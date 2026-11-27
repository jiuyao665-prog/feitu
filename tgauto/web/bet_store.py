# -*- coding: utf-8 -*-
"""杀组算法（大小 / 单双 / 组合盘）+ 倍投

三组，各自独立开关：
    bs    大小     大 / 小
    oe    单双     单 / 双
    combo 组合盘   大单 / 大双 / 小单 / 小双

每组两种来源：
    manual  手动：用户自己勾选下哪些
    kill    杀组：对接算法大厅的杀组卡（random_kill.build_groups）
            算法给出「杀哪一组」→ 自动下该组之外的项
            例：bs 杀「大」→ 下 小（1 注）
                oe 杀「单」→ 下 双（1 注）
                combo 杀「大单」→ 下 大双/小单/小双（3 注，正好是「杀一注下三注」）

倍投：
    enabled 倍投开关，factor 倍数，maxLevel 最多升几档（防爆），maxStake 单注上限
    结算口径：本期净盈亏 > 0 → 档位复位；否则档位 +1（到顶后保持）
    每注注额 = perBet × factor^level

赔率：bs/oe 取盘口 base，combo 取盘口 combo（引擎页「赔率」设置）
结算：按真实开奖和值判定 —— 和值 ≥14 为大，奇数为单；组合盘 = 大小 + 单双
"""
import os
import json
import math as _math
import time
import uuid
try:
    import betfmt                       # 【mk101】分隔符统一出口（读 betFormat）
except Exception:
    betfmt = None

try:
    import refund_rules as _rr          # 【mk336】统一返本判定
except Exception:
    _rr = None

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:                     # 兜底：无 user_ctx 时退回全局文件
    _uc = None


