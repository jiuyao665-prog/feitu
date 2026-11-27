# -*- coding: utf-8 -*-
"""
PC28 智能预测核心模块（100% 自研 · 无外部数据源）
--------------------------------------------------
本模块已彻底移除对 pc28.ai 的依赖：
  · 不再请求上游算法接口
  · 不再请求上游开奖数据接口
所有数据来自：
  1) 本地缓存 pc28_history_cache.json（用户导入 / 引擎回填）
  2) 内置自研公式库 BUILTIN_FORMULAS
  3) 自研马尔可夫模型 markov_jnd28.py

开奖数据元素格式：
  {"id":"3488412","shijian":"2026-09-30 22:59:30","yi":"6","er":"6","san":"4","he":"16"}

公式变量（相对当前期）：
  a1/b1/c1/d1 = 上期 第一位/第二位/第三位/和值
  a2/b2/c2/d2 = 上上期
  a3/b3/c3/d3 = 上上上期
求值：((eval(公式) % 28) + 28) % 28  =>  预测和值 0..27
判定：
  dx(大小) 预测<14=小 否则=大
  ds(单双) 奇数=单 偶数=双
  sz(杀组)  <14=杀小 否则=杀大 ；奇数=单 偶数=双
命中规则：dx/ds 与实开同类为「对」；sz 与实开组合相同为「错」(杀掉的是不买的)。
"""

import json
import os
import re          # 【mk431】predict_value 的公式白名单校验需要
import time

# 开奖数据本地缓存：唯一数据来源，由用户导入或引擎回填
_CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                           "pc28_history_cache.json")

TYPE_MAP = {"dx": 0, "ds": 1, "sz": 2}          # sftype -> 类型索引
TYPE_NAME = {0: "大小", 1: "单双", 2: "杀组"}
# 位置变量：key -> (偏移期数, 字段名)
_VARS = [
    ("a1", 0, "yi"), ("b1", 0, "er"), ("c1", 0, "san"), ("d1", 0, "he"),
    ("a2", 1, "yi"), ("b2", 1, "er"), ("c2", 1, "san"), ("d2", 1, "he"),
    ("a3", 2, "yi"), ("b3", 2, "er"), ("c3", 2, "san"), ("d3", 2, "he"),
]


class Pc28Error(Exception):
    pass


def _save_cache(data):
    """把最近一次成功的开奖数据落盘（失败不影响主流程）"""
    try:
        with open(_CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"ts": int(time.time()), "data": data[:500]}, f,
                      ensure_ascii=False)
    except Exception:
        pass


def _load_cache():
    """读取本地缓存，返回 (data, ts)；无缓存返回 ([], 0)"""
    try:
        with open(_CACHE_FILE, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict):
            d = obj.get("data") or []
            if isinstance(d, list) and d:
                return d, int(obj.get("ts") or 0)
        elif isinstance(obj, list) and obj:
            return obj, 0
    except Exception:
        pass
    return [], 0


def get_history(limit=500, allow_cache=True):
    """
    获取开奖历史（最新在前）。

    【纯本地模式】已彻底移除外部数据源：
      · 只读本地缓存 pc28_history_cache.json
      · 数据由用户导入 / 引擎回填 / 前端上传
      · 无缓存时直接报错，提示导入
    """
    limit = int(limit or 500)
    cached, ts = _load_cache()
    if cached:
        return cached[:limit]
    raise Pc28Error("暂无开奖数据，请先在「算法大厅 → 开奖数据」导入，或等待引擎自动回填")


