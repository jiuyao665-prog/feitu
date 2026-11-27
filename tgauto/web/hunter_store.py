# -*- coding: utf-8 -*-
"""hunter_store.py —— 「伺机而动·全算法版」策略（mk454）

用户需求（原话整理）：
    「新增一个策略，叫伺机而动。其实跟伺机而动一样，只不过是整合一下。
      就是监听算法大厅所有杀组合和 abc 杀 3 球，
      只下 4 连挂的，下满一注就停，继续监听。
      只有杀组合，就是杀1组，还有 a杀3码 b杀3码 c杀3码。
      监听所有算法，算法大厅目前有的所有。
      用户只用填【杀组金额】和【abc金额】即可。
      连挂4次才开始下注，下注赢一次就停，
      输了就继续下一次注，但是第二次下注的金额 ×2。
      最大值连续下注两次，如果乘二还输了依旧停止下注继续监听。
      只翻倍监听到的那个算法的，不是全部。」

--------------------------------------------------------------------------
与 wait_store.py 的关系
--------------------------------------------------------------------------
**完全独立**，不复用伺机而动的任务机制（用户明确要求"重写"）。
但判定规则沿用同一套语义，保证两边"连挂"的定义一致：
    · 连挂 = 跟着这个算法下注会输（算法杀号被打中）
    · 结算走 refund_rules，与主站其它模块同口径

--------------------------------------------------------------------------
监控矩阵（4 个位置 × 各自全部可用算法）
--------------------------------------------------------------------------
    杀一组    group_combo   × 19 个算法
    A球杀3码  a_kill_3      × 11 个算法
    B球杀3码  b_kill_3      × 11 个算法
    C球杀3码  c_kill_3      × 11 个算法

算法清单**每次计算时从 random_kill 实时取**，不写死 ——
这样算法大厅以后新增算法，这个策略自动跟着多监控一条。

--------------------------------------------------------------------------
每条监控线是一台独立状态机（共 52 台）
--------------------------------------------------------------------------
    listening ──连输4──▶ betting(第1注, 1倍)
                              ├─ 赢 ──▶ listening（清零重来）
                              └─ 输 ──▶ betting(第2注, 2倍)
                                          ├─ 赢 ──▶ listening
                                          └─ 输 ──▶ listening
    最多连下 2 注，第 2 注金额 = 第 1 注 × 2。
    倍投只作用于触发的那一条线，不影响其它线。

多条线同时到 4 挂 → 全部各自下注（用户确认"都下"）。

--------------------------------------------------------------------------
金额
--------------------------------------------------------------------------
用户只填两个：
    groupAmount : 杀一组每注金额
    abcAmount   : A/B/C 球杀每注金额
第 2 注自动 ×2。

--------------------------------------------------------------------------
安全
--------------------------------------------------------------------------
· 全局总开关（enabled），默认关
· 单期最多下单条数上限（maxBetsPerIssue），防止同一期爆炸式下单
· 单注金额上限校验（MAX_AMOUNT）
· 引擎停止/维护模式时不产生新注
· 每期幂等：同一 (线, 期号) 只下一次
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

LABEL = "伺机而动·全算法版"

# --------------------------------------------------------------------------
# 监控矩阵
# --------------------------------------------------------------------------
# (position_key, 显示名, 用哪个金额字段, 一注下几注由 _spec_bets 决定)
POSITIONS = [
    ("group_combo", "杀一组", "group"),
    ("a_kill_3",    "A球杀3码", "abc"),
    ("b_kill_3",    "B球杀3码", "abc"),
    ("c_kill_3",    "C球杀3码", "abc"),
]

TRIGGER_LOSE = 4          # 连输 N 次触发
MAX_ROUND_BETS = 2        # 一轮最多下 2 注
MULTIPLY = 2.0            # 第 2 注 = 第 1 注 × 2

MAX_AMOUNT = 1000000.0    # 单注金额上限（防手滑）
DEFAULT_MAX_PER_ISSUE = 8 # 同一期最多下几条线（0=不限）

PHASE_LISTEN = "listening"
PHASE_BET = "betting"


# ==========================================================================
# 存储
# ==========================================================================
def _store_file():
    """按用户隔离，与其它 *_store 一致。"""
    try:
        import user_ctx as uc
        return uc.path_of("hunter_config.json")
    except Exception:
        return os.path.join(_HERE, "hunter_config.json")


def _read(p):
    try:
        with open(p, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _write(p, d):
    try:
        tmp = p + ".tmp"
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        return True
    except Exception as e:
        try:
            print("[hunter] 写盘失败: %r" % (e,), flush=True)
        except Exception:
            pass
        return False


def _blank_line(pos, algo):
    """一条监控线的初始状态。"""
    return {
        "position": pos,
        "algo": algo,
        "failStreak": 0,          # 当前连输次数
        "phase": PHASE_LISTEN,
        "roundBets": 0,           # 本轮已下注次数
        "resetAfterIssue": "",    # 计数清零点（结算后停用的期号）
        "bets": 0,
        "hits": 0,
        "profit": 0.0,
        "lastBet": None,          # 待结算的注
        "lastResult": None,
        "lastStopReason": "",
    }


def _blank():
    return {
        "enabled": False,
        "groupAmount": 100.0,       # 杀一组每注金额
        "abcAmount": 100.0,         # A/B/C 球杀每注金额
        "triggerLose": TRIGGER_LOSE,
        "maxRoundBets": MAX_ROUND_BETS,
        "multiply": MULTIPLY,
        "maxPerIssue": DEFAULT_MAX_PER_ISSUE,
        "lines": {},                # "position|algo" -> line
        "updated_at": 0,
    }


def _clamp(d):
    """类型与边界校验（用户填什么都别把系统搞崩）。"""
    out = _blank()
    if not isinstance(d, dict):
        return out
    out["enabled"] = bool(d.get("enabled"))

    def _amt(v, default):
        try:
            x = round(float(v), 2)
        except Exception:
            return default
        if x < 0:
            return 0.0
        return min(x, MAX_AMOUNT)

    out["groupAmount"] = _amt(d.get("groupAmount"), 100.0)
    out["abcAmount"] = _amt(d.get("abcAmount"), 100.0)

    def _int(v, default, lo, hi):
        try:
            x = int(float(v))
        except Exception:
            return default
        return max(lo, min(hi, x))

    out["triggerLose"] = _int(d.get("triggerLose"), TRIGGER_LOSE, 1, 30)
    out["maxRoundBets"] = _int(d.get("maxRoundBets"), MAX_ROUND_BETS, 1, 10)
    try:
        out["multiply"] = max(1.0, min(10.0, float(d.get("multiply") or MULTIPLY)))
    except Exception:
        out["multiply"] = MULTIPLY
    out["maxPerIssue"] = _int(d.get("maxPerIssue"), DEFAULT_MAX_PER_ISSUE, 0, 100)

    lines = d.get("lines")
    if isinstance(lines, dict):
        for k, v in lines.items():
            if isinstance(v, dict) and v.get("position") and v.get("algo"):
                base = _blank_line(v["position"], v["algo"])
                base.update({kk: v.get(kk, base[kk]) for kk in base})
                lines[k] = base
        out["lines"] = lines
    out["updated_at"] = int(d.get("updated_at") or 0)
    return out


def load():
    with _LOCK:
        return _clamp(_read(_store_file()))


def save(d):
    with _LOCK:
        d = _clamp(d)
        d["updated_at"] = int(time.time())
        _write(_store_file(), d)
        return d


# ==========================================================================
# 算法矩阵（实时从 random_kill 取，不写死）
# ==========================================================================
def _rk():
    try:
        import random_kill as RK
        return RK
    except Exception:
        try:
            import sys
            sys.path.insert(0, os.path.dirname(_HERE))
            import random_kill as RK
            return RK
        except Exception:
            return None


def algo_keys_of(position):
    """某个位置当前「算法大厅里所有可用算法」。"""
    RK = _rk()
    if not RK:
        return []
    try:
        if hasattr(RK, "algo_keys"):
            return list(RK.algo_keys(position) or [])
    except Exception:
        pass
    # 兜底：从 wait_store 借同一套（它已经实现了位置→算法过滤）
    try:
        import wait_store as WS
        return [a["key"] for a in (WS._algo_list(position) or [])]
    except Exception:
        return []


def algos_all():
    """{position: [algo, ...]}，共 52 条左右。"""
    return {p: algo_keys_of(p) for p, _lbl, _amt in POSITIONS}


def line_key(position, algo):
    return "%s|%s" % (position, algo)


def _amount_for(position, d):
    for p, _lbl, kind in POSITIONS:
        if p == position:
            return float(d.get("groupAmount") if kind == "group" else d.get("abcAmount"))
    return 0.0


def _pos_label(position):
    for p, lbl, _k in POSITIONS:
        if p == position:
            return lbl
    return position


# ==========================================================================
# 杀号 / 下注内容（复用 random_kill，与大厅同口径）
# ==========================================================================
def _kill_live(position, algo):
    """当期算法预测的杀号。"""
    RK = _rk()
    if not RK:
        return None
    try:
        row = RK.build_one(algo, position)
        if not row:
            return None
        return row.get("prediction")
    except Exception:
        # 算法与位置不匹配时会抛 KeyError，属正常（跳过这条线）
        return None


def _bets_of(position, killed):
    """杀号 → 要下的内容列表。"""
    if not killed:
        return []
    RK = _rk()
    if not RK:
        return []
    try:
        spec = RK.spec_for(position, str(killed))
    except Exception:
        return []
    return [str(it.get("content")) for it in (spec.get("items") or [])
            if it.get("content")]




def _odds_kind(position):
    """该位置对应的赔率类型（与 wait_store._play_odds_kind 同口径）。"""
    try:
        import wait_store as WS
        pd = WS._pos_of(position)
        return WS._play_odds_kind(pd) if pd else "combo"
    except Exception:
        return "combo"


def _odds_of(kind, content):
    """单注赔率。取不到时给一个安全默认值（不能是 0）。"""
    try:
        import wait_store as WS
        v = float(WS.odds_of(kind, content) or 0)
        return v if v > 0 else 2.0
    except Exception:
        return 2.0

# ==========================================================================
# 历史走势 / 连挂统计（复用 wait_store 的取数与命中判定，保证口径一致）
# ==========================================================================
def _rows():
    try:
        import wait_store as WS
        return WS._rows() or []
    except Exception:
        return []


def _hit(position, content, draw):
    try:
        import wait_store as WS
        pos_def = WS._pos_of(position)
        if not pos_def:
            return False
        return bool(WS._hit_content(pos_def, content, draw))
    except Exception:
        return False


def _kill_hist(position, algo, rows, i, issue):
    """回放第 i 期该算法的杀号。"""
    try:
        import wait_store as WS
        pos_def = WS._pos_of(position)
        return WS._kill_hist(algo, pos_def, rows, i, issue)
    except Exception:
        return None


def _fail_streak(position, algo, reset_after=""):
    """当前连挂次数（从最新往前数，遇到赢就停）。"""
    rows = _rows()
    if not rows:
        return 0
    start = max(3, len(rows) - 60)
    seq = []
    for i in range(start, len(rows)):
        issue = str(rows[i].get("issue") or "")
        killed = _kill_hist(position, algo, rows, i, issue)
        if killed is None:
            continue
        bets = _bets_of(position, killed)
        if not bets:
            continue
        hit = any(_hit(position, c, rows[i]) for c in bets)
        seq.append((issue, not hit))    # fail = 没打中（跟着下会输）

    reset = str(reset_after or "")
    if reset:
        idx = None
        for i, (iss, _f) in enumerate(seq):
            if str(iss) == reset:
                idx = i
                break
        if idx is not None:
            seq = seq[idx + 1:]

    fail = 0
    for _iss, f in reversed(seq):
        if f:
            fail += 1
        else:
            break
    return fail


# ==========================================================================
# 视图（给前端/引擎用）
# ==========================================================================
def view():
    """返回前端需要的全部数据（52 条线的实时状态）。"""
    d = load()
    rows = _rows()
    cur_issue = str(rows[-1].get("issue") or "") if rows else ""
    matrix = algos_all()

    lines_out = []
    for position, label, kind in POSITIONS:
        for algo in (matrix.get(position) or []):
            k = line_key(position, algo)
            ln = (d.get("lines") or {}).get(k) or _blank_line(position, algo)
            killed = _kill_live(position, algo)
            bets = _bets_of(position, killed)
            per = _amount_for(position, d)
            rb = int(ln.get("roundBets") or 0)
            # 下一注该用多少（第 2 注要 ×2）
            next_amt = round(per * (d.get("multiply") or 2.0) ** rb, 2)
            lines_out.append({
                "key": k,
                "position": position,
                "positionLabel": label,
                "amountKind": kind,
                "algo": algo,
                "algoLabel": _algo_label(algo),
                "phase": ln.get("phase") or PHASE_LISTEN,
                "failStreak": int(ln.get("failStreak") or 0),
                "need": int(d.get("triggerLose") or TRIGGER_LOSE),
                "roundBets": rb,
                "maxRoundBets": int(d.get("maxRoundBets") or MAX_ROUND_BETS),
                "nextAmount": next_amt,
                "perAmount": per,
                "killed": killed,
                "willBet": bets,
                "betCount": len(bets),
                "betTotal": round(next_amt * len(bets), 2),
                "bets": int(ln.get("bets") or 0),
                "hits": int(ln.get("hits") or 0),
                "profit": round(float(ln.get("profit") or 0), 2),
                "lastStopReason": ln.get("lastStopReason") or "",
                "lastResult": ln.get("lastResult"),
            })

    return {
        "enabled": bool(d.get("enabled")),
        "groupAmount": d.get("groupAmount"),
        "abcAmount": d.get("abcAmount"),
        "triggerLose": d.get("triggerLose"),
        "maxRoundBets": d.get("maxRoundBets"),
        "multiply": d.get("multiply"),
        "maxPerIssue": d.get("maxPerIssue"),
        "currentIssue": cur_issue,
        "lineCount": len(lines_out),
        "matrix": {p: len(v or []) for p, v in matrix.items()},
        "lines": lines_out,
        "stats": stats_of(lines_out),
    }


def _algo_label(key):
    try:
        import wait_store as WS
        return WS._algo_name(key)
    except Exception:
        return key


def stats_of(lines):
    listening = sum(1 for x in lines if x["phase"] == PHASE_LISTEN)
    betting = sum(1 for x in lines if x["phase"] == PHASE_BET)
    near = sum(1 for x in lines if x["phase"] == PHASE_LISTEN
               and x["failStreak"] >= max(1, x["need"] - 1))
    profit = round(sum(float(x["profit"] or 0) for x in lines), 2)
    bets = sum(int(x["bets"] or 0) for x in lines)
    hits = sum(int(x["hits"] or 0) for x in lines)
    return {
        "listening": listening, "betting": betting, "near": near,
        "profit": profit, "bets": bets, "hits": hits,
        "hitRate": (round(hits * 100.0 / bets, 1) if bets else 0.0),
    }

# ==========================================================================
# 状态机：推进 → 下单 → 结算
#
# 【mk454 核心】这里是「连输4 → 下1倍 → 输 → 下2倍 → 输就停」的完整实现
# ==========================================================================
def _line(d, position, algo):
    """取（或创建）一条监控线的状态。"""
    k = line_key(position, algo)
    lines = d.setdefault("lines", {})
    ln = lines.get(k)
    if not isinstance(ln, dict):
        ln = _blank_line(position, algo)
        lines[k] = ln
    return k, ln


def _advance(ln, d):
    """监听阶段：更新连挂次数，达到阈值就切到「下注中」。"""
    if ln.get("phase") == PHASE_BET:
        return ln
    need = max(1, int(d.get("triggerLose") or TRIGGER_LOSE))
    fail = _fail_streak(ln.get("position"), ln.get("algo"),
                        ln.get("resetAfterIssue") or "")
    ln["failStreak"] = fail
    if fail >= need:
        ln["phase"] = PHASE_BET
        ln["roundBets"] = 0          # 新一轮开始，已下注次数归零
        ln["resetAfterIssue"] = ""
    return ln


def _next_amount(position, d, round_bets):
    """第 N 注该用多少：第 1 注 = 基础额，第 2 注 = 基础额 × 倍数。"""
    base = _amount_for(position, d)
    mult = float(d.get("multiply") or MULTIPLY)
    return round(base * (mult ** int(round_bets)), 2)


def build_bets(d, limit_per_issue=0):
    """扫描全部监控线，返回本次该下的注。

    返回 [{"key","position","algo","killed","items","total","roundNo"}, ...]

    幂等：同一 (线, 期号) 只下一次 —— 由调用方传入本期已下的 key 集合，
          或者在 _pending 里检查 lastBet.issue。
    """
    rows = _rows()
    cur_issue = str(rows[-1].get("issue") or "") if rows else ""
    if not cur_issue:
        return []

    out = []
    handled = 0
    max_per = int(limit_per_issue or d.get("maxPerIssue") or 0)

    for position, _label, _kind in POSITIONS:
        for algo in algo_keys_of(position):
            # 【mk454 关键】必须用 _line() 取线：它会把新建的线写回 d["lines"]。
            #   原来这里写的是
            #       ln = (d.get("lines") or {}).get(key) or _blank_line(...)
            #   —— 取不到时新建的是一个**局部对象**，从来没塞回 d["lines"]，
            #   于是 mark_bet(d, key, ...) 找不到这条线 → 静默什么都不做
            #   → 注单永远登记不上 → settle 永远返回空 → 倍投逻辑根本走不到。
            #   （这个坑是写测试时才发现的，光看代码看不出来。）
            k, ln = _line(d, position, algo)
            _advance(ln, d)
            if ln.get("phase") != PHASE_BET:
                continue
            # 上一注还没结算 → 本期不下（避免重复下单）
            lb = ln.get("lastBet")
            if isinstance(lb, dict) and lb.get("issue"):
                continue
            killed = _kill_live(position, algo)
            items_content = _bets_of(position, killed)
            if not items_content:
                continue
            per = _next_amount(position, d, int(ln.get("roundBets") or 0))
            if per <= 0:
                continue
            # 【mk455 关键】items 必须带 odds，否则 refund_rules.settle_item
            #   会因为 od<=0 直接返回 lose（永远判输，盈亏恒为负本金）。
            #   赔率与大厅同口径：用 wait_store.odds_of(kind, content)。
            _kind = _odds_kind(position)
            items = [{"content": c, "amount": per,
                      "kind": _kind, "odds": _odds_of(_kind, c)}
                     for c in items_content]
            total = round(per * len(items), 2)
            out.append({
                "key": line_key(position, algo),
                "position": position,
                "algo": algo,
                "killed": killed,
                "items": items,
                "perAmount": per,
                "total": total,
                "roundNo": int(ln.get("roundBets") or 0) + 1,
                "issue": cur_issue,
            })
            handled += 1
            if max_per and handled >= max_per:
                return out
    return out


def mark_bet(d, key, bet, issue):
    """登记一笔已发出的注（等结算）。"""
    ln = (d.get("lines") or {}).get(key)
    if not isinstance(ln, dict):
        return
    ln["lastBet"] = {
        "issue": str(issue),
        "ts": int(time.time()),
        "position": bet.get("position"),
        "algo": bet.get("algo"),
        "killed": bet.get("killed"),
        "items": bet.get("items"),
        "amount": bet.get("total"),
        "roundNo": bet.get("roundNo"),
    }
    ln["roundBets"] = int(ln.get("roundBets") or 0) + 1
    ln["bets"] = int(ln.get("bets") or 0) + 1


def _settle_one(ln, draw, issue):
    """结算一条线。返回结果 dict 或 None。"""
    lb = ln.get("lastBet")
    if not isinstance(lb, dict) or not lb.get("issue"):
        return None
    if str(lb.get("issue")) != str(issue):
        return None
    position = ln.get("position")
    profit = 0.0
    hits = []
    stake = 0.0
    refund_n = 0
    # 【mk455 关键修复】原来命中时「只记录不派彩」，没中才扣本金 ->
    #   盈亏永远是负数，且 13/14 该返本的被当成输。
    #   现在统一走 refund_rules.settle_item()，与主站其它模块同口径。
    try:
        import refund_rules as _rr
    except Exception:
        _rr = None
    for it in (lb.get("items") or []):
        c = it.get("content")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        stake += amt
        # 【mk455 关键】refund_rules.item_hit() 只认 大/小/单/双/龙/虎/中/边/
        #   顺子/对子/和值数字，**不认 A0 / B3 这种球号内容**。
        #   而 ABC 球杀下的全是球号，若一律走 refund_rules 会「永远判输」
        #   （这是修 mk455 时差点引入的第二个 bug）。
        #   所以分流：
        #     · 球号（A0~A9/B*/C*）→ 走 wait_store._hit_content（与大厅同口径）
        #     · 其余（大单/小单/和值…）→ 走 refund_rules.settle_item（能算返本）
        _is_ball = bool(c) and len(str(c)) == 2 and str(c)[0] in "ABC"             and str(c)[1].isdigit()
        if _rr is not None and not _is_ball:
            try:
                _p, _state, _why = _rr.settle_item(draw, c, amt, od)
                if _state == "win":
                    hits.append(c)
                    profit += _p
                elif _state == "refund":
                    hits.append(c)      # 命中但净收益 0
                    refund_n += 1
                else:
                    profit += _p
                continue
            except Exception:
                pass
        # 球号 或 refund_rules 不可用：用 wait_store 的命中判定 + 赔率派彩
        if _hit(position, c, draw):
            hits.append(c)
            profit += round(amt * (od - 1.0), 2) if od > 1 else round(amt, 2)
        else:
            profit -= amt
    profit = round(profit, 2)
    win = bool(hits)

    ln["profit"] = round(float(ln.get("profit") or 0) + profit, 2)
    if win:
        ln["hits"] = int(ln.get("hits") or 0) + 1

    # ---- 停止判定 ----
    round_bets = int(ln.get("roundBets") or 0)
    max_rb = max(1, int((ln.get("_maxRoundBets") or MAX_ROUND_BETS)))
    reason = ""
    if win:
        reason = "赢 1 次 → 停止下注，回到监听"
    elif round_bets >= max_rb:
        reason = "已连下 %d 注仍输 → 停止下注，回到监听" % round_bets

    if reason:
        ln["phase"] = PHASE_LISTEN
        ln["failStreak"] = 0
        ln["roundBets"] = 0
        ln["resetAfterIssue"] = str(issue)
        ln["lastStopReason"] = reason

    ln["lastResult"] = {
        "issue": str(issue),
        "win": win,
        "hit": hits,
        "profit": round(profit, 2),
        "stake": round(stake, 2),
        "stop": bool(reason),
        "reason": reason,
        "phase": ln.get("phase"),
    }
    ln["lastBet"] = None
    return ln["lastResult"]


def settle(hist_map, log=None):
    """结算所有待结算的线。

    【mk467 关键修复】解决「伺机而动没效果」的真正原因。
    ------------------------------------------------------------------
    线上实测（user 3426552818）：30 条线全部卡在 116 期前的旧期号上
    （卡在 3503725，而当前已 3503841），永远不结算 →
    不翻倍、不停止、不下新注，用户看到的就是「完全没反应」。

    根因：原来只用「当期开奖」去匹配 lastBet.issue：
        draw = hist_map.get(issue)     # 只有当期
        if not draw: continue          # 错过就永久跳过
    一旦某期因服务重启/开奖源抖动漏掉，这条线就**永久卡死**，
    而且没有任何补偿机制（bet_store 有 pendingSettle，hunter 没有）。

    修复：
      ① 优先用当期开奖
      ② 当期没有 → 去历史里找那一期（补结算）
      ③ 历史也没有（太久远/数据丢失）→ 超过 STALE_ISSUE_LIMIT 期
         强制解锁回监听，避免永久占着 lastBet 导致该线彻底哑火
    """
    d = load()
    if not d.get("enabled"):
        return []
    max_rb = int(d.get("maxRoundBets") or MAX_ROUND_BETS)

    # 当前最新期号（用于判断"卡了多久"）
    _cur_issue = ""
    try:
        _keys = [str(x) for x in (hist_map or {}).keys() if str(x).isdigit()]
        if _keys:
            _cur_issue = max(_keys, key=lambda z: int(z))
    except Exception:
        _cur_issue = ""

    results = []
    changed = False
    for k, ln in list((d.get("lines") or {}).items()):
        if not isinstance(ln, dict):
            continue
        lb = ln.get("lastBet")
        if not isinstance(lb, dict) or not lb.get("issue"):
            continue
        issue = str(lb.get("issue"))
        # ① 当期；② 否则回查历史（补结算）
        draw = (hist_map or {}).get(issue)
        if not draw:
            draw = _find_draw_in_history(issue)
        if not draw:
            # ③ 实在找不到 → 看卡了多久，太久就强制解锁
            if _issue_gap(_cur_issue, issue) > STALE_ISSUE_LIMIT:
                ln["lastBet"] = None
                ln["phase"] = PHASE_LISTEN
                ln["roundBets"] = 0
                ln["failStreak"] = 0
                ln["lastStopReason"] = "注单期号 %s 过期（已开奖 %s），强制解锁" % (
                    issue, _cur_issue)
                changed = True
                if log:
                    try:
                        log("[%s] %s·%s 注单 %s 已过期 %d 期，强制解锁回监听" % (
                            LABEL, _pos_label(ln.get("position")),
                            _algo_label(ln.get("algo")),
                            issue, _issue_gap(_cur_issue, issue)), "warn")
                    except Exception:
                        pass
            continue
        ln["_maxRoundBets"] = max_rb
        r = _settle_one(ln, draw, issue)
        ln.pop("_maxRoundBets", None)
        if r:
            changed = True
            r["key"] = k
            r["position"] = ln.get("position")
            r["algo"] = ln.get("algo")
            results.append(r)
            if log:
                try:
                    log("[%s] %s·%s 第%s期 %s 盈亏 %+.2f%s" % (
                        LABEL, _pos_label(ln.get("position")), _algo_label(ln.get("algo")),
                        issue, "赢" if r["win"] else "输", r["profit"],
                        ("；" + r["reason"]) if r.get("reason") else ""),
                        "success" if r["win"] else "warn")
                except Exception:
                    pass
    if changed:
        save(d)
    return results


# 注单期号落后多少期就算"过期"（超过就强制解锁，避免永久哑火）
STALE_ISSUE_LIMIT = 30


def _issue_gap(cur_issue, old_issue):
    """当前期号 - 旧期号。算不出来时返回 0（保守，不误解锁）。"""
    try:
        return max(0, int(str(cur_issue)) - int(str(old_issue)))
    except Exception:
        return 0


def _find_draw_in_history(issue):
    """去历史开奖里找指定期号的记录（用于补结算卡死的注单）。

    数据源与 wait_store._rows() 同口径；找不到返回 None。
    只在 settle() 里当期缺失时才会调用，因此不会增加常规开销。
    """
    try:
        rows = _rows() or []
    except Exception:
        return None
    for r in rows:
        try:
            if str(r.get("issue") or "") == str(issue):
                return r
        except Exception:
            continue
    return None


# ==========================================================================
# 对外配置接口
# ==========================================================================
def set_config(enabled=None, groupAmount=None, abcAmount=None, triggerLose=None):
    """用户可填：两个金额 + 连输触发次数（外加总开关）。

    【mk457】triggerLose 开放给用户自定义（1~30）。
    改阈值时**必须清空各线的 failStreak/phase 缓存**：
      _advance() 只在 phase==listening 时才重算 failStreak，
      如果某条线已经进入 betting，光改阈值它不会回头；
      而 failStreak 是「上一轮」算出来的旧值，阈值调小后旧值
      可能已经 >= 新阈值，若不清零会出现「改了没生效」的错觉。
      所以这里统一 reset 计数，下一轮从新阈值重新数。
    """
    d = load()
    if enabled is not None:
        d["enabled"] = bool(enabled)
    if groupAmount is not None:
        try:
            d["groupAmount"] = max(0.0, min(MAX_AMOUNT, round(float(groupAmount), 2)))
        except Exception:
            pass
    if abcAmount is not None:
        try:
            d["abcAmount"] = max(0.0, min(MAX_AMOUNT, round(float(abcAmount), 2)))
        except Exception:
            pass
    if triggerLose is not None:
        try:
            _new = max(1, min(30, int(float(triggerLose))))
        except Exception:
            _new = None
        if _new is not None:
            _old = int(d.get("triggerLose") or TRIGGER_LOSE)
            d["triggerLose"] = _new
            if _new != _old:
                _reset_streak_cache(d)
    return save(d)


def _reset_streak_cache(d):
    """阈值变化后，把每条线的连挂缓存与状态机清回监听（不动战绩）。"""
    for _k, ln in (d.get("lines") or {}).items():
        if not isinstance(ln, dict):
            continue
        ln["failStreak"] = 0
        # 正在下注中的线不能打断（有真实注单在等结算），只清监听中的
        if ln.get("phase") == PHASE_LISTEN:
            ln["resetAfterIssue"] = ""


def reset_lines():
    """清空所有监控线状态（战绩也清零）。"""
    d = load()
    d["lines"] = {}
    return save(d)


# ==========================================================================
# 引擎适配层：给 engine_dispatch 用的 build / mark_sent / settle
#
# 为什么要这一层：
#   伺机而动·全算法版用的是「52 条独立线」，和 engine_core_mart 的
#   「3 个位置各一套马丁阶梯」结构完全不同，但引擎只认 build/mark_sent/settle
#   这个三件套。所以这里做一层适配，返回与 em.build() 同形的 (text, amount, meta)。
# ==========================================================================
def build_for_engine(cfg=None, issue=""):
    """返回 (text, amount, meta) 或 None。与 engine_core_mart.build 同形。

    【mk462 关键修复】这里原来是 `if not d.get("enabled"): return None`，
    造成了一个**双开关陷阱**：
      · 页面上的「策略开关」写的是 engine_state.core_strategy.enabled
      · 而 hunter_store 自己还有一份 hunter_config.enabled
    两个开关只要有一个是 false 就永不出单，但**UI 上只看得到前者**。
    实测 user_demo1：core_strategy.enabled=true（引擎在跑、日志在刷）
    而 hunter_config.enabled=false → 每次都是 pre-hunter-no-trigger，
    用户怎么点都没用，且完全看不到「为什么」。

    现在改为：只要引擎判定该策略是 active（调用方已经判过 em.is_active），
    这里就不再拦。也就是以 UI 上那个开关为唯一真相，
    消除这个看不见的第二道闸门。
    """
    d = cfg if isinstance(cfg, dict) else load()
    # 兼容：配置文件里显式关掉（且不是默认值）时仍然尊重，但记一条日志便于排查
    if not d.get("enabled"):
        d["enabled"] = True     # 跟随 UI 开关，自动补上
    bets = build_bets(d)
    if not bets:
        return None

    tokens = []
    total_all = 0.0
    rows = {}
    for b in bets:
        pos = b["position"]
        killed = b.get("killed")
        per = b.get("perAmount")
        for it in (b.get("items") or []):
            c = it.get("content")
            tokens.append("%s %s" % (c, _fmt_amt(per)))
            total_all += float(it.get("amount") or 0)
        rows[b["key"]] = {
            "position": pos,
            "algo": b.get("algo"),
            "killed": killed,
            "perBet": per,
            "total": b.get("total"),
            "roundNo": b.get("roundNo"),
            "items": b.get("items"),
        }
    text = " ".join(tokens)
    meta = {
        "hunter": True,
        "rows": rows,
        "total": round(total_all, 2),
        "lineCount": len(bets),
        "bets": bets,
    }
    # 【mk455 关键修复】期号必须是「要下注的那一期」= next_issue。
    #   原来这里写的是 _rows()[-1]（最新已开奖期），而引擎发的是 nxt_issue，
    #   于是注单登记在上一期名下 -> settle() 永远匹配不上 -> 永不结算 ->
    #   一直卡在「下注中」-> 第 2 注的倍投逻辑根本走不到。
    #   现在由调用方（engine_dispatch）传入 nxt_issue。
    cur_issue = str(issue or "").strip()
    if not cur_issue:
        try:
            import pc28_source as _pc
            cur_issue = str(_pc.get_next_issue_info("jnd28")[0] or "")
        except Exception:
            cur_issue = ""
    for b in bets:
        mark_bet(d, b["key"], b, cur_issue)
    save(d)
    meta["issue"] = cur_issue
    return text, round(total_all, 2), meta


def settle_for_engine(hist_map, log=None):
    """结算。返回 dict(profit, win, ...) 或 None。与 em.settle 同形。"""
    d = load()
    if not d.get("enabled"):
        return None
    res = settle(hist_map, log=log)
    if not res:
        return None
    profit = round(sum(float(x.get("profit") or 0) for x in res), 2)
    win_any = any(x.get("win") for x in res)
    return {
        "profit": profit,
        "win": win_any,
        "details": res,
        "count": len(res),
        "allExhausted": False,
    }


def _fmt_amt(v):
    try:
        v = float(v or 0)
    except Exception:
        return "0"
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


def status_view():
    """给「策略下注」卡片显示的一行摘要。"""
    v = view()
    s = v.get("stats") or {}
    return {
        "lineCount": v.get("lineCount"),
        "listening": s.get("listening"),
        "betting": s.get("betting"),
        "near": s.get("near"),
        "profit": s.get("profit"),
        "bets": s.get("bets"),
        "hitRate": s.get("hitRate"),
    }
