# -*- coding: utf-8 -*-
"""maintenance.py —— 维护模式：一键全停（mk438）

用户需求（原话）：
    「我点维护模式，所有用户引擎自动停止、自动报数自动停止，
      不要使用任何功能，等待我维护完成」

原来的实现（mk247）只做了「拦 HTTP 请求」：
    api.py 的 _global_auth_gate 里判断 maintenance_mode，
    非管理员访问 /api/* 返回 503。
问题：
    · 引擎是**后台线程**在跑（_poll_loop 每 5 秒一轮），
      不看 HTTP 请求，所以维护期间照样开奖、照样下单、照样报数；
    · 用户只是刷不到页面，钱还在动。

本模块提供 halt_all()：
    在打开维护模式时，把所有用户的「会花钱/会发消息」的开关全部关掉。

关闭清单（逐一对应真实字段）：
    1. 引擎          engine_state.json → engine_running = False
    2. 自动报数      report_config.json → enabled = False
    3. 自动追号      chase_config.json  → enabled = False
    4. 长龙捕手      dragon_config.json → enabled = False
    5. 特殊杀组      pair_config.json   → enabled = False
    6. 跟投监听      follow_config.json → enabled = False
    7. 抢红包        redpacket.json     → enabled = False
    8. 服务通知      service_notice.json→ enabled = False

设计要点：
  · **不删除任何配置**，只把 enabled 置 False，恢复时用户自己重新打开即可
  · 每个用户 try/except 独立处理，一个坏文件不影响其他人
  · 返回结构化结果，后台界面可以显示「停了 N 个用户」
  · 幂等：重复调用没有副作用
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))

_LOCK = threading.RLock()

# 状态文件（相对用户名目录）。值为要置 False 的键名。
_FLAGS = (
    ("report_config.json", "enabled", "自动报数"),
    ("chase_config.json", "enabled", "自动追号"),
    ("dragon_config.json", "enabled", "长龙捕手"),
    ("pair_config.json", "enabled", "特殊杀组"),
    ("follow_config.json", "enabled", "跟投监听"),
    ("redpacket.json", "enabled", "自动抢红包"),
    ("service_notice.json", "enabled", "服务通知"),
)


def _users_dir():
    try:
        import user_ctx as uc
        return uc.USERS_DIR
    except Exception:
        return os.path.join(_HERE, "data", "users")


def _read(p):
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _write(p, d):
    """原子写，与项目其它 store 保持同一套做法。"""
    tmp = p + ".tmp"
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


def halt_all(reason="维护模式"):
    """把所有用户的所有「自动执行」开关关掉。

    返回:
        {
          "ok": True,
          "users": 处理的用户数,
          "changed": [{"user": ..., "what": [...], "engine": bool}, ...],
          "totalFlags": 关掉的总开关数,
        }
    """
    with _LOCK:
        root = _users_dir()
        users = []
        try:
            users = [d for d in os.listdir(root)
                     if os.path.isdir(os.path.join(root, d))]
        except Exception:
            users = []

        changed = []
        total_flags = 0

        for u in users:
            udir = os.path.join(root, u)
            hits = []
            engine_stopped = False

            # ---- 1) 引擎 ----
            p = os.path.join(udir, "engine_state.json")
            d = _read(p)
            if d is not None and d.get("engine_running"):
                d["engine_running"] = False
                d["engine_started_at"] = None
                rt = d.get("runtime") if isinstance(d.get("runtime"), dict) else {}
                rt["stopped_reason"] = reason
                d["runtime"] = rt
                if _write(p, d):
                    engine_stopped = True
                    hits.append("引擎")

            # ---- 2) 其它自动开关 ----
            for fn, key, label in _FLAGS:
                fp = os.path.join(udir, fn)
                fd = _read(fp)
                if fd is None:
                    continue
                if fd.get(key):
                    fd[key] = False
                    if _write(fp, fd):
                        hits.append(label)

            if hits:
                changed.append({"user": u, "what": hits,
                                "engine": engine_stopped})
                total_flags += len(hits)

        # ---- 3) 内存里的引擎状态也要同步 ----
        #   引擎线程读的是 _STATES 内存对象，只改磁盘文件的话，
        #   正在跑的进程要等到下次 _load_state 才生效（可能是几小时后）。
        try:
            import sys as _s
            _api = _s.modules.get("api")
            if _api is not None:
                for u in users:
                    try:
                        raw = _api._STATES.of(u)
                        if raw and raw.get("engine_running"):
                            raw["engine_running"] = False
                            raw["engine_started_at"] = None
                            rt = raw.get("runtime")
                            if not isinstance(rt, dict):
                                rt = {}
                                raw["runtime"] = rt
                            rt["stopped_reason"] = reason
                    except Exception:
                        pass
        except Exception:
            pass

        try:
            print("[maintenance] 已停止 %d 个用户的 %d 项自动功能（%s）"
                  % (len(changed), total_flags, reason), flush=True)
        except Exception:
            pass

        return {
            "ok": True,
            "users": len(users),
            "changed": changed,
            "changedUsers": len(changed),
            "totalFlags": total_flags,
            "at": int(time.time()),
        }


def blocked_names():
    """维护期间被停掉的功能名（给前端展示用）。"""
    return [label for _f, _k, label in _FLAGS]


# ==========================================================================
# 【mk448】VIP 到期 → 只停这个用户的全部自动功能
#
# 用户要求（原话）：
#   「如果用户正在投注或者是正在使用其他功能，VIP 到期了就直接停止，
#     他的功能就全部停止」
#
# 与 halt_all() 的区别：
#   halt_all() 是「维护模式」，停**全站所有人**；
#   本函数只停**指定的一个用户**，绝不能误伤别人。
#
# 跟 halt_all 一样，必须同时改两处：
#   ① 磁盘上的 *_config.json（下次启动不会又跑起来）
#   ② api._STATES 里的内存状态（正在跑的线程要立刻看到 engine_running=False）
#      只改磁盘的话，正在跑的那轮要等下次 _load_state 才生效，可能几十分钟。
# ==========================================================================
def halt_user(username, reason="VIP 到期"):
    """停掉单个用户的全部自动功能。返回 {"ok","user","what","engine"}。"""
    u = str(username or "").strip()
    if not u:
        return {"ok": False, "msg": "用户名为空"}
    try:
        import user_ctx as _uc
        udir = _uc.user_dir(u, create=False)
    except Exception:
        udir = os.path.join(_users_dir(), u)
    if not os.path.isdir(udir):
        return {"ok": False, "msg": "用户数据目录不存在", "user": u}

    with _LOCK:
        hits = []
        engine_stopped = False

        # ---- 1) 引擎 ----
        p = os.path.join(udir, "engine_state.json")
        d = _read(p)
        if d is not None and d.get("engine_running"):
            d["engine_running"] = False
            d["engine_started_at"] = None
            rt = d.get("runtime") if isinstance(d.get("runtime"), dict) else {}
            rt["stopped_reason"] = reason
            d["runtime"] = rt
            if _write(p, d):
                engine_stopped = True
                hits.append("引擎")

        # ---- 2) 其它自动开关 ----
        for fn, key, label in _FLAGS:
            fp = os.path.join(udir, fn)
            fd = _read(fp)
            if fd is None:
                continue
            if fd.get(key):
                fd[key] = False
                if _write(fp, fd):
                    hits.append(label)

        # ---- 3) 同步内存里的引擎状态（关键：让正在跑的线程立刻停）----
        try:
            import sys as _s
            _api = _s.modules.get("api")
            if _api is not None:
                try:
                    raw = _api._STATES.of(u)
                except Exception:
                    raw = None
                if raw and raw.get("engine_running"):
                    raw["engine_running"] = False
                    raw["engine_started_at"] = None
                    rt = raw.get("runtime")
                    if not isinstance(rt, dict):
                        rt = {}
                        raw["runtime"] = rt
                    rt["stopped_reason"] = reason
                    if "引擎" not in hits:
                        hits.append("引擎")
        except Exception:
            pass

        if hits:
            try:
                print("[vip-expire] 已停止用户 %s 的功能：%s（%s）"
                      % (u, "、".join(hits), reason), flush=True)
            except Exception:
                pass
        return {"ok": True, "user": u, "what": hits,
                "engine": engine_stopped, "at": int(time.time())}
