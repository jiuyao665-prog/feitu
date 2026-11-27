# -*- coding: utf-8 -*-
"""
JND28 马尔可夫预测算法
----------------------
口径（与 pc28_ai.py 完全一致）：
  - 三骰子和值 he ∈ [0, 27]
  - 大小：he <  14 -> 小；he >= 14 -> 大
  - 单双：he % 2 == 0 -> 双；否则 -> 单
  - 杀组：取「大/小」×「单/双」四组中的一组判错

模型：分层马尔可夫（Hierarchical Markov）
  第 1 层（粗状态层）：把每期和值压成 4 个粗状态
      0=小双  1=小单  2=大双  3=大单
    一阶：P(S_t | S_{t-1})        4x4 转移矩阵
    二阶：P(S_t | S_{t-2}, S_{t-1}) 16x4 转移矩阵
    均带拉普拉斯平滑，避免零概率。
  第 2 层（点估计层）：在预测出的目标粗状态内部，
    用条件频次估计具体和值 P(he | S)，取最大者。

冷启动：当样本 < MIN_SAMPLES 时退化为全局频率分布，并置 degraded=True。

对外接口：
  coarse_state(he)                -> int 粗状态
  state_name(state)               -> str 中文名
  build_transition(data, order)   -> 转移频次/概率矩阵
  markov_predict(data, type, order, with_matrix) -> dict 预测结果
  markov_backtest(data, type, rounds, min_train, order) -> dict 回测统计
  quick_markov(type)              -> dict 精简结果（自动取线上数据）
"""

import math
import json

try:
    from pc28_ai import get_history
except Exception:  # 允许独立测试
    get_history = None

# ============================== 常量 ==============================

SUM_MIN = 0
SUM_MAX = 27
BIG_THRESHOLD = 14          # he >= 14 为大，否则为小
MIN_SAMPLES = 30            # 冷启动阈值
DEFAULT_LAPLACE = 1.0       # 拉普拉斯平滑系数

STATE_NAME = {0: "小双", 1: "小单", 2: "大双", 3: "大单"}

# 每个粗状态对应的（大小, 单双）真值
_STATE_TRAIT = {
    0: ("小", "双"),
    1: ("小", "单"),
    2: ("大", "双"),
    3: ("大", "单"),
}


# ============================== 基础工具 ==============================

def coarse_state(he):
    """和值 -> 粗状态 (0=小双 1=小单 2=大双 3=大单)"""
    big = 1 if he >= BIG_THRESHOLD else 0
    odd = he % 2
    if big == 0:
        return 1 if odd else 0
    return 3 if odd else 2


def state_name(state):
    return STATE_NAME.get(state, "未知")


def state_traits(state):
    """返回 (大小, 单双)"""
    return _STATE_TRAIT.get(state, ("?", "?"))


def _seq_from_data(data):
    """把最新在前的记录列表转成时间正序的和值序列"""
    seq = []
    for it in data:
        v = it.get("he")
        if v is None:
            continue
        try:
            seq.append(int(v))
        except Exception:
            continue
    seq.reverse()          # 最新在前 -> 时间正序
    return seq


def _laplace_matrix(counts, n_states, laplace=DEFAULT_LAPLACE):
    """把频次矩阵按行做拉普拉斯平滑，返回概率矩阵"""
    probs = []
    for row in counts:
        total = sum(row) + laplace * n_states
        if total <= 0:
            probs.append([1.0 / n_states] * n_states)
        else:
            probs.append([(c + laplace) / total for c in row])
    return probs


# ============================== 转移矩阵构建 ==============================