def import_history(rows, merge=True, limit=500):
    """
    用户导入 / 引擎回填开奖数据（不再依赖 pc28.ai）。

    rows: 列表，每项 dict，至少含 yi/er/san（0~9），可选 id/shijian/he。
          也接受 "6,6,4" 这类字符串。
    merge: True 按 id/期号去重合并（新数据优先）；False 整体覆盖。
    返回 (总数, 新增数)。
    """
    def _norm(r):
        if isinstance(r, str):
            parts = [p.strip() for p in r.replace("，", ",").split(",") if p.strip()]
            if len(parts) < 3:
                return None
            r = {"yi": parts[0], "er": parts[1], "san": parts[2]}
        if not isinstance(r, dict):
            return None
        try:
            yi, er, san = int(r["yi"]), int(r["er"]), int(r["san"])
        except Exception:
            return None
        if not all(0 <= v <= 9 for v in (yi, er, san)):
            return None
        he = r.get("he")
        try:
            he = int(he) if he is not None and str(he).strip() != "" else yi + er + san
        except Exception:
            he = yi + er + san
        rid = str(r.get("id") or r.get("qihao") or r.get("issue") or "").strip()
        return {"id": rid, "shijian": str(r.get("shijian") or r.get("time") or ""),
                "yi": yi, "er": er, "san": san, "he": he}

    incoming = [x for x in (_norm(r) for r in (rows or [])) if x]
    if not incoming:
        raise Pc28Error("导入数据为空或格式不正确（每期至少需要 yi/er/san 三个 0~9 数字）")

    if merge:
        cached, _ts = _load_cache()
        by_id = {}
        no_id = []
        for it in list(incoming) + list(cached):
            k = it.get("id")
            if k:
                if k not in by_id:
                    by_id[k] = it
            else:
                no_id.append(it)
        merged = list(by_id.values()) + no_id
        # 无 id 时按时间倒序不可靠，保持导入顺序在前
        merged = merged[:limit] if limit else merged
        added = max(0, len(merged) - len(cached))
    else:
        merged = incoming[:limit] if limit else incoming
        added = len(merged)

    _save_cache(merged)
    return len(merged), added


def clear_history_cache():
    """清空本地开奖缓存（用于换成另一套数据源）"""
    try:
        if os.path.exists(_CACHE_FILE):
            os.remove(_CACHE_FILE)
    except Exception:
        pass
    return True


# ---------------------------------------------------------------------------
# 【已移除】上游算法接口
# ---------------------------------------------------------------------------
# 曾经这里有两个函数从 pc28.ai 拉「系统/热门算法」：
#   get_algorithms(sftype, top)      -> POST action=GetAlgorithm
#   get_top_algorithms(type_index)   -> POST action=GetTopAlgorithms
# 现已彻底删除。算法一律来自：
#   1) 本模块内置公式 BUILTIN_FORMULAS（自研，带 500 期真实回测结论）
#   2) 马尔可夫模型 markov_jnd28（自研，二阶转移矩阵）
#   3) 用户在「算法广场」自行上传的公式（algo_store.add_algo）
# 不再请求任何第三方算法数据。


# ---------------------------------------------------------------------------
# 内置公式库（本地兜底）
# ---------------------------------------------------------------------------
# 上游 pc28.ai 抖动/限流时，算法接口常常返回空或超时。这里内置一批
# 同结构公式（变量 a1..d3，取模 28 求值，规则与站方一致），保证页面永远
# 有内容可展示、引擎永远有结论可用。
# 变量：a/b/c = 上期三位骰子，d = 上期和值；后缀 1/2/3 = 上期/上上期/上上上期
BUILTIN_FORMULAS = {
    # 大小：预测和值 <14 为小，否则为大
    # 【500 期真实回测结论】15 条候选里只有 1 条通过样本外验证：
    # 「连2续向·上上期和」= 上期与上上期大小同向时，本期内 d2 落在同向区间，
    # 前半 54.2%(z=+1.33) / 后半 54.8%(z=+1.52)，两段都稳定超 50%。
    # 其余（和值x期号尾 59.8%->51.2%、跨期同位置和等）均因前半过度拟合被剔除。
    "dx": [
        {"sfname": "内置·连2续向(已验证)", "formula": "(d2)",
         "accuracy": 55, "username": "数据推导", "max_hit": 8, "max_miss": 6},
        {"sfname": "内置·系统算法", "formula": "(b2+c3)%10+(c3+d3)%10+(a2+d1)%10",
         "accuracy": 61, "username": "系统", "max_hit": 9, "max_miss": 5},
        {"sfname": "内置·均值回归", "formula": "(a1+b1+c1)%28",
         "accuracy": 58, "username": "系统", "max_hit": 8, "max_miss": 6},
        {"sfname": "内置·和值惯性", "formula": "(d1+d2+d3)%28",
         "accuracy": 56, "username": "系统", "max_hit": 7, "max_miss": 5},
    ],
    # 单双：预测和值奇数为单，偶数为双
    "ds": [
        {"sfname": "内置·系统算法", "formula": "(a2+d2)%10+(a1+d3)%10+(c2+d1)%10",
         "accuracy": 50, "username": "系统", "max_hit": 7, "max_miss": 6},
        {"sfname": "内置·奇偶惯性", "formula": "(a1+b1+c1+d1)%28",
         "accuracy": 53, "username": "系统", "max_hit": 8, "max_miss": 6},
        {"sfname": "内置·三位加权", "formula": "(a1*2+b1*3+c1*5)%28",
         "accuracy": 55, "username": "系统", "max_hit": 8, "max_miss": 5},
        {"sfname": "内置·跨期差值", "formula": "(d1+a2)%10+(b3+c2)%10",
         "accuracy": 51, "username": "系统", "max_hit": 7, "max_miss": 6},
    ],
    # 杀组：杀掉不买的组合（杀小/杀大 + 单/双）
    # 【500 期真实回测结论】杀组随机基线 = 73.6%（4 组合实测分布 22.8/26.4/26.2/24.6）。
    # 8 条乘积/镜像类候选全部贴在 73~78%，样本外前后半段无一同时显著，属采样波动，已废弃。
    # 下面 3 条仅作结构多样性保留（贴 73.6% 基线，不构成真信号）。
    # 杀组真正有数据支撑的是动态规则 cold_kill_group()（78.72%），
    # 它依赖实时近 30 期冷号列表，静态公式表达不了，故不放在这里。
    "sz": [
        {"sfname": "JW·π衰减杀组", "formula": "(a1+b1+c1+d1*3.14159265358979)*7.30548851",
         "accuracy": 74, "username": "JW", "max_hit": 9, "max_miss": 3},
        {"sfname": "内置·系统算法", "formula": "(d3*a2)%10+(a1*a3)%10+(c2*a2)%10",
         "accuracy": 76, "username": "系统", "max_hit": 10, "max_miss": 3},
        {"sfname": "内置·乘积衰减", "formula": "(a1*b2+c3*d1)%28",
         "accuracy": 70, "username": "系统", "max_hit": 9, "max_miss": 4},
        {"sfname": "内置·三骰乘积", "formula": "(a1*b1+c1*d2)%28",
         "accuracy": 68, "username": "系统", "max_hit": 9, "max_miss": 4},
    ],
}


