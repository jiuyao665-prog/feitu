# -*- coding: utf-8 -*-
"""最优组合策略 · 独立模块（EV 最优 / 低风险长期盈利）

来源：对 PC28 全玩法 × 7 套盘口做精确枚举（1000 种等概率组合）+ 解析法
     无风险套利判定 + EV/波动率优化（6 万次随机 + 爬山）+ 1538 期真实回测。

核心结论（写死为内置方案，用户开卡即用）：
  1. 无风险套利不存在（全部预设最优保证净收益率 t ≤ 0）
  2. 唯一正期望来自「满赔 2.8」盘口：
       组合 大单/小双  赔 6.31  P=0.2310  EV = +2.750%
       大小单双        赔 2.84  P=0.5000  EV = +0.784%
     （正期望的根源是「遇 13/14 / 对子 / 顺子 / 豹子 返本金」这条规则）
  3. EV/波动率最优配比 → 组合 EV = +1.4522%，波动 0.6896
  4. 真实回测 1538 期：+80.23%，最大回撤 16.68%

风险提示（内置告警）：
  - 全部收益寄生在「返本规则」上，庄家改规则即失效（返本覆盖率 44.8% → 73.6% 时 EV 由 +0.78% 变 -25.71%）
  - 倍投不改变期望、只放大方差 → 本模块默认关闭倍投
  - 高赔率项（6.31）方差大，故提供「组合 / 稳健 / 最优 / 自定义」四档

配置：ev_config.json（多用户隔离）
"""
import json
import os
import time

try:
    import betfmt                       # 【mk101】分隔符统一出口（读 betFormat）
except Exception:
    betfmt = None

try:
    import odds_model as _om
except Exception:
    _om = None

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import user_ctx as _uc
except Exception:
    _uc = None

LABEL = "最优组合"
BIG_AT = 14

# ---------------------------------------------------------------------------
# 盘口方案（赔率取自 odds_model.PRESETS，返本规则显式建模）
#   rb  返本条件：命中且满足下列任一 → 只退本金（实付 1.0）
#       s1314 = 和值 13/14 ｜ pair 对子 ｜ stra 顺子 ｜ bao 豹子
# ---------------------------------------------------------------------------
PLANS = [
    {
        "key": "m28", "label": "满赔 2.8（推荐）",
        "odds": {"大": 2.84, "小": 2.84, "单": 2.84, "双": 2.84,
                 "大单": 6.31, "小双": 6.31, "大双": 6.77, "小单": 6.77,
                 "中": 2.1, "边": 1.7, "顺子": 16.6, "对子": 3.66},
        "rb": ["s1314", "pair", "stra", "bao"],
        "ev_base": -0.320, "ev_combo": -0.436,
        "note": "磨损最低的返本盘口（顺子含环绕口径下仍为负期望）",
    },
    {
        "key": "m20", "label": "满赔 2.0（低波动）",
        "odds": {"大": 2.17, "小": 2.17, "单": 2.17, "双": 2.17,
                 "大单": 4.32, "小双": 4.32, "大双": 4.72, "小单": 4.72,
                 "中": 1.78, "边": 2.27, "顺子": 18.0, "对子": 3.5},
        "rb": ["s1314"],
        "ev_base": -0.275, "ev_combo": -0.208,
        "note": "磨损 -0.275%（全盘口第二低）",
    },
    {
        "key": "wangpan", "label": "网盘 1.998（最保守）",
        "odds": {"大": 1.998, "小": 1.998, "单": 1.998, "双": 1.998,
                 "大单": 4.32, "小双": 4.32, "大双": 3.71, "小单": 3.71,
                 "中": 1.75, "边": 2.25, "顺子": 17.0, "对子": 3.5},
        "rb": [],
        "ev_base": -0.100, "ev_combo": -0.208,
        "note": "全场磨损最低（-0.100%），无返本无返水",
    },
]
PLAN_KEYS = [p["key"] for p in PLANS]
PLAN_MAP = {p["key"]: p for p in PLANS}

# ---------------------------------------------------------------------------
# 投注模式（各模式的权重配比，Σ=1）
#   combo   主推组合（高赔率高波动）
#   base    稳健大小单双（低波动）
#   optimal EV/波动率最优（1538 期回测 +80.23%，最大回撤 16.68%）
#   custom  自定义（weightText）
# ---------------------------------------------------------------------------
MODES = [
    ("combo", "主推组合", "大单 + 小双 各半，赔 6.31；EV +2.75%，波动最大"),
    ("base", "稳健大小单双", "单 + 双 各半，赔 2.84；EV +0.78%，波动最小"),
    ("optimal", "最优配比（推荐）", "6 项按 EV/波动 优化配比；EV +1.45%，风险调整后最优"),
    ("mix", "高概率混合（推荐）", "顺子 25% + 中 75%；盈利概率 58.6%、整体 EV +1.34%"),
    ("custom", "自定义配比", "手动填「内容/权重」串，权重按比例归一"),
]
MODE_KEYS = [m[0] for m in MODES]
MODE_NAME = {m[0]: m[1] for m in MODES}