def build_transition(data, order=1):
    """
    构建粗状态转移矩阵。
    order=1 -> 4x4；order=2 -> 16x4（下标 = s_prev2 * 4 + s_prev1）
    返回 dict: {
        order, counts, probs, totals,
        global_probs,  # 4 维全局分布
        samples
    }
    """
    seq = _seq_from_data(data)
    states = [coarse_state(v) for v in seq]
    n = len(states)

    global_counts = [0, 0, 0, 0]
    for s in states:
        global_counts[s] += 1
    gtotal = sum(global_counts) + DEFAULT_LAPLACE * 4
    global_probs = [(c + DEFAULT_LAPLACE) / gtotal for c in global_counts]

    if order == 2:
        counts = [[0] * 4 for _ in range(16)]
        for i in range(2, n):
            key = states[i - 2] * 4 + states[i - 1]
            counts[key][states[i]] += 1
    else:
        counts = [[0] * 4 for _ in range(4)]
        for i in range(1, n):
            counts[states[i - 1]][states[i]] += 1

    probs = _laplace_matrix(counts, 4)
    totals = [sum(r) for r in counts]

    return {
        "order": order,
        "counts": counts,
        "probs": probs,
        "totals": totals,
        "global_probs": global_probs,
        "samples": n,
    }


# ============================== 第 2 层：条件和值分布 ==============================

def sum_hist_by_state(data, state=None):
    """
    统计各粗状态下具体和值的出现频次。
    state=None 返回 {state: {he: count}}；否则只返回该 state 的 {he: count}
    """
    seq = _seq_from_data(data)
    hist = {0: {}, 1: {}, 2: {}, 3: {}}
    for v in seq:
        s = coarse_state(v)
        hist[s][v] = hist[s].get(v, 0) + 1
    if state is None:
        return hist
    return hist.get(state, {})


def best_sum_in_state(data, state, min_count=0):
    """
    给定粗状态，返回该状态下概率最高的和值 (he, count, prob)。
    若该状态无样本，则退化到全局最高频和值。
    """
    hist = sum_hist_by_state(data, state)
    if not hist:
        ghist = sum_hist_by_state(data)
        merged = {}
        for s in ghist:
            for k, c in ghist[s].items():
                merged[k] = merged.get(k, 0) + c
        hist = merged
    if not hist:
        return None, 0, 0.0
    total = sum(hist.values())
    best = max(hist.items(), key=lambda kv: (kv[1], -kv[0]))
    return best[0], best[1], best[1] / total if total else 0.0


# ============================== 当前上下文 ==============================

def _current_context(data, order):
    """
    返回用于预测下一期的上下文。
    order=1 -> (prev_state, None)
    order=2 -> (prev_state, prev2_state)
    """
    seq = _seq_from_data(data)
    if not seq:
        return None, None
    states = [coarse_state(v) for v in seq]
    if order == 2:
        if len(states) < 2:
            return states[-1], None
        return states[-1], states[-2]
    return states[-1], None


# ============================== 组盘定义（杀组/单组/双组） ==============================
#
# 四形态：0=小双 1=小单 2=大双 3=大单
#
# 常见盘口（可自由选择）：
#   dx  大小       : {小双,小单} vs {大双,大单}
#   ds  单双       : {小双,大双} vs {小单,大单}
#   dz  大小单双双组(对角线配对) : 盘A {大单 vs 小双} / 盘B {大双 vs 小单}
#   q4  四组单组   : 四组中押一组
#   sz  杀组       : 四组中杀一组（与 q4 互补）
#
# 双组盘的两条对角线：
#   DZ_PAIR_A = (小双, 大单)   互补对
#   DZ_PAIR_B = (小单, 大双)   互补对

DZ_PAIR_A = (0, 3)   # 小双 / 大单
DZ_PAIR_B = (1, 2)   # 小单 / 大双

# 预置组盘：code -> 描述（供前端下拉/条目分类）
GROUP_PLAYS = {
    "dx": {"name": "大小", "kind": "dual", "members": [[0, 1], [2, 3]]},
    "ds": {"name": "单双", "kind": "dual", "members": [[0, 2], [1, 3]]},
    "dz": {"name": "双组对角", "kind": "pair", "members": [list(DZ_PAIR_A), list(DZ_PAIR_B)]},
    "q4": {"name": "四组单组", "kind": "single", "members": [[0], [1], [2], [3]]},
    "sz": {"name": "杀组", "kind": "kill", "members": [[0], [1], [2], [3]]},
}