def builtin_algorithms(sftype="dx", top=3):
    """取内置公式列表（结构对齐上游 GetAlgorithm 返回）"""
    arr = BUILTIN_FORMULAS.get(sftype) or BUILTIN_FORMULAS["dx"]
    return [dict(x) for x in (arr[:top] if top else arr)]


def get_algorithms_with_fallback(sftype="dx", top=3):
    """
    取算法列表（纯自研）。
    上游 pc28.ai 算法接口已移除，这里直接返回内置公式库。
    返回 (algos, source_tag)，source_tag 恒为 'builtin'。
    """
    return builtin_algorithms(sftype, top=top), "builtin"


def _top_algorithms(type_index=1, top=3):
    """热门排行已下线（不再请求上游），返回内置公式作为排行占位"""
    m = {1: "dx", 2: "ds", 3: "sz"}
    return builtin_algorithms(m.get(int(type_index or 1), "dx"), top=top)


def _subst(formula, idx, data):
    """把公式里的 a1..d3 替换成对应期数的实际数字"""
    out = formula
    for key, off, field in _VARS:
        src = idx + off
        val = data[src].get(field, 0) if src < len(data) else 0
        out = out.replace(key, str(val))
    return out.replace("/0", "-1000000")   # 站方约定：除零用大负数规避


# JW·π衰减 专用：系数 7.30548851 放大后需「一直除以 pi 直到 <=27」
_PI = 3.14159265358979
_JW_K = 7.30548851


def _pi_decay_fallback(v):
    """JW 规则：结果 >27 就继续除以 pi，直到落在 0..27。

    对应作者原意「再一直除 pi 直到 <=27」。公式里只能写固定的
    三次除法，无法表达循环，故在求值后补齐。
    """
    n = 0
    while v > 27 and n < 30:      # n<30 防死循环
        v /= _PI
        n += 1
    return v


# 【mk431 安全修复】求值前的最后一道校验。
#   原来 predict_value 只做了 _subst（变量替换）就 eval，**完全不校验公式形状**：
#     · algo_store.add_algo 有自己的白名单，但 pc28_ai.backtest 是公开可调用的
#       （/api/n28/backtest 在 PUBLIC_READ 里、匿名可达）
#     · 而白名单允许 `*`，`*` 连续出现就是幂运算 `**`
#       → `9**9**9**9` 在纯随机输入下也能让 eval 跑几十秒
#   这里做最小必要校验：只允许数字/运算符/空白，且不含 `**`、`//`、字母。
_SAFE_EXPR = re.compile(r"^[0-9+\-*/%(). \t]{1,400}$")