def _store():
    """当前用户的下注配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("bet_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "bet_config.json")

BIG_AT = 14                      # 和值 >= 14 为大（PC28 标准）
MAX_LEVEL = 20                   # 倍投档位硬上限

# (组键, 组名, 赔率kind, 全部项, 对应算法大厅杀组 position)
GROUP_DEFS = [
    ("bs", "大小", "base", ["大", "小"], "group_bs"),
    ("oe", "单双", "base", ["单", "双"], "group_oe"),
    ("combo", "组合盘", "combo", ["大单", "大双", "小单", "小双"], "group_combo"),
    # 【mk153】杀双组：对接算法大厅 group_combo2（一次杀 2 个组合形态），
    #   如 杀「大单 + 小双」→ 下注剩余「大双 / 小单」。
    #   下注 kind 仍为 combo；多杀值用 "+" 连接，_items_of / view 已天然支持。
    ("combo2", "杀双组", "combo", ["大单", "大双", "小单", "小双"], "group_combo2"),
    # 【mk154】杀龙虎 / 杀边中：对接算法大厅 group_lh / group_edge。
    #   判定口径见 _hit_of（与 dragon_store / ev_store / custom_play 一致）。
    ("lh",   "杀龙虎", "lh",   ["龙", "虎"], "group_lh"),
    ("edge", "杀边中", "edge", ["边", "中"], "group_edge"),
]
GROUP_MAP = {g[0]: g for g in GROUP_DEFS}


# ---------------------------------------------------------------------------
# 结构
# ---------------------------------------------------------------------------
def _blank_group(gkey):
    """单组的默认配置。"""
    return {
        "enabled": True,         # 【mk92】默认开启（用户可自由关闭任意组）
        "mode": "manual",        # manual 手选 / kill 杀组（界面已固定为 kill）
        "picks": [],             # manual 模式下勾选的项
        "algo": "rate100",       # 【mk89/mk122】默认「近 100 期胜率最高」
    }


# ---------------------------------------------------------------------------
# 【任务化】task = 一条独立的杀组任务
# ---------------------------------------------------------------------------
# 为什么改成数组：
#   原来是 groups{bs,oe,combo,...} 固定 6 个键，界面上 6 块全部铺开，
#   眼看过去一长串、很难快速找到「我关心的那一块」。
#   任务化之后每条任务是一张可折叠的卡，和「伺机而动」一致：
#     - 每条任务自己选一个维度（大小/单双/组合盘/杀双组/杀龙虎/杀边中）
#     - 每条任务独立开关、独立算法、独立状态
#     - 可以删除不需要的任务，只留关心的那几条
#   同一维度默认不允许重复添加（避免同盘口重复下注），
#   由 _task_dup_index() 判定，apply_body 里会给出明确提示。
MAX_TASKS = 30


def _blank_task(gkey=None, name=None):
    """一条新任务的默认配置。"""
    gkey = gkey or GROUP_DEFS[0][0]
    label = GROUP_MAP.get(gkey, ("", gkey))[1]
    base = _blank_group(gkey)
    base.update({
        # 【关键】id 用维度 key 派生，保证稳定可复现。
        "id": "bt-" + gkey,
        "name": name or label,
        "key": gkey,             # 用哪个维度（GROUP_DEFS 的 key）
        # 【任务化】每条任务自己的每注金额，必填（新建默认 100）。
        # 不再有「跟随全局」的概念：金额完全下沉到每个板块。
        "amount": 100.0,
        # 【任务化】倍投也下沉到每个板块：每条任务独立设置倍数/档位/上限。
        "chase": _blank_task_chase(),
        "state": _blank_task_state(),
        # 【mk315】2.8伺机（仅组合盘用）：连开 N 次杂才下注
        "r28": {"enabled": False, "trigger": 3},
    })
    return base


def _blank_task_chase():
    """单条任务的倍投配置（每个板块独立）。"""
    return {
        "enabled": False,
        "factor": 2.0,           # 倍数
        "maxLevel": 5,           # 最多升几档
        "maxStake": 0.0,         # 单注上限，0 = 不限
        "resetOnHit": True,      # 命中后复位
    }


def _blank_task_state():
    """单条任务的运行状态（倍投档位按任务独立计算）。"""
    return {
        "level": 0,              # 该任务当前倍投档位
        "bets": 0,               # 该任务已投期数
        "lose": 0,               # 该任务连挂期数
        "profit": 0.0,           # 该任务本轮盈亏
        "histProfit": 0.0,       # 该任务历史盈亏
        "hits": 0,               # 该任务命中次数
        "lastStopReason": None,
        "startedAt": None,
    }


def _task_dup_index(tasks, gkey, exclude_id=None):
    """返回与 gkey 重复的任务下标；没有重复返回 -1。

    同一维度不允许并存两条任务：大小只有「杀大/杀小」两种结果，
    两条任务一旦都开，等于对同一盘口重复下注，注额会翻倍，
    而且各自的倍投档位会互相干扰，盈亏统计也会失真。
    """
    for i, t in enumerate(tasks or []):
        if not isinstance(t, dict):
            continue
        if exclude_id and t.get("id") == exclude_id:
            continue
        if t.get("key") == gkey:
            return i
    return -1


def _blank_chase():
    return {
        "enabled": False,
        "factor": 2.0,           # 倍数
        "maxLevel": 5,           # 最多升几档
        "maxStake": 0.0,         # 单注上限，0 = 不限
        "resetOnHit": True,      # 命中后复位
    }


def _blank_romance():
    """【mk312】防浪漫默认配置"""
    return {
        "enabled": False,
        "amount": 100.0,      # 每注金额（13 和 14 各一注）
        "minMiss": 0,         # 触发门槛：13/14 任一遗漏 >= 该值才补注；0=每期都补
        "numbers": [13, 14],  # 固定补这两个和值
        "state": {            # 统计
            "bets": 0,        # 累计补注次数
            "hits": 0,        # 命中次数
            "profit": 0.0,    # 累计盈亏
            "histProfit": 0.0,
        },
    }


def _blank():
    return {
        "enabled": False,
        "perBet": 100,           # 每注基础金额
        # 【任务化】tasks 是可增删的任务数组；groups 仅作旧配置兼容读取
        "tasks": [_blank_task(g[0]) for g in GROUP_DEFS],
        "chase": _blank_chase(),
        "state": _blank_state(),
        # 【mk312】防浪漫：杀组有可能开 13/14 时，补两注对冲
        "romance": _blank_romance(),
    }


def _blank_state():
    return {
        "status": "idle",        # idle / running / manual_stopped
        "level": 0,              # 当前倍投档位（0 = 首档）
        "bets": 0,               # 已投期数
        "lose": 0,               # 连挂期数
        "totalBet": 0.0,         # 累计投入
        "profit": 0.0,           # 本轮累计盈亏
        "histProfit": 0.0,       # 历史累计盈亏
        "hits": 0,
        "lastBet": None,         # {issue, items:[{group,content,amount,odds}], amount, level, ts}
        "lastResult": None,      # {issue, sum, win, hit:[], profit, ts}
        "startedAt": None,
    # mk261: 未结算注单挂起队列（防被下期 mark_sent 覆盖丢失）
    "pendingSettle": [],
    }


# ---------------------------------------------------------------------------
# 读写
# ---------------------------------------------------------------------------
def load():
    d = _blank()
    store = _store()
    try:
        with open(store, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if "enabled" in raw:
                d["enabled"] = raw["enabled"]
            if "perBet" in raw:
                d["perBet"] = raw["perBet"]
            # 【mk312】防浪漫配置读回
            if isinstance(raw.get("romance"), dict):
                _r = _blank_romance()
                _r.update({k: v for k, v in raw["romance"].items() if k in _r})
                if isinstance(raw["romance"].get("state"), dict):
                    _r["state"].update(raw["romance"]["state"])
                d["romance"] = _r

            # ---- 【任务化】新格式：tasks 数组 ----
            tk = raw.get("tasks")
            if isinstance(tk, list):
                # 【注意】这里必须只判断 isinstance，不能加 `and tk`：
                # 用户主动删光所有任务后，磁盘上是空数组 []，
                # 若写成 `and tk` 就会走 else 分支、又变回默认 6 条，
                # 表现就是「删不掉」。
                tasks = []
                seen = set()
                for it in tk:
                    if not isinstance(it, dict):
                        continue
                    gk = str(it.get("key") or "")
                    if gk not in GROUP_MAP:
                        continue                     # 未知维度，丢弃
                    if gk in seen:
                        continue                     # 同维度只保留第一条
                    seen.add(gk)
                    t = _blank_task(gk, it.get("name"))
                    t["id"] = str(it.get("id") or t["id"])
                    for f_ in ("enabled", "mode", "picks", "algo", "amount"):
                        if f_ in it:
                            t[f_] = it[f_]
                    # 【mk315】2.8伺机（任务级）
                    if isinstance(it.get("r28"), dict):
                        t["r28"] = {
                            "enabled": bool(it["r28"].get("enabled")),
                            "trigger": int(it["r28"].get("trigger") or 3),
                        }
                    # 【任务化】每条任务自己的倍投配置也要读回来
                    if isinstance(it.get("chase"), dict):
                        t["chase"] = dict(_blank_task_chase(), **it["chase"])
                    if isinstance(it.get("state"), dict):
                        t["state"] = dict(_blank_task_state(), **it["state"])
                    tasks.append(t)
                d["tasks"] = tasks          # 允许为空
            else:
                # ---- 旧格式兼容：groups 字典 → tasks 数组 ----
                gr = raw.get("groups")
                if isinstance(gr, dict):
                    tasks = []
                    for gkey, label, kind, allitems, rpos in GROUP_DEFS:
                        old = gr.get(gkey)
                        if not isinstance(old, dict):
                            continue
                        t = _blank_task(gkey)
                        for f_ in ("enabled", "mode", "picks", "algo", "amount"):
                            if f_ in old:
                                t[f_] = old[f_]
                        tasks.append(t)
                    if tasks:
                        d["tasks"] = tasks

            ch = raw.get("chase")
            if isinstance(ch, dict):
                d["chase"] = dict(_blank_chase(), **ch)
            st = raw.get("state")
            if isinstance(st, dict):
                d["state"] = dict(_blank_state(), **st)
    except Exception:
        pass
    # 【mk89】一次性迁移：旧代码硬编码的 cold 默认值 → 按胜率自动选算法
    try:
        for _t in (d.get("tasks") or []):
            if not isinstance(_t, dict):
                continue
            if str(_t.get("algo") or "") == "cold":
                _t["algo"] = "rate100"
            # 【mk122】旧 auto/rate/best/空 → rate100，避免前端选不中下拉项
            if str(_t.get("algo") or "") in ("", "auto", "rate", "best"):
                _t["algo"] = "rate100"
    except Exception:
        pass
    _clamp(d)
    return d


def save(d):
    store = _store()
    tmp = store + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, store)
        return True
    except Exception as e:
        print("[bet] save failed:", repr(e), flush=True)
        return False


def _clamp(d):
    try:
        v = float(d.get("perBet"))
    except Exception:
        v = 0.0
    d["perBet"] = round(max(0.0, v), 2)

    # ---- 【任务化】校验 tasks 数组 ----
    tk = d.get("tasks")
    if not isinstance(tk, list):
        tk = []
    clean = []
    seen = set()
    try:
        import random_kill as _RK
        valid = [a[0] for a in _RK.GROUP_ALGOS]
    except Exception:
        _RK = None
        valid = ["random", "hot", "cold", "flip", "streak"]

    for it in tk:
        if not isinstance(it, dict):
            continue
        gkey = str(it.get("key") or "")
        if gkey not in GROUP_MAP:
            continue
        if gkey in seen:            # 同维度只留一条
            continue
        seen.add(gkey)
        _def = GROUP_MAP[gkey]
        allitems = _def[3]
        base = _blank_group(gkey)
        base.update({k: it[k] for k in ("enabled", "mode", "algo") if k in it})
        # 【mk316】2.8伺机：必须显式带过来，否则每次 _clamp 都被丢掉
        #   （这里用白名单重建 task，漏掉的字段会静默丢失 ——
        #    表现就是「点了开关，提示成功，但状态又变回关闭」）
        if isinstance(it.get("r28"), dict):
            base["r28"] = {
                "enabled": bool(it["r28"].get("enabled")),
                "trigger": max(1, min(int(it["r28"].get("trigger") or 3), 50)),
            }
        base["key"] = gkey          # ← 必须补：重建时不能丢维度
        # 【mk92】杀组算法固定为「算法下注」：mode 恒为 kill
        base["enabled"] = bool(base.get("enabled"))
        base["mode"] = "kill"
        # 算法合法性
        _m = str(base.get("algo") or "")
        _ok_auto = False
        try:
            if _RK is not None:
                _ok_auto = bool(_RK.is_auto(_m))
        except Exception:
            _ok_auto = _m in ("auto", "rate", "best", "rate20", "rate50", "rate100", "hitmax")
        if base["algo"] not in valid and not _ok_auto:
            base["algo"] = "rate100"
        picks = it.get("picks")
        if not isinstance(picks, list):
            picks = []
        base["picks"] = [p for p in picks if p in allitems]
        # id / name / state
        # 【关键】id 必须稳定：用「key + 序号」派生，而不是随机 uuid。
        # 随机 uuid 只在内存里生成，若配置没落盘，下次 load 又是新 id，
        # 前端拿到的 id 后端认不出 → 删除/修改全部失败。
        # 用维度 key 派生后，同一维度永远是同一个 id，天然幂等。
        base["id"] = str(it.get("id") or ("bt-" + gkey))
        base["name"] = str(it.get("name") or GROUP_MAP[gkey][1])[:20]
        # 【任务化】该任务自己的每注金额（必填，默认 100，必为正数）
        _amt = it.get("amount")
        try:
            _amt = float(_amt) if _amt is not None else 0.0
        except Exception:
            _amt = 0.0
        if _amt <= 0:
            _amt = 100.0      # 缺失/非法 → 回落到默认值，保证能出单
        base["amount"] = round(max(0.0, _amt), 2)
        # 【任务化】该任务自己的倍投配置
        _ch = it.get("chase") if isinstance(it.get("chase"), dict) else {}
        _tch = _blank_task_chase()
        _tch["enabled"] = bool(_ch.get("enabled"))
        try:
            _f = float(_ch.get("factor") or 2)
        except Exception:
            _f = 2.0
        _tch["factor"] = round(min(max(1.0, _f), 100.0), 3)
        try:
            _ml = int(_ch.get("maxLevel") or 0)
        except Exception:
            _ml = 0
        _tch["maxLevel"] = max(0, min(_ml, MAX_LEVEL))
        try:
            _ms = float(_ch.get("maxStake") or 0)
        except Exception:
            _ms = 0.0
        _tch["maxStake"] = round(max(0.0, _ms), 2)
        _tch["resetOnHit"] = bool(_ch.get("resetOnHit", True))
        base["chase"] = _tch
        st = it.get("state") if isinstance(it.get("state"), dict) else {}
        _st = _blank_task_state()
        for k in ("level", "bets", "lose", "hits"):
            try:
                _st[k] = max(0, int(st.get(k) or 0))
            except Exception:
                pass
        for k in ("profit", "histProfit"):
            try:
                _st[k] = round(float(st.get(k) or 0), 2)
            except Exception:
                pass
        _st["level"] = min(_st["level"], MAX_LEVEL)
        _st["lastStopReason"] = st.get("lastStopReason")
        _st["startedAt"] = st.get("startedAt")
        base["state"] = _st
        clean.append(base)
        if len(clean) >= MAX_TASKS:
            break

    # 【任务化】允许删光：用户可以不配任何任务（此时不会出单）。
    # 只有在「从来没有过 tasks 字段」时才给默认 6 条，方便首次使用。
    d["tasks"] = clean
    # 清理历史遗留字段，避免新旧混存
    d.pop("groups", None)

    ch = d.get("chase")
    if not isinstance(ch, dict):
        ch = _blank_chase()
    try:
        f = float(ch.get("factor") or 2)
    except Exception:
        f = 2.0
    ch["factor"] = round(min(max(1.0, f), 100.0), 3)
    try:
        ml = int(ch.get("maxLevel") or 0)
    except Exception:
        ml = 0
    ch["maxLevel"] = max(0, min(ml, MAX_LEVEL))
    try:
        ms = float(ch.get("maxStake") or 0)
    except Exception:
        ms = 0.0
    ch["maxStake"] = round(max(0.0, ms), 2)
    ch["enabled"] = bool(ch.get("enabled"))
    ch["resetOnHit"] = bool(ch.get("resetOnHit", True))
    d["chase"] = ch

    if not isinstance(d.get("state"), dict):
        d["state"] = _blank_state()
    return d


# ---------------------------------------------------------------------------
# 赔率 / 杀组
# ---------------------------------------------------------------------------
def odds_of(kind, content):
    """赔率：base -> 大小单双，combo -> 组合盘。取不到返回 0。"""
    try:
        import odds_model
        return float(odds_model.get(kind, content) or 0)
    except Exception:
        return 0.0


# 【mk456】杀值缓存
#   为什么需要：RK.build_groups() / RK.best_algo() 在进程冷启动时
#   要全量回测（实测首次 8.66s，之后 0.17s）。
#   /api/bet 的 GET 会遍历所有任务调 kill_of，于是「重启后第一次打开
#   投注配置页」会卡 8 秒，前端 12s 超时，用户看到转圈甚至报错。
#   加 8 秒缓存：同一算法+位置在本期内反复请求直接命中。
#   数据本身是「当期杀值」，一期之内不会变，缓存是安全的。
_KILL_CACHE = {}
_KILL_CACHE_TTL = 150.0   # 一期约 3 分钟，期内杀值不变；150s 足够且不会跨期
_KILL_CACHE_LOCK = __import__("threading").RLock()


def _rows_issue():
    """当前最新期号（缓存 key 用）。取不到返回空串。"""
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import random_kill as _RK
        rs = _RK._rows() if hasattr(_RK, "_rows") else None
        if rs:
            return rs[-1].get("issue")
    except Exception:
        pass
    return ""


def kill_of(algo, rkill_pos, detail=None):
    """带上缓存的取杀值（见 _KILL_CACHE 注释）。"""
    # key 带期号：跨期必须重算，否则会把上期杀值当本期用（严重）
    try:
        _iss = str((_rows_issue() or ""))
    except Exception:
        _iss = ""
    _key = (str(algo or ""), str(rkill_pos or ""), _iss)
    _now = time.time()
    with _KILL_CACHE_LOCK:
        _hit = _KILL_CACHE.get(_key)
        if _hit and (_now - _hit[0]) < _KILL_CACHE_TTL:
            if isinstance(detail, dict) and _hit[2]:
                detail.update(_hit[2])
            return _hit[1]
    _d = {}
    _v = _kill_of_raw(algo, rkill_pos, _d if isinstance(detail, dict) else None)
    with _KILL_CACHE_LOCK:
        if len(_KILL_CACHE) > 200:
            _KILL_CACHE.clear()
        _KILL_CACHE[_key] = (_now, _v, dict(_d))
    if isinstance(detail, dict):
        detail.update(_d)
    return _v


def _kill_of_raw(algo, rkill_pos, detail=None):
    """取算法大厅某算法在某杀组位置的当前杀值。失败返回 None。
    【mk89】algo 为 空 / "rate" / "best" / "auto" 时，按历史胜率自动挑该位置最优算法。
    【mk122】新增四档自动模式（rate20 / rate50 / rate100 / hitmax）：实时回测后择优；
    传入 detail (dict) 时回填实际选中的算法与指标（供前端显示）。
    """
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import random_kill as RK
        mode = str(algo or "")
        # 【mk122】自动模式：按口径/指标实时择优
        if RK.is_auto(mode):
            _spec, _key = RK.auto_spec(mode)
            _a, _v = RK.best_algo(rkill_pos, lookback=_spec["lookback"], metric=_spec["metric"])
            algo = _a or "cold"
        cards = RK.build_groups(algo=algo)
        for c in cards:
            if c.get("position") == rkill_pos:
                if detail is not None:
                    detail["algo"] = algo
                    detail["algoName"] = c.get("algoName") or algo
                    detail["awardRate"] = c.get("awardRate")
                    detail["awardRate20"] = c.get("awardRate20")
                    detail["curLg"] = c.get("curLg")
                    detail["histMaxLg"] = c.get("histMaxLg")
                return c.get("prediction")
    except Exception as e:
        print("[bet] kill_of failed:", repr(e), flush=True)
    return None


def _amount_of(d, level=None):
    """全局档位每注金额 = perBet × factor^level，受 maxStake 限制。

    注意：任务化之后每条任务有自己的 level，
    实际出单请用 _task_amount(d, task) —— 这个函数保留给兼容调用。
    """
    ch = d.get("chase") or {}
    per = float(d.get("perBet") or 0)
    if level is None:
        level = int((d.get("state") or {}).get("level") or 0)
    if ch.get("enabled"):
        _lv = min(max(0, int(level or 0)), 20)
        try:
            per = per * (float(ch.get("factor") or 2.0) ** _lv)
        except Exception:
            pass
        if not _math.isfinite(per) or per <= 0:
            per = float(d.get("perBet") or 0)
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        per = min(per, ms)
    return round(max(0.0, per), 2)


def _chase_of_task(d, last_bet=None):
    """【mk465】取「这笔注单所属任务」的 chase 配置。

    出单金额走 _task_amount() 用的是**任务级** chase + 任务级 state.level；
    结算必须用同一份配置，否则会出现：
        出单按 2 倍（任务级 enabled=true）
        结算按全局 enabled=false → level 归零 → 下注金额回到基础档
    用户看到的就是「输了不翻倍」。

    定位任务的方式（依次尝试）：
      ① 注单 items 里带的 taskId（mark_sent 时写入的最可靠）
      ② 注单 items 里的 group/label 与任务 key/name 匹配
      ③ 只有一个任务时直接用它
      ④ 都找不到 → 回落全局 chase（保持老行为）
    """
    tasks = d.get("tasks") or []
    if not isinstance(tasks, list) or not tasks:
        return d.get("chase") or {}

    lb = last_bet if isinstance(last_bet, dict) else {}
    items = lb.get("items") or []

    # ① 按 taskId
    for it in items:
        if not isinstance(it, dict):
            continue
        tid = str(it.get("taskId") or "").strip()
        if not tid:
            continue
        for t in tasks:
            if not isinstance(t, dict):
                continue
            if str(t.get("id") or "").strip() == tid:
                ch = t.get("chase")
                if isinstance(ch, dict):
                    return ch
                return d.get("chase") or {}

    # ② 按 group / label 匹配任务 key / name
    keys = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        for f in ("group", "label", "taskName"):
            v = str(it.get(f) or "").strip()
            if v:
                keys.add(v)
    if keys:
        for t in tasks:
            if not isinstance(t, dict):
                continue
            if (str(t.get("key") or "").strip() in keys
                    or str(t.get("name") or "").strip() in keys):
                ch = t.get("chase")
                if isinstance(ch, dict):
                    return ch
                return d.get("chase") or {}

    # ③ 只有一个任务
    if len(tasks) == 1 and isinstance(tasks[0], dict):
        ch = tasks[0].get("chase")
        if isinstance(ch, dict):
            return ch

    # ④ 回落全局
    return d.get("chase") or {}


def _task_of_bet(d, last_bet=None):
    """【mk465】找出这笔注单对应的「任务对象」（可变引用，用于回写档位）。

    与 _chase_of_task 用同一套匹配规则，但返回的是 **task dict 本身**，
    这样才能把新的 level 写回 t["state"]["level"]。
    """
    tasks = d.get("tasks") or []
    if not isinstance(tasks, list) or not tasks:
        return None
    lb = last_bet if isinstance(last_bet, dict) else {}
    items = lb.get("items") or []

    # ① taskId
    for it in items:
        if not isinstance(it, dict):
            continue
        tid = str(it.get("taskId") or "").strip()
        if not tid:
            continue
        for t in tasks:
            if isinstance(t, dict) and str(t.get("id") or "").strip() == tid:
                return t

    # ② group / label / taskName
    keys = set()
    for it in items:
        if not isinstance(it, dict):
            continue
        for f in ("group", "label", "taskName"):
            v = str(it.get(f) or "").strip()
            if v:
                keys.add(v)
    if keys:
        for t in tasks:
            if not isinstance(t, dict):
                continue
            if (str(t.get("key") or "").strip() in keys
                    or str(t.get("name") or "").strip() in keys):
                return t

    # ③ 只有一个任务
    if len(tasks) == 1 and isinstance(tasks[0], dict):
        return tasks[0]
    return None


def _set_task_level(task, level):
    """【mk465】把档位写回任务级 state（出单金额读的就是它）。"""
    if not isinstance(task, dict):
        return
    try:
        stt = task.get("state")
        if not isinstance(stt, dict):
            stt = {}
            task["state"] = stt
        stt["level"] = max(0, int(level or 0))
    except Exception:
        pass


def _task_amount(d, task):
    """某条任务此刻的每注金额 = 该任务自己的 amount × 该任务自己的倍投。

    【任务化】金额与倍投完全下沉到每个板块：
    每条任务有独立的 amount / chase.enabled / factor / maxLevel / maxStake。
    全局 perBet 与全局 chase 仅作历史兼容，实际出单不再使用。
    """
    t = task or {}
    try:
        per = float(t.get("amount") or 0)
    except Exception:
        per = 0.0
    if per <= 0:
        return 0.0
    # 优先用任务自己的 chase；旧数据没有该字段时回落到全局
    ch = t.get("chase")
    if not isinstance(ch, dict):
        ch = d.get("chase") or {}
    if ch.get("enabled"):
        lv = int((t.get("state") or {}).get("level") or 0)
        _lv = min(max(0, lv), 20)
        try:
            per = per * (float(ch.get("factor") or 2.0) ** _lv)
        except Exception:
            pass
        if not _math.isfinite(per) or per <= 0:
            per = float(t.get("amount") or 0)
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        per = min(per, ms)
    return round(max(0.0, per), 2)



# ===========================================================================
# 【mk312】防浪漫（Romance Guard）
# ---------------------------------------------------------------------------
# 什么是「浪漫」：PC28 和值 13 / 14 是两端对称的和值，组合盘（大单/大双/小单/小双）
# 遇到 13、14 时按「返本」处理，不算任何一组。所以当杀组算法杀掉「大单」或
# 「小双」时，剩下的三组里 13/14 是「漏网之鱼」—— 开出这两个和值时，
# 我们的组合盘注单会返本而不是赢钱。
#
# 防浪漫 = 在「可能开 13/14」的那一期，额外补两注和值 13 和 14，
#          用和值盘口的赔付把返本的那点亏补回来。
#
# 触发条件（用户口径）：
#   · 被杀组里含「大单」或「小双」→ 有可能开 13/14
#   · 且（可选）13 或 14 的当前遗漏 >= minMiss 期
# ===========================================================================

ROMANCE_TARGET = ("大单", "小双")     # 命中这两个被杀组就触发
ROMANCE_NUMS = (13, 14)               # 补注的和值


# 和值 -> 其对应的组合盘形态
#   13 = 小单（小 + 单），14 = 大双（大 + 双）
ROMANCE_COMBO = {13: "小单", 14: "大双"}


def romance_candidates(bets_by_group, romance):
    """【mk313】按和值逐个判断「这一期还能不能开」，返回该补的和值列表。

    bets_by_group: {组键: [已下注内容]}，例如
        {"combo": ["大双","小单","小双"], "bs": ["大"]}
        注意是「已下注」不是「被杀」—— 下了的形态开出时我们赢，
        没下的形态才是敞口。

    romance: d["romance"]

    判定：
      · 13 可能开 ⟺ 组合盘覆盖里没有「小单」
      · 14 可能开 ⟺ 组合盘覆盖里没有「大双」
      · 若本期根本没开组合盘任务（bets_by_group 里没有 combo/combo2），
        说明组合盘整体是敞口 → 13 和 14 都可能开
      · 可选遗漏门槛：某和值遗漏 < minMiss → 本期不补它

    返回 (list_of_sums, reason)
    """
    if not isinstance(romance, dict) or not romance.get("enabled"):
        return [], "未开启"

    # 组合盘实际下注了哪些形态
    covered = set()
    has_combo = False
    for gk in ("combo", "combo2"):
        if gk in bets_by_group:
            has_combo = True
            for c in (bets_by_group.get(gk) or []):
                covered.add(str(c))

    out = []
    reasons = []
    for num in (romance.get("numbers") or list(ROMANCE_NUMS)):
        try:
            n = int(num)
        except Exception:
            continue
        combo = ROMANCE_COMBO.get(n)
        if combo is None:
            continue
        # 该和值对应的组合形态已被下注覆盖 → 开出时我们赢，不需要防
        if has_combo and combo in covered:
            continue
        out.append(n)
        reasons.append("%d(%s)" % (n, "未覆盖" if has_combo else "组合盘未开"))

    if not out:
        if has_combo:
            return [], "13/14 对应形态均已覆盖（%s）" % "/".join(sorted(covered))
        return [], "无可补和值"

    # 遗漏门槛：逐个和值判断
    try:
        min_miss = int(romance.get("minMiss") or 0)
    except Exception:
        min_miss = 0
    if min_miss > 0:
        om = _romance_omission()
        if om:
            keep, drop = [], []
            for n in out:
                cur = int(om.get(n, 0) or 0)
                if cur >= min_miss:
                    keep.append(n)
                else:
                    drop.append("%d(遗漏%d<%d)" % (n, cur, min_miss))
            if not keep:
                return [], "遗漏未达门槛：%s" % "、".join(drop)
            reasons = [r for r in reasons if int(r.split("(")[0]) in keep]
            out = keep

    return out, "可能开 " + "、".join(reasons)


def _romance_omission():
    """【mk313】取 13/14 的当前遗漏期数 {13: n, 14: m}；取不到返回 {}。
    复用 chase_store.omission()（有 60s 缓存，不会每期都打外部接口）。
    """
    try:
        import chase_store as _ch
        om = _ch.omission()
        vals = (om or {}).get("values") or {}
        out = {}
        for n in ROMANCE_NUMS:
            if n in vals:
                out[n] = int(vals[n])
            elif str(n) in vals:
                out[n] = int(vals[str(n)])
        return out
    except Exception:
        return {}


def romance_items(d, nums=None):
    """生成防浪漫注单（只包含 nums 里的和值）"""
    r = d.get("romance") or {}
    if not r.get("enabled"):
        return []
    try:
        amt = float(r.get("amount") or 0)
    except Exception:
        amt = 0.0
    if amt <= 0:
        return []
    out = []
    for n in (nums if nums is not None else (r.get("numbers") or list(ROMANCE_NUMS))):
        try:
            num = int(n)
        except Exception:
            continue
        out.append({
            "group": "romance", "label": "防浪漫", "taskId": "romance",
            "taskName": "防浪漫", "content": str(num), "kind": "sumnum",
            "amount": amt, "odds": round(odds_of("sumnum", str(num)), 2),
        })
    return out


def _romance_view(d):
    """【mk312】前端展示用：配置 + 本期触发状态 + 13/14 遗漏"""
    r = d.get("romance") or _blank_romance()
    st = r.get("state") or {}
    # 本期是否触发
    fire, why = False, ""
    nums = []
    try:
        # 【mk313】自己算「组合盘实际下注了哪些形态」，不调 _items_of
        # （_items_of 内部也会算防浪漫，直接调用会递归）
        _bg = {}
        for t in (d.get("tasks") or []):
            if not isinstance(t, dict) or not t.get("enabled"):
                continue
            gkey = str(t.get("key") or "")
            if gkey not in ("combo", "combo2"):
                continue
            if gkey not in GROUP_MAP:
                continue
            _label, _kind, _allitems = GROUP_MAP[gkey][1], GROUP_MAP[gkey][2], GROUP_MAP[gkey][3]
            if t.get("mode") == "kill":
                k = kill_of(t.get("algo"), GROUP_MAP[gkey][4])
                if not k:
                    continue
                _ks = [x for x in str(k).split("+") if x]
                if not _ks or any(x not in _allitems for x in _ks):
                    continue
                _bets = [c for c in _allitems if c not in _ks]
            else:
                _bets = [c for c in (t.get("picks") or []) if c in _allitems]
            if _bets:
                _bg.setdefault(gkey, []).extend(_bets)
        nums, why = romance_candidates(_bg, r)
        fire = bool(nums)
    except Exception as _e:
        why = "判定失败: %r" % (_e,)
    om = _romance_omission()
    return {
        "enabled": bool(r.get("enabled")),
        "amount": float(r.get("amount") or 0),
        "minMiss": int(r.get("minMiss") or 0),
        "numbers": r.get("numbers") or list(ROMANCE_NUMS),
        "targets": list(ROMANCE_TARGET),
        "fire": bool(fire),
        "nums": list(nums),        # 【mk313】本期实际要补的和值（逐个判定）
        "why": why,
        "omission": {str(k): v for k, v in (om or {}).items()},
        "state": {
            "bets": int(st.get("bets") or 0),
            "hits": int(st.get("hits") or 0),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
        },
        "odds": {str(n): round(odds_of("sumnum", str(n)), 2) for n in (r.get("numbers") or list(ROMANCE_NUMS))},
    }


# ===========================================================================
# 【mk315】2.8伺机（内嵌于组合盘任务）
# ---------------------------------------------------------------------------
# 2.8 模式的返本条件 = 13/14 + 对子 + 顺子 + 豹子 → 只退本金（白玩一期）。
# 真正分输赢的只有「杂」。连开 N 次杂才下注；开出回本类型 → 本轮结束。
# 状态在 romance28_store（全局，随开奖推进）；启用开关按任务独立。
# ===========================================================================

def _r28_state():
    try:
        import romance28_store as R28
        return R28.load().get("state") or {}
    except Exception:
        return {}


def _r28_gate(t):
    """该任务是否应被拦下（= 监听中，本期不出单）"""
    cfg = t.get("r28") or {}
    if not cfg.get("enabled"):
        return False
    return (_r28_state().get("phase") or "") != "betting"


def _task_r28_view(t):
    cfg = t.get("r28") or {}
    on = bool(cfg.get("enabled"))
    st = _r28_state() if on else {}
    return {
        "enabled": on,
        "trigger": int(cfg.get("trigger") or 3),
        "phase": st.get("phase") or "listening",
        "miscStreak": int(st.get("miscStreak") or 0),
        "bets": int(st.get("bets") or 0),
        "refunds": int(st.get("refunds") or 0),
        "lastDraw": st.get("lastDraw") or None,
        "gated": _r28_gate(t),
    }


def _items_of(d):
    """算出本期全部下注项 [{group,label,content,amount,odds,note}] 与说明。

    【任务化】遍历 tasks 数组；每条任务独立生成自己的注单，
    并带上自己的每注金额（倍投档位按任务独立计算）。
    """
    out = []
    notes = []
    _killed_all = []          # 【mk312】本轮所有被杀的组，供防浪漫判定
    _bets_by_group = {}       # 【mk313】本轮各组实际下注的形态
    for t in (d.get("tasks") or []):
        _ks = []              # 【mk312】每个任务重置，避免串到下一个任务
        if not isinstance(t, dict):
            continue
        gkey = str(t.get("key") or "")
        if gkey not in GROUP_MAP:
            continue
        label, kind, allitems = GROUP_MAP[gkey][1], GROUP_MAP[gkey][2], GROUP_MAP[gkey][3]
        rpos = GROUP_MAP[gkey][4]
        tname = str(t.get("name") or label)
        if not t.get("enabled"):
            continue
        per = _task_amount(d, t)
        if per <= 0:
            notes.append("%s：金额为 0，本期跳过" % tname)
            continue
        # 【mk315】2.8伺机：组合盘任务在监听中不出单
        if gkey == "combo" and _r28_gate(t):
            _st28 = _r28_state()
            notes.append("%s：2.8伺机监听中（连开 %d/%d 次杂），本期跳过" % (
                tname, int(_st28.get("miscStreak") or 0),
                int((t.get("r28") or {}).get("trigger") or 3)))
            continue
        if t.get("mode") == "kill":
            killed = kill_of(t.get("algo"), rpos)
            if killed is None:
                notes.append("%s：算法杀组取不到，本期跳过" % tname)
                continue
            _ks = [x for x in str(killed).split("+") if x]
            if not _ks or any(k not in allitems for k in _ks):
                notes.append("%s：算法返回未知组「%s」，本期跳过" % (tname, killed))
                continue
            bets = [c for c in allitems if c not in _ks]
            notes.append("%s：杀「%s」→ 下 %s" % (tname, " + ".join(_ks), "/".join(bets)))
        else:
            bets = [c for c in (t.get("picks") or []) if c in allitems]
            if not bets:
                notes.append("%s：未勾选下注项，本期跳过" % tname)
                continue
            notes.append("%s：手选 → 下 %s" % (tname, "/".join(bets)))
        for c in bets:
            out.append({"group": gkey, "label": label, "taskId": t.get("id"),
                        "taskName": tname, "content": c, "kind": kind,
                        "amount": per, "odds": round(odds_of(kind, c), 2)})
        # 【mk313】收集「本任务实际下注了哪些形态」，供防浪漫按和值判定。
        # 注意：不是被杀组，而是已下注 —— 下了的形态开出时我们赢，
        # 没下的才是敞口（13 对应小单、14 对应大双）。
        if t.get("mode") == "kill" and _ks:
            _killed_all.extend(_ks)
        _bets_by_group.setdefault(gkey, []).extend(list(bets))
    # ------------------------------------------------------------------
    # 【mk313】防浪漫：按和值逐个判断「还能不能开」，能开才补它
    #   13 = 小单，14 = 大双：该形态没在组合盘下注 → 该和值可能开 → 补它
    # ------------------------------------------------------------------
    _nums, _why = romance_candidates(_bets_by_group, d.get("romance"))
    if _nums:
        _ri = romance_items(d, _nums)
        if _ri:
            out.extend(_ri)
            notes.append("防浪漫：%s → 补 %s（每注 %s）" % (
                _why, "/".join(it["content"] for it in _ri), _fmt_amt(_ri[0]["amount"])))
    elif d.get("romance", {}).get("enabled"):
        notes.append("防浪漫：%s" % _why)
    return out, notes


def _fmt_amt(v):
    v = float(v or 0)
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


# ---------------------------------------------------------------------------
# 引擎接口
# ---------------------------------------------------------------------------
def build(d=None):
    """返回 (text, amount, meta) 或 None。text 例：大/100 小/100

    【任务化】每注金额已由 _items_of 按任务自己的档位算好，
    这里不再统一乘 perBet，直接汇总。
    """
    d = d or load()
    if not d.get("enabled"):
        return None
    items, notes = _items_of(d)
    if not items:
        return None
    amt = round(sum(float(it.get("amount") or 0) for it in items), 2)
    if amt <= 0:
        return None
    # 分隔符跟随「投注配置 → 下注格式」（slash/plain/ya）
    if betfmt is not None:
        text = betfmt.join_pairs(items, fmt_amt=_fmt_amt)
    else:
        text = " ".join("%s/%s" % (it["content"], _fmt_amt(it.get("amount")))
                        for it in items)
    st = d["state"]
    meta = {
        "items": items,
        "amount": amt,
        "perAmount": (float(items[0].get("amount") or 0) if items else 0),
        "level": int(st.get("level") or 0),
        "round": int(st.get("bets") or 0) + 1,
        "notes": notes,
    }
    return text, amt, meta


def mark_sent(issue, meta, d=None):
    """记录本期已投，供下一期结算。"""
    d = d or load()
    st = d["state"]
    # mk261 防丢单：上一注还没结算就挂起，不能直接被覆盖
    #   根因：开奖源熔断时 settle() 取不到开奖直接 return None，lastBet 悬挂；
    #   下期 mark_sent 直接覆盖 lastBet，未结算的输单永久丢失，档位不升。
    _lb0 = st.get("lastBet")
    if isinstance(_lb0, dict) and _lb0.get("issue"):
        _li0 = str(_lb0.get("issue") or "")
        _lr0 = st.get("lastResult") or {}
        if _li0 and str(_lr0.get("issue") or "") != _li0:
            _q = st.get("pendingSettle")
            if not isinstance(_q, list):
                _q = []
            if not any(str(x.get("issue") or "") == _li0
                       for x in _q if isinstance(x, dict)):
                _q.append(_lb0)
            st["pendingSettle"] = _q[-20:]
    st["lastBet"] = {
        "issue": str(issue),
        "ts": int(time.time()),
        # 【mk465】必须保留 taskId / taskName：
        #   结算时要靠它定位「这笔注属于哪条任务」，才能用该任务自己的
        #   chase 配置与任务级 level 推进档位。原来这里把 taskId 丢了，
        #   结算只能猜（或误用全局 chase），导致「输了不翻倍」。
        "items": [{"group": x.get("group"), "label": x.get("label"),
                   "taskId": x.get("taskId"), "taskName": x.get("taskName"),
                   "content": x.get("content"), "kind": x.get("kind"),
                   "amount": float(x.get("amount") or 0),
                   "odds": float(x.get("odds") or 0)} for x in (meta.get("items") or [])],
        "amount": float(meta.get("amount") or 0),
        "level": int(meta.get("level") or 0),
    }
    st["status"] = "running"
    if not st.get("startedAt"):
        st["startedAt"] = int(time.time())
    st["bets"] = int(st.get("bets") or 0) + 1
    st["totalBet"] = round(float(st.get("totalBet") or 0) + float(meta.get("amount") or 0), 2)
    save(d)


def _draw_valid(draw):
    """【mk73】占位/未开奖记录不参与结算（防「未开奖就提示输赢」）。

    优先用 pc28_source.is_settled（和值 3~18 且与三数一致）；
    取不到时用本地等价判断兜底。
    """
    try:
        import pc28_source as _ps
        return bool(_ps.is_settled(draw))
    except Exception:
        pass
    # 兜底判据（与 pc28_source.is_settled 一致）：
    #   骰子面 0~9 → 和值 0~27；三数必须齐全且与 sum 自洽
    d = draw or {}
    try:
        nums = [int(d.get(k)) for k in ("num1", "num2", "num3")]
    except Exception:
        return False
    if any(x < 0 or x > 9 for x in nums):
        return False
    try:
        s = int(d.get("sum"))
    except Exception:
        return False
    return 0 <= s <= 27 and s == sum(nums)


def groups_of_sum(s):
    """和值 -> (大/小, 单/双, 组合)"""
    s = int(s)
    d = "大" if s >= BIG_AT else "小"
    o = "单" if (s % 2) else "双"
    return d, o, d + o


def _int_or(v, default=-1):
    try:
        return int(v)
    except Exception:
        return default


def lh_of(num1, num3):
    """龙虎合：龙 = 首骰 > 尾骰；虎 = 首骰 < 尾骰；平局为「合」（不算命中）。
    【mk154】口径与 dragon_store / custom_play 一致。
    """
    a, b = _int_or(num1), _int_or(num3)
    if a < 0 or b < 0:
        return None
    if a > b:
        return "龙"
    if a < b:
        return "虎"
    return "合"


def edge_of(s):
    """边中：中 = 10~17；边 = 两端（0~9 / 18~27）。
    【mk154】口径与 dragon_store / ev_store / custom_play 一致。
    """
    s = _int_or(s)
    if s < 0:
        return None
    return "中" if 10 <= s <= 17 else "边"


def _hit_of(content, big, odd, combo, lh, edge):
    """【mk154】单个下注项是否命中（统一判定，settle 用）。"""
    c = str(content or "")
    if c in ("大", "小"):
        return big == c
    if c in ("单", "双"):
        return odd == c
    if c in ("大单", "大双", "小单", "小双"):
        return combo == c
    if c in ("龙", "虎"):
        return lh == c
    if c in ("边", "中"):
        return edge == c
    return False


def _settle_core(hist_map, log=None, _d=None):
    """mk261: 结算核心（原 settle 主体），支持外部传入 d。"""
    d = _d or load()
    lb = d["state"].get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    # 【mk222】幂等闸：同一期只结算一次（防 tick 重复调用把档位推乱）
    _lr0 = d["state"].get("lastResult") or {}
    if str(_lr0.get("issue") or "") == issue:
        return None
    _items0 = list(lb.get("items") or [])
    # 【mk101】结算回显文案同样跟随下注格式
    if betfmt is not None:
        _betText0 = betfmt.join_pairs([x for x in _items0 if x.get("content")],
                                      fmt_amt=_fmt_amt)
    else:
        _betText0 = " ".join("%s/%s" % (x.get("content"), _fmt_amt(x.get("amount")))
                             for x in _items0 if x.get("content"))
    _amtTotal0 = float(lb.get("amount") or 0)
    draw = hist_map.get(issue)
    if not draw:
        return None
    # 【mk73】占位/未开奖数据跳过（防提前判输赢）
    if not _draw_valid(draw):
        return None
    try:
        s = int(draw.get("sum"))
    except Exception:
        try:
            s = int(draw.get("num1")) + int(draw.get("num2")) + int(draw.get("num3"))
        except Exception:
            s = None
    d["state"]["lastBet"] = None
    st = d["state"]
    if s is None:
        save(d)
        return None

    big, odd, combo = groups_of_sum(s)
    # 【mk336】供返本判定使用（需要三位数字）
    lb_draw = draw
    # 【mk154】龙虎 / 边中判定（权威口径，平局「合」不算命中）
    _lh = lh_of(draw.get("num1"), draw.get("num3"))
    _edge = edge_of(s)

    profit = 0.0
    hits = []
    notes = []
    _stake = 0.0
    _payout = 0.0
    for it in (lb.get("items") or []):
        c = it.get("content")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        _stake += amt
        # 【mk154】统一用 _hit_of（含龙虎 / 边中）
        hit = _hit_of(c, big, odd, combo, _lh, _edge)
        # 【mk336】改用统一结算：命中后还要看是否触发「返本」
        #   原来只按名义赔率算，完全没考虑盘口返本规则，所以盈亏一直是错的。
        if _rr is not None:
            _p, _state, _why = _rr.settle_item(lb_draw, c, amt, od)
            if _state == "win":
                hits.append(c)
                _payout += amt * od
                profit += _p
            elif _state == "refund":
                hits.append(c)
                _payout += amt          # 只退本金
                profit += 0.0
                notes.append("%s 返本（%s）" % (c, _why))
            else:
                profit += _p
                if _why:
                    notes.append("%s %s" % (c, _why))
        elif hit:
            hits.append(c)
            if od > 0:
                _payout += amt * od
                profit += amt * (od - 1.0)
            else:
                notes.append("%s 赔率未定义" % c)
        else:
            profit += -amt
    profit = round(profit, 2)
    # 【mk336】是否发生过返本（只退本金）
    _has_refund = any(("返本" in str(n)) for n in notes)
    # 【mk217】倍投只看「真实开奖是否命中投注项」，不再用净盈亏：
    #   盈亏受赔率/注额影响，一注中、三注亏时会被判输而继续翻倍；
    #   用户口径：中了就回基础档，没中才翻倍。
    win = bool(hits)
    st["lastStake"] = round(_stake, 2)
    st["lastPayout"] = round(_payout, 2)

    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    # 档位推进（mk70 同步修复「中奖也翻倍」：
    #   倍投关闭期间不再让档位残留，中奖无条件回基础档）
    #
    # 【mk465 关键修复】必须按「任务级」chase 判定，不能读全局 chase！
    #   bet_store 第 615 行早就写明：
    #     「每条任务有独立的 amount / chase.enabled / factor / maxLevel；
    #       全局 perBet 与全局 chase 仅作历史兼容，实际出单不再使用」
    #   但结算这里一直在读 d["chase"]（全局），于是出现：
    #     · 任务级 chase.enabled = true（用户确实开了倍投）→ 出单按 2 倍
    #     · 全局   chase.enabled = false            → 结算把 level 归零
    #   结果：**输了不翻倍**，用户反馈「第二把不翻倍」就是它。
    #   实测 LSNBV：全局 False，任务「组合盘」True → 倍投完全失效。
    _ch = _chase_of_task(d, lb)
    _tobj = _task_of_bet(d, lb)
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        st["lose"] = 0
        if (not _ch.get("enabled")) or _ch.get("resetOnHit", True):
            st["level"] = 0
            _set_task_level(_tobj, 0)
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        if _ch.get("enabled"):
            ml = int(_ch.get("maxLevel") or 0)
            cur = int(st.get("level") or 0) + 1
            _nl = min(cur, ml) if ml > 0 else 0
            st["level"] = _nl
            # 【mk465】任务级档位必须一起推进 —— 出单金额读的是
            #   t["state"]["level"]（见 _task_amount），
            #   只改全局 st["level"] 的话，下一注金额根本不变。
            _set_task_level(_tobj, _nl)
        else:
            st["level"] = 0
            _set_task_level(_tobj, 0)
    st["lastResult"] = {"issue": issue, "sum": s, "win": win, "hit": hits,
                        "lh": _lh, "edge": _edge,
                        "profit": profit, "ts": int(time.time()), "level": int(st.get("level") or 0),
                        "betText": _betText0, "amount": _amtTotal0}
    save(d)

    if log:
        try:
            log("杀组算法 第%s期 开%s（%s/%s/%s）→ 下%s 中%s，盈亏 %+.2f（档位%d）" % (
                issue, s, big, odd, combo,
                "/".join(str(x.get("content")) for x in (lb.get("items") or [])),
                "/".join(hits) if hits else "无", profit, int(st.get("level") or 0)),
                "success" if win else "warn")
        except Exception:
            pass
    return {"issue": issue, "sum": s, "win": win, "hit": hits,
            # 【mk336】返本标记：dispatch 记录时会带上，前端显示成「返」
            "refund": bool(_has_refund),
            "profit": profit, "amount": float(lb.get("amount") or 0),
            "betText": _betText0,
            "stake": round(_stake, 2), "payout": round(_payout, 2),
            "level": int(st.get("level") or 0),
            "note": "；".join(notes)}


def settle(hist_map, log=None):
    """mk261: 先补结算 pendingSettle 挂起队列，再结算 lastBet。

    为什么需要这个：
      开奖源熔断时 _settle_core 取不到开奖直接 return None，lastBet 悬挂；
      下期 mark_sent 会覆盖 lastBet，那笔未结算的输单就永久丢失，档位不升，
      表现为「第二局输了第三局金额没翻倍」。
      现在 mark_sent 覆盖前会把悬挂单塞进 pendingSettle，这里每轮先补结算。
    """
    d = load()
    st = d["state"]
    _q = st.get("pendingSettle")
    _ret = None
    if isinstance(_q, list) and _q:
        _rest = []
        for _it in _q:
            if not isinstance(_it, dict) or not _it.get("issue"):
                continue
            _ii = str(_it.get("issue") or "")
            _dr = hist_map.get(_ii)
            if not _dr or not _draw_valid(_dr):
                _rest.append(_it)
                continue
            _d2 = load()
            _lr2 = _d2["state"].get("lastResult") or {}
            if str(_lr2.get("issue") or "") == _ii:
                continue
            # mk261 修复：补结算会临时占用 lastBet，结算完必须还原当前注单
            _keep_lb = _d2["state"].get("lastBet")
            _d2["state"]["lastBet"] = _it
            _r = _settle_core(hist_map, log, _d2)
            try:
                _d3 = load()
                if _keep_lb and str((_keep_lb or {}).get("issue") or "") != _ii:
                    _d3["state"]["lastBet"] = _keep_lb
                    save(_d3)
            except Exception:
                pass
            if _r:
                _ret = _r
                if log:
                    try:
                        log("%s 补结算挂起单 第%s期 → %s，盈亏 %+.2f（档位%d）" % (
                            LABEL, _ii, "中" if _r.get("win") else "输",
                            float(_r.get("profit") or 0),
                            int(_r.get("level") or 0)),
                            "success" if _r.get("win") else "warn")
                    except Exception:
                        pass
        d = load()
        d["state"]["pendingSettle"] = _rest[-20:]
        save(d)
    _r2 = _settle_core(hist_map, log)
    return _r2 or _ret


def reset_round(d=None):
    """复位：清零本轮统计与倍投档位，保留历史盈亏。"""
    d = d or load()
    st = d["state"]
    for k in ("level", "bets", "lose", "totalBet", "profit"):
        st[k] = 0
    st["lastBet"] = None
    st["lastResult"] = None
    st["startedAt"] = None
    st["status"] = "running" if d.get("enabled") else "idle"
    save(d)
    return d


# ---------------------------------------------------------------------------
# 视图
# ---------------------------------------------------------------------------
def _algo_list():
    """【mk87/mk122】杀组算法下拉数据源，分两个区块：
      group="auto"   → 算法大厅实时自动选（20/50/100 期胜率 + 连胜）
      group="custom" → 用户手动指定具体算法
    失败时回退内置。
    """
    try:
        import random_kill as _RK
        out = [{"key": m["key"], "label": m["label"], "group": "auto"}
               for m in _RK.auto_modes()]
        # 【mk262】「自定义算法」只列算法大厅里收藏过的算法
        _fav = _fav_algo_keys()
        # 【mk262】严格只列收藏的：没收藏就一个都不列（不再回退全部）
        out += [{"key": a[0], "label": a[1], "group": "custom", "positions": [getattr(_RK, "_TG_DIM", {}).get(a[0])] if getattr(_RK, "_TG_DIM", {}).get(a[0]) else [g[4] for g in GROUP_DEFS]} for a in _RK.GROUP_ALGOS if a[0] in _fav]
        if len(out) > 1:
            return out
    except Exception:
        pass
    return [{"key": "rate100", "label": "近 100 期胜率最高", "group": "auto"},
            {"key": "hitmax", "label": "连胜最高", "group": "auto"},
            {"key": "cold", "label": "冷组回杀", "group": "custom"},
            {"key": "hot", "label": "热组追杀", "group": "custom"}]

def _fav_algo_keys():
    """【mk267】当前用户收藏的算法 key 集合（健壮版）。

    为什么不能只用 user_ctx.get_current()：
      api.py 全局闸对白名单接口（如 /api/pair）直接 return，
      不会设置 request.username，导致 get_current() 取不到用户。

    这里按优先级解析：
      1. request.username（require_auth 设置过）
      2. Authorization / X-Token / ?token= 直接查 SESSIONS
      3. user_ctx.get_current()
      4. 都失败 → 返回空集合
    """
    u = None
    # 1) require_auth 设置过的
    try:
        from flask import request, has_request_context
        if has_request_context():
            u = getattr(request, "username", None)
            if not u:
                # 2) 自己解析 token
                tk = ""
                auth = request.headers.get("Authorization", "")
                if auth.startswith("Bearer "):
                    tk = auth[7:].strip()
                if not tk:
                    tk = request.headers.get("X-Token", "").strip()
                if not tk:
                    tk = request.args.get("token", "").strip()
                if tk:
                    # 【mk268】api.py 以 __main__ 运行，import api 会拿到空副本，
                    #   必须从 sys.modules 里找真正在跑的那个模块。
                    _sess = None
                    try:
                        import sys as _sys
                        for _nm in ("__main__", "api"):
                            _m = _sys.modules.get(_nm)
                            if _m is not None and hasattr(_m, "SESSIONS"):
                                _sess = getattr(_m, "SESSIONS")
                                break
                        if _sess is None:
                            import api as _api
                            _sess = getattr(_api, "SESSIONS", None)
                    except Exception:
                        _sess = None
                    try:
                        s = (_sess or {}).get(tk)
                        if s:
                            u = s.get("username")
                    except Exception:
                        pass
    except Exception:
        pass
    # 3) 线程局部
    if not u:
        try:
            import user_ctx as _uc2
            u = _uc2.get_current()
        except Exception:
            u = None
    if not u:
        return set()
    try:
        import algo_fav as AF
        raw = set(AF.keys_of(u) or [])
        # 【mk283】收藏 key 可能是 "position|algo"（如 group_combo|jw_pi2），
        #   匹配 GROUP_ALGOS 需要的是纯 algo（jw_pi2）。
        #   这里两种形式都放进去，兼容前端星标判断与后端算法匹配。
        out = set()
        for k in raw:
            out.add(k)
            if "|" in k:
                _pos, _algo = k.split("|", 1)
                if _algo:
                    out.add(_algo)
        return out
    except Exception:
        return set()

def _mode_pair(v):
    """【mk123】存储值 → (模式, 参数)。"""
    try:
        import random_kill as _RK
        return _RK.split_mode(v)
    except Exception:
        _m = str(v or "")
        if _m in ("rate20", "rate50", "rate100"):
            return "rate", _m
        if _m == "hitmax":
            return "hit", ""
        return "custom", _m

def _ui_modes(position=None):
    """【mk123/mk173】模式目录：按当前杀组维度生成第二级算法列表。"""
    try:
        import random_kill as _RK
        modes = _RK.auto_ui_modes()
        algos = []
        _fav_ui = _fav_algo_keys()   # 【mk262】收藏集合
        for a in _RK.GROUP_ALGOS:
            # TG 专用算法只进入它声明支持的维度；普通算法支持单双组。
            try:
                tg_dim = getattr(_RK, "_TG_DIM", {}).get(a[0])
                if tg_dim and position and tg_dim != position:
                    continue
            except Exception:
                pass
            # 【mk262】只列收藏过的算法
            if _fav_ui and a[0] not in _fav_ui:
                continue
            algos.append({"key": a[0], "label": a[1], "group": "custom"})
        for m in modes:
            if m.get("paramType") == "algo":
                m["params"] = algos

        return modes
    except Exception:
        return []

def auto_meta(mode):
    """【mk122】自动模式 → {key,label,metric,lookback}；非自动返回 None。"""
    try:
        import random_kill as _RK
        _spec, _key = _RK.auto_spec(mode)
        if _spec:
            return {"key": _key, "label": _spec["label"],
                    "metric": _spec["metric"], "lookback": _spec["lookback"]}
    except Exception:
        pass
    return None


def view(d=None, with_preview=True):
    d = d or load()
    st = d["state"]
    per = _amount_of(d)
    ch = d.get("chase") or {}

    groups = []
    per = _amount_of(d)
    # 【任务化】遍历 tasks，每条任务带上自己的算法预览、杀值、状态
    for t in (d.get("tasks") or []):
        if not isinstance(t, dict):
            continue
        gkey = str(t.get("key") or "")
        if gkey not in GROUP_MAP:
            continue
        label, kind, allitems = GROUP_MAP[gkey][1], GROUP_MAP[gkey][2], GROUP_MAP[gkey][3]
        rpos = GROUP_MAP[gkey][4]
        mode_val = t.get("algo") or "rate100"
        tst = t.get("state") or {}
        killed = None
        pick = {}
        if t.get("enabled") and t.get("mode") == "kill" and with_preview:
            killed = kill_of(mode_val, rpos, detail=pick)
        if t.get("mode") == "kill":
            ks = [x for x in str(killed or "").split("+") if x]
            if killed and all(k in allitems for k in ks):
                picks = [c for c in allitems if c not in ks]
            else:
                picks = []
        else:
            picks = [c for c in (t.get("picks") or []) if c in allitems]
        _tper = _task_amount(d, t)
        groups.append({
            "id": t.get("id"),
            "name": str(t.get("name") or label),
            "key": gkey, "label": label, "kind": kind,
            "enabled": bool(t.get("enabled")),
            "mode": t.get("mode") or "manual",
            "algo": mode_val,
            "algoAuto": auto_meta(mode_val),
            "algoMode": _mode_pair(mode_val)[0],
            "algoParam": _mode_pair(mode_val)[1],
            "uiModes": _ui_modes(rpos),
            "picked": pick,
            "algoOptions": _algo_list(),
            "picks": t.get("picks") or [],
            "killed": killed,
            "willBet": picks,
            "amount": t.get("amount"),   # 该任务自己的金额
            "perAmount": _tper,          # 该任务此刻每注金额（含倍投）
            # 【任务化】该任务自己的倍投配置
            "chase": {
                "enabled": bool((t.get("chase") or {}).get("enabled")),
                "factor": float((t.get("chase") or {}).get("factor") or 2.0),
                "maxLevel": int((t.get("chase") or {}).get("maxLevel") or 0),
                "maxStake": float((t.get("chase") or {}).get("maxStake") or 0),
                "resetOnHit": bool((t.get("chase") or {}).get("resetOnHit", True)),
            },
            "items": [{"content": c, "odds": round(odds_of(kind, c), 2)} for c in allitems],
            # 【mk315】2.8伺机（仅组合盘）
            "r28": _task_r28_view(t) if gkey == "combo" else None,
            "state": {
                "level": int(tst.get("level") or 0),
                "bets": int(tst.get("bets") or 0),
                "lose": int(tst.get("lose") or 0),
                "profit": round(float(tst.get("profit") or 0), 2),
                "histProfit": round(float(tst.get("histProfit") or 0), 2),
                "hits": int(tst.get("hits") or 0),
                "lastStopReason": tst.get("lastStopReason"),
                "startedAt": tst.get("startedAt"),
            },
        })

    # 本期合计（各任务金额已按自己档位算好，直接汇总）
    items, notes = _items_of(d) if d.get("enabled") else ([], [])
    total = round(sum(float(it.get("amount") or 0) for it in items), 2) if items else 0.0
    # 平均每注（用于顶部统计展示；各任务金额可能不同）
    per = round(total / len(items), 2) if items else 0.0
    if betfmt is not None and items:
        betText = betfmt.join_pairs(items, fmt_amt=_fmt_amt)
    else:
        betText = " ".join("%s/%s" % (it["content"], _fmt_amt(it.get("amount")))
                           for it in items) if items else ""

    return {
        "enabled": bool(d.get("enabled")),
        # 【任务化】全局 perBet 已弃用：金额完全下沉到每个板块。
        # perBet 恒为 0，perBetNow 给出「平均每注」仅供参考。
        "perBet": 0.0,
        "perBetNow": per,
        "groups": groups,            # 名字保留 groups，前端改动最小
        "maxTasks": MAX_TASKS,
        "groupDefs": [{"key": g[0], "label": g[1]} for g in GROUP_DEFS],
        # 【任务化】还能添加哪些维度（前端「添加任务」弹选择用）
        "availableDims": [
            {"key": g[0], "label": g[1]}
            for g in GROUP_DEFS
            if _task_dup_index(d.get("tasks") or [], g[0]) < 0
        ],
        "chase": {
            "enabled": bool(ch.get("enabled")),
            "factor": float(ch.get("factor") or 2.0),
            "maxLevel": int(ch.get("maxLevel") or 0),
            "maxStake": float(ch.get("maxStake") or 0),
            "resetOnHit": bool(ch.get("resetOnHit", True)),
        },
        "betText": betText,
        "amountTotal": total,
        "betCount": len(items),
        # 【mk312】防浪漫：配置 + 本期是否触发 + 13/14 遗漏
        "romance": _romance_view(d),
        "notes": notes,
        "state": {
            "status": st.get("status") or "idle",
            "level": int(st.get("level") or 0),
            "bets": int(st.get("bets") or 0),
            "lose": int(st.get("lose") or 0),
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "hits": int(st.get("hits") or 0),
            "lastResult": st.get("lastResult"),
            "pendingIssue": ((st.get("lastBet") or {}).get("issue")
                             if isinstance(st.get("lastBet"), dict) else None),
            "startedAt": st.get("startedAt"),
        },
    }


# ---------------------------------------------------------------------------
# POST 处理
# ---------------------------------------------------------------------------
def _parse_group_payload(val, gkey):
    """校验单组提交：{enabled,mode,picks,algo}"""
    g = GROUP_MAP[gkey]
    allitems = g[3]
    out = {}
    if "enabled" in val:
        out["enabled"] = bool(val["enabled"])
    if "mode" in val:
        m = str(val["mode"] or "")
        if m not in ("manual", "kill"):
            return None, "下注方式只能是 manual / kill"
        out["mode"] = m
    # 【mk123】新协议：algoMode(rate/hit/custom) + algoParam(期数或算法key)，优先于旧 algo
    #   注意：不能用 "mode" —— 它在本模块已被占用表示下注方式(manual/kill)
    if "algoMode" in val:
        _md = str(val.get("algoMode") or "").strip()
        _pm = str(val.get("algoParam") if "algoParam" in val else (val.get("algo") or "")).strip()
        if _md not in ("rate", "hit", "custom"):
            return None, "%s：未知算法模式 %s" % (g[1], _md)
        try:
            import random_kill as _RK
            _joined = _RK.join_mode(_md, _pm)
        except Exception:
            _joined = ("hitmax" if _md == "hit" else (_pm or "rate100"))
        out["algo"] = _joined
    elif "algo" in val:
        try:
            import random_kill as _RK
            valid = [a[0] for a in _RK.GROUP_ALGOS]
        except Exception:
            valid = ["random", "hot", "cold", "flip", "streak"]
        # 【mk122】接受自动模式 key（rate20/rate50/rate100/hitmax）与旧别名
        _v = str(val["algo"])
        try:
            _v_ok = bool(_RK.is_auto(_v))
        except Exception:
            _v_ok = _v in ("rate", "best", "auto", "rate20", "rate50", "rate100", "hitmax")
        if val["algo"] not in valid and not _v_ok:
            return None, "%s：未知算法 %s" % (g[1], val["algo"])
        out["algo"] = ("rate100" if _v in ("rate", "best", "auto") else _v)
    if "picks" in val:
        raw = val["picks"]
        if isinstance(raw, str):
            raw = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
        if not isinstance(raw, (list, tuple)):
            return None, "%s：picks 需要是数组" % g[1]
        bad = [p for p in raw if p not in allitems]
        if bad:
            return None, "%s：不支持的项 %s（可选 %s）" % (g[1], "/".join(map(str, bad)), "/".join(allitems))
        out["picks"] = list(raw)
    return out, None


def apply_body(body, log=None):
    """POST /api/bet 的处理。返回 (ok, msg, data)。"""
    d = load()
    changed = []

    if "perBet" in body:
        try:
            v = round(float(body.get("perBet")), 2)
        except Exception:
            return False, "每注金额无效", None
        if v < 0:
            return False, "每注金额不能为负", None
        d["perBet"] = v
        changed.append("每注金额→%s" % _fmt_amt(v))

    # ---- 【任务化】任务增删改 ----
    # 前端两种调用方式都支持：
    #   ① 任务级：{action:'add'|'del'|'update', task:{...}} 或 {action:'add', key:'bs'}
    #   ② 组级（兼容旧前端）：{groups:{bs:{enabled:true}}}  —— 按 key 匹配到对应任务
    act = str(body.get("action") or "").strip().lower()

    # ① 新增任务
    if act == "add":
        tasks = d.get("tasks") or []
        if len(tasks) >= MAX_TASKS:
            return False, "最多 %d 个任务" % MAX_TASKS, None
        gkey = str(body.get("key") or "").strip()
        if not gkey:
            # 没指定维度 → 自动挑一个还没被占用的维度
            used = set(t.get("key") for t in tasks if isinstance(t, dict))
            for _g in GROUP_DEFS:
                if _g[0] not in used:
                    gkey = _g[0]
                    break
            if not gkey:
                return False, "所有维度都已添加过任务，请先删除一个", None
        if gkey not in GROUP_MAP:
            return False, "未知维度：%s" % gkey, None
        dup = _task_dup_index(tasks, gkey)
        if dup >= 0:
            return False, "「%s」已经有任务了，同一维度不能重复添加" % GROUP_MAP[gkey][1], None
        nt = _blank_task(gkey, body.get("name"))
        tasks.append(nt)
        d["tasks"] = tasks
        changed.append("新增任务「%s」" % nt["name"])

    # ② 删除任务
    elif act == "del":
        tid = str(body.get("id") or "").strip()
        tasks = [t for t in (d.get("tasks") or []) if isinstance(t, dict)]
        if not tid:
            return False, "缺少任务 id", None
        rest = [t for t in tasks if t.get("id") != tid]
        if len(rest) == len(tasks):
            return False, "找不到该任务", None
        # 【任务化】允许删光：删完就没有任务，不会出单，但不再阻止
        d["tasks"] = rest
        changed.append("删除任务「%s」" % (
            (next((t.get("name") for t in tasks if t.get("id") == tid), "") or "")))

    # ③ 修改任务
    elif act == "update":
        tid = str(body.get("id") or "").strip()
        tasks = [t for t in (d.get("tasks") or []) if isinstance(t, dict)]
        tgt = None
        for t in tasks:
            if t.get("id") == tid:
                tgt = t
                break
        if tgt is None:
            return False, "找不到该任务", None
        if "name" in body:
            nm = str(body.get("name") or "").strip()[:20]
            if nm and nm != tgt.get("name"):
                tgt["name"] = nm
                changed.append("名字→%s" % nm)
        if "amount" in body:
            try:
                _a = round(float(body.get("amount")), 2)
            except Exception:
                return False, "每注金额无效", None
            if _a <= 0:
                return False, "每注金额必须大于 0", None
            if tgt.get("amount") != _a:
                tgt["amount"] = _a
                changed.append("「%s」每注→%s" % (tgt.get("name"), _fmt_amt(_a)))
        # 【mk315】任务级 2.8伺机
        if isinstance(body.get("r28"), dict):
            _rc = body["r28"]
            _cur = tgt.get("r28") if isinstance(tgt.get("r28"), dict) else {"enabled": False, "trigger": 3}
            if "enabled" in _rc:
                _cur["enabled"] = bool(_rc["enabled"])
                changed.append("「%s」2.8伺机→%s" % (tgt.get("name"), "开" if _cur["enabled"] else "关"))
            if "trigger" in _rc:
                try:
                    _tr = int(_rc["trigger"])
                except Exception:
                    return False, "连开次数无效", None
                if _tr < 1:
                    return False, "连开次数至少为 1", None
                _cur["trigger"] = min(_tr, 50)
                changed.append("「%s」连开→%d 次" % (tgt.get("name"), _cur["trigger"]))
            tgt["r28"] = _cur
        if "key" in body:
            nk = str(body.get("key") or "").strip()
            if nk not in GROUP_MAP:
                return False, "未知维度：%s" % nk, None
            if nk != tgt.get("key"):
                if _task_dup_index(tasks, nk, exclude_id=tid) >= 0:
                    return False, "「%s」已经有任务了" % GROUP_MAP[nk][1], None
                tgt["key"] = nk
                changed.append("维度→%s" % GROUP_MAP[nk][1])
        # 【任务化】该任务自己的倍投配置
        if "chase" in body and isinstance(body.get("chase"), dict):
            cp = body["chase"]
            tch = tgt.get("chase") if isinstance(tgt.get("chase"), dict) else _blank_task_chase()
            if "enabled" in cp:
                tch["enabled"] = bool(cp["enabled"])
                changed.append("「%s」倍投→%s" % (tgt.get("name"), "开" if tch["enabled"] else "关"))
            if "factor" in cp:
                try:
                    _f = float(cp["factor"])
                except Exception:
                    return False, "倍数无效", None
                if _f < 1:
                    return False, "倍数不能小于 1", None
                tch["factor"] = round(min(_f, 100.0), 3)
            if "maxLevel" in cp:
                try:
                    _ml = int(cp["maxLevel"])
                except Exception:
                    return False, "最大档位无效", None
                if _ml < 0:
                    return False, "最大档位不能为负", None
                tch["maxLevel"] = min(_ml, MAX_LEVEL)
            if "maxStake" in cp:
                try:
                    _ms = float(cp["maxStake"])
                except Exception:
                    return False, "单注上限无效", None
                if _ms < 0:
                    return False, "单注上限不能为负", None
                tch["maxStake"] = round(_ms, 2)
            if "resetOnHit" in cp:
                tch["resetOnHit"] = bool(cp["resetOnHit"])
            tgt["chase"] = tch
        # 其余字段走原有解析（enabled/mode/algo/picks）
        parsed, err = _parse_group_payload(
            {k: body[k] for k in ("enabled", "mode", "algo", "algoMode", "algoParam", "picks")
             if k in body}, tgt.get("key"))
        if err:
            return False, err, None
        for k, v in (parsed or {}).items():
            if tgt.get(k) != v:
                tgt[k] = v
                if k == "enabled":
                    changed.append("「%s」→%s" % (tgt["name"], "开" if v else "关"))
                elif k == "algo":
                    changed.append("「%s」算法→%s" % (tgt["name"], v))
                elif k == "picks":
                    changed.append("「%s」选项→%s" % (tgt["name"], "/".join(v) or "空"))

    # ② 兼容旧前端：groups 字典按 key 匹配到任务
    gpatch = body.get("groups")
    if isinstance(gpatch, dict):
        tasks = [t for t in (d.get("tasks") or []) if isinstance(t, dict)]
        for gkey, val in gpatch.items():
            if gkey not in GROUP_MAP:
                return False, "未知组：%s" % gkey, None
            if not isinstance(val, dict):
                return False, "%s 参数格式错误" % gkey, None
            idx = _task_dup_index(tasks, gkey)
            if idx < 0:
                return False, "「%s」还没有任务，请先添加" % GROUP_MAP[gkey][1], None
            parsed, err = _parse_group_payload(val, gkey)
            if err:
                return False, err, None
            tgt = tasks[idx]
            before = dict(tgt)
            tgt.update(parsed)
            if tgt != before:
                if "enabled" in parsed:
                    changed.append("%s→%s" % (tgt["name"], "开" if tgt["enabled"] else "关"))
                if "picks" in parsed:
                    changed.append("%s选项→%s" % (tgt["name"], "/".join(tgt["picks"]) or "空"))
                if "algo" in parsed:
                    changed.append("%s算法→%s" % (tgt["name"], tgt["algo"]))

    chp = body.get("chase")
    if isinstance(chp, dict):
        ch = d["chase"]
        if "enabled" in chp:
            ch["enabled"] = bool(chp["enabled"])
            changed.append("倍投→%s" % ("开" if ch["enabled"] else "关"))
            # mk70：开关切换即清残留档位
            d["state"]["level"] = 0
            d["state"]["lose"] = 0
        if "factor" in chp:
            try:
                f = float(chp["factor"])
            except Exception:
                return False, "倍数无效", None
            if f < 1:
                return False, "倍数不能小于 1", None
            ch["factor"] = round(min(f, 100.0), 3)
            changed.append("倍数→%s" % ch["factor"])
        if "maxLevel" in chp:
            try:
                ml = int(chp["maxLevel"] or 0)
            except Exception:
                ml = 0
            if ml < 0:
                return False, "最大档位不能为负", None
            ch["maxLevel"] = min(ml, MAX_LEVEL)
            changed.append("最大档位→%s" % ch["maxLevel"])
        if "maxStake" in chp:
            try:
                ms = round(float(chp["maxStake"] or 0), 2)
            except Exception:
                return False, "单注上限无效", None
            if ms < 0:
                return False, "单注上限不能为负", None
            ch["maxStake"] = ms
            changed.append("单注上限→%s" % _fmt_amt(ms))
        if "resetOnHit" in chp:
            ch["resetOnHit"] = bool(chp["resetOnHit"])
            changed.append("中后复位→%s" % ("是" if ch["resetOnHit"] else "否"))

    if body.get("reset"):
        reset_round(d)
        changed.append("已复位（档位归零）")
    if body.get("resetLevel"):
        d["state"]["level"] = 0
        d["state"]["lose"] = 0
        changed.append("档位已归零")

    # 【mk312】防浪漫配置
    _rom = body.get("romance")
    if isinstance(_rom, dict):
        r = d.get("romance") if isinstance(d.get("romance"), dict) else _blank_romance()
        if "enabled" in _rom:
            r["enabled"] = bool(_rom["enabled"])
            changed.append("防浪漫→%s" % ("开" if r["enabled"] else "关"))
        if "amount" in _rom:
            try:
                _a = round(float(_rom["amount"]), 2)
            except Exception:
                return False, "防浪漫每注金额无效", None
            if _a < 0:
                return False, "防浪漫每注金额不能为负", None
            r["amount"] = _a
            changed.append("防浪漫每注→%s" % _fmt_amt(_a))
        if "minMiss" in _rom:
            try:
                _m = int(_rom["minMiss"])
            except Exception:
                return False, "防浪漫遗漏门槛无效", None
            if _m < 0:
                return False, "防浪漫遗漏门槛不能为负", None
            r["minMiss"] = min(_m, 999)
            changed.append("防浪漫门槛→%d 期" % r["minMiss"])
        if isinstance(_rom.get("numbers"), list):
            _ns = []
            for _n in _rom["numbers"]:
                try:
                    _v = int(_n)
                except Exception:
                    continue
                if 0 <= _v <= 27 and _v not in _ns:
                    _ns.append(_v)
            if _ns:
                r["numbers"] = sorted(_ns)
                changed.append("防浪漫和值→%s" % "/".join(str(x) for x in r["numbers"]))
        d["romance"] = r

    # 【mk310】全局开关只在「非任务级操作」时才处理。
    #   前端切子任务发 {action:'update', id:'bt-oe', enabled:true}，
    #   body 里同样有 enabled 字段 —— 原条件 `"enabled" in body` 命中，
    #   于是切任一子任务开关，全局主开关也被一起打开（用户反馈的现象）。
    _act = str(body.get("action") or "").strip()
    _is_task_op = _act in ("add", "del", "update")
    if "enabled" in body and not _is_task_op:
        want = bool(body["enabled"])
        if want:
            # 【任务化】金额下沉到每个板块，这里检查「每个已启用的任务都有金额」
            _tasks = [t for t in (d.get("tasks") or []) if isinstance(t, dict)]
            _on = [t for t in _tasks if t.get("enabled")]
            if not _on:
                return False, "请至少开启一个任务", None
            for t in _on:
                try:
                    _a = float(t.get("amount") or 0)
                except Exception:
                    _a = 0.0
                if _a <= 0:
                    return False, "「%s」请填写每注金额（大于 0）" % (t.get("name") or "任务"), None
            for t in _on:
                if t.get("mode") == "manual" and not t.get("picks"):
                    return False, "%s：手选模式下请至少勾选一项" % (t.get("name") or "任务"), None
            # 预演一遍，确保真能出注（杀组取不到就让用户先知道）
            it, notes = _items_of(d)
            if not it:
                return False, "本期无有效下注项：%s" % ("；".join(notes) or "请检查各任务设置"), None
            d["state"]["status"] = "running"
            if not d["state"].get("startedAt"):
                d["state"]["startedAt"] = int(time.time())
        else:
            if d["state"].get("status") == "running":
                d["state"]["status"] = "manual_stopped"
            d["state"]["lastBet"] = None
        d["enabled"] = want
        changed.append("开关→%s" % ("已开启" if want else "已关闭"))
        if log:
            it, _n = _items_of(d) if want else ([], [])
            log("杀组算法%s（每注%s，注数%s，共%s，倍投%s）" % (
                "开启" if want else "关闭", _fmt_amt(_amount_of(d)), len(it),
                _fmt_amt(_amount_of(d) * len(it)),
                ("%s倍/%s档" % (d["chase"]["factor"], d["chase"]["maxLevel"]))
                if d["chase"].get("enabled") else "关"),
                "success" if want else "warn")

    _clamp(d)
    if changed:
        save(d)
    return True, "；".join(changed) if changed else "无改动", view(d)