def pair_of_state(state):
    """返回该粗状态所属的对角双组盘名：'A' 或 'B'"""
    return "A" if state in DZ_PAIR_A else "B"


def _group_prob(probs, members):
    """给定各状态概率，返回某个组成员概率之和"""
    return sum(probs[i] for i in members)


def predict_group(probs, play="dz"):
    """
    基于四状态概率分布，按组盘口径产出结论。

    play:
      'dx' 大小     -> 大 / 小
      'ds' 单双     -> 单 / 双
      'dz' 双组对角 -> 盘A:大单|小双；盘B:大双|小单（取两条对角线里更稳的一条）
      'q4' 四组单组 -> 小双/小单/大双/大单
      'sz' 杀组     -> 杀X（杀概率最低的一组）

    返回 (text, confidence, detail)
    """
    n = 4
    probs = probs if len(probs) == n else [0.25] * n

    if play == "dx":
        p_big = probs[2] + probs[3]
        p_small = probs[0] + probs[1]
        if p_big >= p_small:
            return "大", p_big, {"小": round(p_small, 4), "大": round(p_big, 4)}
        return "小", p_small, {"小": round(p_small, 4), "大": round(p_big, 4)}

    if play == "ds":
        p_odd = probs[1] + probs[3]
        p_even = probs[0] + probs[2]
        if p_odd >= p_even:
            return "单", p_odd, {"单": round(p_odd, 4), "双": round(p_even, 4)}
        return "双", p_even, {"单": round(p_odd, 4), "双": round(p_even, 4)}

    if play == "dz":
        # 两条对角线各取组内最高概率状态，比较谁更集中（组内概率差更大者更"稳"）
        a_hi = max(DZ_PAIR_A, key=lambda i: probs[i])
        b_hi = max(DZ_PAIR_B, key=lambda i: probs[i])
        a_margin = abs(probs[DZ_PAIR_A[0]] - probs[DZ_PAIR_A[1]])
        b_margin = abs(probs[DZ_PAIR_B[0]] - probs[DZ_PAIR_B[1]])
        detail = {
            "盘A": {state_name(i): round(probs[i], 4) for i in DZ_PAIR_A},
            "盘B": {state_name(i): round(probs[i], 4) for i in DZ_PAIR_B},
        }
        if a_margin >= b_margin:
            # 盘A 两方：小双 / 大单
            other = DZ_PAIR_A[1] if a_hi == DZ_PAIR_A[0] else DZ_PAIR_A[0]
            # 组内两方归一：谁概率高押谁
            conf = probs[a_hi] / (probs[DZ_PAIR_A[0]] + probs[DZ_PAIR_A[1]] + 1e-9)
            # 展示：押的一端在前，被压的对角线一端在后，不加括号、不带内部代号
            text = state_name(other) + state_name(a_hi)
            return text, conf, detail
        else:
            other = DZ_PAIR_B[1] if b_hi == DZ_PAIR_B[0] else DZ_PAIR_B[0]
            conf = probs[b_hi] / (probs[DZ_PAIR_B[0]] + probs[DZ_PAIR_B[1]] + 1e-9)
            text = state_name(other) + state_name(b_hi)
            return text, conf, detail

    if play == "q4":
        best = max(range(4), key=lambda i: probs[i])
        return state_name(best), probs[best], {"单组": state_name(best)}

    if play == "sz":
        worst = min(range(4), key=lambda i: probs[i])
        return "杀" + state_name(worst), 1.0 - probs[worst], {"杀": state_name(worst)}

    best = max(range(4), key=lambda i: probs[i])
    return state_name(best), probs[best], {}


# ============================== 预测 ==============================