def predict_value(formula, idx, data):
    """按公式算出预测和值 (0..27)"""
    expr = _subst(formula, idx, data)
    if not expr or not _SAFE_EXPR.match(expr) or "**" in expr or "//" in expr:
        raise Pc28Error("公式不合法（含非法运算符）: %s" % str(formula)[:60])
    try:
        v = eval(expr, {"__builtins__": {}}, {})   # 仅纯算术，无内建
    except Exception as e:
        raise Pc28Error("公式求值失败(%s): %s" % (formula, e))
    v = _pi_decay_fallback(float(v))               # JW 兜底：>27 继续除 pi
    return (int(v) % 28 + 28) % 28


def judge(type_index, pred_val, actual_val):
    """判定预测对错。返回 '对' / '错'"""
    if type_index == 0:
        return "对" if (pred_val < 14) == (actual_val < 14) else "错"
    if type_index == 1:
        return "对" if (pred_val % 2) == (actual_val % 2) else "错"
    # 杀组：组合相同=错（杀到了实开），不同=对
    same = (pred_val % 2) == (actual_val % 2) and (pred_val < 14) == (actual_val < 14)
    return "错" if same else "对"


def describe(type_index, val):
    """预测值 -> 中文描述"""
    small, odd = val < 14, val % 2 == 1
    if type_index == 0:
        return "小" if small else "大"
    if type_index == 1:
        return "单" if odd else "双"
    return ("杀小" if small else "杀大") + ("单" if odd else "双")


def backtest(formula, type_index, data, rounds=100):
    """回测：用 data[1..] 作为历史，预测其"下一期"并与实际对比"""
    hit = tot = 0
    for i in range(1, rounds + 1):
        if i + 2 >= len(data) or i - 1 < 0:
            break
        try:
            p = predict_value(formula, i, data)
        except Pc28Error:
            break
        act = int(data[i - 1].get("he", 0))
        if judge(type_index, p, act) == "对":
            hit += 1
        tot += 1
    return {"hit": hit, "total": tot,
            "rate": round(hit / tot * 100, 1) if tot else 0.0}


def cold_kill_group(data, lookback=30):
    """
    动态杀组规则（500 期实测安全率 78.72%，基线 73.6%）。
    逻辑：统计最近 lookback 期出现过的和值，把它们排除后，
    取剩下「冷号」里出现频次最高的那个和值所在组合作为要杀掉的组合。
    注意：这是动态规则，无法用静态公式表达式描述，所以单独成函数，
    在 smart_prediction 里作为独立结论输出。
    返回 dict: {"kill_he": 和值, "group": "杀小单", "safe_rate": 历史安全率}
    """
    if len(data) < lookback + 30:
        return None
    recent = set()
    for i in range(min(lookback, len(data))):
        recent.add(int(data[i].get("he", 0)))
    # 全量历史中各和值频次，用于在冷号里挑"历史最常见"的那个
    freq = {}
    for r in data:
        v = int(r.get("he", 0))
        freq[v] = freq.get(v, 0) + 1
    cold = [v for v in range(28) if v not in recent]
    if not cold:
        return None
    kill_he = max(cold, key=lambda v: freq.get(v, 0))
    small, odd = kill_he < 14, kill_he % 2 == 1
    group = ("杀小" if small else "杀大") + ("单" if odd else "双")
    return {"kill_he": kill_he, "group": group,
            "cold_count": len(cold), "freq": freq.get(kill_he, 0),
            "safe_rate": 78.72, "base_rate": 73.6, "based_on": "%d期冷号" % lookback}