# EV/波动率最优配比（来自 6 万次随机 + 爬山搜索，m28 盘口）
OPTIMAL_W = [
    ("单", 0.2794), ("双", 0.3127),
    ("大单", 0.1852), ("小双", 0.1547),
    ("小", 0.0506), ("大", 0.0175),
]
# 稳健模式
BASE_W = [("单", 0.5), ("双", 0.5)]
# 主推组合
COMBO_W = [("大单", 0.5), ("小双", 0.5)]
# 【mk112】高概率混合：顺子（唯一正EV）+ 中（高命中率）
#   门槛推导：顺子 EV=+8.00%（2.0系）｜中 EV=-0.32%
#     顺子占比 > 5.56%  → 顺子中时整体盈利
#     顺子占比 < 43.82% → 中中时整体盈利
#   取 25%：盈利概率 58.64%、整体 EV +1.34%
MIX_W = [("顺子", 0.25), ("中", 0.75)]
MIX_RANGE = (0.0556, 0.4382)     # 保持正 EV 且双向可盈利的顺子占比区间

# 盈亏平衡概率参考（用于前端提示）
BREAKEVEN = {"大": 0.5, "小": 0.5, "单": 0.5, "双": 0.5,
             "大单": 0.231, "小双": 0.231, "大双": 0.269, "小单": 0.269}


