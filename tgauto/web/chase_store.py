# -*- coding: utf-8 -*-
"""自动追号（和值追号）—— 支持多个和值同时追

原理：用户选定若干和值（0-27，可多选），每期对每个和值固定注额投「N」（注单不带「和值」前缀），
     直到开出其中任意一个和值（命中）。命中后可选「追到直停」或「一直追」。
结算口径与赔率：复用 odds_model 的 sumnum 盘口赔率（引擎页「赔率」设置）。

多数字口径：
  每期对选中的每个和值各投 amount 元，一期总投入 = amount × 选中个数。
  开奖命中其中一个 → 该注按赔率赔付赢 amount×(odds-1)，其余注全亏 -amount。
  因此「命中」= 开出任意一个所选和值。

兼容：旧配置只有单个 "number" 字段，读入时自动升级为 "numbers"。
"""
import os
import json
import time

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
except Exception:
    _uc = None


def _rr_net(draw, content, amt, odds):
    """【mk336】按返本规则算净盈亏。返回 (profit, state, reason)
    state: lose / win / refund
    如果 refund_rules 不可用，退回原来的朴素算法。
    """
    if _rr is not None:
        try:
            return _rr.settle_item(draw, content, amt, odds)
        except Exception:
            pass
    # 兜底：原算法
    try:
        amt = float(amt or 0); odds = float(odds or 0)
    except Exception:
        return 0.0, "lose", ""
    if odds > 0:
        return round(amt * (odds - 1.0), 2), "win", ""
    return -amt, "lose", ""


