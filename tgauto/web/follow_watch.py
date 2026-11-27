# -*- coding: utf-8 -*-
"""
跟投模式（自动跟注）核心模块  mk44
--------------------------------------------------
功能：在指定监控群里，实时监听指定用户的下注消息，抓到后原样复制到我方投注窗口群。

实现要点：
1. 复用 tg_api.WORKER 的常驻 asyncio loop + telethon client，挂 @client.on(events.NewMessage)
   事件处理器（真·实时，秒级触发），不新开线程/新连接。
2. 事件回调里做三件事：判断是否监控群 → 判断 sender 是否目标用户 → 解析并复制下注。
3. 投注文案解析复用 play_model.BET_CONTENT_RULES 的口径（内容/金额 空格循环），
   解析不出内容则跳过并记日志（绝不发出垃圾消息）。
4. 跟投金额规则：mode=ratio(1:1，原样复制) / mode=multiple(倍率，按比例缩放，可设上限)。
5. 期号去重：同一 (监控群, 目标用户, 期号) 只跟一次，避免对方重复发/我方重复跟。

对外接口（供 api.py 调用）：
  - FollowWatcher.load() / save(cfg)          配置读写（落盘 follow_config.json）
  - FollowWatcher.attach(tg_module)           绑定 tg_api 模块，挂事件处理器（幂等）
  - FollowWatcher.detach()                    卸掉处理器
  - FollowWatcher.test_extract(group, user)   测试提取：读监控群最近消息，抓目标用户最新下注并预览
  - FollowWatcher.status()                    运行状态（供 UI 显示）
  - FollowWatcher.resolve_sender_id(tg, group, user)  把 @username 解析成数字 id
"""
import asyncio
import json
import os
import re
import threading
import time
from datetime import datetime

_HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None