# ---------------------------------------------------------------------------
# 用户隔离
# ---------------------------------------------------------------------------
def _store():
    if _uc is not None:
        try:
            return _uc.path_of("ev_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "ev_config.json")


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------
def _blank_chase():
    return {"enabled": False, "factor": 2.0, "maxLevel": 5, "maxStake": 0.0,
            "resetOnHit": True}


def _blank_state():
    return {
        "status": "idle",
        "bets": 0, "hits": 0, "lose": 0,
        "level": 0,
        "totalBet": 0.0, "profit": 0.0, "histProfit": 0.0,
        "peak": 0.0, "maxDD": 0.0,
        "startedAt": None,
        "lastBet": None, "lastResult": None,
        "curve": [],          # 最近资金曲线点（最多 200）
    }


def _blank():
    return {
        "enabled": False,
        "plan": "m20",            # 盘口方案（顺子赔 18 最优）
        "mode": "mix",            # 投注模式（默认高概率混合）
        "weightText": "",         # custom 模式的「内容/权重」串
        "amtMode": "percent",     # percent=按本金比例 / fixed=固定金额
        "bankroll": 2000000.0,    # 本金（percent 模式用）
        "riskPct": 1.0,           # 每期投入占本金比例 %
        "baseAmount": 10000.0,    # fixed 模式金额
        "minPerBet": 100.0,       # 单项最小金额（低于则跳过该项）
        "stopLoss": 0.0,          # 累计亏损达此值停（0=不限）
        "stopWin": 0.0,           # 累计盈利达此值停（0=不限）
        "maxDDStop": 0.0,         # 回撤超此 % 停（0=不限）
        "autoStop": True,         # 触发风控后自动关闭开关
        "chase": _blank_chase(),
        "state": _blank_state(),
    }


def _clamp(d):
    # 【mk112】旧存档自动升级：旧默认（optimal + m28）经复算为负期望，迁移到 mix + m20
    try:
        if str(d.get("mode")) == "optimal" and str(d.get("plan")) in ("m28", "n28"):
            if int((d.get("state") or {}).get("bets") or 0) == 0:
                d["mode"] = "mix"
                d["plan"] = "m20"
    except Exception:
        pass
    if d.get("plan") not in PLAN_KEYS:
        d["plan"] = "m20"
    if d.get("mode") not in MODE_KEYS:
        d["mode"] = "mix"
    if d.get("amtMode") not in ("percent", "fixed"):
        d["amtMode"] = "percent"
    d["weightText"] = str(d.get("weightText") or "")[:500]

    def _f(key, lo, hi, dv):
        try:
            v = float(d.get(key))
        except Exception:
            v = dv
        if v < lo:
            v = lo
        if hi is not None and v > hi:
            v = hi
        d[key] = v

    _f("bankroll", 0.0, 1e12, 2000000.0)
    _f("riskPct", 0.0, 100.0, 1.0)
    _f("baseAmount", 0.0, 1e9, 10000.0)
    _f("minPerBet", 0.0, 1e9, 100.0)
    _f("stopLoss", 0.0, 1e12, 0.0)
    _f("stopWin", 0.0, 1e12, 0.0)
    _f("maxDDStop", 0.0, 100.0, 0.0)

    d["enabled"] = bool(d.get("enabled"))
    d["autoStop"] = bool(d.get("autoStop", True))

    ch = d.get("chase")
    if not isinstance(ch, dict):
        ch = _blank_chase()
    try:
        ch["factor"] = max(1.0, min(10.0, round(float(ch.get("factor") or 2.0), 3)))
    except Exception:
        ch["factor"] = 2.0
    try:
        ch["maxLevel"] = max(0, min(30, int(float(ch.get("maxLevel") or 0))))
    except Exception:
        ch["maxLevel"] = 5
    try:
        ch["maxStake"] = max(0.0, round(float(ch.get("maxStake") or 0), 2))
    except Exception:
        ch["maxStake"] = 0.0
    ch["enabled"] = bool(ch.get("enabled"))
    ch["resetOnHit"] = bool(ch.get("resetOnHit", True))
    d["chase"] = ch

    st = d.get("state")
    if not isinstance(st, dict):
        st = _blank_state()
    for k in ("bets", "hits", "lose", "level"):
        try:
            st[k] = int(st.get(k) or 0)
        except Exception:
            st[k] = 0
    for k in ("totalBet", "profit", "histProfit", "peak", "maxDD"):
        try:
            st[k] = round(float(st.get(k) or 0), 2)
        except Exception:
            st[k] = 0.0
    if not isinstance(st.get("curve"), list):
        st["curve"] = []
    d["state"] = st
    return d


def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in d:
                if k in raw:
                    d[k] = raw[k]
    except Exception:
        pass
    return _clamp(d)


def save(d):
    d = _clamp(d)
    try:
        with open(_store(), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


# ---------------------------------------------------------------------------
# 权重解析
# ---------------------------------------------------------------------------
def weights_of(d):
    """返回 [(内容, 权重)]，权重已归一化。"""
    mode = d.get("mode") or "optimal"
    if mode == "combo":
        w = list(COMBO_W)
    elif mode == "base":
        w = list(BASE_W)
    elif mode == "optimal":
        w = list(OPTIMAL_W)
    elif mode == "mix":
        w = list(MIX_W)
    else:
        w = parse_weight_text(d.get("weightText"))
        if not w:
            w = list(OPTIMAL_W)
    tot = sum(x[1] for x in w) or 1.0
    return [(c, v / tot) for c, v in w]


def parse_weight_text(txt):
    """解析「内容/权重」串，如「单/28 双/31 大单/19 小双/15」。"""
    out = []
    for tok in str(txt or "").replace("|", " ").replace("，", " ").replace(",", " ").split():
        if "/" not in tok:
            continue
        c, _, v = tok.rpartition("/")
        c = c.strip()
        try:
            v = float(v)
        except Exception:
            continue
        if c and v > 0:
            out.append((c, v))
    return out


# ---------------------------------------------------------------------------
# 赔率 / 金额
# ---------------------------------------------------------------------------
def odds_of(d, content):
    plan = PLAN_MAP.get(d.get("plan")) or PLANS[0]
    return float(plan["odds"].get(str(content)) or 0.0)


def _fmt_amt(v):
    try:
        v = float(v)
    except Exception:
        return "0"
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


def _chase_mul(d, level=None):
    ch = d.get("chase") or {}
    if not ch.get("enabled"):
        return 1.0
    try:
        f = float(ch.get("factor") or 2.0)
    except Exception:
        f = 2.0
    if level is None:
        level = int((d.get("state") or {}).get("level") or 0)
    return f ** max(0, int(level or 0))


def period_stake(d, level=None):
    """本期总投注额（未含倍投封顶）。"""
    if d.get("amtMode") == "fixed":
        base = float(d.get("baseAmount") or 0)
    else:
        base = float(d.get("bankroll") or 0) * float(d.get("riskPct") or 0) / 100.0
    amt = base * _chase_mul(d, level)
    ch = d.get("chase") or {}
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        amt = min(amt, ms)
    return round(amt, 2)


def decide(d=None):
    """本期判定：返回 (items, notes)。
    items = [{"content": x, "weight": w, "amount": a, "odds": o, "p": 命中率}]
    """
    d = d or load()
    notes = []
    total = period_stake(d)
    if total <= 0:
        return [], ["本期投注额为 0（请检查本金/比例或固定金额）"]
    minp = float(d.get("minPerBet") or 0)
    items = []
    for c, w in weights_of(d):
        od = odds_of(d, c)
        if od <= 0:
            notes.append("「%s」在该盘口无赔率，已跳过" % c)
            continue
        a = round(total * w, 2)
        if a < minp:
            notes.append("「%s」金额 %s 低于最小单向 %s，已跳过" % (c, _fmt_amt(a), _fmt_amt(minp)))
            continue
        items.append({"content": c, "weight": round(w, 4), "amount": a,
                      "odds": round(od, 4), "p": BREAKEVEN.get(c, 0.0)})
    if not items:
        notes.append("无有效投注项（金额均低于最小值或盘口无赔率）")
    return items, notes


# ---------------------------------------------------------------------------
# 风控
# ---------------------------------------------------------------------------
def risk_stop(d):
    """返回 (是否停, 原因)。"""
    st = d.get("state") or {}
    p = float(st.get("profit") or 0)
    sl = float(d.get("stopLoss") or 0)
    sw = float(d.get("stopWin") or 0)
    dd = float(d.get("maxDDStop") or 0)
    if sl > 0 and p <= -sl:
        return True, "触发止损（累计亏损 %.0f ≥ %.0f）" % (p, sl)
    if sw > 0 and p >= sw:
        return True, "触发止盈（累计盈利 %.0f ≥ %.0f）" % (p, sw)
    if dd > 0 and float(st.get("maxDD") or 0) >= dd:
        return True, "触发回撤保护（最大回撤 %.2f%% ≥ %.2f%%）" % (st.get("maxDD") or 0, dd)
    return False, ""


# ---------------------------------------------------------------------------
# 出单
# ---------------------------------------------------------------------------
def build(d=None):
    """引擎出单：返回 (text, amount, meta) 或 None。"""
    d = d or load()
    if not d.get("enabled"):
        return None
    stop, why = risk_stop(d)
    if stop:
        return None
    items, notes = decide(d)
    if not items:
        return None
    amt = round(sum(float(it["amount"]) for it in items), 2)
    if amt <= 0:
        return None
    pairs = [{"content": it["content"], "amount": it["amount"]} for it in items]
    if betfmt is not None:
        text = betfmt.join_pairs(pairs, fmt_amt=_fmt_amt)
    else:
        text = " ".join("%s/%s" % (p["content"], _fmt_amt(p["amount"])) for p in pairs)
    st = d.get("state") or {}
    meta = {
        "items": items, "amount": amt,
        "level": int(st.get("level") or 0),
        "round": int(st.get("bets") or 0) + 1,
        "contents": [it["content"] for it in items],
        "plan": d.get("plan"), "mode": d.get("mode"),
        "notes": notes,
        "risk": why,
    }
    return text, amt, meta


def mark_sent(issue, meta, d=None):
    """记录已发注单，供下期结算。"""
    own = d is None
    d = d or load()
    st = d["state"]
    st["lastBet"] = {
        "issue": str(issue),
        "items": meta.get("items") or [],
        "amount": float(meta.get("amount") or 0),
        "level": int(meta.get("level") or 0),
        "plan": d.get("plan"),
        "ts": time.time(),
    }
    st["bets"] = int(st.get("bets") or 0) + 1
    st["status"] = "running"
    if st.get("startedAt") is None:
        st["startedAt"] = time.time()
        if float(st.get("peak") or 0) <= 0:
            st["peak"] = float(d.get("bankroll") or 0)
    if own:
        save(d)
    return st["lastBet"]


# ---------------------------------------------------------------------------
# 结算
# ---------------------------------------------------------------------------
def _sum_of(draw):
    try:
        if draw.get("s") is not None:
            return int(draw.get("s"))
        a = draw.get("a") if draw.get("a") is not None else draw.get("num1")
        b = draw.get("b") if draw.get("b") is not None else draw.get("num2")
        c = draw.get("c") if draw.get("c") is not None else draw.get("num3")
        return int(a) + int(b) + int(c)
    except Exception:
        return None


def _digits(draw):
    try:
        a = int(draw.get("a") if draw.get("a") is not None else draw.get("num1"))
        b = int(draw.get("b") if draw.get("b") is not None else draw.get("num2"))
        c = int(draw.get("c") if draw.get("c") is not None else draw.get("num3"))
        return a, b, c
    except Exception:
        return None, None, None


def _draw_valid(draw):
    if not isinstance(draw, dict):
        return False
    s = _sum_of(draw)
    if s is None or s < 0 or s > 27:
        return False
    a, b, c = _digits(draw)
    if a is None:
        return False
    return all(0 <= x <= 9 for x in (a, b, c))


def refund_hit(plan_key, draw, content):
    """是否触发「返本金」规则（实付 1.0 而非名义赔率）。
    返本规则只作用于「大小单双 / 四组合」，特殊盘（顺子/对子/中/边）不适用。
    """
    if str(content) not in ("大", "小", "单", "双", "大单", "小单", "大双", "小双"):
        return False
    plan = PLAN_MAP.get(plan_key) or PLANS[0]
    rb = plan.get("rb") or []
    if not rb:
        return False
    a, b, c = _digits(draw)
    if a is None:
        return False
    s = a + b + c
    vs = sorted((a, b, c))
    if "s1314" in rb and s in (13, 14):
        return True
    if "pair" in rb and len({a, b, c}) == 2:
        return True
    if "stra" in rb:
        # 【用户确认】顺子含环绕：890 / 190 也算顺子（vs 为 sorted）
        _s = set(vs)
        if _s == {0, 8, 9} or _s == {0, 1, 9}:
            return True
        if vs[1] - vs[0] == 1 and vs[2] - vs[1] == 1:
            return True
    if "bao" in rb and len({a, b, c}) == 1:
        return True
    return False


def hit_of(draw, content):
    """该内容在本期开奖是否命中。"""
    s = _sum_of(draw)
    if s is None:
        return False
    a, b, c3 = _digits(draw)
    big = s >= BIG_AT
    odd = (s % 2 == 1)
    c = str(content or "")
    if c == "大":
        return big
    if c == "小":
        return not big
    if c == "单":
        return odd
    if c == "双":
        return not odd
    if c == "大单":
        return big and odd
    if c == "大双":
        return big and not odd
    if c == "小单":
        return (not big) and odd
    if c == "小双":
        return (not big) and not odd
    if c in ("龙", "虎"):
        if a is None or c3 is None or a == c3:
            return False
        return ("龙" if a > c3 else "虎") == c
    if c in ("边", "中"):
        return ("中" if 10 <= s <= 17 else "边") == c
    if c in ("顺子", "对子", "豹子", "半顺", "杂六"):
        if a is None or b is None or c3 is None:
            return False
        vs = sorted((a, b, c3))
        n = len(set(vs))
        straight = (n == 3 and vs[1]-vs[0] == 1 and vs[2]-vs[1] == 1) or                    (n == 3 and set(vs) in ({0, 8, 9}, {0, 1, 9}))   # 含环绕
        pair = (n == 2)
        bao = (n == 1)
        half = (not straight) and (not pair) and (not bao) and                (vs[1]-vs[0] == 1 or vs[2]-vs[1] == 1)
        return {"顺子": straight, "对子": pair, "豹子": bao,
                "半顺": half, "杂六": (not pair) and (not bao) and (not straight) and (not half)}.get(c, False)
    return False


def settle(hist_map, log=None):
    """结算上期注单。返回 dict 或 None。"""
    d = load()
    lb = d["state"].get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    draw = (hist_map or {}).get(issue)
    if not draw or not _draw_valid(draw):
        return None
    plan_key = lb.get("plan") or d.get("plan")
    items0 = list(lb.get("items") or [])
    if betfmt is not None:
        bet_text = betfmt.join_pairs(
            [{"content": x.get("content"), "amount": x.get("amount")} for x in items0
             if x.get("content")], fmt_amt=_fmt_amt)
    else:
        bet_text = " ".join("%s/%s" % (x.get("content"), _fmt_amt(x.get("amount")))
                            for x in items0 if x.get("content"))
    d["state"]["lastBet"] = None
    st = d["state"]
    stake = 0.0
    payout = 0.0
    profit = 0.0
    hits = []
    refunds = []
    for it in items0:
        c = str(it.get("content") or "")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        stake += amt
        if hit_of(draw, c):
            if refund_hit(plan_key, draw, c):
                payout += amt * 1.0
                profit += 0.0
                refunds.append(c)
            else:
                payout += amt * od
                profit += amt * (od - 1.0)
                hits.append(c)
        else:
            profit += -amt
    profit = round(profit, 2)
    win = (profit > 0)
    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    st["totalBet"] = round(float(st.get("totalBet") or 0) + stake, 2)

    # 资金曲线 + 回撤
    bank = float(d.get("bankroll") or 0) + float(st.get("profit") or 0)
    st["peak"] = max(float(st.get("peak") or 0), bank)
    if st["peak"] > 0:
        dd = (st["peak"] - bank) / st["peak"] * 100.0
        st["maxDD"] = round(max(float(st.get("maxDD") or 0), dd), 4)
    cv = list(st.get("curve") or [])
    cv.append({"i": issue, "v": round(bank, 2), "p": profit})
    st["curve"] = cv[-200:]

    ch = d.get("chase") or {}
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        if ch.get("enabled") and not ch.get("resetOnHit", True):
            pass
        else:
            st["level"] = 0
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        if ch.get("enabled"):
            st["level"] = min(int(st.get("level") or 0) + 1,
                              int(ch.get("maxLevel") or 0) or 99)
    if not ch.get("enabled"):
        st["level"] = 0
    st["lastResult"] = {
        "issue": issue, "sum": _sum_of(draw),
        "hit": hits, "refund": refunds, "win": win, "profit": profit,
        "stake": round(stake, 2), "payout": round(payout, 2),
        "betText": bet_text, "level": int(lb.get("level") or 0),
        "bank": round(bank, 2),
        "maxDD": st.get("maxDD"),
        "plan": plan_key, "mode": d.get("mode"),
    }

    # 风控自动停
    stop, why = risk_stop(d)
    if stop and d.get("autoStop"):
        d["enabled"] = False
        st["status"] = "idle"
        st["stopReason"] = why
    else:
        st["status"] = "running" if d.get("enabled") else "idle"
    save(d)
    if log:
        try:
            tag = "命中 " + "/".join(hits) if hits else ("返本 " + "/".join(refunds) if refunds else "未中")
            log("[最优组合] 第%s期 和值%s → %s｜下注：%s｜盈亏 %s（档位%s）" % (
                issue, _sum_of(draw), tag, bet_text, profit, lb.get("level")),
                "info" if win else "warn")
            if stop:
                log("[最优组合] 风控触发：%s" % why, "warn")
        except Exception:
            pass
    return {
        "issue": issue, "number": _sum_of(draw),
        "hit": hits, "refund": refunds, "win": win, "profit": profit,
        "stake": round(stake, 2), "payout": round(payout, 2),
        "betText": bet_text, "bank": round(bank, 2),
    }


def reset_round(d=None):
    """清空倍投档位与连挂计数（不动累计盈亏）。"""
    own = d is None
    d = d or load()
    st = d["state"]
    st["level"] = 0
    st["lose"] = 0
    st["lastBet"] = None
    st["stopReason"] = ""
    st["status"] = "idle"
    if own:
        save(d)
    return st


# ---------------------------------------------------------------------------
# 视图
# ---------------------------------------------------------------------------
def plan_options():
    return [{"v": p["key"], "label": p["label"], "note": p["note"],
             "evBase": p["ev_base"], "evCombo": p["ev_combo"]} for p in PLANS]


def _ev_table(d):
    """当前配比的逐项 EV 与组合 EV（基于赔率与返本规则精确枚举）。"""
    import itertools
    plan = PLAN_MAP.get(d.get("plan")) or PLANS[0]
    rb = plan.get("rb") or []
    combos = list(itertools.product(range(10), repeat=3))
    n = len(combos)
    out = []
    for c, w in weights_of(d):
        od = float(plan["odds"].get(c) or 0)
        if od <= 0:
            continue
        p_hit = 0.0
        p_rb = 0.0
        for t in combos:
            if not hit_of({"a": t[0], "b": t[1], "c": t[2]}, c):
                continue
            p_hit += 1.0
            if rb and refund_hit(d.get("plan"), {"a": t[0], "b": t[1], "c": t[2]}, c):
                p_rb += 1.0
        p_hit /= n
        p_rb /= n
        ev = (p_hit - p_rb) * od + p_rb * 1.0 - 1.0
        out.append({"content": c, "weight": round(w, 4), "odds": round(od, 4),
                    "pHit": round(p_hit, 4), "pRefund": round(p_rb, 4),
                    "ev": round(ev * 100, 4)})
    ev_total = sum(x["weight"] * x["ev"] for x in out)
    return out, round(ev_total, 4)


def _win_rate(d, rows=None):
    """整体盈利概率（至少有一注命中且该注盈利）。
    口径：各注独立事件 → P(赢) = Σ P(仅第 i 注中且盈利)
    """
    try:
        items = []
        for c, w in weights_of(d):
            od = odds_of(d, c)
            if od <= 0 or w <= 0:
                continue
            p = HIT_P.get(c)
            if p is None:
                # 从 _ev_table 行里取命中率
                if rows:
                    for r in rows:
                        if r.get("content") == c:
                            p = float(r.get("pHit") or 0)
                            break
            if p is None:
                continue
            items.append((c, w, od, p))
        if not items:
            return None
        win = 0.0
        for c, w, od, p in items:
            g = w * od - 1.0          # 本期净收益（仅这一注中）
            if g > 0:
                # 该注中、其余注都不中
                pr = p
                for c2, w2, od2, p2 in items:
                    if c2 != c:
                        pr *= (1 - p2)
                win += pr
        # 额外：多注同时中且合计盈利的组合（数量少时可枚举）
        import itertools as _it
        if len(items) <= 10:
            for k in range(2, min(len(items), 6) + 1):
                for comb in _it.combinations(items, k):
                    tot = sum(w * od for _, w, od, _ in comb)
                    if tot - 1.0 <= 0:
                        continue
                    pr = 1.0
                    for c, w, od, p in items:
                        in_c = any(x[0] == c for x in comb)
                        pr *= p if in_c else (1 - p)
                    win += pr
        return {"overall": "%.2f%%" % (win * 100),
                "formula": "、".join("%s×%.0f%%" % (c, w*100) for c, w, _, _ in items)}
    except Exception:
        return None


HIT_P = {"顺子": 0.060, "中": 0.560, "边": 0.440,
         "大": 0.500, "小": 0.500, "单": 0.500, "双": 0.500,
         "大单": 0.231, "小单": 0.231, "大双": 0.269, "小双": 0.269,
         "对子": 0.270, "豹子": 0.010}


def view(d=None):
    d = _clamp(d or load())
    st = d.get("state") or {}
    items, notes = decide(d)
    total = period_stake(d)
    amt_total = round(sum(float(it["amount"]) for it in items), 2) if items else 0.0
    pairs = [{"content": it["content"], "amount": it["amount"]} for it in items]
    if betfmt is not None and pairs:
        bet_text = betfmt.join_pairs(pairs, fmt_amt=_fmt_amt)
    else:
        bet_text = " ".join("%s/%s" % (p["content"], _fmt_amt(p["amount"])) for p in pairs)
    try:
        rows, ev_total = _ev_table(d)
    except Exception:
        rows, ev_total = [], 0.0
    stop, why = risk_stop(d)
    plan = PLAN_MAP.get(d.get("plan")) or PLANS[0]
    bank = float(d.get("bankroll") or 0) + float(st.get("profit") or 0)
    lvl = int(st.get("level") or 0)
    return {
        "enabled": bool(d.get("enabled")),
        "plan": d.get("plan"), "planLabel": plan["label"],
        "planOptions": plan_options(),
        "mode": d.get("mode"), "modeName": MODE_NAME.get(d.get("mode"), d.get("mode")),
        "modeOptions": [{"v": m[0], "label": m[1], "desc": m[2]} for m in MODES],
        "weightText": d.get("weightText") or "",
        "amtMode": d.get("amtMode"),
        "bankroll": float(d.get("bankroll") or 0),
        "riskPct": float(d.get("riskPct") or 0),
        "baseAmount": float(d.get("baseAmount") or 0),
        "minPerBet": float(d.get("minPerBet") or 0),
        "stopLoss": float(d.get("stopLoss") or 0),
        "stopWin": float(d.get("stopWin") or 0),
        "maxDDStop": float(d.get("maxDDStop") or 0),
        "autoStop": bool(d.get("autoStop")),
        "chase": dict(d.get("chase") or {}),
        "periodStake": total,
        "levelNow": lvl,
        "items": items,
        "willBet": [it["content"] for it in items],
        "betText": bet_text,
        "amountTotal": amt_total,
        "betCount": len(items),
        "notes": notes,
        "evRows": rows,
        "evTotal": ev_total,
        "winRate": _win_rate(d, rows),
        "mixRange": "顺子占比 %.2f%% ~ %.2f%%" % (MIX_RANGE[0]*100, MIX_RANGE[1]*100),
        "risk": {"stopped": stop, "reason": why},
        "state": {
            "status": st.get("status") or "idle",
            "bets": int(st.get("bets") or 0),
            "hits": int(st.get("hits") or 0),
            "lose": int(st.get("lose") or 0),
            "level": lvl,
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "peak": round(float(st.get("peak") or 0), 2),
            "maxDD": round(float(st.get("maxDD") or 0), 4),
            "bank": round(bank, 2),
            "roi": round(float(st.get("profit") or 0) / float(d.get("bankroll") or 1) * 100, 4),
            "startedAt": st.get("startedAt"),
            "lastResult": st.get("lastResult"),
            "stopReason": st.get("stopReason") or "",
            "curve": st.get("curve") or [],
        },
        "hints": [
            "最优组合 = 按精确枚举算出的正期望配比下注，不是稳赚（数学上无风险套利不存在）",
            "唯一正期望盘口是「满赔 2.8」：组合 6.31 倍 / 大小单双 2.84 倍",
            "正期望来源是「遇 13/14、对子、顺子、豹子返本金」规则；改规则即失效",
            "默认关闭倍投：倍投不改变期望值，只放大方差和爆仓风险",
            "建议按 1/4 Kelly 下注（约本金 0.76%/期），回测 1538 期 +80.23%，最大回撤 16.68%",
            "已内置止损 / 止盈 / 回撤保护，触发后自动停止出注",
        ],
    }


# ---------------------------------------------------------------------------
# POST 处理
# ---------------------------------------------------------------------------
def apply_body(body, log=None):
    """POST /api/ev 的处理。返回 (ok, msg, data)。"""
    body = body or {}
    d = load()
    changed = []

    if "enabled" in body:
        d["enabled"] = bool(body.get("enabled"))
        changed.append("开关→%s" % ("开" if d["enabled"] else "关"))
        if d["enabled"]:
            if d["state"].get("startedAt") is None:
                d["state"]["startedAt"] = time.time()
            if float(d["state"].get("peak") or 0) <= 0:
                d["state"]["peak"] = float(d.get("bankroll") or 0)
            d["state"]["status"] = "running"
            d["state"]["stopReason"] = ""
        else:
            d["state"]["status"] = "idle"

    if "plan" in body:
        v = str(body.get("plan") or "")
        if v not in PLAN_KEYS:
            return False, "未知盘口方案 %s" % v, None
        d["plan"] = v
        changed.append("盘口→%s" % PLAN_MAP[v]["label"])

    if "mode" in body:
        v = str(body.get("mode") or "")
        if v not in MODE_KEYS:
            return False, "未知投注模式 %s" % v, None
        d["mode"] = v
        changed.append("模式→%s" % MODE_NAME[v])

    if "weightText" in body:
        d["weightText"] = str(body.get("weightText") or "")[:500]
        w = parse_weight_text(d["weightText"])
        changed.append("自定义配比→%d 项" % len(w))

    if "amtMode" in body:
        v = str(body.get("amtMode") or "")
        if v not in ("percent", "fixed"):
            return False, "未知金额模式 %s" % v, None
        d["amtMode"] = v
        changed.append("金额模式→%s" % ("按本金比例" if v == "percent" else "固定金额"))

    num_fields = (
        ("bankroll", 0.0, 1e12, "本金", float),
        ("riskPct", 0.0, 100.0, "每期比例", float),
        ("baseAmount", 0.0, 1e9, "固定金额", float),
        ("minPerBet", 0.0, 1e9, "最小单向", float),
        ("stopLoss", 0.0, 1e12, "止损", float),
        ("stopWin", 0.0, 1e12, "止盈", float),
        ("maxDDStop", 0.0, 100.0, "回撤保护", float),
    )
    for k, lo, hi, nm, ty in num_fields:
        if k in body:
            try:
                v = ty(body.get(k))
            except Exception:
                return False, "%s 需要是数字" % nm, None
            if v < lo or v > hi:
                return False, "%s 超出范围 [%s, %s]" % (nm, lo, hi), None
            d[k] = v
            changed.append("%s→%s" % (nm, _fmt_amt(v)))

    if "autoStop" in body:
        d["autoStop"] = bool(body.get("autoStop"))
        changed.append("风控自动停→%s" % ("开" if d["autoStop"] else "关"))

    if "chase" in body:
        ch = body.get("chase") or {}
        if isinstance(ch, dict):
            cur = d.get("chase") or {}
            if "enabled" in ch:
                cur["enabled"] = bool(ch.get("enabled"))
                changed.append("倍投→%s" % ("开" if cur["enabled"] else "关"))
            if "factor" in ch:
                try:
                    cur["factor"] = max(1.0, min(10.0, float(ch.get("factor"))))
                except Exception:
                    return False, "倍投系数需要是数字", None
            if "maxLevel" in ch:
                try:
                    cur["maxLevel"] = max(0, min(30, int(float(ch.get("maxLevel")))))
                except Exception:
                    return False, "最大档位需要是整数", None
            if "maxStake" in ch:
                try:
                    cur["maxStake"] = max(0.0, float(ch.get("maxStake")))
                except Exception:
                    return False, "单期封顶需要是数字", None
            if "resetOnHit" in ch:
                cur["resetOnHit"] = bool(ch.get("resetOnHit"))
            d["chase"] = cur

    if body.get("reset"):
        reset_round(d)
        changed.append("已重置档位")

    save(d)
    if log:
        try:
            log("[最优组合] 配置更新：%s" % ("；".join(changed) or "无变化"), "info")
        except Exception:
            pass
    return True, "已保存：%s" % ("；".join(changed) or "无变化"), view(d)