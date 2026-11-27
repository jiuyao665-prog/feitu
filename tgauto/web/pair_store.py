# -*- coding: utf-8 -*-
"""
特殊杀组 · 独立模块（与杀组算法完全分开，独立配置/独立接口/独立卡片）

规则：一注「组合」+ 一注「单双」同时下，覆盖 3 个组合，等价杀掉剩下那 1 个。

    杀 小单  →  下 大单 + 双      覆盖 大单/大双/小双
    杀 小双  →  下 大双 + 单      覆盖 大单/大双/小单
    杀 大双  →  下 小双 + 单      覆盖 大单/小单/小双
    杀 大单  →  下 小单 + 双      覆盖 大双/小单/小双

    通用：杀 XY → 下「X'Y」+「Y'」（X' = X 的反面大小，Y' = Y 的反面单双）
杀组来源：固定对接「算法大厅」（group_combo 位置），本卡不提供手选。

配置：pair_config.json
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
    """当前用户的特殊杀组配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("pair_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "pair_config.json")
BIG_AT = 14
MAX_LEVEL = 20

LABEL = "特殊杀组"
RATIO_SUGGEST = 0.5              # 建议：组合注金额 = 单双注金额的 50%
KIND_OE = "oe"                   # 单双注
KIND_COMBO = "combo"             # 组合注
COMBOS = ["大单", "大双", "小单", "小双"]
ALGOS = [("cold", "冷组回杀"), ("hot", "热组追杀"), ("flip", "反转追杀"),
         ("streak", "连开追杀"), ("random", "随机杀组")]


def _algo_list():
    """【mk87/mk122】算法下拉数据源，分两个区块：
      group="auto"   → 算法大厅实时自动选（20/50/100 期胜率 + 连胜）
      group="custom" → 用户手动指定具体算法
    失败时回退内置。
    """
    try:
        import random_kill as _RK
        out = [{"key": m["key"], "label": m["label"], "group": "auto"}
               for m in _RK.auto_modes()]
        # 【mk266】「自定义算法」只列算法大厅里收藏过的算法
        _fav = _fav_algo_keys()
        out += [{"key": a[0], "label": a[1], "group": "custom"}
                for a in _RK.GROUP_ALGOS if a[0] in _fav]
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

def _ui_modes():
    """【mk123】模式目录（自定义模式带算法列表）。"""
    try:
        import random_kill as _RK
        modes = _RK.auto_ui_modes()
        # 【mk266】只列收藏过的算法
        _fav_ui = _fav_algo_keys()
        algos = [{"key": a[0], "label": a[1]}
                 for a in _RK.GROUP_ALGOS if a[0] in _fav_ui]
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
_OPP = {"大": "小", "小": "大", "单": "双", "双": "单"}


# ---------------------------------------------------------------------------
# 核心映射
# ---------------------------------------------------------------------------
def kill_variant(x, y):
    """杀 XY → 下「X'Y」+「Y'」（返回值：[组合注, 单双注]）

    杀 小单 → ["大单", "双"]      杀 小双 → ["大双", "单"]
    杀 大双 → ["小双", "单"]      杀 大单 → ["小单", "双"]
    """
    if x not in _OPP or y not in _OPP:
        return None
    return [_OPP[x] + y, _OPP[y]]


def bets_of_kill(combo):
    """被杀组合 → 该同下的两注；非法返回 None"""
    if not combo or len(combo) != 2:
        return None
    if combo not in COMBOS:
        return None
    return kill_variant(combo[0], combo[1])


def kill_of_bets(combo_bet, oe_bet):
    """反向：由「组合注 + 单双注」推回被杀组合"""
    if not combo_bet or len(combo_bet) != 2 or oe_bet not in _OPP:
        return None
    x, y = combo_bet[0], combo_bet[1]
    if x not in _OPP or y not in _OPP:
        return None
    if y != _OPP[oe_bet]:
        return None
    return _OPP[x] + y


def covers(combo_bet, oe_bet):
    """两注覆盖的组合列表"""
    k = kill_of_bets(combo_bet, oe_bet)
    if not k:
        return []
    return [c for c in COMBOS if c != k]


def norm_pick(picks):
    """归一：只留一个合法被杀组合"""
    for p in (picks or []):
        if p in COMBOS:
            return [p]
    return []


def odds_of(kind, content):
    try:
        import odds_model
        return float(odds_model.get(kind, content) or 0)
    except Exception:
        return 0.0


def groups_of_sum(s):
    s = int(s)
    d = "大" if s >= BIG_AT else "小"
    o = "单" if (s % 2) else "双"
    return d, o, d + o


def algo_kill_detail(algo=None, info=None):
    """【mk122】对 algo_kill 的增强版：额外回填「实际选中的算法 + 指标」到 info。
    返回被杀组合（如 "大双"）或 None。
    """
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import random_kill as RK
        mode = str(algo or "")
        picked = mode
        # 自动模式（rate20/50/100、hitmax）或空值 → 实时择优
        _spec, _key = RK.auto_spec(mode)
        if _spec is None and not mode:
            _spec, _key = RK.auto_spec("rate100")
        if _spec is not None:
            _a, _v = RK.best_algo("group_combo",
                                  lookback=int(_spec.get("lookback") or 100),
                                  metric=str(_spec.get("metric") or "rate"))
            if _a:
                picked = _a
        cards = RK.build_groups(algo=picked or None)
        for c in cards:
            if c.get("position") == "group_combo":
                if info is not None:
                    info["algo"] = c.get("algo") or picked
                    info["algoName"] = c.get("algoName") or picked
                    info["awardRate"] = c.get("awardRate")
                    info["awardRate20"] = c.get("awardRate20")
                    info["curLg"] = c.get("curLg")
                    info["histMaxLg"] = c.get("histMaxLg")
                return c.get("prediction")
        # 未匹配到 → 回退：跟随大厅默认排序
        if not picked:
            cards = sorted(cards, key=lambda c: (c.get("algo") or "",
                                                 c.get("series") or "",
                                                 c.get("position") or ""))
            for c in cards:
                if c.get("position") == "group_combo":
                    return c.get("prediction")
    except Exception as e:
        print("[pair] algo_kill_detail failed:", repr(e), flush=True)
    return None

def algo_kill(algo=None):
    """算法大厅当前杀掉的组合（group_combo 位置）。
    algo = 自动模式（rate20/rate50/rate100/hitmax）或具体算法 key；
    空 = 等价 rate100（跟随算法大厅「近 100 期胜率最高」）。
    【mk89】原为按 algo 名排序取第一张（等价冷组回杀），已改为按胜率选优。
    【mk122】各口径真正生效（旧实现无论选哪档都走默认 100 期）。
    """
    return algo_kill_detail(algo)


def _auto_pick_for_view(algo):
    """【mk122】view 构建 preview 时顺带拿到实时选中信息。"""
    info = {}
    _k = algo_kill_detail(algo, info)
    return info


def _valid_algos():
    try:
        import random_kill as RK
        return [a[0] for a in RK.GROUP_ALGOS]
    except Exception:
        return [a[0] for a in ALGOS]
def is_valid_algo(key):
    """【mk122】合法算法 = 具体算法 key 或自动模式 key（含旧别名）。"""
    _m = str(key or "")
    if not _m:
        return True                       # 空 = 跟随算法大厅默认（兼容旧配置）
    if _m in ("auto", "rate", "best"):
        return True
    if _m in _valid_algos():
        return True
    try:
        import random_kill as RK
        return bool(RK.is_auto(_m))
    except Exception:
        return _m in ("rate20", "rate50", "rate100", "hitmax")

def _algo_name(key):
    """算法 key → 中文名；空 key = 跟随算法大厅默认"""
    if not key:
        return "算法大厅默认"
    # 【mk122】自动模式先解析（rate20/rate50/rate100/hitmax + 旧别名）
    _m = auto_meta(key)
    if _m:
        return _m["label"]
    try:
        import random_kill as RK
        for a in RK.GROUP_ALGOS:
            if a[0] == key:
                return a[1]
    except Exception:
        pass
    for k, lb in ALGOS:
        if k == key:
            return lb
    return str(key)


# ---------------------------------------------------------------------------
# 结构 / 读写
# ---------------------------------------------------------------------------
def _blank_chase():
    return {"enabled": False, "factor": 2.0, "maxLevel": 5, "maxStake": 0.0, "resetOnHit": True}


def _blank_state():
    return {
        "status": "idle", "level": 0, "bets": 0, "lose": 0,
        "totalBet": 0.0, "profit": 0.0, "histProfit": 0.0, "hits": 0,
        "lastBet": None, "lastResult": None, "startedAt": None,
        # mk261: 未结算注单挂起队列（防被下期 mark_sent 覆盖丢失）
        "pendingSettle": [],
    }


def _blank():
    return {
        "enabled": False,
        "betOE": 100,            # 单双注金额（基础）
        "betCombo": 50,          # 组合注金额（基础）—— 建议为单双注的 50%
        "mode": "kill",          # 固定 kill：杀组一律取自算法大厅（保留字段做旧配置兼容）
        "picks": [],             # 遗留字段（不再使用，保留以免旧配置报错）
        "algo": "rate100",       # 【mk122】默认「近 100 期胜率最高」（旧值空=跟随默认，等价）
        "chase": _blank_chase(),
        "state": _blank_state(),
        # 【mk315】2.8伺机：连开 N 次杂才下注；开出回本类型本轮结束
        "r28": {"enabled": False, "trigger": 3},
    }

def load():
    d = _blank()
    store = _store()
    try:
        with open(store, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            old_per = raw.get("perBet")
            for k in ("enabled", "mode", "algo"):
                if k in raw:
                    d[k] = raw[k]
            # 新字段
            if "betOE" in raw:
                d["betOE"] = raw["betOE"]
            elif old_per is not None:
                d["betOE"] = old_per            # 旧配置：perBet 迁移为单双注
            if "betCombo" in raw:
                d["betCombo"] = raw["betCombo"]
            elif old_per is not None:
                # 旧的「两注同额」：组合注取同额，不擅自改动金额，只给建议提示
                d["betCombo"] = old_per
            if "pairRatio" in raw:
                d["pairRatio"] = raw["pairRatio"]
            if isinstance(raw.get("picks"), list):
                d["picks"] = raw["picks"]
            if isinstance(raw.get("chase"), dict):
                d["chase"] = dict(_blank_chase(), **raw["chase"])
            # 【mk315】2.8伺机
            if isinstance(raw.get("r28"), dict):
                d["r28"] = {
                    "enabled": bool(raw["r28"].get("enabled")),
                    "trigger": int(raw["r28"].get("trigger") or 3),
                }
            if isinstance(raw.get("state"), dict):
                d["state"] = dict(_blank_state(), **raw["state"])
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
        print("[pair] save failed:", repr(e), flush=True)
        return False


def _clamp(d):
    try:
        v = float(d.get("betOE"))
    except Exception:
        v = 100.0
    d["betOE"] = round(max(0.0, v), 2)
    try:
        v2 = float(d.get("betCombo"))
    except Exception:
        v2 = d["betOE"] * RATIO_SUGGEST
    d["betCombo"] = round(max(0.0, v2), 2)
    # 兼容读取：perBet 始终反映单双注金额
    d["perBet"] = d["betOE"]
    d["mode"] = "kill"                    # 固定对接算法大厅，不再支持手选
    # 【mk122】旧值归一化：空/auto/rate/best → rate100；非法 → rate100
    _m = str(d.get("algo") or "")
    if _m in ("", "auto", "rate", "best"):
        d["algo"] = "rate100"
    elif not is_valid_algo(_m):
        d["algo"] = "rate100"
    d["picks"] = norm_pick(d.get("picks") or [])
    d["enabled"] = bool(d.get("enabled"))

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
    # 【mk315】2.8伺机归一化
    _r28 = d.get("r28") if isinstance(d.get("r28"), dict) else {"enabled": False, "trigger": 3}
    try:
        _tr = int(_r28.get("trigger") or 3)
    except Exception:
        _tr = 3
    d["r28"] = {"enabled": bool(_r28.get("enabled")), "trigger": max(1, min(_tr, 50))}
    if not isinstance(d.get("state"), dict):
        d["state"] = _blank_state()
    return d


def _scale(ch):
    """倍投缩放系数 factor^level"""
    if not ch.get("enabled"):
        return 1.0
    lv = int(ch.get("_level") or 0)
    try:
        return float(ch.get("factor") or 2.0) ** lv
    except Exception:
        return 1.0


def _amount_kind(d, kind, level=None):
    """某一注种当前档位金额。

    kind: KIND_OE（单双注）/ KIND_COMBO（组合注）
    两者基础金额分开设置，倍投按同一系数放大，共用单注上限。
    """
    ch = dict(d.get("chase") or {})
    if level is None:
        level = int((d.get("state") or {}).get("level") or 0)
    ch["_level"] = int(level)
    base = float(d.get("betCombo") if kind == KIND_COMBO else d.get("betOE") or 0)
    per = base * _scale(ch)
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        per = min(per, ms)
    return round(max(0.0, per), 2)


def _amount_of(d, level=None):
    """兼容旧签名：返回单双注金额"""
    return _amount_kind(d, KIND_OE, level)


def _fmt_amt(v):
    v = float(v or 0)
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


# ---------------------------------------------------------------------------
# 出注项
# ---------------------------------------------------------------------------
def resolve(d):
    """算出本期同下的两注 + 被杀组合 + 说明。返回 (bets, killed, notes)

    bets = [{"content": "大单", "kind": "combo"}, {"content": "双", "kind": "base"}]
    """
    notes = []
    akey = d.get("algo") or ""
    k = algo_kill(akey)
    if not k:
        notes.append("%s：算法大厅杀组取不到（%s），本期跳过" % (LABEL, _algo_name(akey)))
        return [], None, notes
    pr = bets_of_kill(k)
    if not pr:
        notes.append("%s：算法返回未知组「%s」，本期跳过" % (LABEL, k))
        return [], None, notes
    bets = [{"content": pr[0], "kind": "combo"}, {"content": pr[1], "kind": "base"}]
    notes.append("%s：算法大厅（%s）杀「%s」→ 同下 %s + %s（覆盖 %s）" % (
        LABEL, _algo_name(akey), k, pr[0], pr[1], "/".join(covers(pr[0], pr[1]))))
    return bets, k, notes


def _items(d, per=None):
    """构建带金额与赔率的注单项（组合注与单双注金额各自独立）"""
    bets, killed, notes = resolve(d)
    out = []
    for b in bets:
        k = KIND_COMBO if b["kind"] == "combo" else KIND_OE
        amt = _amount_kind(d, k)
        out.append({
            "content": b["content"],
            "kind": b["kind"],
            "odds": round(odds_of(b["kind"], b["content"]), 2),
            "amount": amt,
        })
    return out, killed, notes


def _ratio_check(d):
    """建议提示：组合注金额 建议为 单双注的 50%"""
    oe = float(d.get("betOE") or 0)
    cb = float(d.get("betCombo") or 0)
    if oe <= 0:
        return {"ok": False, "ratio": None, "suggest": 0.0,
                "text": "先填单双注金额"}
    r = cb / oe
    sug = round(oe * RATIO_SUGGEST, 2)
    ok = abs(r - RATIO_SUGGEST) < 1e-6
    if ok:
        txt = "组合注 = 单双注的 50%%，符合建议（%s / %s）" % (_fmt_amt(cb), _fmt_amt(oe))
    else:
        txt = "建议组合注金额为单双注的 50%%（即 %s），当前为 %s（%.0f%%）" % (
            _fmt_amt(sug), _fmt_amt(cb), r * 100)
    return {"ok": ok, "ratio": round(r, 4), "suggest": sug, "text": txt}


# ---------------------------------------------------------------------------
# 引擎接口
# ---------------------------------------------------------------------------
def build(d=None):
    """返回 (text, amount, meta) 或 None。text 例：大单/100 双/100"""
    d = d or load()
    if not d.get("enabled"):
        return None
    items, killed, notes = _items(d)
    if len(items) < 2:
        return None
    amt = round(sum(float(it["amount"]) for it in items), 2)
    if amt <= 0:
        return None
    text = (betfmt.join_pairs(items, fmt_amt=_fmt_amt) if betfmt is not None
            else " ".join("%s/%s" % (it["content"], _fmt_amt(it["amount"])) for it in items))
    rc = _ratio_check(d)
    if not rc["ok"] and rc["ratio"] is not None:
        notes.append(rc["text"])
    meta = {
        "items": items,
        "amount": amt,
        "perAmount": items[0]["amount"],
        "amountOE": _amount_kind(d, KIND_OE),
        "amountCombo": _amount_kind(d, KIND_COMBO),
        "ratioCheck": rc,
        "killed": killed,
        "level": int((d.get("state") or {}).get("level") or 0),
        "round": int((d.get("state") or {}).get("bets") or 0) + 1,
        "notes": notes,
    }
    return text, amt, meta


def mark_sent(issue, meta, d=None):
    d = d or load()
    st = d["state"]
    # mk261 防丢单：上一注还没结算就挂起，不能直接被覆盖
    #   根因：开奖源熔断时 settle() 取不到开奖直接 return None，lastBet 悬挂；
    #   下期 mark_sent 直接覆盖 lastBet，未结算的输单永久丢失，档位不升，
    #   表现为「第二局输了第三局金额没翻倍」。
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
        "items": [{"content": x.get("content"), "kind": x.get("kind"),
                   "amount": float(x.get("amount") or 0),
                   "odds": float(x.get("odds") or 0)} for x in (meta.get("items") or [])],
        "killed": meta.get("killed"),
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
    取不到该函数时用本地等价判断兜底。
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


def _settle_core(hist_map, log=None, _d=None):
    """mk261: 结算核心（原 settle 主体），支持外部传入 d。"""
    d = _d or load()
    lb = d["state"].get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    # 【mk222】幂等闸：同一期只结算一次
    _lr0 = d["state"].get("lastResult") or {}
    if str(_lr0.get("issue") or "") == issue:
        return None
    draw = hist_map.get(issue)
    if not draw:
        return None
    # 【mk73】占位数据（未开奖）跳过，等下一轮上游刷新
    if not _draw_valid(draw):
        return None
    # 结算后仍要能回看「本期下了什么」，先把明细留一份
    _items0 = list(lb.get("items") or [])
    if betfmt is not None:
        _betText0 = betfmt.join_pairs([x for x in _items0 if x.get("content")],
                                      fmt_amt=_fmt_amt)
    else:
        _betText0 = " ".join("%s/%s" % (x.get("content"), _fmt_amt(x.get("amount")))
                             for x in _items0 if x.get("content"))
    _amtTotal0 = float(lb.get("amount") or 0)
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
    profit = 0.0
    hits = []
    notes = []
    _stake = 0.0          # 本期总投注额（本金合计）
    _payout = 0.0         # 本期命中返还合计（含本金）
    for it in (lb.get("items") or []):
        c = str(it.get("content") or "")
        kind = str(it.get("kind") or "")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        _stake += amt
        if kind == "combo" or c in COMBOS:
            hit = (combo == c)
        elif c in ("单", "双"):
            hit = (odd == c)
        elif c in ("大", "小"):
            hit = (big == c)
        else:
            hit = False
        if hit:
            hits.append(c)
            # 【mk336】命中后还要判返本：中奖但盘口规定返本 → 净 0
            _p, _state, _why = _rr_net(draw, c, amt, od)
            if _state == "refund":
                _payout += amt          # 只退本金
                profit += 0.0
                notes.append("%s 返本（%s）" % (c, _why))
            elif _state == "win":
                _payout += amt * od
                profit += _p
            else:
                notes.append("%s %s" % (c, _why or "赔率未定义"))
        else:
            profit += -amt
    profit = round(profit, 2)
    # 【mk217】倍投只看真实开奖是否命中投注项（不再用净盈亏）
    win = bool(hits)

    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    ch = d.get("chase") or {}
    # mk70 修复「中奖也翻倍」：
    #   原实现升档/归零都 gate 在 ch.enabled 上 —— 倍投关闭期间中奖不归零，
    #   level 残留（如卡在 1/2）。用户再打开倍投时，残留档位立刻生效，
    #   下期金额直接跳到 3 倍/6 倍，表现为「中了反而加注」。
    #   现在：挂 → 只有开了倍投才升档；中 → 无条件回基础档（除非用户显式
    #   设置 resetOnHit=false 并开着倍投）；倍投关闭时强制 level=0，杜绝残留。
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        st["lose"] = 0
        if (not ch.get("enabled")) or ch.get("resetOnHit", True):
            st["level"] = 0
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        if ch.get("enabled"):
            ml = int(ch.get("maxLevel") or 0)
            cur = int(st.get("level") or 0) + 1
            st["level"] = min(cur, ml) if ml > 0 else 0
        else:
            st["level"] = 0
    st["lastResult"] = {"issue": issue, "sum": s, "win": win, "hit": hits,
                        "profit": profit, "ts": int(time.time()),
                        "level": int(st.get("level") or 0),
                        "betText": _betText0, "amount": _amtTotal0,
                        "stake": round(_stake, 2), "payout": round(_payout, 2),
                        "killed": lb.get("killed")}
    save(d)

    if log:
        try:
            log("%s 第%s期 开%s（%s/%s/%s）→ 下%s 中%s，盈亏 %+.2f（档位%d）" % (
                LABEL, issue, s, big, odd, combo,
                "/".join(str(x.get("content")) for x in (lb.get("items") or [])),
                "/".join(hits) if hits else "无", profit, int(st.get("level") or 0)),
                "success" if win else "warn")
        except Exception:
            pass
    return {"issue": issue, "sum": s, "win": win, "hit": hits,
            "profit": profit, "amount": float(lb.get("amount") or 0),
            "level": int(st.get("level") or 0),
            "killed": lb.get("killed"),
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
                # 还结不了（开奖源仍熔断/超出 30 期窗口），继续挂着
                _rest.append(_it)
                continue
            _d2 = load()
            _lr2 = _d2["state"].get("lastResult") or {}
            if str(_lr2.get("issue") or "") == _ii:
                continue                      # 已结算过，丢弃
            # mk261 修复：补结算会临时占用 lastBet，结算完必须还原当前注单，
            #   否则当前 lastBet（如 9002）会被 _settle_core 置 None 冲掉。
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
def _r28_view(d):
    """【mk315】2.8伺机视图"""
    cfg = d.get("r28") or {}
    on = bool(cfg.get("enabled"))
    st = {}
    if on:
        try:
            import romance28_store as R28
            st = R28.load().get("state") or {}
        except Exception:
            st = {}
    return {
        "enabled": on,
        "trigger": int(cfg.get("trigger") or 3),
        "phase": st.get("phase") or "listening",
        "miscStreak": int(st.get("miscStreak") or 0),
        "bets": int(st.get("bets") or 0),
        "lastDraw": st.get("lastDraw") or None,
        "gated": bool(on and (st.get("phase") or "") != "betting"),
    }


def view(d=None, with_preview=True):
    d = d or load()
    st = d["state"]
    per = _amount_of(d)
    ch = d.get("chase") or {}
    mode = "kill"                      # 固定对接算法大厅

    killed = None
    willBet = []
    cover = []
    _picked_info = {}                      # 【mk122】实时选中算法/指标
    if with_preview:
        _tmp = {}
        killed = algo_kill_detail(d.get("algo") or "rate100", _tmp)
        _picked_info = _tmp
        if killed:
            pr = bets_of_kill(killed)
            if pr:
                willBet = list(pr)
                cover = covers(pr[0], pr[1])
    else:
        picks = norm_pick(d.get("picks") or [])
        killed = picks[0] if picks else None
        if killed:
            pr = bets_of_kill(killed)
            if pr:
                willBet = pr
                cover = covers(pr[0], pr[1])

    items, _killed, notes = _items(d) if d.get("enabled") else ([], None, [])
    total = round(sum(float(x["amount"]) for x in items), 2) if items else 0.0
    betText = (betfmt.join_pairs(items, fmt_amt=_fmt_amt) if betfmt is not None
               else (" ".join("%s/%s" % (it["content"], _fmt_amt(it["amount"])) for it in items) if items else ""))
    rc = _ratio_check(d)
    amtOE = _amount_kind(d, KIND_OE)
    amtCB = _amount_kind(d, KIND_COMBO)
    if not rc["ok"] and rc["ratio"] is not None:
        notes.append(rc["text"])

    return {
        "enabled": bool(d.get("enabled")),
        "betOE": float(d.get("betOE") or 0),
        "betCombo": float(d.get("betCombo") or 0),
        "perBet": float(d.get("betOE") or 0),          # 兼容：单双注金额
        "perBetNow": amtOE,
        "amountOE": amtOE,
        "amountCombo": amtCB,
        "ratioCheck": rc,
        "ratioSuggest": RATIO_SUGGEST,
        # 【mk315】2.8伺机
        "r28": _r28_view(d),
        "mode": mode,
        "algo": d.get("algo") or "rate100",
        "algoName": _algo_name(d.get("algo") or ""),
        "algoAuto": auto_meta(d.get("algo") or ""),   # 【mk122】哪档自动（None=自定义）
        "picked": _picked_info,                        # 【mk122】实时选中的算法/指标
        "algoMode": _mode_pair(d.get("algo") or "")[0],   # 【mk123】算法模式：rate/hit/custom
        "algoParam": _mode_pair(d.get("algo") or "")[1],  # 【mk123】第二个下拉
        "uiModes": _ui_modes(),                           # 【mk123】模式目录
        "getAlgo": True,
        "picks": norm_pick(d.get("picks") or []),
        "killed": killed,
        "willBet": willBet,
        "cover": cover,
        "combos": list(COMBOS),
        "algos": _algo_list(),   # 【mk87】动态（含 TG 杀组）
        "betText": betText,
        "amountTotal": total,
        "betCount": len(items),
        "notes": notes,
        "chase": {
            "enabled": bool(ch.get("enabled")),
            "factor": float(ch.get("factor") or 2.0),
            "maxLevel": int(ch.get("maxLevel") or 0),
            "maxStake": float(ch.get("maxStake") or 0),
            "resetOnHit": bool(ch.get("resetOnHit", True)),
        },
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
        "hints": [
            "杀组来源：默认对接「算法大厅」，每期自动取当期杀值，本卡不提供手选",
            "两注金额分开设置：组合注与单双注各自填金额，倍投同步放大",
            "建议组合注金额为单双注的 50%%（当前 %s / %s）" % (_fmt_amt(amtCB), _fmt_amt(amtOE)),
            "特殊杀组 = 一注组合 + 一注单双，覆盖 3 个组合，等价杀掉剩下那 1 个",
            "杀 小单 → 下 大单 + 双 ｜ 杀 小双 → 下 大双 + 单 ｜ 杀 大双 → 下 小双 + 单 ｜ 杀 大单 → 下 小单 + 双",
            "与「杀组算法」完全独立，各自独立开关、独立金额、独立倍投",
        ],
    }


# ---------------------------------------------------------------------------
# POST 处理
# ---------------------------------------------------------------------------
def apply_body(body, log=None):
    """POST /api/pair 的处理。返回 (ok, msg, data)。"""
    d = load()
    changed = []

    if "betOE" in body or "perBet" in body:
        raw = body.get("betOE", body.get("perBet"))
        try:
            v = round(float(raw), 2)
        except Exception:
            return False, "单双注金额无效", None
        if v < 0:
            return False, "单双注金额不能为负", None
        d["betOE"] = v
        changed.append("单双注金额→%s" % _fmt_amt(v))

    if "betCombo" in body:
        try:
            v = round(float(body.get("betCombo")), 2)
        except Exception:
            return False, "组合注金额无效", None
        if v < 0:
            return False, "组合注金额不能为负", None
        d["betCombo"] = v
        changed.append("组合注金额→%s" % _fmt_amt(v))

    # 【mk315】2.8伺机配置
    if isinstance(body.get("r28"), dict):
        _rc = body["r28"]
        _cur = d.get("r28") if isinstance(d.get("r28"), dict) else {"enabled": False, "trigger": 3}
        if "enabled" in _rc:
            _cur["enabled"] = bool(_rc["enabled"])
            changed.append("2.8伺机→%s" % ("开" if _cur["enabled"] else "关"))
        if "trigger" in _rc:
            try:
                _tr = int(_rc["trigger"])
            except Exception:
                return False, "连开次数无效", None
            if _tr < 1:
                return False, "连开次数至少为 1", None
            _cur["trigger"] = min(_tr, 50)
            changed.append("连开→%d 次杂" % _cur["trigger"])
        d["r28"] = _cur
    # 按建议比例一键对齐
    if body.get("applySuggest"):
        d["betCombo"] = round(float(d.get("betOE") or 0) * RATIO_SUGGEST, 2)
        changed.append("组合注按建议→%s（单双注的 50%%）" % _fmt_amt(d["betCombo"]))

    # 已固定对接算法大厅：忽略手选切换，避免旧页面/旧脚本误开手选
    if str(body.get("mode") or "") not in ("", "kill"):
        changed.append("已固定对接算法大厅，忽略手选切换")

    # 【mk123】新协议优先：algoMode(rate/hit/custom) + algoParam
    #   不能用 "mode" —— 本模块已用它表示下注方式(kill/manual)
    if "algoMode" in body:
        _md = str(body.get("algoMode") or "").strip()
        _pm = str(body.get("algoParam") if "algoParam" in body else (body.get("algo") or "")).strip()
        if _md not in ("rate", "hit", "custom"):
            return False, "未知算法模式 %s" % _md, None
        try:
            import random_kill as _RK
            av = _RK.join_mode(_md, _pm)
        except Exception:
            av = ("hitmax" if _md == "hit" else (_pm or "rate100"))
        d["algo"] = av
        changed.append("杀组算法→%s" % _algo_name(av))
    elif "algo" in body:
        av = str(body.get("algo") or "")
        # 【mk122】接受自动模式 key；旧别名统一归一到 rate100
        if av in ("auto", "rate", "best", ""):
            av = "rate100"
        elif not is_valid_algo(av):
            return False, "未知杀组算法 %s" % av, None
        d["algo"] = av
        changed.append("杀组算法→%s" % _algo_name(av))

    if "picks" in body:
        raw = body["picks"]
        if isinstance(raw, str):
            raw = [p.strip() for p in raw.replace("，", ",").split(",") if p.strip()]
        if not isinstance(raw, (list, tuple)):
            return False, "picks 需要是数组", None
        bad = [p for p in raw if p not in COMBOS]
        if bad:
            return False, "不支持的组 %s（可选 %s）" % ("/".join(map(str, bad)), "/".join(COMBOS)), None
        d["picks"] = norm_pick(list(raw))
        changed.append("杀→%s" % ("/".join(d["picks"]) or "空"))

    chp = body.get("chase")
    if isinstance(chp, dict):
        ch = d["chase"]
        if "enabled" in chp:
            ch["enabled"] = bool(chp["enabled"])
            changed.append("倍投→%s" % ("开" if ch["enabled"] else "关"))
            # mk70：开关切换即清残留档位，避免旧档位在下次开启时突然生效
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

    if "enabled" in body:
        want = bool(body["enabled"])
        if want:
            if float(d.get("betOE") or 0) <= 0:
                return False, "请先填写单双注金额（大于 0）", None
            if float(d.get("betCombo") or 0) <= 0:
                return False, "请先填写组合注金额（大于 0）", None
            if not algo_kill(d.get("algo") or ""):
                return False, "算法大厅杀组取不到（%s），请稍后在算法大厅刷新" % _algo_name(d.get("algo") or ""), None
            items, _k, _n = _items(d)
            if len(items) < 2:
                return False, "本期无有效下注项：%s" % ("；".join(_n) or "请检查设置"), None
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
            it, _k, _n = _items(d) if want else ([], None, [])
            log("%s%s（组合注%s + 单双注%s，注数%s，共%s，杀%s，倍投%s）" % (
                LABEL, "开启" if want else "关闭",
                _fmt_amt(_amount_kind(d, KIND_COMBO)), _fmt_amt(_amount_kind(d, KIND_OE)), len(it),
                _fmt_amt(sum(float(x["amount"]) for x in it) if it else 0),
                (_k or "—"),
                ("%s倍/%s档" % (d["chase"]["factor"], d["chase"]["maxLevel"]))
                if d["chase"].get("enabled") else "关"),
                "success" if want else "warn")

    _clamp(d)
    if changed:
        save(d)
    return True, "；".join(changed) if changed else "无改动", view(d)


def kill_preview(algo=None):
    """算法大厅杀组预览：该算法杀哪个组合 + 该同下哪两注"""
    algo = algo or (load().get("algo") or "")
    k = algo_kill(algo)
    out = {"algo": algo, "algoName": _algo_name(algo), "combo": k, "bets": [], "cover": [],
           "algos": _algo_list()}   # 【mk87】动态（含 TG 杀组）
    if k:
        pr = bets_of_kill(k)
        if pr:
            out["bets"] = pr
            out["cover"] = covers(pr[0], pr[1])
    return out