def _config_file():
    """当前用户的跟投任务配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("follow_config.json")
        except Exception:
            pass
    return os.path.join(_HERE, "follow_config.json")


def _state_file():
    """当前用户的引擎状态文件路径（读 windows 用）。"""
    if _uc is not None:
        try:
            return _uc.path_of("engine_state.json")
        except Exception:
            pass
    return os.path.join(_HERE, "engine_state.json")

MAX_TASKS = 10

DEFAULT_TASK = {
    "id": 1,
    "name": "任务1",
    "enabled": True,
    "group": "",          # 监控群：群链接 / @username / 数字 id
    "user": "",           # 监控用户：@username / 数字 TG ID
    "mode": "ratio",      # ratio=1:1跟投 / multiple=倍率跟投
    "ratio": 100,         # 倍率跟投时的百分比，100=1:1（范围 1~1000）
    "maxAmount": 0,       # 单注金额上限（0=不限），防对方大额把我们带飞
    "minAmount": 0,       # 单注金额下限（0=不限），小于则跳过
    "target": "",         # 可选的独立下发目标；留空=用全局投注窗口群
    # mk70/mk71: 余额策略  inherit=跟全局投注配置 / off=不查直接下注 / continue=不足也下注 / skip=不足跳过
    "balanceCheck": "inherit",
}


def _now():
    return datetime.now().strftime("%H:%M:%S")


def _safe_int(v, d=0):
    try:
        return int(float(str(v).strip()))
    except Exception:
        return d


# ------------------------------------------------------------------
# 下注文案解析：沿用系统统一口径「内容/金额」以空格循环
#   例："大单/100 小双/158000" -> [{"content":"大单","amount":100}, ...]
#       "大双159 小单509"      -> [{"content":"大双","amount":159}, ...]
# ------------------------------------------------------------------
_PAIR_RE = re.compile(r"^(.+?)\s*/\s*(\d+)$")          # 内容/金额  或  内容 / 金额
_TAIL_RE = re.compile(r"^(.+?)(\d+)$")                  # 内容金额（无分隔符，右切数字）



# ---- mk63: 球位盘「空格分隔」格式支持 ----
# 支持: A0 2000 / A0/2000 / A0押2000 / 球A0 2000 / A0-2000
# 球位 = 字母(A-Z 或 大小单双等) + 可选数字/中文，如 A0 / B12 / 大单 / 小双
_BALL_SPLIT_RE = re.compile(r'^([A-Za-z]{1,2}\d{1,2}|[大小单双龙虎]{1,3}|\d{1,2}号?|和值\d{1,2})$')
_AMT_ONLY_RE = re.compile(r'^\d{1,7}$')

def _try_ball_pairs(tokens):
    """把 ['A0','2000','A2','2000',...] 这类「球位+金额」交替序列合并成 units。
    返回 (units, consumed_all) —— consumed_all 为 True 表示整段都被识别为球位盘。
    """
    units = []
    i = 0
    n = len(tokens)
    while i < n - 1:
        a, b = tokens[i], tokens[i+1]
        la = a.lstrip('@#')
        # 球位在前、金额在后
        if _BALL_SPLIT_RE.match(la) and _AMT_ONLY_RE.match(b):
            # 排除纯数字球位歧义：球位不能只是数字(除非带「号」)
            if not re.match(r'^\d{1,2}号$', la) and not re.match(r'^和值\d{1,2}$', la):
                if la.isdigit():
                    i += 1
                    continue
            units.append({"content": la, "amount": int(b), "raw": "%s %s" % (a, b)})
            i += 2
            continue
        i += 1
    return units

def parse_bet_text(text, rules=None):
    """把一段下注文案解析成 [{content, amount, raw}]；解析不出返回 []。

    rules: play_model.BET_CONTENT_RULES（可选，用于取 min/max/forbid_words）
    """
    if not text:
        return []
    rules = rules or {}
    amt_cfg = rules.get("amount") or {}
    amin = _safe_int(amt_cfg.get("min", 1), 1)
    amax = _safe_int(amt_cfg.get("max", 1000000), 1000000)
    forbid = [w for w in (rules.get("forbid_words") or []) if w]

    units = []
    # 【mk63】先尝试「球位盘」空格分隔格式：A0 2000 A2 2000 B0 7000 ...
    _toks = [t for t in re.split(r"[\s\u3000\r\n]+", str(text).strip()) if t]
    _ball_units = _try_ball_pairs(_toks)
    if _ball_units:
        _out = []
        for _u in _ball_units:
            if _u["amount"] < amin or _u["amount"] > amax:
                continue
            if any(w in _u["raw"] for w in forbid):
                continue
            _out.append(_u)
        if _out:
            return _out
    # 按空白（含全角空格）切，支持换行
    for token in re.split(r"[\s\u3000\r\n]+", str(text).strip()):
        token = token.strip()
        if not token:
            continue
        content = amount = None
        m = _PAIR_RE.match(token)
        if m:
            content, amount = m.group(1).strip(), _safe_int(m.group(2))
        else:
            m = _TAIL_RE.match(token)
            if m:
                content, amount = m.group(1).strip(), _safe_int(m.group(2))
        if content is None or amount is None:
            continue
        # 过滤明显不是投注 token 的内容（纯数字、纯金额、含禁词、超长）
        if not content or len(content) > 16:
            continue
        if content.isdigit():
            continue
        if any(w in token for w in forbid):
            continue
        if amount < amin or amount > amax:
            continue
        units.append({"content": content, "amount": amount, "raw": token})
    return units


def format_follow_text(units, scale=1.0, max_amount=0, min_amount=0):
    """把解析出的注按 内容/金额 重新拼成下发文案；空格循环，禁止 " | "。"""
    parts = []
    for u in units:
        amt = int(round(u["amount"] * scale)) if scale != 1.0 else int(u["amount"])
        if max_amount and amt > max_amount:
            amt = int(max_amount)
        if min_amount and amt < min_amount:
            continue
        if amt <= 0:
            continue
        parts.append("%s/%d" % (u["content"], amt))
    return " ".join(parts)


class FollowWatcher:
    """跟投监控器（单例使用）。

    【多用户】配置按用户名分开缓存：self._cfgs[username]。
    cfg 属性保留（兼容旧代码），返回「当前用户」的配置。
    """

    def __init__(self):
        self._cfgs = {}                # username -> cfg
        self._lock = threading.Lock()
        self._tg = None                # tg_api 模块
        # 【mk105】多用户隔离：handler / 监听态 / 去重表 / 统计全部按用户分开。
        #   原来 _handler / _attached 是全局单例：第二个用户点「开启跟投」会被
        #   attach() 的「已在监听」早退直接跳过 → 他的 client 上根本没挂处理器，
        #   表现为「跟投开了但不跟」。
        self._handlers = {}            # username -> telethon 事件处理器
        self._attached = set()         # 已挂载监听的 username 集合
        self._seen_by = {}             # username -> {task_id: 最近处理过的消息 key}
        self._stats_by = {}            # username -> 统计 dict
        self._log_fn = None

    def _is_attached(self, u=None):
        return (u or self._u()) in self._attached

    def _worker_for(self, tg_module, u=None):
        """取某用户的具体 TGWorker（绕过依赖线程上下文的 WORKER 代理）。"""
        if tg_module is None:
            tg_module = self._tg
        if tg_module is None:
            return None
        try:
            if hasattr(tg_module, "get_worker"):
                owner = u or self._u()
                slot = 0
                try:
                    with open(_state_file(), encoding="utf-8") as f:
                        state = json.load(f)
                    slot = int(state.get("tg_active_slot") or 0)
                except Exception:
                    pass
                return tg_module.get_worker(owner, slot)
        except Exception:
            pass
        return getattr(tg_module, "WORKER", None)

    @property
    def _stats(self):
        """当前用户的统计容器（事件回调/复制下注里直接读写）。"""
        u = self._u()
        s = self._stats_by.get(u)
        if s is None:
            s = {"hits": 0, "sent": 0, "skipped": 0, "errors": 0,
                 "last_hit_at": None, "last_sent_at": None,
                 "last_text": "", "last_error": "", "last_balance": None}
            self._stats_by[u] = s
        return s

    @property
    def _seen(self):
        """当前用户的去重表。"""
        u = self._u()
        d = self._seen_by.get(u)
        if d is None:
            d = {}
            self._seen_by[u] = d
        return d

    # ---------------- 多用户配置容器 ----------------
    def _u(self):
        if _uc is not None:
            try:
                return _uc.get_current()
            except Exception:
                pass
        return "admin"

    @property
    def cfg(self):
        """当前用户的配置（不存在则从磁盘加载）。"""
        u = self._u()
        with self._lock:
            c = self._cfgs.get(u)
            if c is None:
                c = {"enabled": False, "tasks": [], "updated_at": None}
                self._cfgs[u] = c
                self._load_into(u, c)
            return c

    @cfg.setter
    def cfg(self, v):
        u = self._u()
        with self._lock:
            self._cfgs[u] = v

    def _path_for(self, u):
        if _uc is not None:
            try:
                return _uc.path_of("follow_config.json", u)
            except Exception:
                pass
        return os.path.join(_HERE, "follow_config.json")

    def _load_into(self, u, c):
        try:
            with open(self._path_for(u), "r", encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict):
                c["enabled"] = bool(d.get("enabled", False))
                tasks = d.get("tasks") or []
                c["tasks"] = [self._norm_task(t, i + 1) for i, t in enumerate(tasks)][:MAX_TASKS]
                c["updated_at"] = d.get("updated_at")
        except Exception:
            pass
        return c

    # ---------------- 配置读写 ----------------
    def load(self):
        u = self._u()
        with self._lock:
            c = self._cfgs.get(u)
            if c is None:
                c = {"enabled": False, "tasks": [], "updated_at": None}
                self._cfgs[u] = c
        return self._load_into(u, c)

    def save(self, body):
        """保存配置；兼容两种入参：
          ① {enabled, tasks:[...]}          —— 旧多任务结构
          ② {enabled, group, user, mode, ratio, target, minAmount, maxAmount}
                                           —— mk54 扁平跟投结构（引擎页跟投模式）
        """
        body = body or {}
        tasks = body.get("tasks")
        if isinstance(tasks, list):
            # 【mk80】补校验：数组结构同样要求每条任务都有群和用户，防止空壳写坏配置
            _bad = []
            for _i, _t in enumerate(tasks):
                if not isinstance(_t, dict):
                    continue
                _g2 = str(_t.get("group") or "").strip()
                _u2 = str(_t.get("user") or "").strip()
                if not _g2:
                    _bad.append("第%d条：请填写监控群（群链接或 @用户名）" % (_i + 1))
                elif not _u2:
                    _bad.append("第%d条：请填写监控用户（@用户名 或数字 ID）" % (_i + 1))
            if _bad:
                return {"ok": False, "msg": "；".join(_bad)}
            self.cfg["tasks"] = [self._norm_task(t, i + 1) for i, t in enumerate(tasks)][:MAX_TASKS]
        elif ("group" in body) or ("user" in body):
            # 扁平结构 → 收敛成单任务，保持引擎内部 tasks 口径不变
            # 【mk80】补校验：群/用户为空时不落盘，避免把可用配置写坏
            _g = str(body.get("group") or "").strip()
            _u = str(body.get("user") or "").strip()
            if not _g and not _u:
                return {"ok": False, "msg": "请填写监控群和监控用户"}
            if not _g:
                return {"ok": False, "msg": "请填写监控群（群链接或 @用户名）"}
            if not _u:
                return {"ok": False, "msg": "请填写监控用户（@用户名 或数字 ID）"}
            task_body = dict(body)
            # Flat form enabled is the watcher master, not the task switch.
            task_body["enabled"] = bool(body.get("taskEnabled", True))
            self.cfg["tasks"] = [self._norm_task(task_body, 1)]
        if "enabled" in body:
            self.cfg["enabled"] = bool(body.get("enabled"))
        self.cfg["updated_at"] = time.time()
        try:
            self._resolve_user_ids()
        except Exception:
            pass
        try:
            with open(self._path_for(self._u()), "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            return {"ok": False, "msg": "保存失败: %s" % e}
        # 配置变更后自动重挂监听
        if self._tg is not None:
            try:
                self.attach(self._tg)
            except Exception:
                pass
        return {"ok": True, "data": self.cfg}

    def _resolve_user_ids(self):
        """mk69: 把任务里的 @username 自动解析成数字 user_id 并缓存。
        用户只需填用户名；后台静默解析，匹配时优先用稳定的 user_id。
        """
        tg = self._tg
        if tg is None:
            return
        # 【mk105】显式取当前用户的 worker（不依赖线程上下文的 WORKER 代理）
        worker = self._worker_for(tg, self._u())
        if worker is None or not hasattr(worker, "submit"):
            return
        for task in (self.cfg.get("tasks") or []):
            u = str(task.get("user") or "").strip()
            if not u:
                continue
            # 已是数字 id：直接回填
            if u.lstrip("-").isdigit():
                if str(task.get("user_id") or "") != u.lstrip("-"):
                    task["user_id"] = u.lstrip("-")
                continue
            # 已有缓存：跳过
            if str(task.get("user_id") or "").strip():
                continue
            try:
                r = worker.submit(worker._probe_user_async(u), timeout=20)
            except Exception:
                r = None
            if isinstance(r, dict) and r.get("ok") and r.get("id") is not None:
                task["user_id"] = str(r.get("id"))
                self._log("已解析用户名 %s → user_id=%s" % (u, r.get("id")))
            else:
                self._log("用户名 %s 解析失败，暂用 username 匹配" % u, "warn")

    def _norm_task(self, t, idx):
        t = t or {}
        return {
            "id": _safe_int(t.get("id"), idx),
            "name": str(t.get("name") or ("任务%d" % idx)),
            "enabled": bool(t.get("enabled", True)),
            "group": str(t.get("group") or "").strip(),
            "user": str(t.get("user") or "").strip(),
            "user_id": (str(t.get("user_id")).strip() if t.get("user_id") not in (None,"") else ""),
            "mode": (t.get("mode") or "ratio") if t.get("mode") in ("ratio", "multiple") else "ratio",
            "ratio": max(1, min(1000, _safe_int(t.get("ratio"), 100))),
            "maxAmount": max(0, _safe_int(t.get("maxAmount"), 0)),
            "minAmount": max(0, _safe_int(t.get("minAmount"), 0)),
            "target": str(t.get("target") or "").strip(),
            "balanceCheck": (t.get("balanceCheck") if t.get("balanceCheck") in ("inherit","off","continue","skip") else "inherit"),
        }

    # ---------------- 日志 / 状态 ----------------
    def set_logger(self, fn):
        self._log_fn = fn

    def _log(self, msg, level="info"):
        try:
            if self._log_fn:
                self._log_fn("[follow] %s" % msg, level)
            else:
                print("[follow] %s" % msg, flush=True)
        except Exception:
            pass

    def status(self):
        return {
            "enabled": self.cfg.get("enabled", False),
            "attached": self._is_attached(),
            "tasks": len(self.cfg.get("tasks") or []),
            "stats": dict(self._stats),
            "updated_at": self.cfg.get("updated_at"),
        }

    def public(self):
        """给前端的配置视图。"""
        return {
            "enabled": self.cfg.get("enabled", False),
            "tasks": self.cfg.get("tasks") or [],
            "maxTasks": MAX_TASKS,
            "attached": self._is_attached(),
            "stats": dict(self._stats),
            "updated_at": self.cfg.get("updated_at"),
        }

    def stats(self):
        return dict(self._stats)

    def toggle(self, on, tg_module=None):
        """开启/关闭跟投监听。"""
        # 【mk83】切换前强制从磁盘重载当前用户配置，避免用了旧/空的内存快照
        #   （原来直接读 self.cfg，多用户场景下可能拿到别的用户或未加载的空配置，
        #    导致明明有任务却报「请先添加至少一个跟投任务」）
        try:
            _u = self._u()
            with self._lock:
                c = self._cfgs.get(_u)
                if c is None:
                    c = {"enabled": False, "tasks": [], "updated_at": None}
                    self._cfgs[_u] = c
                    self._load_into(_u, c)
        except Exception:
            pass
        self.cfg["enabled"] = bool(on)
        self.cfg["updated_at"] = time.time()
        try:
            with open(self._path_for(self._u()), "w", encoding="utf-8") as f:
                json.dump(self.cfg, f, ensure_ascii=False, indent=2)
        except Exception as e:
            return {"ok": False, "msg": "保存失败: %s" % e}
        if tg_module is not None:
            self._tg = tg_module
        if on:
            _tasks = [t for t in (self.cfg.get("tasks") or [])
                      if isinstance(t, dict) and t.get("enabled", True)
                      and str(t.get("group") or "").strip()
                      and str(t.get("user") or "").strip()]
            if not _tasks:
                self.cfg["enabled"] = False
                try:
                    with open(self._path_for(self._u()), "w", encoding="utf-8") as f:
                        json.dump(self.cfg, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass
                return {"ok": False, "msg": "没有有效的跟投任务：请填写监控群、监控用户并启用任务", "enabled": False, "attached": False}
            try:
                self._resolve_user_ids()
                with open(self._path_for(self._u()), "w", encoding="utf-8") as f:
                    json.dump(self.cfg, f, ensure_ascii=False, indent=2)
            except Exception:
                pass
            if self._tg is None:
                return {"ok": False, "msg": "TG 模块未就绪", "enabled": True}
            r = self.attach(self._tg)
            if not r.get("ok"):
                return {"ok": False, "msg": r.get("msg"), "enabled": True}
        else:
            self.detach()
            r = {"ok": True}
        return {"ok": True, "enabled": bool(on), "attached": self._is_attached()}

    # ---------------- 事件监听接入 ----------------
    def attach(self, tg_module):
        """绑定 tg_api 模块并挂事件处理器（幂等，按用户隔离）。"""
        self._tg = tg_module
        owner = self._u()
        if not (self.cfg.get("enabled") and self.cfg.get("tasks")):
            return {"ok": True, "attached": self._is_attached(owner), "msg": "未启用或无任务"}
        # 【mk105】必须取「该用户自己的」worker：原来用 WORKER 代理，它会依赖
        #   线程上下文，在多用户/请求线程里可能解析到别人的 client。
        worker = self._worker_for(tg_module, owner)
        if worker is None or not getattr(worker, "loop", None):
            return {"ok": False, "msg": "TG loop 未就绪"}
        if owner in self._attached and self._handlers.get(owner) is not None:
            return {"ok": True, "attached": True, "msg": "已在监听"}
        try:
            # 【mk105】先确保 loop 起来，再取该用户自己的 client
            if not getattr(worker, "loop", None):
                worker.start()
            client = getattr(worker, "client", None)
            if client is None:
                return {"ok": False, "msg": "TG client 未连接"}
            attached = worker.submit(self._attach_async(owner, client), timeout=30)
            if attached is not True:
                return {"ok": False, "attached": False,
                        "msg": (attached.get("error") if isinstance(attached, dict) else "TG 监听挂载未完成")}
            self._attached.add(owner)
            self._log("事件监听已挂载[%s]，任务数 %d" % (
                owner, len(self.cfg.get("tasks") or [])))
            return {"ok": True, "attached": True}
        except Exception as e:
            self._log("挂载失败 %r" % (e,), "error")
            return {"ok": False, "msg": "挂载失败: %s" % e}

    async def _attach_async(self, owner, client):
        """在 TG 常驻 loop 里给指定用户的 client 注册 NewMessage 处理器。
        【mk105】client 由调用方显式传入，不再走依赖线程上下文的 worker 代理。
        """
        from telethon import events
        if client is None:
            raise RuntimeError("TG client 未连接")
        # 先卸旧的，避免重复挂载
        _old = self._handlers.get(owner)
        if _old is not None:
            try:
                client.remove_event_handler(_old)
            except Exception:
                pass
            self._handlers[owner] = None

        watcher = self
        slot = 0
        try:
            worker = self._worker_for(self._tg, owner)
            slot = int(getattr(worker, "slot", 0) or 0)
        except Exception:
            pass
        @client.on(events.NewMessage(incoming=True))
        async def _on_msg(event):
            # 事件回调跑在 tg-loop 线程里，先恢复该事件归属的用户上下文
            if _uc is not None:
                try:
                    _uc.set_current(owner)
                except Exception:
                    pass
            try:
                import tg_api as _tg_slot
                previous_slot = _tg_slot.get_slot()
                _tg_slot.set_slot(slot)
                await watcher._handle_event(event, client)
            except Exception as e:
                watcher._stats["errors"] += 1
                watcher._stats["last_error"] = repr(e)
                watcher._log("事件处理异常 %r" % (e,), "error")
            finally:
                try:
                    _tg_slot.set_slot(previous_slot)
                except Exception:
                    pass
                if _uc is not None:
                    try:
                        _uc.clear_current()
                    except Exception:
                        pass

        self._handlers[owner] = _on_msg
        return True

    def detach(self):
        owner = self._u()
        # 【mk264】不再依赖 _attached 集合：只要 _handlers 里还有该 owner 的 handler
        #   就尝试移除。原实现 `if owner in self._attached` 在进程重启后
        #   （_attached 为空但 handler 仍挂在 client 上）会跳过移除，
        #   导致「关了跟投还在跟」。
        _h = self._handlers.get(owner)
        if _h is not None or owner in self._attached:
            try:
                worker = self._worker_for(self._tg, owner)
                if worker is not None and getattr(worker, "loop", None):
                    worker.submit(self._detach_async(owner, getattr(worker, "client", None)),
                                  timeout=15)
            except Exception:
                pass
        self._attached.discard(owner)
        self._handlers[owner] = None
        return {"ok": True}

    async def _detach_async(self, owner, client):
        _h = self._handlers.get(owner)
        if client is not None and _h is not None:
            try:
                client.remove_event_handler(_h)
            except Exception:
                pass
        self._handlers[owner] = None
        return True

    # ---------------- 事件处理 ----------------
    async def _handle_event(self, event, client):
        # 【mk264】总开关兜底：detach() 在某些情况下（进程重启后 _attached 为空、
        #   toggle 走了异常分支）没能真正移除 handler，handler 会继续挂在 client 上。
        #   原实现只检查 task.enabled，不看 cfg.enabled → 用户关了跟投总开关，
        #   只要任务还是 enabled 就继续跟单，表现为「我关了它还在跟」。
        #   这里每次事件都实时读盘校验总开关，关了就立刻不跟。
        try:
            _u = self._u()
            _c = self._cfgs.get(_u)
            if _c is None:
                _c = {"enabled": False, "tasks": []}
                self._cfgs[_u] = _c
            # 每次都从磁盘重读，保证「刚关掉就立刻不跟」（内存缓存可能是旧的）
            self._load_into(_u, _c)
            if not _c.get("enabled"):
                return
        except Exception:
            pass
        msg = event.message
        if not msg or not (msg.raw_text or "").strip():
            return
        text = msg.raw_text.strip()
        # 只处理看起来像下注文案的消息（含 "/" 或能解析出注）
        units_preview = parse_bet_text(text)
        if not units_preview:
            return

        chat_id = None
        try:
            chat = await event.get_chat()
            chat_id = getattr(chat, "id", None)
            chat_username = getattr(chat, "username", None) or ""
            chat_title = getattr(chat, "title", None) or ""
        except Exception:
            chat_username, chat_title = "", ""

        sender_id = str(getattr(msg, "sender_id", "") or "")
        try:
            sender = await event.get_sender()
            sender_username = getattr(sender, "username", None) or ""
        except Exception:
            sender_username = ""

        for task in (self.cfg.get("tasks") or []):
            if not task.get("enabled"):
                continue
            if not task.get("group") or not task.get("user"):
                continue
            if not self._match_group(task, chat_id, chat_username, chat_title):
                continue
            if not self._match_user(task, sender_id, sender_username):
                continue
            # 期号去重：优先用消息里的期号，取不到就用 msg.id
            issue = self._extract_issue(text) or ("m%s" % msg.id)
            key = "%s|%s" % (task.get("id"), issue)
            if self._seen.get(task.get("id")) == key:
                continue
            self._seen[task.get("id")] = key

            self._stats["hits"] += 1
            self._stats["last_hit_at"] = _now()
            self._stats["last_text"] = text[:200]
            self._log("命中 [%s] 群=%s 用户=%s 期=%s :: %s"
                      % (task.get("name"), chat_title or chat_username, sender_username or sender_id, issue, text[:120]))
            await self._copy_bet(task, units_preview, client)
            break   # 一个任务命中即可，避免同群多任务重复跟

    def _match_group(self, task, chat_id, chat_username, chat_title):
        g = (task.get("group") or "").strip()
        gl = g.lower()
        if gl.startswith("https://t.me/") or gl.startswith("t.me/"):
            gl = gl.split("/")[-1].split("?")[0]
        if gl.startswith("@"):
            gl = gl[1:]
        # 数字 id
        if g.lstrip("-").isdigit() and chat_id is not None:
            return str(chat_id) == g.lstrip("-") or str(chat_id) == g
        if chat_username and gl == str(chat_username).lower():
            return True
        if chat_title and gl == str(chat_title).lower():
            return True
        # 兜底：群目标字符串包含关系（标题里带关键词）
        return bool(gl and chat_title and gl in str(chat_title).lower())

    def _match_user(self, task, sender_id, sender_username):
        # mk69: 优先用后台解析缓存过的 user_id（稳定），username 作回退
        uid = str(task.get("user_id") or "").strip()
        if uid and uid.lstrip("-").isdigit() and sender_id is not None:
            if str(sender_id) == uid.lstrip("-"):
                return True
        u = (task.get("user") or "").strip()
        ul = u.lower()
        if ul.startswith("@"):
            ul = ul[1:]
        if u.lstrip("-").isdigit():
            return str(sender_id) == u
        if sender_username and ul == str(sender_username).lower():
            return True
        return False

    @staticmethod
    def _extract_issue(text):
        """从文案里提取期号（3~8 位连续数字，且后面跟 ':' 或 '期' 更可靠）。"""
        m = re.search(r"(\d{4,8})\s*[:：期]", text)
        if m:
            return m.group(1)
        m = re.search(r"第\s*(\d{4,8})\s*期", text)
        if m:
            return m.group(1)
        return ""

    # ---------------- 复制下注 ----------------
    async def _query_balance(self, target):
        """mk68: 静默实时查询余额（复用 tg_api.WORKER.ask_balance）。
        返回主币种余额 float；查不到/超时/异常返回 None。
        """
        tg = self._tg
        if tg is None:
            return None
        worker = self._worker_for(tg, self._u())
        if worker is None or not hasattr(worker, 'ask_balance'):
            self._log('余额查询不可用（WORKER.ask_balance 缺失）', 'warn')
            return None
        try:
            loop = asyncio.get_event_loop()
            snap = await loop.run_in_executor(
                None, lambda: worker.ask_balance(target, keyword="余额", wait=6))
        except Exception as e:
            self._log('余额查询异常：%r' % (e,), 'warn')
            return None
        if not snap:
            return None
        if isinstance(snap, (int, float)):
            return float(snap)
        if isinstance(snap, dict):
            for k in ('balance', 'amount', 'main', 'mainCoin', 'value'):
                v = snap.get(k)
                if isinstance(v, (int, float)):
                    return float(v)
                if isinstance(v, str):
                    try:
                        return float(v.strip())
                    except Exception:
                        pass
            bal = snap.get('balances') or snap.get('items') or []
            if isinstance(bal, list):
                for it in bal:
                    if isinstance(it, dict) and it.get('main'):
                        try:
                            return float(it.get('amount') or it.get('balance') or 0)
                        except Exception:
                            pass
        return None

    async def _copy_bet(self, task, units, client):
        mode = task.get("mode", "ratio")
        if mode == "multiple":
            scale = max(1, _safe_int(task.get("ratio"), 100)) / 100.0
        else:
            scale = 1.0
        outgoing = format_follow_text(units, scale=scale,
                                      max_amount=task.get("maxAmount", 0),
                                      min_amount=task.get("minAmount", 0))
        if not outgoing:
            self._stats["skipped"] += 1
            self._log("解析后无可跟注（被上下限过滤），跳过", "warn")
            return
        targets = [task.get("target")] if task.get("target") else self._window_targets()
        if not targets:
            self._stats["skipped"] += 1
            self._log("无可用下发目标（投注窗口群为空）", "warn")
            return
        # mk70: 余额策略按任务开关 balanceCheck 分支（off=不查直接下注 / continue=查了不足也下 / skip=不足跳过）
        bc = task.get("balanceCheck") or "inherit"
        if bc == "inherit":
            # 跟全局投注配置（settings_model.lowBalanceAction：no_check/continue/auto_stop）
            _g = "no_check"
            try:
                _g = (self._global_low_balance_action() or "no_check")
            except Exception:
                _g = "no_check"
            bc = {"no_check": "off", "continue": "continue", "auto_stop": "skip"}.get(_g, "off")
        if bc not in ("off", "continue", "skip"):
            bc = "off"
        need_amt = 0.0
        for _tok in str(outgoing).split():
            if "/" in _tok:
                try:
                    need_amt += float(_tok.rsplit("/", 1)[1])
                except Exception:
                    pass
        if bc == "off":
            self._log("余额检查已关闭（off），直接跟出（本次需 %.2f）" % need_amt)
        else:
            snap = await self._query_balance(targets[0])
            if snap is not None:
                self._stats["last_balance"] = snap
                try:
                    cur_amt = float(snap)
                except Exception:
                    cur_amt = 0.0
                if bc == "skip" and need_amt > 0 and cur_amt < need_amt:
                    self._stats["skipped"] += 1
                    self._log("余额不足跳过：当前 %.4f < 需下注 %.2f" % (cur_amt, need_amt), "warn")
                    return
                self._log("下注前余额快照：%.4f（本次需 %.2f，策略 %s）" % (cur_amt, need_amt, bc))
            else:
                if bc == "skip":
                    self._log("下注前余额查询失败/超时，跳过本次跟投", "warn")
                    self._stats["skipped"] += 1
                    return
                self._log("余额查询失败/超时，但策略为 %s，照常跟出" % bc, "warn")

        for t in targets:
            try:
                r = await client.send_message(t, outgoing)
                self._stats["sent"] += 1
                self._stats["last_sent_at"] = _now()
                self._log("已跟出 → %s :: %s" % (t, outgoing))
            except Exception as e:
                self._stats["errors"] += 1
                self._stats["last_error"] = repr(e)
                self._log("跟出失败 → %s : %r" % (t, e), "error")

    def _window_targets(self):
        """从 STATE（由 api.py 注入 provider）取投注窗口群的目标列表。

        【mk94】防「改群后仍发旧群」：每次下注前先强制从磁盘重读 engine_state.json
        覆盖内存 STATE["windows"]。根因：改群只写落盘，运行中的旧进程内存里仍是旧
        windows，provider 读内存 → 继续发到旧群。这里下注前刷一遍，保证立即生效、
        无需重启。读失败则回退内存态，绝不影响现有逻辑。
        """
        try:
            if callable(self._windows_provider):
                provider = self._windows_provider
            else:
                provider = lambda: []
            ws = provider() or []
            # 磁盘覆盖：读 engine_state.json 的 windows，作为最新权威值
            try:
                import json as _json
                _state_fp = _state_file()
                with io.open(_state_fp, encoding="utf-8") as _f:
                    _d = _json.load(_f)
                # 每个 TG 槽位使用自己的投注群；slot>0 禁止回退主账号窗口。
                _sl = 0
                try:
                    import sys as _sys
                    _tm = _sys.modules.get("tg_api")
                    _sl = int(_tm.get_slot() or 0) if _tm is not None else 0
                except Exception:
                    _sl = 0
                if _sl > 0:
                    _dw = ((_d.get("_slots") or {}).get(str(_sl)) or {}).get("windows")
                    ws = _dw if isinstance(_dw, list) else []
                else:
                    _dw = _d.get("windows")
                    if isinstance(_dw, list) and _dw:
                        ws = _dw
            except Exception:
                pass  # 读盘失败就用内存态
        except Exception:
            ws = []
        out = []
        for w in ws:
            if not isinstance(w, dict):
                continue
            if w.get("enabled") is False:
                continue
            t = w.get("target") or w.get("username") or w.get("id")
            if t:
                out.append(t)
        return out

    def _global_low_balance_action(self):
        """mk71b: 读全局投注配置的 lowBalanceAction（no_check/continue/auto_stop）。
        优先取 api.py 注入的 STATE["settings"]；无注入时回读落盘 engine_settings.json；
        读取失败/未配置时回落 no_check（与 settings_model.DEFAULT 一致）。"""
        # 1) 注入优先（api.py 同进程注入，实时值）
        try:
            prov = getattr(self, "_settings_provider", None)
            if callable(prov):
                obj = prov()
                if isinstance(obj, dict):
                    v = str(obj.get("lowBalanceAction") or "").strip()
                    if v in ("no_check", "continue", "auto_stop"):
                        return v
        except Exception:
            pass
        # 2) 落盘回退（跨进程/未注入场景）
        try:
            import os, json
            if _uc is not None:
                fp = _uc.path_of("engine_settings.json")
            else:
                fp = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "engine_settings.json")
            with io.open(fp, encoding="utf-8") as f:
                obj = json.load(f)
            if isinstance(obj, dict):
                v = str(obj.get("lowBalanceAction") or "").strip()
                if v in ("no_check", "continue", "auto_stop"):
                    return v
        except Exception:
            pass
        return "no_check"

    def set_settings_provider(self, fn):
        """mk71b: 由 api.py 注入，返回 STATE["settings"]（全局投注配置对象）。"""
        self._settings_provider = fn
    # 由 api.py 注入：返回 STATE["windows"]
    _windows_provider = staticmethod(lambda: [])

    def set_windows_provider(self, fn):
        self._windows_provider = fn

    # ---------------- 测试提取（同步，供 API 调用） ----------------
    def test_extract(self, group, user, limit=200):
        """读监控群最近消息，找目标用户最新一条可解析的下注文案并预览。"""
        tg = self._tg
        if tg is None:
            return {"ok": False, "error": "TG 模块未绑定"}
        owner = self._u()
        # 【mk105】显式取该用户自己的 worker，并把 client 直接传进协程。
        #   原来走 WORKER 代理 + 在协程里重新解析 client，协程跑在 tg-loop 线程时
        #   user_ctx 上下文已丢失 → 回落到 admin 的 client → 读不到自己的群，
        #   前端就提示「没有」。这是「抓取不到」的真正根因。
        worker = self._worker_for(tg, owner)
        if worker is None:
            return {"ok": False, "error": "TG 未初始化"}
        try:
            # 【mk105】先启动 loop 再取 client（未启动时 client 必为 None）。
            worker.start()
            client = getattr(worker, "client", None)
            if client is None:
                return {"ok": False, "error": "TG 未连接：请先登录 / 检查网络"}
            # 【mk83】前端 long 超时 45s，后端留 5s 余量 → 40s（原 60s 会让前端先超时）
            r = worker.submit(self._test_extract_async(group, user, limit, client),
                              timeout=40)
            return r
        except Exception as e:
            return {"ok": False, "error": "测试提取异常: %s" % e}

    async def _test_extract_async(self, group, user, limit, client=None):
        import play_model as pm
        if client is None:
            # 兜底（兼容旧调用）：协程内解析可能回落到 admin，仅作最后手段
            worker = self._worker_for(self._tg, self._u())
            client = getattr(worker, "client", None)
        if client is None:
            return {"ok": False, "error": "TG 未连接：请先登录 / 检查网络"}
        try:
            if not await client.is_user_authorized():
                return {"ok": False, "error": "TG 未授权，请先登录"}
        except Exception:
            return {"ok": False, "error": "TG 授权状态检查失败"}

        # 【mk83】群目标归一化：支持 https://t.me/xxx、t.me/xxx、@xxx、数字 id
        #   原实现直接把原始串丢给 get_entity，填「群链接」必定解析失败 → 用户看到「没读取到消息」
        raw_g = str(group or "").strip()
        g = raw_g
        lg = g.lower()
        for _pre in ("https://t.me/", "http://t.me/", "https://telegram.me/", "t.me/", "telegram.me/"):
            if lg.startswith(_pre):
                g = g[len(_pre):]
                break
        g = g.split("/")[0].split("?")[0].strip()
        if not g:
            return {"ok": False, "error": "监控群无法识别（请填群链接或 @用户名）"}
        # 【mk83】邀请链接无法用 get_entity 解析：t.me/+xxxx、t.me/joinchat/xxxx
        if g.startswith("+") or g.lower() == "joinchat":
            return {"ok": False, "error": "不支持邀请链接（t.me/+xxx 或 joinchat），请填群公开链接（t.me/群名）或 @群名"}
        if g.lstrip("-").isdigit():
            ent = int(g)
        elif g.startswith("@"):
            ent = g
        else:
            ent = "@" + g
        try:
            ent = await client.get_entity(ent)
        except Exception as e:
            return {"ok": False, "error": "监控群解析失败（我方账号是否已进群？）: %s" % e}

        want_uid = None
        want_uname = None
        u = str(user or "").strip()
        if u.lstrip("-").isdigit():
            want_uid = str(u)
        else:
            want_uname = u.lstrip("@").lower()
        if not want_uid and not want_uname:
            return {"ok": False, "error": "监控用户为空"}

        scanned = 0
        # 【mk83】性能修复：原实现每条消息都 await m.get_sender()（200 条 = 200 次 API 调用），
        #   导致耗时远超前端 12s 超时 → 前端 abort 后回退 mock → 用户看到「没读取到消息」。
        #   现在：sender 结果按 id 缓存；且只有「sender_id 直接命中」或「还没确定 uid」时才查 sender。
        _sender_cache = {}
        try:
            # 先尝试用 user 反查实体，拿到数字 id 可跳过逐条 get_sender
            if not want_uid and want_uname:
                try:
                    _ent2 = await client.get_entity("@" + want_uname)
                    _id2 = getattr(_ent2, "id", None)
                    if _id2 is not None:
                        want_uid = str(_id2)
                except Exception:
                    pass
            async for m in client.iter_messages(ent, limit=int(limit)):
                scanned += 1
                text = (m.raw_text or "").strip()
                if not text:
                    continue
                sid = str(getattr(m, "sender_id", "") or "")
                hit_user = False
                if want_uid and sid == want_uid:
                    hit_user = True
                if not hit_user and want_uname:
                    # 只在 sender_id 没命中时才查 sender，且带缓存（同一人只查一次）
                    if sid and sid in _sender_cache:
                        sun = _sender_cache[sid]
                    else:
                        sun = ""
                        try:
                            snd = await m.get_sender()
                            sun = (getattr(snd, "username", None) or "").lower()
                        except Exception:
                            sun = ""
                        if sid:
                            _sender_cache[sid] = sun
                    if sun and sun == want_uname:
                        hit_user = True
                        if not want_uid:
                            want_uid = sid
                if not hit_user:
                    continue
                units = parse_bet_text(text, getattr(pm, "BET_CONTENT_RULES", None))
                if not units:
                    continue
                return {
                    "ok": True,
                    "group_id": getattr(ent, "id", None),
                    "group_title": getattr(ent, "title", None),
                    "user_id": want_uid or sid,
                    "issue": self._extract_issue(text),
                    "raw": text[:300],
                    "text": text[:300],   # 【mk83】与前端口径对齐（原来只给 raw，前端读 text 拿不到 → 显示空白）
                    "units": units,
                    "scanned": scanned,
                    "date": m.date.strftime("%m-%d %H:%M:%S") if getattr(m, "date", None) else "",
                }
        except Exception as e:
            return {"ok": False, "error": "读取消息失败: %s" % e}
        return {"ok": False, "error": "最近 %d 条消息里没找到该用户的下注文案" % scanned}


# 全局单例
WATCHER = FollowWatcher()