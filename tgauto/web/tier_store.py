# -*- coding: utf-8 -*-
"""余额自适应下注（独立下注模块 · mk127）

与普通下注卡「算法下注」同一套组结构：每组 = 一个玩法维度
（大小 / 单双 / 组合盘），由算法大厅的杀组结果自动决定「杀哪个 → 下哪些」。
区别只有一个：**每注金额不是固定值，而是按余额所处档位自动升降**。

档位口径（用户定义）：
  一档所需 = 启用组数 × 投注注数系数 × 倍投总系数 × 基准金额
  以「3 组 × 基准 1 元 × 3 期 2 倍」为例：
    第1期 每组 1 → 3×1=3
    第2期 每组 2 → 3×2=6     合计 21  ← 一档
    第3期 每组 4 → 3×4=12
  → 余额 ≥21 用 1 元档；≥42 用 2 元档；≥63 用 3 元档 …… 每 +21 升 1 档。

注：与普通下注卡的区别 —— 普通下注每注金额固定（perBet），
    本卡每注金额 = 基准金额 × 余额档位（再乘倍投倍率）。
"""
import os
import json
import math as _math
import time

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None

try:
    import betfmt
except Exception:
    betfmt = None

LABEL = "余额自适应"
MAX_TIER = 99
DEFAULT_TIER_COUNT = 5

# 【mk129】余额自适应只保留「组合盘」一组
# （原三组「大小/单双/组合盘」中的大小、单双已按需求删除）
GROUP_DEFS = [
    ("combo", "组合盘", "combo", ["大单", "大双", "小单", "小双"], "group_combo"),
]
GROUP_MAP = {g[0]: g for g in GROUP_DEFS}
GROUP_KEYS = [g[0] for g in GROUP_DEFS]