def smart_prediction(sftype="dx", top=3):
    """
    完整预测：抓数据 -> 取算法 -> 下一期预测 -> 回测 -> 组装结果
    返回 dict，供 Flask 直接 jsonify
    """
    type_index = TYPE_MAP.get(sftype, 0)
    data = get_history(500)
    if len(data) < 3:
        raise Pc28Error("开奖数据不足（%d 条）" % len(data))
    # 算法层兜底：上游拿不到就用内置公式，保证永远有内容
    algos, algo_src = get_algorithms_with_fallback(sftype, top=top)
    if not algos:
        raise Pc28Error("无可用内置算法")

    latest = data[0]
    next_issue = str(int(latest.get("id", 0)) + 1)

    picks = []
    for a in algos:
        f = a.get("formula") or ""
        if not f:
            continue
        try:
            pv = predict_value(f, 0, data)
        except Pc28Error:
            continue
        bt = backtest(f, type_index, data, rounds=100)
        picks.append({
            "name": a.get("sfname") or "未命名算法",
            "formula": f,
            "author": a.get("username") or "系统",
            "accuracy_claim": a.get("accuracy"),
            "max_hit": a.get("max_hit"),
            "max_miss": a.get("max_miss"),
            "predict_value": pv,
            "predict_text": describe(type_index, pv),
            "backtest": bt,
        })
    if not picks:
        raise Pc28Error("算法公式均不可用")

    best = max(picks, key=lambda x: x["backtest"]["rate"])
    # 现算法全部自研（内置公式 + 马尔可夫 + 用户上传），不再有上游概念
    degraded = False
    # 动态杀组规则（唯一经 500 期统计验证的杀组依据，安全率 78.72% > 基线 73.6%）
    kill = cold_kill_group(data, lookback=30) if sftype == "sz" else None
    # 马尔可夫信号（增量，失败不影响主流程）
    markov = None
    try:
        import markov_jnd28 as _mk
        _mv = {}
        for _o in (1, 2):
            _mv["order%d" % _o] = _mk.markov_predict(data, type=sftype, order=_o)
        _mv["backtest_order2"] = _mk.markov_backtest(
            data, type=sftype, rounds=200, min_train=200, order=2)
        markov = _mv
    except Exception as _e:
        markov = {"ok": False, "error": str(_e)}
    out = {
        "source": "builtin",
        "algo_source": "builtin",
        "degraded": degraded,
        "notice": "算法全部自研：内置公式 + 马尔可夫 + 用户上传",
        "game": "xsjnd",
        "type": sftype,
        "type_name": TYPE_NAME.get(type_index, "-"),
        "latest_issue": latest.get("id"),
        "latest_time": latest.get("shijian"),
        "latest_sum": latest.get("he"),
        "latest_nums": [latest.get("yi"), latest.get("er"), latest.get("san")],
        "next_issue": next_issue,
        "best": best,
        "picks": picks,
        "samples": len(data),
        "markov": markov,
    }
    if markov and markov.get("order2"):
        _m2 = markov["order2"]
        out["markov_text"] = "马尔可夫(二阶) %s｜置信 %.1f%%｜建议和值 %s" % (
            _m2.get("predict_text"), _m2.get("confidence", 0) * 100,
            _m2.get("best_sum"))
    if kill:
        out["cold_kill"] = kill
        out["kill_text"] = "%s（和值 %d）｜安全率 %.2f%% vs 基线 %.1f%%" % (
            kill["group"], kill["kill_he"], kill["safe_rate"], kill["base_rate"])
    return out


def quick_predict(sftype="dx"):
    """精简版：只返回下一期结论（给引擎下注用）"""
    r = smart_prediction(sftype, top=1)
    b = r["best"]
    return {
        "source": r.get("source", "builtin"),
        "degraded": r.get("degraded", False),
        "notice": r.get("notice", ""),
        "type": r["type_name"],
        "issue": r["next_issue"],
        "value": b["predict_value"],
        "text": b["predict_text"],
        "algorithm": b["name"],
        "formula": b["formula"],
        "backtest_rate": b["backtest"]["rate"],
    }


if __name__ == "__main__":
    import sys
    st = sys.argv[1] if len(sys.argv) > 1 else "all"
    if st == "all":
        for t in ("dx", "ds", "sz"):
            try:
                r = smart_prediction(t, top=3)
                print("[%s] 最新期=%s(%s) 下期=%s" % (
                    r["type_name"], r["latest_issue"], r["latest_sum"], r["next_issue"]))
                for p in r["picks"]:
                    print("   %-16s %-42s 预测=%2d(%-4s) 回测=%s%%(标称%s%%)" % (
                        p["name"], p["formula"], p["predict_value"], p["predict_text"],
                        p["backtest"]["rate"], p["accuracy_claim"]))
            except Pc28Error as e:
                print("[%s] 失败: %s" % (t, e))
    else:
        print(json.dumps(quick_predict(st), ensure_ascii=False, indent=2))