def _store():
    """当前用户的追号配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("chase_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "chase_config.json")

SUM_MIN, SUM_MAX = 0, 27
STOP_MODES = ("stop_on_win", "always")   # 追到直停 / 一直追
MAX_PICK = 28                            # 最多同时追 28 个和值


def _blank():
    return {
        "enabled": False,        # 追号开关
        "numbers": [13],         # 追的和值（可多个）
        "number": 13,            # 兼容旧字段 = numbers[0]
        "amount": 1000,          # 每个和值每期固定注额（倍投关闭时用）
        # 【mk421】步涨：连续 every 期不中，就固定涨 mgStep 元（加法，不是乘法）
        #   投注 1000 · 40 期没中涨 500
        #     → 第 1~40 期 1000，第 41~80 期 1500，第 81~120 期 2000 …
        "martingale": False,     # 步涨开关（沿用字段名，兼容老前端）
        "mgEvery": 40,           # 多少期没开才涨一次
        "mgStep": 10,            # 每次固定涨多少（加法）
        "mgMaxLevel": 10,        # 最多涨几档（防止无限涨）
        "mgMaxStake": 0,         # 单注上限，0=不限
        # 【mk422】每个和值单独覆盖步涨参数
        #   {"13": {"every": 20, "step": 50}, "14": {"step": 100}}
        #   没写的字段自动回落全局，不用给每个号都填一遍
        "mgPer": {},
        "advanced": False,       # 兼容旧字段（已废弃，仅老数据读取用）
        "perNumber": {},         # 兼容旧字段 {"13": {initial, step, current, lose}}
        "stopMode": "stop_on_win",
        "maxRounds": 0,          # 最多追多少期，0 = 不限
        "state": _blank_state(),
    }


def _mg_cfg_of(d, num=None):
    """【mk422】取某个和值的步涨参数。

    优先级：mgPer["13"] 里显式设了就用它，否则沿用全局 mgEvery / mgStep。
    这样「不单独配」就等于跟全局走，配了才覆盖——不用给 28 个号都填一遍。
    返回 (every, step, maxlv, cap)

    【mk431 安全修复 · 逐号配置不得放宽资金风控】
      原实现里 maxLevel / maxStake 也走 `pick()`，即同样优先读 mgPer[num]：
          mgPer["13"] = {"maxStake": 99999999}
      就能让 13 这一个号**单注上不封顶**，把全局 mgMaxStake 完全绕过。
      而「最多几档 / 单注上限」是资金风控的硬约束，不应该被单个号的配置放宽。

      现在改为：
        · every / step : 仍允许逐号覆盖（这是用户想要的业务灵活性）
        · maxLevel     : 逐号只能**更严**（更小），不能更大
        · maxStake     : 逐号只能**更严**（更小/先到先限），不能更大
        · 全局为 0（=不限）时，逐号设置视为「仅对该号生效的限额」，允许
    """
    per = d.get("mgPer") if isinstance(d.get("mgPer"), dict) else {}
    item = per.get(str(num)) if num is not None else None
    if not isinstance(item, dict):
        item = {}

    def pick(key, gkey, default, cast=int, lo=None, hi=None):
        v = item.get(key)
        if v in (None, ""):
            v = d.get(gkey)
        try:
            out = cast(float(v))
        except Exception:
            out = default
        if lo is not None and out < lo:
            out = lo
        if hi is not None and out > hi:
            out = hi
        return out

    every = pick("every", "mgEvery", 40, int, 1, 500)
    step = pick("step", "mgStep", 10.0, float, 0.0, 100000.0)

    # ---- 档位上限：全局优先，逐号只能收紧 ----
    global_maxlv = pick("__none__", "mgMaxLevel", 10, int, 0, 30)
    per_maxlv_raw = item.get("maxLevel")
    maxlv = global_maxlv
    if per_maxlv_raw not in (None, ""):
        try:
            per_maxlv = max(0, min(30, int(float(per_maxlv_raw))))
        except Exception:
            per_maxlv = global_maxlv
        if global_maxlv > 0:
            # 全局有上限 → 逐号只能更小（0 视为「不限」也不允许放宽）
            maxlv = per_maxlv if 0 < per_maxlv <= global_maxlv else global_maxlv
        else:
            # 全局不限 → 允许该号单独设限
            maxlv = per_maxlv

    # ---- 单注上限：全局优先，逐号只能收紧 ----
    global_cap = pick("__none__", "mgMaxStake", 0.0, float, 0.0, None)
    per_cap_raw = item.get("maxStake")
    cap = global_cap
    if per_cap_raw not in (None, ""):
        try:
            per_cap = max(0.0, float(per_cap_raw))
        except Exception:
            per_cap = 0.0
        if global_cap > 0:
            # 全局有上限 → 取两者较小（0 视为「不限」→ 仍用全局）
            cap = min(global_cap, per_cap) if per_cap > 0 else global_cap
        else:
            cap = per_cap

    return every, step, maxlv, cap


def _mg_stake(d, base, lose, num=None):
    """【mk421/422】按「步涨」规则算本期注额。

    语义（用户明确）：连续 N 期不中，就固定涨一个金额，加法累加。
        投注 10 · 40 期没中涨 10
          → 第 1~40 期   10
          → 第 41~80 期  20   （不是 ×2，是 +10）
          → 第 81~120 期 30
          → 第 121~160期 40 …

    lose = 这个和值当前已经连挂了几期（本轮）
    档位 = lose // every     （0 起步）
    注额 = base + step × 档位

    【mk422】num 传了就用该和值自己的 every/step（mgPer），
      没配的自动回落到全局，两者可以混用。
    """
    if not d.get("martingale"):
        return round(float(base or 0), 2)
    every, step, maxlv, cap = _mg_cfg_of(d, num)
    lv = int(max(0, lose) // every)
    if maxlv > 0 and lv > maxlv:
        lv = maxlv
    amt = float(base or 0) + step * lv
    if cap > 0 and amt > cap:
        amt = cap
    return round(amt, 2)


def _blank_state():
    return {
        "status": "idle",        # idle / running / hit_stopped / round_limit / manual_stopped
        "rounds": 0,             # 本轮已投期数
        "lose": 0,               # 本轮连挂期数
        "totalBet": 0.0,         # 本轮累计投入
        "profit": 0.0,           # 本轮累计盈亏
        "histProfit": 0.0,       # 历史累计盈亏（跨轮）
        "hits": 0,               # 历史命中次数
        "lastBet": None,         # {issue, items:[{number,amount,odds}], amount, round, ts}
        "lastResult": None,      # {issue, sum, win, hit:[], profit, ts}
        "startedAt": None,
        "hitAt": None,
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
            for k in ("enabled", "amount", "stopMode", "maxRounds", "advanced", "perNumber",
                      # 【mk420】倍投字段
                      "martingale", "mgEvery", "mgStep", "mgMaxLevel", "mgMaxStake",
                      # 【mk422】每个和值的步涨覆盖
                      "mgPer"):
                if k in raw:
                    d[k] = raw[k]
            # 多数字优先；旧的单数字字段自动升级
            if "numbers" in raw:
                d["numbers"] = raw.get("numbers")
            elif "number" in raw:
                d["numbers"] = [raw.get("number")]
            st = raw.get("state")
            if isinstance(st, dict):
                d["state"] = dict(_blank_state(), **st)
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
        print("[chase] save failed:", repr(e), flush=True)
        return False


def _clamp(d):
    ns = d.get("numbers")
    if not isinstance(ns, (list, tuple)):
        ns = [d.get("number")]
    out = []
    for n in ns:
        try:
            v = int(n)
        except Exception:
            continue
        v = max(SUM_MIN, min(SUM_MAX, v))
        if v not in out:
            out.append(v)
    if not out:
        out = [13]
    out = sorted(out)[:MAX_PICK]
    d["numbers"] = out
    d["number"] = out[0]          # 兼容旧字段
    try:
        a = float(d.get("amount"))
    except Exception:
        a = 0.0
    d["amount"] = round(max(0.0, a), 2)
    if d.get("stopMode") not in STOP_MODES:
        d["stopMode"] = "stop_on_win"
    try:
        mr = int(d.get("maxRounds") or 0)
    except Exception:
        mr = 0
    d["maxRounds"] = max(0, mr)

    # 【mk420】倍投字段收敛
    d["martingale"] = bool(d.get("martingale"))
    try:
        _ev = int(float(d.get("mgEvery") or 40))
    except Exception:
        _ev = 40
    d["mgEvery"] = max(1, min(500, _ev))
    # 【mk421】步涨每次涨多少：0 ~ 100000（加法，不是倍数）
    try:
        _fc = float(d.get("mgStep") if d.get("mgStep") is not None else 10)
    except Exception:
        _fc = 10.0
    d["mgStep"] = round(max(0.0, min(100000.0, _fc)), 2)
    try:
        _ml = int(float(d.get("mgMaxLevel") if d.get("mgMaxLevel") is not None else 10))
    except Exception:
        _ml = 10
    d["mgMaxLevel"] = max(0, min(30, _ml))
    try:
        _ms = float(d.get("mgMaxStake") or 0)
    except Exception:
        _ms = 0.0
    d["mgMaxStake"] = round(max(0.0, _ms), 2)

    # 【mk422】每个和值的步涨覆盖：只保留合法和值 + 合法字段
    _mper = {}
    _rawper = d.get("mgPer")
    if isinstance(_rawper, dict):
        for _k, _v in _rawper.items():
            try:
                _n = int(_k)
            except Exception:
                continue
            if _n < SUM_MIN or _n > SUM_MAX or not isinstance(_v, dict):
                continue
            _item = {}
            if _v.get("every") not in (None, ""):
                try:
                    _item["every"] = max(1, min(500, int(float(_v["every"]))))
                except Exception:
                    pass
            if _v.get("step") not in (None, ""):
                try:
                    _item["step"] = round(max(0.0, min(100000.0, float(_v["step"]))), 2)
                except Exception:
                    pass
            if _v.get("maxLevel") not in (None, ""):
                try:
                    _item["maxLevel"] = max(0, min(30, int(float(_v["maxLevel"]))))
                except Exception:
                    pass
            if _v.get("maxStake") not in (None, ""):
                try:
                    _item["maxStake"] = round(max(0.0, float(_v["maxStake"])), 2)
                except Exception:
                    pass
            if _item:
                _mper[str(_n)] = _item
    d["mgPer"] = _mper

    _normalize_advanced(d)
    if not isinstance(d.get("state"), dict):
        d["state"] = _blank_state()
    return d


def _money(value, default=0.0):
    try:
        value = float(value)
    except Exception:
        value = default
    return round(max(0.0, value), 2)


def _normalize_advanced(d):
    """Normalize per-number advanced chase state and preserve old configs."""
    raw = d.get("perNumber")
    if not isinstance(raw, dict):
        raw = {}
    out = {}
    nums = d.get("numbers") if isinstance(d.get("numbers"), (list, tuple)) else [d.get("number") or 13]
    for n in nums:
        try:
            n = int(n)
        except Exception:
            continue
        old = raw.get(str(n), raw.get(n, {}))
        if not isinstance(old, dict):
            old = {}
        initial = _money(old.get("initial", d.get("amount", 0)))
        step = _money(old.get("step", 0))
        current = _money(old.get("current", initial))
        if current <= 0 and initial > 0:
            current = initial
        out[str(n)] = {
            "initial": initial,
            "step": step,
            "current": current,
            "lose": max(0, int(old.get("lose") or 0)),
        }
    d["perNumber"] = out
    d["advanced"] = bool(d.get("advanced"))
    return d


def numbers_of(d):
    ns = d.get("numbers")
    if not isinstance(ns, (list, tuple)) or not ns:
        return [int(d.get("number") or 13)]
    return [int(x) for x in ns]


# ---------------------------------------------------------------------------
# 赔率 / 文案
# ---------------------------------------------------------------------------
def odds_of(number):
    """和值赔率：取引擎页盘口表 sumnum。取不到返回 0（结算不计盈亏）。"""
    try:
        import odds_model
        return float(odds_model.get("sumnum", str(int(number))) or 0)
    except Exception:
        return 0.0


def _amt(v):
    v = float(v or 0)
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


def bet_text(d):
    """注单文案片段（多数字空格分隔）：13/1000 14/1000

    注意：不带「和值」二字前缀 —— 投注机器人不认该前缀，会判为无效注单。
    【mk101】分隔符跟随「投注配置 → 下注格式」（slash/plain/ya）。
    """
    amt = _amt(d.get("amount"))
    nums = numbers_of(d)
    if d.get("advanced"):
        _normalize_advanced(d)
        return " ".join("%d/%s" % (n, _amt(d["perNumber"].get(str(n), {}).get("current")))
                        for n in nums
                        if _money(d["perNumber"].get(str(n), {}).get("current")) > 0)
    if betfmt is not None:
        return betfmt.join_numbers(nums, amt, fmt_amt=_amt)
    return " ".join("%d/%s" % (n, amt) for n in nums)


# ---------------------------------------------------------------------------
# 遗漏统计（某个和值距今多少期没开）
# ---------------------------------------------------------------------------
_OM_CACHE = {"key": None, "ts": 0.0, "data": None}
_OM_TTL = 20.0
_OM_AI_TTL = 60.0          # pc28.ai 真实遗漏：1 分钟缓存（别把人家打爆）
_OM_AI = {"ts": 0.0, "data": None}


def warm_omission():
    """【mk456】预热远端遗漏表（启动时后台调用一次）。

    为什么需要：
      fetch_missed() 是一次真实 HTTPS 请求，实测 3 秒。而 /api/bet 的 view()
      会经过 _romance_omission -> omission() -> fetch_missed()，
      于是「重启后第一次打开投注配置页」要等 3s（叠加杀值后 4~6s），
      前端 12s 超时边缘，手机弱网下直接超时报错。
      启动时后台预热一次，用户第一次打开就能命中缓存。
    """
    try:
        _omission_remote()
        return True
    except Exception:
        return False


def _omission_remote():
    """取 pc28.ai 的真实遗漏表（该站自己统计的全量历史）。

    本地样本只有几百期，0/1/27 这类千期一开的极值和值在样本内根本不会出现，
    算不出真实遗漏（只能给下界）。pc28.ai 有站点级统计，直接用它。
    """
    now = time.time()
    if _OM_AI["data"] is not None and (now - _OM_AI["ts"]) < _OM_AI_TTL:
        return _OM_AI["data"]
    got = None
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import pc28_source as S
        got = S.fetch_missed(timeout=10)
    except Exception as e:
        print("[chase] 远端遗漏获取失败:", repr(e), flush=True)
        got = None
    if got and isinstance(got.get("values"), dict) and len(got["values"]) >= 28:
        _OM_AI.update({"ts": now, "data": got})
        return got
    return None


def omission(force=False):
    """返回 0-27 每个和值的当前遗漏期数（距今多少期未开）。

    数据优先级：
      1) pc28.ai 真实遗漏表（站点全量统计，精确值）
      2) 本地数据集回放（仅几百期样本，极值和值只能给 >=N 下界）
    """
    # 优先用真实遗漏
    got = _omission_remote()
    if got:
        rows = []
        try:
            import n28_engine as E
            rows = E.load_dataset()
        except Exception:
            rows = []
        return {
            "values": {int(k): int(v) for k, v in got["values"].items()},
            "never": [],
            "total": (len(rows) if rows else None),
            "basedOn": (str(rows[-1].get("issue")) if rows else None),
            "source": "pc28.ai",
            "exact": True,
            "maxMiss": max(int(v) for v in got["values"].values()),
        }
    now = time.time()
    if not force and _OM_CACHE["data"] is not None and (now - _OM_CACHE["ts"]) < _OM_TTL:
        return _OM_CACHE["data"]
    rows = []
    try:
        import n28_engine as E
        rows = E.load_dataset()
    except Exception:
        try:
            p = os.path.join(os.path.dirname(HERE), "pc28_dataset.json")
            with open(p, encoding="utf-8") as f:
                rows = (json.load(f) or {}).get("rows") or []
        except Exception:
            rows = []
    n = len(rows)
    last = {}
    for i, r in enumerate(rows):
        try:
            last[int(r.get("s"))] = i
        except Exception:
            continue

    # 「从未出现」不能拿样本总期数冒充遗漏值：
    #   0/1/27 这类极值和值每期概率只有 0.1%~0.3%，平均千期才开一次；
    #   样本只有几百期时它们本来就大概率不会出现。
    #   因此单独标记 never，前端显示成 ">=N 期"，而不是一个精确值。
    miss = {}
    never = []
    for k in range(SUM_MIN, SUM_MAX + 1):
        if k in last:
            miss[k] = n - 1 - last[k]
        else:
            miss[k] = None      # 样本内未出现：未知下界，不是精确遗漏
            never.append(k)

    # 理论频率（千分比）与平均间隔，给前端做判读参考
    from collections import Counter as _C
    _th = _C()
    for _a in range(10):
        for _b in range(10):
            for _c in range(10):
                _th[_a + _b + _c] += 1
    theory = {k: round(_th.get(k, 0) / 10.0, 2) for k in range(SUM_MIN, SUM_MAX + 1)}
    avgGap = {k: (round(1000.0 / _th[k], 0) if _th.get(k) else None)
              for k in range(SUM_MIN, SUM_MAX + 1)}

    data = {
        "values": miss,
        "never": never,
        "total": n,
        "basedOn": (str(rows[-1].get("issue")) if rows else None),
        "source": "local",
        "exact": False,
        "theory": theory,
        "avgGap": avgGap,
        "maxMiss": max([v for v in miss.values() if v is not None] or [0]),
    }
    _OM_CACHE.update({"key": data.get("basedOn"), "ts": now, "data": data})
    return data


# ---------------------------------------------------------------------------
# 引擎接口（签名保持不变）
# ---------------------------------------------------------------------------
def build(d=None):
    """返回 (text, amount, meta) 或 None（未开启/达停投条件）。

    text   : 多数字注单文案，如 "13/1000 14/1000"（无「和值」前缀，机器人认）
    amount : 本期总投入 = 单注额 × 数字个数
    meta   : {items:[{number,amount,odds}], amount, round, numbers}
    """
    d = d or load()
    if not d.get("enabled"):
        return None
    st = d["state"]
    amt = float(d.get("amount") or 0)
    # 【mk225】高级追号模式下金额来自 perNumber[n].current，
    #   与 d["amount"] 无关。原实现先判 amt<=0 就 return None，
    #   导致「只配高级追号、没填每期单注金额」时永远不发单
    #   （用户反馈：开启高级追号配置好后没有反应）。
    _adv = bool(d.get("advanced"))
    # 【mk233】免费版强制关闭高级追号（防止历史配置残留）
    if _adv:
        try:
            import api as _api2
            import user_ctx as _uc2
            _u2 = _uc2.get_current()
            if _u2 and _api2._plan_of(_u2) == "free":
                _adv = False
        except Exception:
            pass
    if not _adv and amt <= 0:
        return None
    mr = int(d.get("maxRounds") or 0)
    if mr and int(st.get("rounds") or 0) >= mr:
        return None
    ns = numbers_of(d)
    if not ns:
        return None
    _normalize_advanced(d)
    if d.get("martingale"):
        # 【mk420/422】步涨：每个和值按自己的连挂期数 + 自己的 every/step 算
        _mg = st.get("mgLose") if isinstance(st.get("mgLose"), dict) else {}
        items = []
        for n in ns:
            _lose = int(_mg.get(str(n)) or 0)
            _a = _mg_stake(d, amt, _lose, num=n)
            _ev_n = _mg_cfg_of(d, n)[0]
            if _a > 0:
                items.append({
                    "number": n, "amount": _a,
                    "odds": round(odds_of(n), 2),
                    "lose": _lose,
                    "level": int(_lose // max(1, _ev_n)),
                })
        if not items:
            return None
        total = round(sum(x["amount"] for x in items), 2)
    elif d.get("advanced"):
        items = [{"number": n,
                  "amount": _money(d["perNumber"].get(str(n), {}).get("current")),
                  "odds": round(odds_of(n), 2)} for n in ns]
        # A zero current value is invalid; never create a zero-value bet.
        items = [x for x in items if x["amount"] > 0]
        if not items:
            return None
        total = round(sum(x["amount"] for x in items), 2)
    else:
        items = [{"number": n, "amount": round(amt, 2), "odds": round(odds_of(n), 2)}
                 for n in ns]
        total = round(amt * len(ns), 2)
    # 【mk225】高级追号各和值金额可能不同，perAmount 取第一注实际金额，
    #   避免前端/日志显示 d["amount"]（可能是 0）。
    _per = round(float(items[0]["amount"]), 2) if items else round(amt, 2)
    meta = {
        "numbers": ns,
        "items": items,
        "amount": total,
        "perAmount": _per,
        "advanced": _adv,
        "round": int(st.get("rounds") or 0) + 1,
    }
    return bet_text(d), total, meta


def mark_sent(issue, meta, d=None):
    """记录本期已投（多数字逐项记录），供下一期结算。"""
    d = d or load()
    st = d["state"]
    items = meta.get("items") or []
    st["lastBet"] = {
        "issue": str(issue),
        "ts": int(time.time()),
        "items": [{"number": int(x["number"]),
                   "amount": float(x["amount"]),
                   "odds": float(x.get("odds") or 0)} for x in items],
        "numbers": [int(x["number"]) for x in items],
        "amount": float(meta.get("amount") or 0),
        "round": int(meta.get("round") or 0),
    }
    st["status"] = "running"
    if not st.get("startedAt"):
        st["startedAt"] = int(time.time())
    st["rounds"] = int(st.get("rounds") or 0) + 1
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


def _sum_of(draw):
    try:
        return int(draw.get("sum"))
    except Exception:
        try:
            return int(draw.get("num1")) + int(draw.get("num2")) + int(draw.get("num3"))
        except Exception:
            return None


def settle(hist_map, log=None):
    """结算 lastBet（多数字：命中任一所选和值即算命中）。返回 dict 或 None。"""
    d = load()
    lb = d["state"].get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    _nums0 = list(lb.get("numbers") or [x.get("number") for x in (lb.get("items") or [])])
    _amtTotal0 = float(lb.get("amount") or 0)
    _per0 = round(_amtTotal0 / len(_nums0), 2) if _nums0 else 0
    # 注单文案：格式跟随「投注配置 → 下注格式」
    # 【mk101】分隔符不再硬编码（原 0/500，现可为 0押500 / 0500）
    if betfmt is not None:
        _betText0 = betfmt.join_numbers(_nums0, _per0, fmt_amt=_amt)
    else:
        _betText0 = " ".join("%s/%s" % (x, _amt(_per0)) for x in _nums0) if _nums0 else ""
    draw = hist_map.get(issue)
    if not draw:
        return None            # 该期还没开奖，留着下次再结
    # 【mk73】占位/未开奖数据跳过（防提前判输赢）
    if not _draw_valid(draw):
        return None
    s = _sum_of(draw)
    d["state"]["lastBet"] = None
    st = d["state"]
    if s is None:
        save(d)
        return None

    # 兼容旧结构（单 number）
    items = lb.get("items")
    if not isinstance(items, list) or not items:
        items = [{"number": lb.get("number"), "amount": lb.get("amount"),
                  "odds": lb.get("odds")}]

    profit = 0.0
    hit = []
    notes = []
    _stake = 0.0
    _payout = 0.0
    for it in items:
        try:
            num = int(it.get("number"))
        except Exception:
            continue
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        _stake += amt
        if num == s:
            hit.append(num)
            if od > 0:
                # 【mk73 修正】赔率含本金 → 净赚 = 注额 × (赔率 − 1)
                _payout += amt * od
                profit += amt * (od - 1.0)
            else:
                notes.append("和值%d 赔率未定义" % num)
        else:
            profit += -amt
    profit = round(profit, 2)
    # 【mk217】倍投只看真实开奖是否命中（不再用净盈亏）
    win = bool(hit)
# 高级追号按每个数字独立结算（旧逻辑，仅老配置用）
    _normalize_advanced(d)
    if d.get("advanced"):
        for it in items:
            try:
                _nkey = str(int(it.get("number")))
            except Exception:
                continue
            _cfg = d["perNumber"].setdefault(_nkey, {
                "initial": float(it.get("amount") or 0), "step": 0,
                "current": float(it.get("amount") or 0), "lose": 0
            })
            if int(it.get("number")) == s:
                _cfg["current"] = _cfg.get("initial", 0)
                _cfg["lose"] = 0
            else:
                _cfg["current"] = round(_cfg.get("current", 0) + _cfg.get("step", 0), 2)
                _cfg["lose"] = int(_cfg.get("lose") or 0) + 1

    # 【mk420】倍投：每个和值各自累计「连挂期数」，每 every 期升一档。
    #   state.mgLose = {"13": 5, "14": 0}  本轮每个号已连挂几期
    #   命中 → 该号清零；未中 → +1
    #   下一期注额由 _mg_stake(base, mgLose[n]) 现算，不再存 current，
    #   这样改 every / factor 立即生效，也不会出现「存了旧金额改配置不生效」。
    if d.get("martingale"):
        mg = st.get("mgLose")
        if not isinstance(mg, dict):
            mg = {}
        for it in items:
            try:
                _nk = str(int(it.get("number")))
            except Exception:
                continue
            if int(it.get("number")) == s:
                mg[_nk] = 0
            else:
                mg[_nk] = int(mg.get(_nk) or 0) + 1
        st["mgLose"] = mg


    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        st["lose"] = 0
        st["hitAt"] = int(time.time())
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
    st["lastResult"] = {"issue": issue, "sum": s, "win": win, "hit": hit,
                        "profit": profit, "ts": int(time.time()),
                        "betText": _betText0, "amount": _amtTotal0}

    stopped_reason = None
    hit_txt = "/".join(str(x) for x in hit)
    if win and d.get("stopMode") == "stop_on_win":
        d["enabled"] = False
        st["status"] = "hit_stopped"
        stopped_reason = "已命中和值%s，按「追到直停」停止" % hit_txt
    elif d.get("stopMode") == "always" and win:
        # 一直追：命中后开新一轮
        st["rounds"] = 0
        st["totalBet"] = 0.0
        st["profit"] = 0.0
        st["lose"] = 0
        st["startedAt"] = None
    else:
        mr = int(d.get("maxRounds") or 0)
        if mr and int(st.get("rounds") or 0) >= mr:
            d["enabled"] = False
            st["status"] = "round_limit"
            stopped_reason = "已追满 %d 期未命中，自动停止" % mr
    save(d)

    if log:
        try:
            log("自动追号 第%s期 开%s → 追%s %s，盈亏 %+.2f（本轮累计 %+.2f，已投 %s 期）" % (
                issue, s, "/".join(str(x.get("number")) for x in items),
                "命中 %s" % hit_txt if win else "未中", profit,
                st.get("profit") or 0, st.get("rounds") or 0),
                "success" if win else "warn")
            if stopped_reason:
                log("自动追号停止：%s" % stopped_reason, "warn")
        except Exception:
            pass
    return {"issue": issue, "sum": s, "number": (hit[0] if hit else None),
            "numbers": [int(x.get("number")) for x in items if x.get("number") is not None],
            "hit": hit, "win": win, "profit": profit,
            "betText": _betText0,
            "stake": round(_stake, 2), "payout": round(_payout, 2),
            "amount": float(lb.get("amount") or 0), "odds": 0.0,
            "stopped": bool(stopped_reason), "reason": stopped_reason,
            "rounds": int(st.get("rounds") or 0), "note": "；".join(notes)}


def reset_round(d=None):
    """开新一轮（清零本轮统计，保留历史）。"""
    d = d or load()
    st = d["state"]
    for k in ("rounds", "lose", "totalBet", "profit"):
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
def view(d=None, with_omission=True):
    d = d or load()
    st = d["state"]
    ns = numbers_of(d)
    amt = float(d.get("amount") or 0)
    mr = int(d.get("maxRounds") or 0)
    rounds = int(st.get("rounds") or 0)

    items = []
    for n in ns:
        od = odds_of(n)
        items.append({"number": n, "odds": round(od, 2),
                      "net_on_hit": round(amt * (od - 1.0), 2) if od > 0 else None})
    total = round(amt * len(ns), 2)
    note = ""
    if amt > 0 and len(ns) > 1:
        note = "每期对 %d 个和值各投 %s，共 %s" % (len(ns), _amt(amt), _amt(total))

    exp = None
    if amt > 0 and items:
        exp = {
            "count": len(ns),
            "perAmount": round(amt, 2),
            "total": total,
            "items": items,
            "note": note,
        }

    out = {
        "enabled": bool(d.get("enabled")),
        "numbers": ns,
        "number": ns[0] if ns else None,      # 兼容旧前端
        "count": len(ns),
        "amount": amt,
        "amountTotal": total,
        "advanced": bool(d.get("advanced")),
        "perNumber": d.get("perNumber") or {},
        # 【mk420】倍投配置下发
        "martingale": bool(d.get("martingale")),
        "mgEvery": int(d.get("mgEvery") or 40),
        "mgStep": float(d.get("mgStep") if d.get("mgStep") is not None else 10),
        "mgMaxLevel": int(d.get("mgMaxLevel") if d.get("mgMaxLevel") is not None else 10),
        "mgMaxStake": float(d.get("mgMaxStake") or 0),
        # 【mk422】每个和值的步涨覆盖（前端渲染逐号和值输入用）
        "mgPer": d.get("mgPer") or {},
        "mgLose": (st.get("mgLose") if isinstance(st.get("mgLose"), dict) else {}),
        # 每个和值当前档位与下一期注额（前端展示用）
        "mgNow": ([{"number": n,
                    "lose": int((st.get("mgLose") or {}).get(str(n)) or 0),
                    "level": int(int((st.get("mgLose") or {}).get(str(n)) or 0)
                                 // max(1, _mg_cfg_of(d, n)[0])),
                    "every": _mg_cfg_of(d, n)[0],
                    "step": _mg_cfg_of(d, n)[1],
                    "amount": _mg_stake(d, amt, int((st.get("mgLose") or {}).get(str(n)) or 0), num=n)}
                   for n in ns] if d.get("martingale") else []),
        "stopMode": d.get("stopMode"),
        "maxRounds": mr,
        "odds": round(odds_of(ns[0]), 2) if ns else 0.0,
        "range": [SUM_MIN, SUM_MAX],
        "maxPick": MAX_PICK,
        # 【mk227】advanced 模式下 amount 为 0（金额在 perNumber），
        #   原判断 amt > 0 会让「本期注单」预览显示空白，误以为没生效。
        "betText": bet_text(d) if (amt > 0 or d.get("advanced")) else "",
        "state": {
            "status": st.get("status") or "idle",
            "rounds": rounds,
            "lose": int(st.get("lose") or 0),
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "hits": int(st.get("hits") or 0),
            "remaining": (max(0, mr - rounds)) if mr else None,
            "lastResult": st.get("lastResult"),
            "pendingIssue": ((st.get("lastBet") or {}).get("issue")
                             if isinstance(st.get("lastBet"), dict) else None),
            "startedAt": st.get("startedAt"),
            "hitAt": st.get("hitAt"),
        },
        "expect": exp,
    }
    if with_omission:
        try:
            out["omission"] = omission()
        except Exception:
            out["omission"] = None
    return out


def _parse_numbers(raw):
    """把前端传来的 numbers（列表或逗号/空格分隔字符串）解析成合法列表。"""
    if isinstance(raw, str):
        parts = [p for p in raw.replace("，", ",").replace("、", ",")
                 .replace(" ", ",").split(",") if p.strip()]
        out = []
        for p in parts:
            try:
                out.append(int(float(p)))
            except Exception:
                return None, "追号数字含非法值：%s" % p
        return out, None
    if isinstance(raw, (list, tuple)):
        out = []
        for p in raw:
            try:
                out.append(int(float(p)))
            except Exception:
                return None, "追号数字含非法值：%r" % (p,)
        return out, None
    return None, "numbers 需要是数组"


def apply_body(body, log=None):
    """POST /api/chase 的处理。返回 (ok, msg, data)。"""
    d = load()
    changed = []
    # 【mk420】倍投开关 + 参数
    if "martingale" in body:
        d["martingale"] = bool(body.get("martingale"))
        # 开关倍投时清掉档位计数，避免沿用上次的连挂数
        if isinstance(d.get("state"), dict):
            d["state"]["mgLose"] = {}
        _clamp(d)
        changed.append("步涨→%s" % ("开启" if d["martingale"] else "关闭"))
    for _k, _label in (("mgEvery", "多少期涨一次"),
                       ("mgStep", "每次涨多少"),
                       ("mgMaxLevel", "最多几档"),
                       ("mgMaxStake", "单注上限")):
        if _k in body:
            d[_k] = body.get(_k)
            changed.append("%s→%s" % (_label, body.get(_k)))
    if any(x in body for x in ("mgEvery", "mgStep", "mgMaxLevel", "mgMaxStake")):
        _clamp(d)
    # 【mk422】单个和值的步涨覆盖：{"number": 13, "every": 20, "step": 50}
    #   也支持一次传整个 mgPer 对象
    if isinstance(body.get("mgPer"), dict):
        d["mgPer"] = body["mgPer"]
        _clamp(d)
        changed.append("逐号步涨→%d 个已配置" % len(d.get("mgPer") or {}))
    elif isinstance(body.get("mgOne"), dict):
        _o = body["mgOne"]
        try:
            _on = int(_o.get("number"))
        except Exception:
            return False, "和值无效", None
        if _on < SUM_MIN or _on > SUM_MAX:
            return False, "和值超出 %d~%d" % (SUM_MIN, SUM_MAX), None
        _cur = dict(d.get("mgPer") or {})
        _it = dict(_cur.get(str(_on)) or {})
        for _f in ("every", "step", "maxLevel", "maxStake"):
            if _f in _o:
                if _o[_f] in (None, ""):
                    _it.pop(_f, None)
                else:
                    _it[_f] = _o[_f]
        if _it:
            _cur[str(_on)] = _it
        else:
            _cur.pop(str(_on), None)
        d["mgPer"] = _cur
        _clamp(d)
        changed.append("和值 %d 的步涨已更新" % _on)
    if "advanced" in body:
        # 【mk233】免费版不允许开启高级追号
        if body.get("advanced"):
            try:
                import api as _api1
                import user_ctx as _uc1
                _u1 = _uc1.get_current()
                if _u1 and _api1._plan_of(_u1) == "free":
                    return False, "免费版不支持高级追号，升级 VIP 后可用", None
            except Exception:
                pass
        d["advanced"] = bool(body.get("advanced"))
        _normalize_advanced(d)
        changed.append("高级追号→%s" % ("开启" if d["advanced"] else "关闭"))

    if "perNumber" in body:
        if not isinstance(body.get("perNumber"), dict):
            return False, "perNumber 需要是对象", None
        _normalize_advanced(d)
        for raw_n, raw_cfg in body["perNumber"].items():
            try:
                n = int(raw_n)
            except Exception:
                return False, "高级追号和值无效", None
            if n < SUM_MIN or n > SUM_MAX or not isinstance(raw_cfg, dict):
                return False, "高级追号配置无效", None
            if n not in numbers_of(d):
                continue
            try:
                initial = _money(raw_cfg.get("initial"))
                step = _money(raw_cfg.get("step"))
            except Exception:
                return False, "高级追号金额无效", None
            if initial <= 0:
                return False, "每个和值的初始金额必须大于 0", None
            d["perNumber"][str(n)]["initial"] = initial
            d["perNumber"][str(n)]["step"] = step
            if d["perNumber"][str(n)].get("current", 0) <= 0:
                d["perNumber"][str(n)]["current"] = initial
        changed.append("高级追号金额配置已更新")

    if "numbers" in body or "number" in body:
        _normalize_advanced(d)

    # 多数字（numbers 优先，兼容单数字 number）
    if "numbers" in body:
        lst, err = _parse_numbers(body.get("numbers"))
        if err:
            return False, err, None
        if not lst:
            return False, "请至少选择一个和值", None
        for n in lst:
            if n < SUM_MIN or n > SUM_MAX:
                return False, "追号数字需在 %d-%d 之间" % (SUM_MIN, SUM_MAX), None
        if len(set(lst)) > MAX_PICK:
            return False, "最多同时追 %d 个和值" % MAX_PICK, None
        uniq = sorted(set(lst))
        if uniq != numbers_of(d):
            d["numbers"] = uniq
            changed.append("追号数字→%s" % "/".join(str(x) for x in uniq))
    elif "number" in body:
        try:
            n = int(body.get("number"))
        except Exception:
            return False, "追号数字无效", None
        if n < SUM_MIN or n > SUM_MAX:
            return False, "追号数字需在 %d-%d 之间" % (SUM_MIN, SUM_MAX), None
        uniq = numbers_of(d)
        if n in uniq and "toggle" in body:
            if len(uniq) <= 1:
                return False, "至少要保留一个和值", None
            uniq = [x for x in uniq if x != n]
        elif n not in uniq:
            if len(uniq) >= MAX_PICK:
                return False, "最多同时追 %d 个和值" % MAX_PICK, None
            uniq = sorted(uniq + [n])
        d["numbers"] = uniq
        changed.append("追号数字→%s" % "/".join(str(x) for x in uniq))

    # numbers 已经在上面完成兼容解析；此处重新应用一次 perNumber，
    # 保证同一次请求同时提交 numbers + perNumber 时不会因旧数字列表而丢配置。
    if isinstance(body.get("perNumber"), dict):
        _normalize_advanced(d)
        for raw_n, raw_cfg in body["perNumber"].items():
            try:
                n = int(raw_n)
            except Exception:
                continue
            if n not in numbers_of(d) or not isinstance(raw_cfg, dict):
                continue
            cfg = d["perNumber"].setdefault(str(n), {})
            initial = _money(raw_cfg.get("initial"))
            step = _money(raw_cfg.get("step"))
            if initial <= 0:
                return False, "每个和值的初始金额必须大于 0", None
            cfg["initial"] = initial
            cfg["step"] = step
            cfg["current"] = _money(raw_cfg["current"]) if "current" in raw_cfg else initial
            cfg["lose"] = max(0, int(raw_cfg.get("lose") or 0))

    if "amount" in body:
        try:
            a = round(float(body.get("amount")), 2)
        except Exception:
            return False, "下注金额无效", None
        if a < 0:
            return False, "下注金额不能为负", None
        d["amount"] = a
        changed.append("每期单注金额→%s" % _amt(a))

    if "stopMode" in body:
        m = str(body.get("stopMode") or "")
        if m not in STOP_MODES:
            return False, "停投方式只能是 stop_on_win / always", None
        d["stopMode"] = m
        changed.append("停投方式→%s" % ("追到直停" if m == "stop_on_win" else "一直追"))

    if "maxRounds" in body:
        try:
            mr = int(body.get("maxRounds") or 0)
        except Exception:
            mr = 0
        d["maxRounds"] = max(0, mr)
        changed.append("最多追期→%s" % ("不限" if not mr else mr))

    if "reset" in body and body.get("reset"):
        reset_round(d)
        changed.append("已开新一轮")

    if "enabled" in body:
        want = bool(body["enabled"])
        if want:
            if not numbers_of(d):
                return False, "请先选择要追的和值", None
            if float(d.get("amount") or 0) <= 0 and not d.get("advanced"):
                return False, "请先填写每期下注金额（大于 0）", None
            if d.get("advanced"):
                _normalize_advanced(d)
                if not any(_money(x.get("current")) > 0 for x in d.get("perNumber", {}).values()):
                    return False, "请先填写高级追号的初始金额", None
            mr = int(d.get("maxRounds") or 0)
            if mr and int(d["state"].get("rounds") or 0) >= mr:
                reset_round(d)
            d["state"]["status"] = "running"
            if not d["state"].get("startedAt"):
                d["state"]["startedAt"] = int(time.time())
        else:
            if d["state"].get("status") == "running":
                d["state"]["status"] = "manual_stopped"
            d["state"]["lastBet"] = None
        d["enabled"] = want
        changed.append("开关→%s" % ("已开启" if want else "已关闭"))
        if want:
            # 防呆：满盘（追满 28 个和值）+「追到直停」= 每期必命中、开一期就停。
            # 这不是故障，但用户看不到任何解释会误以为「引擎自己乱关」，故明确提示。
            _ns_now = numbers_of(d)
            if len(_ns_now) >= MAX_PICK and d.get("stopMode") == "stop_on_win":
                _tip = ("注意：已选中全部 %d 个和值且停投方式为「追到直停」——"
                        "每期必然命中和值，因此开一期就会自动停止。"
                        "若要长期追号，请把停投方式改成「一直追」，或减少追号数量。"
                        % MAX_PICK)
                changed.append(_tip)
                if log:
                    log("自动追号配置提醒：%s" % _tip, "warn")
        if log:
            ns = numbers_of(d)
            log("自动追号%s（追和值%s，单注%s/期 × %d = %s，%s）" % (
                "开启" if want else "关闭",
                "/".join(str(x) for x in ns), _amt(d["amount"]), len(ns),
                _amt(float(d["amount"] or 0) * len(ns)),
                "追到直停" if d["stopMode"] == "stop_on_win" else "一直追"),
                "success" if want else "warn")

    _clamp(d)
    if changed:
        save(d)
    return True, "；".join(changed) if changed else "无改动", view(d)


def status_text(v):
    """给日志/前端用的中文状态。"""
    return {
        "idle": "未开始", "running": "追号中", "hit_stopped": "已命中停止",
        "round_limit": "达期数上限停止", "manual_stopped": "已手动停止",
    }.get(v, v)