def markov_predict(data, type="dx", order=1, with_matrix=False):
    """
    马尔可夫预测。

    type: 'dx' 大小 | 'ds' 单双 | 'sz' 杀组
    order: 1 或 2
    with_matrix: 是否返回完整转移矩阵

    返回 dict:
    {
      ok, type, order, degraded, samples,
      state_probs: [p0,p1,p2,p3],
      predict_state, predict_state_name,
      predict_text,        # 大小/单双/杀组的可读结论
      confidence,          # 置信度 0~1
      best_sum,            # 条件最优和值
      best_sum_prob,
      safe_rate_hint,      # 基于历史的粗略命中提示
    }
    """
    seq = _seq_from_data(data)
    n = len(seq)
    degraded = n < MIN_SAMPLES

    trans = build_transition(data, order=order)
    prev1, prev2 = _current_context(data, order)

    if prev1 is None:
        # 完全无数据，退化为全局
        probs = trans["global_probs"]
        degraded = True
    elif degraded:
        # 冷启动：混合全局分布与局部计数（局部计数极少时靠全局兜底）
        probs = trans["global_probs"]
    else:
        if order == 2 and prev2 is None:
            probs = trans["global_probs"]
            degraded = True
        else:
            key = (prev2 * 4 + prev1) if order == 2 else prev1
            probs = trans["probs"][key]

    # 归一化保护
    s = sum(probs)
    if s <= 0:
        probs = [0.25] * 4
    else:
        probs = [p / s for p in probs]

    predict_state = max(range(4), key=lambda i: probs[i])
    confidence = probs[predict_state]
    big, odd = state_traits(predict_state)

    best_sum, best_cnt, best_p = best_sum_in_state(data, predict_state)

    # 类型化结论（统一走组盘口径）
    if type in ("dx", "ds", "dz", "q4", "sz"):
        predict_text, confidence, _detail = predict_group(probs, play=type)
    else:
        predict_text = state_name(predict_state)
        confidence = probs[predict_state]

    out = {
        "ok": True,
        "type": type,
        "order": order,
        "degraded": degraded,
        "samples": n,
        "state_probs": [round(p, 4) for p in probs],
        "predict_state": predict_state,
        "predict_state_name": state_name(predict_state),
        "predict_text": predict_text,
        "confidence": round(confidence, 4),
        "best_sum": best_sum,
        "best_sum_prob": round(best_p, 4),
        "best_sum_count": best_cnt,
        "last_he": seq[-1] if seq else None,
    }

    if with_matrix:
        out["transition"] = {
            "order": trans["order"],
            "counts": trans["counts"],
            "probs": [[round(x, 4) for x in r] for r in trans["probs"]],
            "totals": trans["totals"],
        }
        out["global_probs"] = [round(p, 4) for p in trans["global_probs"]]

    return out


# ============================== 判定与回测 ==============================

def _judge_one(he, ptype, pred):
    """单期命中判定，返回 True/False"""
    if he is None:
        return False
    big = "大" if he >= BIG_THRESHOLD else "小"
    odd = "单" if he % 2 else "双"
    if ptype == "dx":
        return pred == big
    if ptype == "ds":
        return pred == odd
    if ptype == "q4":
        # 单组：完全命中该四组之一
        return pred == state_name(coarse_state(he))
    if ptype == "dz":
        # 双组对角：pred 形如 "大单小双"（押的一端在前，被压一端在后）
        # 命中 = 实际落在「押的那一端」
        actual = state_name(coarse_state(he))
        pick = pred[:2] if len(pred) >= 2 else pred
        return actual == pick
    if ptype == "sz":
        # pred 形如 "杀小双"，命中 = 实际不是该组
        name = pred.replace("杀", "")
        return state_name(coarse_state(he)) != name
    return False


def _predict_point(seq_slice, ptype, order):
    """
    在给定历史切片上做一期预测，返回 predict_text
    seq_slice: 时间正序的和值列表
    构造与 data 同构的输入（最新在前）
    """
    rev = list(reversed(seq_slice))
    data = [{"he": v} for v in rev]
    r = markov_predict(data, type=ptype, order=order, with_matrix=False)
    return r["predict_text"], r