def _store():
    """当前用户的配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("tier_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "tier_config.json")


# ---------------------------------------------------------------------------
# 赔率
# ---------------------------------------------------------------------------
def odds_of(kind, content):
    """赔率：与 bet_store.odds_of 完全同口径（kind = "base" / "combo"）。
    【mk127 修正】原先误用 "bs"/"oe" 作 key，导致大小单双赔率恒为 0。
    """
    try:
        import odds_model
        return float(odds_model.get(kind, content) or 0)
    except Exception:
        return 0.0


# ---------------------------------------------------------------------------
# 算法（复用 bet_store 的口径，保证与普通下注卡一致）
# ---------------------------------------------------------------------------
def auto_meta(mode):
    """自动模式 → {key,label,metric,lookback}；非自动返回 None。"""
    try:
        import random_kill as _RK
        _spec, _key = _RK.auto_spec(mode)
        if _spec:
            return {"key": _key, "label": _spec["label"],
                    "metric": _spec["metric"], "lookback": _spec["lookback"]}
    except Exception:
        pass
    return None


def _mode_pair(v):
    """存储值 → (模式, 参数)。"""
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


def _ui_modes():
    """模式目录：第一级模式 + 第二级参数（自定义模式带算法列表）。"""
    try:
        import random_kill as _RK
        modes = _RK.auto_ui_modes()
        algos = [{"key": a[0], "label": a[1]} for a in _RK.GROUP_ALGOS]
        for m in modes:
            if m.get("paramType") == "algo":
                m["params"] = algos
        return modes
    except Exception:
        return []


def _algo_list():
    """算法下拉数据源（分区块）。"""
    try:
        import random_kill as _RK
        out = [{"key": m["key"], "label": m["label"], "group": "auto"}
               for m in _RK.auto_modes()]
        out += [{"key": a[0], "label": a[1], "group": "custom"} for a in _RK.GROUP_ALGOS]
        if len(out) > 1:
            return out
    except Exception:
        pass
    return [{"key": "rate100", "label": "近 100 期胜率最高", "group": "auto"},
            {"key": "hitmax", "label": "连胜最高", "group": "auto"},
            {"key": "cold", "label": "冷组回杀", "group": "custom"},
            {"key": "hot", "label": "热组追杀", "group": "custom"}]


def kill_of(algo, rkill_pos, detail=None):
    """取算法大厅某算法在某杀组位置的当前杀值（与 bet_store.kill_of 同口径）。"""
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import random_kill as RK
        mode = str(algo or "")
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
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# 结构
# ---------------------------------------------------------------------------
def _blank_group(gkey):
    """默认只开「组合盘」一组：杀 1 个 → 押 3 注，
    正好对上用户举例（3 注 × 倍投系数 7 × 基准 1 = 21）。"""
    return {
        "enabled": (gkey == "combo"),
        "algo": "rate100",       # 默认「近 100 期胜率最高」
        "picks": [],
    }


def _blank_chase():
    return {
        "factor": 2.0,           # 倍投倍数
        "periods": 3,            # 算档期数（倍投几期，决定一档门槛）
        "maxLevel": 3,           # 实际最多升几档（挂后递增）
        "maxStake": 0.0,         # 单注上限，0 = 不限
        "resetOnHit": True,
    }


def _blank_tiers():
    """【mk128】档位表改为用户自定义：每档 {need 余额门槛, perBet 每注金额}。
    这里返回空表，真正的默认表由 ensure_tiers() 按当前配置公式生成。"""
    return []

def ensure_tiers(d, force=False, count=None):
    """确保 d["tiers"] 存在且非空；为空（或 force）时按公式生成默认表：
      第 i 档 need = 注数 × 倍投系数 × 基准 × i，perBet = 基准 × i
    生成后用户可在界面上任意改每一档的门槛与金额。
    """
    d = _clamp(d)
    ts = d.get("tiers")
    if isinstance(ts, list) and ts and not force:
        return ts
    need, _units, _pd, base, _coef = tier_need(d)
    if need <= 0:
        need = (float(base) if base > 0 else 1.0)
    try:
        n = int(count or DEFAULT_TIER_COUNT)
    except Exception:
        n = DEFAULT_TIER_COUNT
    n = max(1, min(MAX_TIER, n))
    out = []
    for i in range(1, n + 1):
        out.append({"need": round(need * i, 4),
                    "perBet": round((float(base) if base > 0 else 1.0) * i, 4)})
    d["tiers"] = out
    return out

def _blank_state():
    return {
        "status": "idle", "level": 0, "bets": 0, "lose": 0,
        "totalBet": 0.0, "profit": 0.0, "histProfit": 0.0, "hits": 0,
        "lastBet": None, "lastResult": None, "startedAt": None,
        "lastAutoTier": None,
    # mk261: 未结算注单挂起队列（防被下期 mark_sent 覆盖丢失）
    "pendingSettle": [],
    }


def _blank():
    return {
        "enabled": False,
        "autoTier": True,
        "base": 1,               # 基准金额（生成档位表时用，也是第 1 档默认每注金额）
        "tiers": _blank_tiers(),  # 【mk128】用户自定义档位表 [{need, perBet}]
        "groups": {g[0]: _blank_group(g[0]) for g in GROUP_DEFS},
        "chase": _blank_chase(),
        "state": _blank_state(),
    }


# ---------------------------------------------------------------------------
# 读写
# ---------------------------------------------------------------------------
def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in d:
                if k in raw:
                    d[k] = raw[k]
            gr = raw.get("groups")
            if isinstance(gr, dict):
                for gkey in GROUP_KEYS:
                    if isinstance(gr.get(gkey), dict):
                        d["groups"][gkey] = dict(_blank_group(gkey), **gr[gkey])
    except Exception:
        pass
    d = _clamp(d)
    # 【mk128】档位表为空 → 首次按公式生成一份默认表，用户再自行修改
    if not d.get("tiers"):
        d["tiers"] = ensure_tiers(d, force=True)
    return d


def save(d):
    d = _clamp(d)
    try:
        with open(_store(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
    except Exception:
        pass
    return d


def _clamp(d):
    d = dict(d or {})
    d["enabled"] = bool(d.get("enabled"))
    d["autoTier"] = bool(d.get("autoTier", True))
    try:
        d["base"] = max(0.0, round(float(d.get("base") or 0), 4))
    except Exception:
        d["base"] = 1.0
    if d["base"] <= 0:
        d["base"] = 1.0
    gr = d.get("groups")
    if not isinstance(gr, dict):
        gr = {}
    clean = {}
    for gkey, label, kind, allitems, rpos in GROUP_DEFS:
        g = gr.get(gkey)
        if not isinstance(g, dict):
            g = _blank_group(gkey)
        algo = str(g.get("algo") or "rate100")
        clean[gkey] = {
            "enabled": bool(g.get("enabled", True)),
            "algo": algo,
            "picks": [c for c in (g.get("picks") or []) if c in allitems],
        }
    d["groups"] = clean
    ch = d.get("chase")
    if not isinstance(ch, dict):
        ch = _blank_chase()
    try:
        ch["factor"] = max(1.0, min(100.0, round(float(ch.get("factor") or 2.0), 3)))
    except Exception:
        ch["factor"] = 2.0
    try:
        ch["periods"] = max(1, min(30, int(float(ch.get("periods") or 3))))
    except Exception:
        ch["periods"] = 3
    try:
        ch["maxLevel"] = max(0, min(50, int(float(ch.get("maxLevel") or 0))))
    except Exception:
        ch["maxLevel"] = 3
    try:
        ch["maxStake"] = max(0.0, round(float(ch.get("maxStake") or 0), 2))
    except Exception:
        ch["maxStake"] = 0.0
    ch["resetOnHit"] = bool(ch.get("resetOnHit", True))
    d["chase"] = ch
    st = d.get("state")
    if not isinstance(st, dict):
        st = _blank_state()
    d["state"] = st
    # 【mk128】用户自定义档位表：need 必须严格递增，perBet > 0，1~MAX_TIER 档
    tsl = d.get("tiers")
    if not isinstance(tsl, list):
        tsl = []
    clean_t = []
    last_need = -1.0
    for t in tsl:
        if not isinstance(t, dict):
            continue
        try:
            nd = round(float(t.get("need") or 0), 4)
        except Exception:
            continue
        try:
            pb = round(float(t.get("perBet") or 0), 4)
        except Exception:
            pb = 0.0
        if nd < 0 or pb < 0:
            continue
        if nd <= last_need:
            nd = round(last_need + 1, 4)
        last_need = nd
        clean_t.append({"need": nd, "perBet": pb})
        if len(clean_t) >= MAX_TIER:
            break
    d["tiers"] = clean_t
    return d


def _items_of(d, with_preview=True):
    """算出本期全部下注项 [{group,label,content,amount,odds}] 与说明。"""
    out = []
    notes = []
    for gkey, label, kind, allitems, rpos in GROUP_DEFS:
        g = (d.get("groups") or {}).get(gkey) or {}
        if not g.get("enabled"):
            continue
        killed = kill_of(g.get("algo"), rpos) if with_preview else None
        ks = [x for x in str(killed or "").split("+") if x]
        if killed and all(k in allitems for k in ks):
            bets = [c for c in allitems if c not in ks]
            notes.append("%s：杀「%s」→ 下 %s" % (label, " + ".join(ks), "/".join(bets)))
        else:
            bets = []
            notes.append("%s：算法杀组取不到，本期跳过" % label)
        for c in bets:
            out.append({"group": gkey, "label": label, "content": c,
                        "kind": kind, "odds": round(odds_of(kind, c), 2)})
    return out, notes


# ---------------------------------------------------------------------------
# 余额档位核心
# ---------------------------------------------------------------------------
def chase_coef(periods=None, factor=None):
    """倍投总系数：1 + f + f² + ... + f^(periods-1)。3 期 2 倍 → 7。"""
    try:
        pd = int(periods or 3)
    except Exception:
        pd = 3
    pd = max(1, min(30, pd))
    try:
        f = float(factor or 2.0)
    except Exception:
        f = 2.0
    f = max(1.0, min(100.0, f))
    c = 0.0
    for i in range(pd):
        c += f ** i
    return c


def _bet_units(d, with_preview=True):
    """本期总注数（= 启用组里实际会下的注数）。"""
    items, _ = _items_of(d, with_preview)
    return len(items)


def tier_need(d, units=None):
    """一档所需余额 = 注数 × 倍投总系数 × 基准金额。

    3 注 × 7 × 1 元 = 21（与用户举例一致）。
    返回 (need, units, periods, base, coef)
    """
    d = _clamp(d)
    ch = d.get("chase") or {}
    if units is None:
        units = _bet_units(d)
    coef = chase_coef(ch.get("periods"), ch.get("factor"))
    base = float(d.get("base") or 0)
    need = round(int(units) * coef * base, 4)
    return need, int(units), int(ch.get("periods") or 3), base, coef


def tier_of(balance, d, units=None):
    """按余额算档位（改用用户自定义档位表）。
    规则：取「门槛 need <= 余额」中门槛最大的那一档；余额低于第 1 档门槛时取第 1 档。
    返回 (level, per_bet, need, balance)
    """
    d = _clamp(d)
    ts = ensure_tiers(d)
    try:
        bal = float(balance or 0)
    except Exception:
        bal = 0.0
    if not ts:
        base = float(d.get("base") or 0)
        return 1, base, 0.0, bal
    lv = 1
    for i, t in enumerate(ts, start=1):
        try:
            if bal >= float(t.get("need") or 0):
                lv = i
            else:
                break
        except Exception:
            continue
    lv = max(1, min(len(ts), lv))
    cur = ts[lv - 1]
    return lv, round(float(cur.get("perBet") or 0), 4), round(float(cur.get("need") or 0), 4), bal


# 【模块级余额缓存】由 engine_dispatch 在下单前注入
_BAL = {"balance": None, "ts": 0.0}


def set_balance(v, ttl=600):
    try:
        _BAL["balance"] = None if v is None else float(v)
        _BAL["ts"] = time.time()
    except Exception:
        _BAL["balance"] = None
        _BAL["ts"] = 0.0
    return _BAL["balance"]


def get_balance(ttl=600):
    try:
        b = _BAL.get("balance")
        if b is None:
            return None
        t = float(_BAL.get("ts") or 0)
        if ttl and (t <= 0 or (time.time() - t) > ttl):
            return None
        return float(b)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 金额 / 组单
# ---------------------------------------------------------------------------
def _fmt_amt(v):
    try:
        v = float(v)
    except Exception:
        return "0"
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.4f" % v).rstrip("0").rstrip(".")


def _chase_mul(d, level):
    ch = d.get("chase") or {}
    try:
        f = float(ch.get("factor") or 2.0)
    except Exception:
        f = 2.0
    return f ** max(0, int(level or 0))


def per_bet_of(d, level=None, balance=None, units=None):
    """本期「每注」金额 = 当前档位金额 × 倍投倍率，受单注上限约束。
    【mk128】档位金额取用户自定义档位表；不再用 base × 档号。
    返回 (per_bet, tier_level, need, balance, units)
    """
    d = _clamp(d)
    ts = ensure_tiers(d)
    if level is None:
        level = int((d.get("state") or {}).get("level") or 0)
    if balance is None:
        balance = get_balance()
    if units is None:
        units = _bet_units(d)
    need, units, pd, base, coef = tier_need(d, units)
    if d.get("autoTier") and balance is not None:
        lv, pg, need, bal = tier_of(balance, d, units)
    else:
        lv = 1
        pg = float((ts[0] if ts else {}).get("perBet") or base or 0)
        need = float((ts[0] if ts else {}).get("need") or need or 0)
        bal = balance
    ch = d.get("chase") or {}
    try:
        mlv = int(ch.get("maxLevel") or 0)
    except Exception:
        mlv = 0
    lvl = max(0, int(level or 0))
    if mlv <= 0:
        lvl = 0
    # 【mk222】档位硬上限 20：防止 level 累积后 factor**level 浮点溢出
    #   （线上曾出现 1e308 注额与 盈亏 +inf）
    if lvl > 20:
        lvl = 20
    try:
        amt = float(pg) * float(_chase_mul(d, lvl))
    except (OverflowError, ValueError):
        amt = float(pg or 0)
    if not _math.isfinite(amt) or amt <= 0:
        amt = float(pg or 0)
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        amt = min(amt, ms)
    return round(amt, 4), lv, need, bal, units


def build(d=None):
    """引擎出单：返回 (text, amount, meta) 或 None。"""
    d = d or load()
    if not d.get("enabled"):
        return None
    items, notes = _items_of(d)
    if not items:
        return None
    bal = get_balance()
    per, tlv, need, bal2, units = per_bet_of(d, balance=bal)
    if per <= 0:
        return None
    pairs = []
    for it in items:
        pairs.append({"content": it["content"], "amount": per})
    total = round(per * len(pairs), 4)
    if total <= 0:
        return None
    if betfmt is not None:
        text = betfmt.join_pairs(pairs, fmt_amt=_fmt_amt)
    else:
        text = " ".join("%s/%s" % (p["content"], _fmt_amt(p["amount"])) for p in pairs)
    meta = {
        "items": [dict(it, amount=per) for it in items],
        "amount": total,
        "perAmount": per,
        "tierLevel": tlv,
        "tierNeed": need,
        "tierBalance": bal2,
        "betCount": len(pairs),
        "level": int((d.get("state") or {}).get("level") or 0),
        "round": int((d.get("state") or {}).get("bets") or 0) + 1,
        "notes": notes,
    }
    try:
        d["state"]["lastAutoTier"] = tlv
    except Exception:
        pass
    return text, total, meta


def mark_sent(issue, meta, d=None):
    own = d is None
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
        "items": meta.get("items") or [],
        "amount": float(meta.get("amount") or 0),
        "level": int(meta.get("level") or 0),
        "tierLevel": meta.get("tierLevel"),
        "ts": time.time(),
    }
    st["bets"] = int(st.get("bets") or 0) + 1
    st["status"] = "running"
    if st.get("startedAt") is None:
        st["startedAt"] = time.time()
    if own:
        save(d)
    return st["lastBet"]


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
    own = d is None
    d = d or load()
    st = d["state"]
    st["level"] = 0
    st["lose"] = 0
    st["lastBet"] = None
    st["status"] = "idle"
    if own:
        save(d)
    return st


# ---------------------------------------------------------------------------
# 视图 / 接口
# ---------------------------------------------------------------------------
def view(d=None, with_preview=True, balance=None):
    d = _clamp(d or load())
    st = d.get("state") or {}
    if balance is None:
        balance = get_balance()
    items, notes = _items_of(d, with_preview)
    units = len(items)
    per, tlv, need, bal2, _u2 = per_bet_of(d, balance=balance, units=units)
    total = round(per * units, 4)
    groups = []
    for gkey, label, kind, allitems, rpos in GROUP_DEFS:
        g = (d.get("groups") or {}).get(gkey) or {}
        mode_val = g.get("algo") or "rate100"
        killed = None
        pick = {}
        if g.get("enabled") and with_preview:
            killed = kill_of(mode_val, rpos, detail=pick)
        ks = [x for x in str(killed or "").split("+") if x]
        if killed and all(k in allitems for k in ks):
            picks = [c for c in allitems if c not in ks]
        else:
            picks = []
        groups.append({
            "key": gkey, "label": label, "kind": kind,
            "enabled": bool(g.get("enabled")),
            "algo": mode_val,
            "algoAuto": auto_meta(mode_val),
            "algoMode": _mode_pair(mode_val)[0],
            "algoParam": _mode_pair(mode_val)[1],
            "uiModes": _ui_modes(),
            "picked": pick,
            "algoOptions": _algo_list(),
            "killed": killed,
            "willBet": picks,
            "items": [{"content": c, "odds": round(odds_of(kind, c), 2)} for c in allitems],
        })
    ch = d.get("chase") or {}
    # 【mk128】档位表：直接下发用户自定义的每一档（含区间与是否当前档）
    tsl = ensure_tiers(d)
    tiers = []
    _lv, _pg, _n, _b = tier_of(balance if balance is not None else 0, d, units)
    for i, t in enumerate(tsl, start=1):
        lo = round(float(t.get("need") or 0), 4)
        hi = round(float((tsl[i] if i < len(tsl) else {}).get("need") or lo), 4)
        tiers.append({
            "level": i,
            "lo": lo,                      # 本档门槛（余额 >= lo 即进入本档）
            "hi": hi,                      # 下一档门槛（最后一档 = 自身）
            "need": lo,
            "perBet": round(float(t.get("perBet") or 0), 4),
            "current": (i == _lv),
        })
    tier_need_now = round(float((tsl[_lv - 1] if 0 < _lv <= len(tsl) else {}).get("need") or 0), 4)
    need = tier_need_now
    enabled_units = len([g for g in groups if g.get("enabled")])
    return {
        "enabled": bool(d.get("enabled")),
        "autoTier": bool(d.get("autoTier")),
        "base": float(d.get("base") or 0),
        "groups": groups,
        "enabledGroups": enabled_units,
        "betCount": units,
        "chase": {
            "enabled": True,
            "factor": float(ch.get("factor") or 2.0),
            "periods": int(ch.get("periods") or 3),
            "maxLevel": int(ch.get("maxLevel") or 0),
            "maxStake": float(ch.get("maxStake") or 0),
            "resetOnHit": bool(ch.get("resetOnHit", True)),
        },
        "coef": chase_coef(ch.get("periods"), ch.get("factor")),
        "tierNeed": need,
        "tierLevelNow": tlv,
        "tierBalance": bal2,
        "perBetNow": per,
        "amountTotal": total,
        "betText": (betfmt.join_pairs([{"content": it["content"], "amount": per} for it in items],
                                      fmt_amt=_fmt_amt)
                    if betfmt is not None and items
                    else " ".join("%s/%s" % (it["content"], _fmt_amt(per)) for it in items)),
        "tiers": tiers,
        "notes": notes,
        "state": {
            "status": st.get("status") or "idle",
            "level": int(st.get("level") or 0),
            "bets": int(st.get("bets") or 0),
            "lose": int(st.get("lose") or 0),
            "hits": int(st.get("hits") or 0),
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "lastAutoTier": st.get("lastAutoTier"),
            "lastBet": st.get("lastBet"),
            "lastResult": st.get("lastResult"),
            "startedAt": st.get("startedAt"),
        },
        "hints": [
            "与普通下注 / 特殊杀组 / 追号 / 长龙捕手完全独立，可叠加出单",
            "每组杀值取自算法大厅，与「普通下注」同一套算法口径",
            "一档所需 = 本期注数 × 倍投总系数 × 基准金额（例：3注 × 7 × 1 = 21）",
            "余额每满一档自动升 1 档，每注金额随之翻倍",
        ],
    }


def apply_body(body, log=None):
    """POST /api/tier 的处理。返回 (ok, msg, data)。"""
    body = body or {}
    d = load()
    changed = []

    if "enabled" in body:
        d["enabled"] = bool(body.get("enabled"))
        if d["enabled"]:
            d["state"]["startedAt"] = time.time()
            d["state"]["status"] = "running"
        else:
            d["state"]["status"] = "idle"
        changed.append("开关→%s" % ("开" if d["enabled"] else "关"))

    if "autoTier" in body:
        d["autoTier"] = bool(body.get("autoTier"))
        changed.append("余额自适应→%s" % ("开" if d["autoTier"] else "关"))

    if "base" in body:
        try:
            v = round(float(body.get("base")), 4)
        except Exception:
            return False, "基准金额无效", None
        if v <= 0:
            return False, "基准金额需大于 0", None
        d["base"] = v
        changed.append("基准金额→%s" % _fmt_amt(v))

    # 【mk128】用户自定义档位表
    if "tiers" in body:
        raw = body.get("tiers")
        if not isinstance(raw, list):
            return False, "tiers 需要是数组", None
        clean = []
        last = -1.0
        for t in raw:
            if not isinstance(t, dict):
                continue
            try:
                nd = round(float(t.get("need") or 0), 4)
            except Exception:
                return False, "档位门槛无效", None
            try:
                pb = round(float(t.get("perBet") or 0), 4)
            except Exception:
                return False, "档位金额无效", None
            if nd < 0:
                return False, "档位门槛不能为负", None
            if pb < 0:
                return False, "档位金额不能为负", None
            if nd <= last:
                nd = round(last + 1, 4)
            last = nd
            clean.append({"need": nd, "perBet": pb})
            if len(clean) >= MAX_TIER:
                break
        if not clean:
            return False, "至少要保留 1 档", None
        d["tiers"] = clean
        changed.append("档位表→%d 档" % len(clean))

    if "groups" in body:
        raw = body.get("groups")
        if not isinstance(raw, dict):
            return False, "groups 需要是对象", None
        for gkey, patch in raw.items():
            if gkey not in GROUP_MAP or not isinstance(patch, dict):
                continue
            g = d["groups"].setdefault(gkey, _blank_group(gkey))
            if "enabled" in patch:
                g["enabled"] = bool(patch["enabled"])
            if "algoMode" in patch or "algoParam" in patch or "algo" in patch:
                try:
                    import random_kill as _RK
                    if "algoMode" in patch:
                        _m = str(patch.get("algoMode") or "").strip()
                        _p = str(patch.get("algoParam") or "").strip()
                        if _m == "custom":
                            g["algo"] = _p or "cold"
                        elif _m == "hit":
                            g["algo"] = "hitmax"
                        else:
                            g["algo"] = _p or "rate100"
                    else:
                        g["algo"] = str(patch.get("algo") or "rate100")
                except Exception:
                    g["algo"] = str(patch.get("algo") or "rate100")
            if "picks" in patch:
                allitems = GROUP_MAP[gkey][3]
                g["picks"] = [c for c in (patch.get("picks") or []) if c in allitems]
            changed.append(GROUP_MAP[gkey][1])

    chp = body.get("chase")
    if isinstance(chp, dict):
        ch = d["chase"]
        if "factor" in chp:
            try:
                f = float(chp.get("factor"))
            except Exception:
                return False, "倍数无效", None
            if f < 1:
                return False, "倍数不能小于 1", None
            ch["factor"] = round(min(f, 100.0), 3)
            changed.append("倍数→%s" % ch["factor"])
        if "periods" in chp:
            try:
                v = int(float(chp.get("periods") or 3))
            except Exception:
                return False, "算档期数无效", None
            ch["periods"] = max(1, min(30, v))
            changed.append("算档期数→%s" % ch["periods"])
        if "maxLevel" in chp:
            try:
                v = int(float(chp.get("maxLevel") or 0))
            except Exception:
                return False, "最大档位无效", None
            ch["maxLevel"] = max(0, min(50, v))
            changed.append("最大升档→%s" % ch["maxLevel"])
        if "maxStake" in chp:
            try:
                v = round(float(chp.get("maxStake") or 0), 2)
            except Exception:
                return False, "单注上限无效", None
            ch["maxStake"] = max(0.0, v)
            changed.append("单注上限→%s" % _fmt_amt(ch["maxStake"]))
        if "resetOnHit" in chp:
            ch["resetOnHit"] = bool(chp["resetOnHit"])
            changed.append("命中归零→%s" % ("开" if ch["resetOnHit"] else "关"))

    if body.get("reset") or body.get("resetLevel"):
        reset_round(d)
        changed.append("已重置档位/连挂")

    # 【mk128】按公式一键重算档位表 —— 放在 base/chase 全部生效之后，
    # 保证用的是用户刚填的新倍数/期数/基准
    if body.get("genTiers"):
        d = _clamp(d)
        d["tiers"] = ensure_tiers(d, force=True, count=body.get("tierCount"))
        changed.append("按公式生成 %d 档" % len(d["tiers"]))

    save(d)
    if log and changed:
        try:
            log("[余额自适应] 配置更新：%s" % "；".join(changed), "info")
        except Exception:
            pass
    return True, ("已保存：" + "；".join(changed)) if changed else "无变更", view(d)


# ---------------------------------------------------------------------------
# 结算
# ---------------------------------------------------------------------------
def _draw_valid(draw):
    if not isinstance(draw, dict):
        return False
    try:
        s = draw.get("sum")
        if s is None:
            a = draw.get("a"); b = draw.get("b"); c = draw.get("c")
            if a is None or b is None or c is None:
                return False
            s = int(a) + int(b) + int(c)
        s = int(s)
        return 0 <= s <= 27
    except Exception:
        return False


def _hit_one(content, s):
    """单项是否命中。"""
    s = int(s)
    big = "大" if s >= 14 else "小"
    odd = "单" if (s % 2 == 1) else "双"
    m = {
        "大": big == "大", "小": big == "小",
        "单": odd == "单", "双": odd == "双",
        "大单": big == "大" and odd == "单",
        "大双": big == "大" and odd == "双",
        "小单": big == "小" and odd == "单",
        "小双": big == "小" and odd == "双",
    }
    return bool(m.get(str(content)))


def _settle_core(hist_map, log=None, _d=None):
    """mk261: 结算核心（原 settle 主体），支持外部传入 d。"""
    d = _d or load()
    st = d.get("state") or {}
    lb = st.get("lastBet")
    if not lb:
        return None
    issue = str(lb.get("issue") or "")
    # 【mk222】幂等闸：同一期只结算一次。
    #   原实现结算后不清 lastBet，tick 每 5 秒调一次 settle()，
    #   同一期被反复结算 → 档位被反复推进/清零，表现为「输了不倍投」。
    _lr0 = st.get("lastResult") or {}
    if str(_lr0.get("issue") or "") == issue:
        return None
    draw = (hist_map or {}).get(issue)
    if not draw or not _draw_valid(draw):
        return None
    try:
        s = int(draw.get("sum") if draw.get("sum") is not None
                else (int(draw.get("a", 0)) + int(draw.get("b", 0)) + int(draw.get("c", 0))))
    except Exception:
        return None
    items = lb.get("items") or []
    stake = float(lb.get("amount") or 0)
    payout = 0.0
    hits = []
    for it in items:
        c = str(it.get("content") or "")
        amt = float(it.get("amount") or 0)
        if _hit_one(c, s):
            hits.append(c)
            o = float(it.get("odds") or 0) or 2.0
            payout += amt * o
    # 【mk217】倍投只看真实开奖是否命中（不再叠加「回款>本金」条件）
    win = bool(hits)
    profit = round(payout - stake, 4)
    ch = d.get("chase") or {}
    st["totalBet"] = round(float(st.get("totalBet") or 0) + stake, 4)
    st["profit"] = round(float(st.get("profit") or 0) + profit, 4)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 4)
    if hits:
        st["hits"] = int(st.get("hits") or 0) + 1
        if ch.get("resetOnHit", True):
            st["level"] = 0
        st["lose"] = 0
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        mlv = int(ch.get("maxLevel") or 0) or 99
        st["level"] = min(int(st.get("level") or 0) + 1, mlv)
    st["lastResult"] = {
        "issue": issue, "sum": s, "hit": hits, "win": win,
        "profit": profit, "stake": stake, "payout": round(payout, 4),
    }
    st["status"] = "running" if d.get("enabled") else "idle"
    # 【mk222】结算完成即清空 lastBet，杜绝同一期被重复结算。
    #   与 bet_store / pair_store / dragon_store / chase_store 口径对齐。
    st["lastBet"] = None
    save(d)
    if log:
        try:
            log("[余额自适应] 第%s期 和值%s → %s｜盈亏 %s（倍投档%s）" % (
                issue, s, "命中 " + "/".join(hits) if hits else "未中",
                profit, st.get("level")), "info" if win else "warn")
        except Exception:
            pass
    return st["lastResult"]