def markov_backtest(data, type="dx", rounds=300, min_train=50, order=1):
    """
    滚动无泄漏回测：
    对最近 rounds 个可预测点，每个点仅用其之前的数据训练，预测当期，对比实际。
    返回 {ok, type, order, rounds, hits, rate, baseline, edge, samples}
    """
    seq = _seq_from_data(data)
    n = len(seq)
    if n <= min_train + 1:
        return {
            "ok": False,
            "error": "样本不足：need > %d, got %d" % (min_train + 1, n),
            "type": type,
            "order": order,
        }

    start = max(min_train, 3)
    idxs = list(range(n - 1, start - 1, -1))[:rounds]

    hits = 0
    total = 0
    per_round = []

    for i in idxs:
        hist = seq[:i]                 # 严格只用 i 之前的数据
        actual = seq[i]
        pred, r = _predict_point(hist, type, order)
        if type == "sz":
            # 杀组：pred 形如 杀X，实际粗状态 != X 即安全
            name = pred.replace("杀", "")
            ok = state_name(coarse_state(actual)) != name
        else:
            ok = _judge_one(actual, type, pred)
        total += 1
        if ok:
            hits += 1
        per_round.append({
            "idx": i,
            "he": actual,
            "pred": pred,
            "hit": ok,
        })

    rate = hits / total if total else 0.0

    # 基线：各类盘口用「历史最多数类比例」做朴素基线
    m = len(seq)
    cnt_big = sum(1 for v in seq if v >= BIG_THRESHOLD)
    cnt_odd = sum(1 for v in seq if v % 2)
    cnt_state = [0, 0, 0, 0]
    for v in seq:
        cnt_state[coarse_state(v)] += 1
    if type == "sz":
        # 杀组：任一时刻有 3/4 粗状态不是被杀那组，朴素基线 0.75
        baseline = 0.75
    elif type == "dx":
        baseline = max(cnt_big, m - cnt_big) / m if m else 0.5
    elif type == "ds":
        baseline = max(cnt_odd, m - cnt_odd) / m if m else 0.5
    elif type == "dz":
        # 双组对角：先在两条对角线里挑组内多数更稳的一条，再取其多数类比例
        best = 0.0
        for pair in (DZ_PAIR_A, DZ_PAIR_B):
            sub = cnt_state[pair[0]] + cnt_state[pair[1]]
            if sub == 0:
                continue
            best = max(best, max(cnt_state[pair[0]], cnt_state[pair[1]]) / sub)
        baseline = best if best else 0.5
    elif type == "q4":
        baseline = max(cnt_state) / m if m else 0.25
    else:
        baseline = max(cnt_big, m - cnt_big) / m if m else 0.5

    return {
        "ok": True,
        "type": type,
        "order": order,
        "rounds": total,
        "hits": hits,
        "rate": round(rate, 4),
        "rate_pct": round(rate * 100, 2),
        "baseline": round(baseline, 4),
        "baseline_pct": round(baseline * 100, 2),
        "edge": round(rate - baseline, 4),
        "edge_pct": round((rate - baseline) * 100, 2),
        "min_train": min_train,
        "samples": n,
        "recent": per_round[:20],
    }


def backtest_all(data, rounds=300, min_train=50):
    """对 dx/ds/sz 三种类型 × 一阶/二阶 做全量回测对比"""
    res = {}
    for t in ("dx", "ds", "sz"):
        for o in (1, 2):
            key = "%s_order%d" % (t, o)
            res[key] = markov_backtest(data, type=t, rounds=rounds,
                                       min_train=min_train, order=o)
    return res


# ============================== 精简接口 ==============================

def quick_markov(type="dx", order=1, limit=500):
    """自动拉线上数据并给出精简预测结果"""
    if get_history is None:
        return {"ok": False, "error": "pc28_ai.get_history 不可用"}
    data = get_history(limit=limit)
    if not data:
        return {"ok": False, "error": "无开奖数据"}
    r = markov_predict(data, type=type, order=order, with_matrix=False)
    r["latest"] = data[0] if data else None
    r["history_count"] = len(data)
    return r


if __name__ == "__main__":
    import pprint
    r = quick_markov("dx", 1)
    pprint.pprint(r)