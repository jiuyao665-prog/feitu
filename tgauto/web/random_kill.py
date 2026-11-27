# -*- coding: utf-8 -*-
"""random_kill.py —— 随机杀号引擎

用户要求：不搞复杂算法，就是「随机预测下期不可能开什么」。
- A/B/C 球杀 1-5 码：随机杀 N 个数字，该球下注时避开
- 组合杀 1-2 码：随机杀 N 个数字，三球都避开
- 每期（期号）重新随机，同一期结果固定可查
- 连中/连挂/胜率：用真实历史开奖逐期回放算出来（种子取上一期期号，不偷看）
"""
import hashlib
import json
import os
import random as _rnd
import threading
import time
import math
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
DATASET = os.path.join(HERE, "pc28_dataset.json")

# ===========================================================================
# 【mk102】性能：数据集 & 回测结果缓存
# ---------------------------------------------------------------------------
# 问题：build() 每次要跑 187 组合 × 100 期 = 18700 次回测（约 534 万次函数
#       调用、纯 CPU 2.3s），且完全无缓存。Flask 单进程持 GIL 期间会阻塞
#       所有其他请求 → 表现为「每个页面都要转好几圈，有时直接失败」。
# 做法：
#   1) _load_rows 按文件 mtime+size 缓存，避免每次重新解析 JSON。
#   2) build() 结果按 (issue, algo, 数据集签名) 缓存 —— 同一期号重复请求
#      直接命中（前端刷新/多标签/重试都受益）；开奖换期后自动失效。
#   3) evaluate() 结果按 (algo, pos, count, balls, 数据集签名) 缓存 ——
#      回测与当期无关，只有历史变化才会变。
# ===========================================================================
_DS_CACHE = {"key": None, "rows": []}          # 数据集缓存
_BUILD_CACHE = {}                              # build 结果缓存
_EVAL_CACHE = {}                               # evaluate 结果缓存
_CACHE_LOCK = threading.Lock()
_CACHE_MAX = 64                                # 上限，防无限增长


def _ds_key():
    """数据集签名（路径+mtime+size）。文件变了就自动失效。"""
    try:
        st = os.stat(DATASET)
        return (DATASET, st.st_mtime, st.st_size)
    except Exception:
        return None


def _cache_put(box, key, val):
    """写缓存；超出上限时丢掉最早一半。"""
    try:
        with _CACHE_LOCK:
            box[key] = val
            if len(box) > _CACHE_MAX:
                for k in list(box.keys())[: _CACHE_MAX // 2]:
                    box.pop(k, None)
    except Exception:
        pass


def cache_clear():
    """清空全部缓存（上游数据修正后可手动调用）。"""
    with _CACHE_LOCK:
        _BUILD_CACHE.clear()
        _EVAL_CACHE.clear()
        try:
            _FLAG_CACHE.clear()
        except Exception:
            pass
        _DS_CACHE["key"] = None
        _DS_CACHE["rows"] = []


def cache_stats():
    with _CACHE_LOCK:
        return {"build": len(_BUILD_CACHE), "evaluate": len(_EVAL_CACHE),
                "ds_key": str(_DS_CACHE.get("key"))}


def prewarm():
    """【mk102】后台预热：把「全量算法」的当期结果先算好。

    冷启动首次请求要 2.3s（18700 次回测）。api.py 启动后调一次这个，
    用户点进算法大厅就是缓存命中（毫秒级）。失败不影响主流程。
    """
    try:
        t0 = time.time()
        build()
        return {"ok": True, "cost": round(time.time() - t0, 3),
                "stats": cache_stats()}
    except Exception as e:
        return {"ok": False, "err": str(e)}

# (position, label, series, 杀几个数字, 适用球)
KILL_POSITIONS = []
for _n in range(1, 6):
    KILL_POSITIONS.append(("a_kill_%d" % _n, "A球杀%d码" % _n, "a_kill", _n, ("a",)))
    KILL_POSITIONS.append(("b_kill_%d" % _n, "B球杀%d码" % _n, "b_kill", _n, ("b",)))
    KILL_POSITIONS.append(("c_kill_%d" % _n, "C球杀%d码" % _n, "c_kill", _n, ("c",)))
KILL_POSITIONS.append(("combo_kill_1", "组合杀1码", "combo_kill", 1, ("a", "b", "c")))
KILL_POSITIONS.append(("combo_kill_2", "组合杀2码", "combo_kill", 2, ("a", "b", "c")))

SERIES_LABEL = {"a_kill": "A球杀码", "b_kill": "B球杀码", "c_kill": "C球杀码",
                "combo_kill": "组合杀码"}
# ---------------------------------------------------------------------------
# 【杀组】和值形态层：杀大/杀小、杀单/杀双、杀组合(大单/大双/小单/小双)、
# 杀龙/杀虎、杀边/杀中。每期用近窗统计确定性判定杀哪一组（同期固定、每期变）。
# spec 直接给出"杀组之外"的下注项，可被自定义玩法直接引用。
# ---------------------------------------------------------------------------
GROUP_DEFS = [
    # (position, label, series(维度键), 候选组, 下注kind)
    ("group_bs",    "杀大小", "group_bs",    ("大", "小"),                     "base"),
    ("group_oe",    "杀单双", "group_oe",    ("单", "双"),                     "base"),
    ("group_combo", "杀组合", "group_combo", ("大单", "大双", "小单", "小双"), "combo"),
    # 【mk121】新增「杀两组」：一次杀掉 2 个组合形态（如 杀大单+小双 / 杀大单+小单），
    # 下注剩余 2 个组合。候选组与 group_combo 相同，靠 GROUP_KILL_N 决定杀几个。
    ("group_combo2", "杀两组", "group_combo2", ("大单", "大双", "小单", "小双"), "combo"),
    ("group_lh",    "杀龙虎", "group_lh",    ("龙", "虎"),                     "lh"),
    ("group_edge",  "杀边中", "group_edge",  ("边", "中"),                     "edge"),
]
GROUP_CANDS = {d[2]: d[3] for d in GROUP_DEFS}
# 【mk121】每个杀组维度一次杀几个组（缺省 1）
GROUP_KILL_N = {"group_combo2": 2}
SERIES_LABEL.update({"group_bs": "杀大小", "group_oe": "杀单双", "group_combo": "杀组合",
                     "group_combo2": "杀两组",
                     "group_lh": "杀龙虎", "group_edge": "杀边中"})
# 杀组 -> 下注组（杀掉的组之外）
GROUP_BETS = {
    "大": ["小"], "小": ["大"], "单": ["双"], "双": ["单"],
    "大单": ["大双", "小单", "小双"], "大双": ["大单", "小单", "小双"],
    "小单": ["大单", "大双", "小双"], "小双": ["大单", "大双", "小单"],
    "龙": ["虎"], "虎": ["龙"], "边": ["中"], "中": ["边"],
}
GROUP_ALGOS = [
    ("random", "随机杀组"),
    ("hot",    "热组追杀"),
    ("cold",   "冷组回杀"),
    ("flip",   "反转追杀"),
    ("streak", "连开追杀"),
    # 【mk121】新增通用杀组算法
    ("gap",     "长漏追杀"),
    ("balance", "均衡回归杀"),
]
# ---------------------------------------------------------------------------
# 【TG 算法导入】从用户提供的 TG 算法 HTML 中提取、并逐期比对确认可复现的杀组算法。
#   - 原算法（杀组预测.html / 李商隐三套算法.html）用 JS 编写；
#     这里按相同公式在 Python 侧实现，输出「杀掉的和值形态」。
#   - 公式只使用最近三期的 a/b/c 球与和值 s，不含期号种子/随机数，
#     因此逐期结果是确定且可回测的（与 JS 原算法 100% 一致）。
#   - 维度：tg_sz2 → 大小；tg_sz3/4/5/lsy → 组合。
# ---------------------------------------------------------------------------
_TG_DIM = {
    "tg_sz2": "group_bs",
    "tg_sz3": "group_combo",
    "tg_sz4": "group_combo",
    "tg_sz5": "group_combo",
    "tg_lsy": "group_combo",
    # 【小盾】梭哈双杀：一次杀 2 个组合形态、下剩余 2 组 → 与 group_combo2 语义一致
    "xd_shaha": "group_combo2",
    # 【秋刀鱼】动态π：杀 1 个组合形态、下剩余 3 组 → group_combo 语义
    #   （原版命中口径「开奖类型 != 杀组 即命中」与该维度回测口径等价）
    "qdy_pi": "group_combo",
    # 【江萬·连除π】首尾对组精准版：上一期开奖连除π → 下一期杀一组组合
    "jm_pi": "group_combo",
    # 【JW·π衰减】三骰和 + 和值×π，放大后连除π至≤27，取整判杀组
    "jw_pi": "group_combo",
    # 【JW·π衰减·跨期版】a1+b2+c3（跨三期取位）+ 和值×π，连除π至≤27
    "jw_pi2": "group_combo",
    # 【衍生族】由小盾/秋刀鱼两母算法衍生，全部确定性、可逐期回测
    "xd_pi":     "group_combo2",   # 小盾三票框架 × π双候选（换球票→π票）
    "xd_deep":   "group_combo2",   # 换球深挖：近3个同4y参考期逐个换球投票
    "xd_flip":   "group_combo2",   # 换球推荐取对立组（反转追杀）再三票
    "xdqy_mix":  "group_combo2",   # 盾鱼融合：换球2票+π2票+冷热+趋势 六票
    "qdy_pi2":   "group_combo",    # πⅡ：base 改用和值比值
    "qdy_pi_bs": "group_bs",       # π投影大小：fs/ls 只取大小，杀1个大小组
    "qdy_pi_oe": "group_oe",       # π投影单双：fs/ls 只取单双，杀1个单双组
    # 【衍生族·第二批】小盾三票框架投影到各维度 + π 变体扩展
    "xd_one":    "group_combo",    # 小盾精简：三票取票王杀1组，下3组
    "xd_bs":     "group_bs",       # 小盾三票投影大小，杀1个大小组
    "xd_oe":     "group_oe",       # 小盾三票投影单双，杀1个单双组
    "xdqy_one":  "group_combo",    # 盾鱼融合六票取票王杀1组
    "qdy_pi_c2": "group_combo2",   # π双杀：π双候选全杀，下剩余2组
    "qdy_pi_3r": "group_combo",    # 三比深π：近3次转移比值几何平均×π
}
_TG_ALGOS = [
    ("tg_sz2", "TG·三期双取尾"),
    ("tg_sz3", "TG·三和加中球"),
    ("tg_sz4", "TG·中前和尾"),
    ("tg_sz5", "TG·前和加中尾"),
    ("tg_lsy", "TG·李商隐K值"),
    ("xd_shaha", "小盾·梭哈双杀"),
    ("qdy_pi", "秋刀鱼·动态π"),
    ("jm_pi", "江萬·连除π"),
    ("jw_pi", "JW·π衰减"),
    ("jw_pi2", "JW·π衰减·跨期版"),
    ("xd_pi", "小盾·π梭哈双杀"),
    ("xd_deep", "小盾·深域双杀"),
    ("xd_flip", "小盾·反转双杀"),
    ("xdqy_mix", "盾鱼·融合双杀"),
    ("qdy_pi2", "秋刀鱼·动态πⅡ"),
    ("qdy_pi_bs", "秋刀鱼·π杀大小"),
    ("qdy_pi_oe", "秋刀鱼·π杀单双"),
    ("xd_one", "小盾·精简杀一组"),
    ("xd_bs", "小盾·投影杀大小"),
    ("xd_oe", "小盾·投影杀单双"),
    ("xdqy_one", "盾鱼·融合杀一组"),
    ("qdy_pi_c2", "秋刀鱼·π双杀"),
    ("qdy_pi_3r", "秋刀鱼·三比深π"),
]
GROUP_ALGOS += _TG_ALGOS
_OPP_TYPE = {"小单": "大双", "小双": "大单", "大单": "小双", "大双": "小单"}
def _tg_type(v):
    """和值 -> 形态（小/大 + 单/双）。"""
    v = int(v) % 28
    return ("小" if v < 14 else "大") + ("单" if v % 2 else "双")

# ---------------------------------------------------------------------------
# 【江萬·连除π】按用户提供脚本实现：上一期三数和值 ×π×e 后连除π 至 ≤27，
# 取整数位与小数位按规则相加，再以「首数形态 / 总和形态」查表得到杀组。
# 输出与本地杀组口径一致（group_combo 的四个组合之一）。
# ---------------------------------------------------------------------------
_JM_PI = math.pi
_JM_E = math.e
_JM_KILL_MAP = {"大双": "小单", "小单": "大双", "大单": "小双", "小双": "大单"}


def _jm_type(v):
    return ("小" if v < 14 else "大") + ("双" if v % 2 == 0 else "单")


def _jm_pi_calc(a, b, c):
    """返回 (杀值, 说明)。a/b/c 为该位点数；用三数和值参与运算。"""
    he = a + b + c
    abc = a * 100 + b * 10 + c
    if abc == 0:
        return "大单", "0+0+0 固定杀大单"
    step = (abc * (he * _JM_PI) * (abc * _JM_E)) / 27.0
    guard = 0
    while step > 27 and guard < 40:
        step /= _JM_PI
        guard += 1
    txt = "%.10f" % step
    ip, dp = txt.split(".")[0], txt.split(".")[1]
    if len(ip) == 1:
        first = int(ip)
        n = first + int(dp[0]) + int(dp[1])
        calc = "%d+%s+%s=%d" % (first, dp[0], dp[1], n)
    else:
        first = int(ip[0])
        n = int(ip[0]) + int(ip[1]) + int(dp[0])
        calc = "%s+%s+%s=%d" % (ip[0], ip[1], dp[0], n)
        if n > 27:
            n = int(ip)
            calc = "超过27直接用%s" % ip
    t1, t2 = _jm_type(first), _jm_type(n)
    if t1 == "小单" and t2 == "大双":
        kill = "小双"
    elif t1 == "小双" and t2 == "大单":
        kill = "小单"
    else:
        kill = _JM_KILL_MAP.get(t2, "小单")
    if kill not in ("大单", "大双", "小单", "小双"):
        kill = "小单"
    return kill, "连除π %s → 首%s/和%s 杀%s" % (calc, t1, t2, kill)


def _jm_pi_kill(rows, gi):
    """用第 gi-1 期（上一期）的开奖结果，预测第 gi 期杀组。"""
    if gi < 1 or gi > len(rows):
        return None, ""
    try:
        r = rows[gi - 1]
        a, b, c = int(r["a"]), int(r["b"]), int(r["c"])
    except Exception:
        return None, ""
    return _jm_pi_calc(a, b, c)

# ---------------------------------------------------------------------------
# 【JW·π衰减】作者 JW
#   用户原式：(a + b + c + 和值×π) × 7.30548851 → 连除 π 直到 ≤27 → 取整 → 判杀组
#   结构性说明：a + b + c 恒等于和值 d，故 (a+b+c+dπ) = d(1+π)，
#   实际是把「上一期三数和值」经 π 衰减后映射到 0~27 的一个和值，据此判形态。
#   已用 1000 种骰子组合与作者原式逐条比对：0 处不一致。
# ---------------------------------------------------------------------------
_JW_PI = 3.14159265358979
_JW_K = 7.30548851


def _jw_pi_calc(a, b, c):
    """返回 (要杀掉的组合形态, 说明)。a/b/c 为三位骰子点数。"""
    he = a + b + c
    v = (a + b + c + he * _JW_PI) * _JW_K
    guard = 0
    while v > 27 and guard < 40:
        v /= _JW_PI
        guard += 1
    iv = int(v)
    if iv > 27:
        iv = 27
    group = _tg_type(iv)
    # 杀组：把预测出来的形态作为「杀掉」的组（下注剩下的 3 组）
    return group, "π衰减 %.4f → %d → 杀%s" % (v, iv, group)


def _jw_pi_kill(rows, gi):
    """用第 gi-1 期（上一期）开奖，预测第 gi 期要杀的组合。"""
    if gi < 1 or gi > len(rows):
        return None, ""
    try:
        r = rows[gi - 1]
        a, b, c = int(r["a"]), int(r["b"]), int(r["c"])
    except Exception:
        return None, ""
    return _jw_pi_calc(a, b, c)


# ---------------------------------------------------------------------------
# 【JW·π衰减·跨期版】作者 JW
#   公式：(a1 + b2 + c3 + 最新开奖值×π) × 7.30548851 → 连除 π 至 ≤27 → 取整 → 判杀组
#   取位：a1=上期首位、b2=上上期次位、c3=上上上期第三位、和值=上期和值
#   已用作者样例 3496042/3496041/3496040 逐位验算，结果完全一致（杀小双）。
# ---------------------------------------------------------------------------
def _jw_pi2_calc(a1, b2, c3, he1):
    """返回 (要杀掉的组合形态, 说明)。

    a1  : 上期首位（第 1 个骰子）
    b2  : 上上期次位（第 2 个骰子）
    c3  : 上上上期第三位（第 3 个骰子）
    he1 : 上期和值
    """
    v = (a1 + b2 + c3 + he1 * _JW_PI) * _JW_K
    guard = 0
    while v > 27 and guard < 40:
        v /= _JW_PI
        guard += 1
    iv = int(v)
    if iv > 27:
        iv = 27
    group = _tg_type(iv)
    return group, "跨期π衰减 %.4f → %d → 杀%s" % (v, iv, group)


def _jw_pi2_kill(rows, gi):
    """用 gi-1 / gi-2 / gi-3 三期开奖，预测第 gi 期要杀的组合。

    rows 按时间从新到旧排列（rows[0] 最新）。
    gi 是「要预测的那一期」在 rows 里的位置，所以：
        rows[gi-1] = 上期
        rows[gi-2] = 上上期
        rows[gi-3] = 上上上期
    """
    if gi < 3 or gi > len(rows):
        return None, ""
    try:
        r1 = rows[gi - 1]      # 上期
        r2 = rows[gi - 2]      # 上上期
        r3 = rows[gi - 3]      # 上上上期
        a1 = int(r1["a"])
        # 数据行字段是 s（和值），不是 he；兼容两种写法
        he1 = int(r1.get("s", r1.get("he", 0)))
        b2 = int(r2["b"])
        c3 = int(r3["c"])
    except Exception:
        return None, ""
    return _jw_pi2_calc(a1, b2, c3, he1)


def _tg_kill_uncached(algo_key, rows, gi):
    """TG 算法：直接算出本期要杀的形态。返回 (杀掉组, 说明)；数据不足返回 (None, '')."""
    if gi < 3:
        return None, ""
    if algo_key == "jm_pi":
        return _jm_pi_kill(rows, gi)
    if algo_key == "jw_pi":
        return _jw_pi_kill(rows, gi)
    if algo_key == "jw_pi2":
        return _jw_pi2_kill(rows, gi)
    if algo_key == "xd_shaha":
        return _xd_shaha_kill(rows, gi)
    if algo_key == "qdy_pi":
        return _qdy_pi_kill(rows, gi)
    if algo_key == "xd_pi":
        return _xd_pi_kill(rows, gi)
    if algo_key == "xd_deep":
        return _xd_deep_kill(rows, gi)
    if algo_key == "xd_flip":
        return _xd_flip_kill(rows, gi)
    if algo_key == "xdqy_mix":
        return _xdqy_mix_kill(rows, gi)
    if algo_key == "qdy_pi2":
        return _qdy_pi2_kill(rows, gi)
    if algo_key == "qdy_pi_bs":
        return _qdy_pi_bs_kill(rows, gi)
    if algo_key == "qdy_pi_oe":
        return _qdy_pi_oe_kill(rows, gi)
    if algo_key == "xd_one":
        return _xd_one_kill(rows, gi)
    if algo_key == "xd_bs":
        return _xd_bs_kill(rows, gi)
    if algo_key == "xd_oe":
        return _xd_oe_kill(rows, gi)
    if algo_key == "xdqy_one":
        return _xdqy_one_kill(rows, gi)
    if algo_key == "qdy_pi_c2":
        return _qdy_pi_c2_kill(rows, gi)
    if algo_key == "qdy_pi_3r":
        return _qdy_pi_3r_kill(rows, gi)
    def gf(r, k):
        try:
            return int(r.get(k) or 0)
        except Exception:
            return 0
    r1, r2, r3 = rows[gi - 1], rows[gi - 2], rows[gi - 3]
    s1, s2, s3 = gf(r1, "s"), gf(r2, "s"), gf(r3, "s")
    b1, c1, c2, b2 = gf(r1, "b"), gf(r1, "c"), gf(r2, "c"), gf(r2, "b")
    if algo_key == "tg_sz2":
        v = ((2 * s1) % 10 + (2 * s2) % 10 + (2 * s3) % 10) % 28
        t = _tg_type(v)
        return ("小" if t.startswith("大") else "大"), "三期和值×2取尾(杀组预测)"
    if algo_key == "tg_sz3":
        v = (s1 + s2 + s3 + b2) % 27 or 27
        return _OPP_TYPE[_tg_type(v)], "三期和值+上期中球(杀组预测)"
    if algo_key == "tg_sz4":
        v = (b2 + s2 + c1) % 28 or 27
        return _tg_type(v), "上期中球+上期和值+本期C球(杀组预测)"
    if algo_key == "tg_sz5":
        v = (b2 + s1 + c2) % 27 or 27
        return _tg_type(v), "上期中球+本期和值+上期C球(杀组预测)"
    if algo_key == "tg_lsy":
        v = ((s1 % 10) + b1 + (s2 % 10) + 8) * 2
        while v > 27:
            v -= 27
        if v <= 0:
            v = 27
        return _tg_type(v), "K值杀组(李商隐三套算法)"
    return None, ""
# ---------------------------------------------------------------------------
# 【小盾·梭哈双杀】移植自「小盾极致梭哈版」并做完美化修正：
#   换球算法(同4y参考期交叉换球) + 冷热统计杀 + 趋势转移杀 → 三票合一取前 2 组杀，
#   下剩余 2 组。维度映射 group_combo2（杀两组）。
#   修正1：原版 trend_kill 构造转移键时把同一期重复 order 次
#          （`tuple(history[i-order]['type'] for _ in range(order))`），
#          本实现改为真正的最近 order 期滑动窗口（标准马尔可夫链）。
#   修正2：原版 probs.get 写法已按注释修复，此处用 probs[g] 直取。
#   全部输入只用 gi 期之前的历史，无未来函数，可逐期回测。
# ---------------------------------------------------------------------------
XD_GROUPS = ("大单", "大双", "小单", "小双")


def _xd_hist_uncached(rows, gi):
    """把数据集 rows[0:gi] 转成小盾格式历史 [{period, nums, sum, type}]。"""
    hist = []
    for r in rows[:gi]:
        try:
            a, b, c = int(r["a"]), int(r["b"]), int(r["c"])
        except Exception:
            continue
        s = a + b + c
        hist.append({"period": str(r.get("issue", "")), "nums": [a, b, c],
                     "sum": s, "type": _tg_type(s)})
    return hist


def _xd_ball_by_3y(nums, y3):
    """0=最小 1=中 2=最大"""
    return sorted(nums)[y3]


def _xd_other_balls(nums, y3):
    lo, mid, hi = sorted(nums)
    if y3 == 0:
        return hi, mid
    if y3 == 1:
        return hi, lo
    return mid, lo


def _xd_predict_double(history):
    """换球算法：向上找同 (和值%4) 的参考期，交叉换球得两个候选和值形态。"""
    if len(history) < 2:
        return [], []
    cur = history[-1]
    c4, c3 = cur["sum"] % 4, cur["sum"] % 3
    ref = None
    for i in range(len(history) - 2, -1, -1):
        if history[i]["sum"] % 4 == c4:
            ref = history[i]
            break
    if ref is None:
        return [], []
    r3 = ref["sum"] % 3
    cur_pick = _xd_ball_by_3y(cur["nums"], c3)
    cur_o1, cur_o2 = _xd_other_balls(cur["nums"], c3)
    ref_pick = _xd_ball_by_3y(ref["nums"], r3)
    ref_o1, ref_o2 = _xd_other_balls(ref["nums"], r3)
    sums = [min(27, max(0, ref_pick + cur_o1 + cur_o2)),
            min(27, max(0, cur_pick + ref_o1 + ref_o2))]
    types = [_tg_type(v) for v in sums]
    if types[0] == types[1]:
        other = {"小双": "小单", "小单": "小双",
                 "大双": "大单", "大单": "大双"}[types[0]]
        return [types[0], other], sums
    return types, sums


def _xd_hotcold_kill(history, lookback=50):
    """冷热统计杀：近50期出现次数最少的组（并列看全史更冷者）。"""
    if len(history) < 10:
        return None
    cnt = Counter(r["type"] for r in history[-lookback:])
    if not cnt:
        return None
    mn = min(cnt.values())
    coldest = [g for g, c in cnt.items() if c == mn]
    if len(coldest) == 1:
        return coldest[0]
    total = Counter(r["type"] for r in history)
    return min(coldest, key=lambda g: total.get(g, 0))


def _xd_trend_kill(history, order=3):
    """趋势转移杀：3阶马尔可夫，上一形态序列后继概率最低的形态杀掉。"""
    if len(history) < order + 1:
        return None
    trans = defaultdict(Counter)
    for i in range(order, len(history)):
        seq = tuple(history[j]["type"] for j in range(i - order, i))
        trans[seq][history[i]["type"]] += 1
    last = tuple(history[j]["type"] for j in range(len(history) - order, len(history)))
    if last not in trans:
        return None
    total = sum(trans[last].values()) + 4
    probs = {g: (trans[last].get(g, 0) + 1) / total for g in XD_GROUPS}
    return min(probs, key=lambda g: probs[g])


def _xd_shaha_kill(rows, gi):
    """小盾·梭哈双杀主入口：返回 (杀组串 '大单+小双', 说明)。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes = Counter()
    parts = []
    dbl, _sums = _xd_predict_double(hist)
    for g in dbl:
        if g in XD_GROUPS:
            votes[g] += 1
    if dbl:
        parts.append("换球杀" + "/".join(dbl))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    if not votes:
        return None, ""
    killed = _xd_top2(votes)
    return "+".join(killed), "小盾三票(" + " ".join(parts) + ")"


def _xd_top2(votes):
    """票选前2杀；同票按固定形态序，保证同期确定性。"""
    idx = {g: i for i, g in enumerate(XD_GROUPS)}
    order = sorted(votes, key=lambda g: (-votes[g], idx.get(g, 9)))
    return sorted(order[:2], key=lambda g: idx.get(g, 9))


def _xd_deep_swap_votes(hist):
    """深域换球：向上找最近 3 个同 (和值%4) 参考期，逐个交叉换球得形态票。"""
    votes = Counter()
    parts = []
    if len(hist) < 2:
        return votes, parts
    cur = hist[-1]
    c4, c3 = cur["sum"] % 4, cur["sum"] % 3
    refs = []
    for i in range(len(hist) - 2, -1, -1):
        if hist[i]["sum"] % 4 == c4:
            refs.append(hist[i])
            if len(refs) >= 3:
                break
    for ref in refs:
        r3 = ref["sum"] % 3
        cur_pick = _xd_ball_by_3y(cur["nums"], c3)
        cur_o1, cur_o2 = _xd_other_balls(cur["nums"], c3)
        ref_pick = _xd_ball_by_3y(ref["nums"], r3)
        ref_o1, ref_o2 = _xd_other_balls(ref["nums"], r3)
        sums = [min(27, max(0, ref_pick + cur_o1 + cur_o2)),
                min(27, max(0, cur_pick + ref_o1 + ref_o2))]
        types = [_tg_type(v) for v in sums]
        if types[0] == types[1]:
            other = {"小双": "小单", "小单": "小双",
                     "大双": "大单", "大单": "大双"}[types[0]]
            votes[types[0]] += 1
            votes[other] += 1
        else:
            for t in types:
                votes[t] += 1
        parts.append("换@%s" % str(ref.get("period", ""))[-4:])
    return votes, parts


def _xd_pi_kill(rows, gi):
    """小盾·π梭哈双杀（衍生）：小盾三票框架，换球票替换为 π 双候选。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes = Counter()
    parts = []
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core:
        _d, _f, _l, ga, gb = core
        votes[ga] += 1
        votes[gb] += 1
        parts.append("π%s/%s" % (ga, gb))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    if not votes:
        return None, ""
    killed = _xd_top2(votes)
    return "+".join(killed), "小盾π三票(" + " ".join(parts) + ")"


def _xd_deep_kill(rows, gi):
    """小盾·深域双杀（衍生）：近3个同4y参考期换球投票 + 冷热30 + 趋势4阶。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes, parts = _xd_deep_swap_votes(hist)
    g1 = _xd_hotcold_kill(hist, lookback=30)
    if g1:
        votes[g1] += 1
        parts.append("冷热30杀" + g1)
    g2 = _xd_trend_kill(hist, order=4)
    if g2:
        votes[g2] += 1
        parts.append("趋势4杀" + g2)
    if not votes:
        return None, ""
    killed = _xd_top2(votes)
    return "+".join(killed), "小盾深域(" + " ".join(parts) + ")"


def _xd_flip_kill(rows, gi):
    """小盾·反转双杀（衍生）：换球推荐取对立组参与投票（反转追杀），+冷热+趋势。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes = Counter()
    parts = []
    dbl, _sums = _xd_predict_double(hist)
    opps = [_OPP_TYPE.get(g, g) for g in dbl if g in XD_GROUPS]
    for g in opps:
        votes[g] += 1
    if opps:
        parts.append("换球反转杀" + "/".join(opps))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    if not votes:
        return None, ""
    killed = _xd_top2(votes)
    return "+".join(killed), "小盾反转(" + " ".join(parts) + ")"


def _xdqy_mix_kill(rows, gi):
    """盾鱼·融合双杀（衍生）：换球2票+π2票+冷热1票+趋势1票，取前2杀。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes = Counter()
    parts = []
    dbl, _sums = _xd_predict_double(hist)
    for g in dbl:
        if g in XD_GROUPS:
            votes[g] += 1
    if dbl:
        parts.append("换球" + "/".join(dbl))
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core:
        _d, _f, _l, ga, gb = core
        votes[ga] += 1
        votes[gb] += 1
        parts.append("π%s/%s" % (ga, gb))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    if not votes:
        return None, ""
    killed = _xd_top2(votes)
    return "+".join(killed), "盾鱼融合(" + " ".join(parts) + ")"


# ---------------------------------------------------------------------------
# 【衍生族·第二批】小盾三票框架投影到各下注维度：
#   杀一组：三票只取票王（1 组），下剩余 3 组；
#   杀大小/杀单双：把三票的形态组投影到大小/单双子维度后累加，杀投影票王。
#   全部复用母算法组件（换球/冷热/趋势/π），确定性、可逐期回测。
# ---------------------------------------------------------------------------
_XD_BS_ORDER = ("大", "小")
_XD_OE_ORDER = ("单", "双")


def _xd_three_votes(hist, rows, gi):
    """小盾标准三票：换球+冷热+趋势。返回 (votes, parts)。"""
    votes = Counter()
    parts = []
    dbl, _s = _xd_predict_double(hist)
    for g in dbl:
        if g in XD_GROUPS:
            votes[g] += 1
    if dbl:
        parts.append("换球杀" + "/".join(dbl))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    return votes, parts


def _xd_six_votes(hist, rows, gi):
    """盾鱼融合六票：换球2+π2+冷热+趋势。返回 (votes, parts)。"""
    votes = Counter()
    parts = []
    dbl, _s = _xd_predict_double(hist)
    for g in dbl:
        if g in XD_GROUPS:
            votes[g] += 1
    if dbl:
        parts.append("换球" + "/".join(dbl))
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core:
        _d, _f, _l, ga, gb = core
        votes[ga] += 1
        votes[gb] += 1
        parts.append("π%s/%s" % (ga, gb))
    g1 = _xd_hotcold_kill(hist)
    if g1:
        votes[g1] += 1
        parts.append("冷热杀" + g1)
    g2 = _xd_trend_kill(hist)
    if g2:
        votes[g2] += 1
        parts.append("趋势杀" + g2)
    return votes, parts


def _xd_pick_one(votes, order):
    """票选第 1 名；同票按给定固定序取先者（确定性）。"""
    mx = max(votes.values())
    for g in order:
        if votes.get(g, 0) == mx:
            return g
    return None


def _xd_one_kill(rows, gi):
    """小盾·精简杀一组（衍生）：三票取票王杀 1 个组合组，下 3 组。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes, parts = _xd_three_votes(hist, rows, gi)
    if not votes:
        return None, ""
    kill = _xd_pick_one(votes, XD_GROUPS)
    return kill, "小盾杀一组(" + " ".join(parts) + ")"


def _xd_proj_kill(rows, gi, proj, order, dim_name):
    """小盾三票投影子维度杀组通用入口。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes, parts = _xd_three_votes(hist, rows, gi)
    if not votes:
        return None, ""
    pv = Counter()
    for g, w in votes.items():
        pv[proj(g)] += w
    kill = _xd_pick_one(pv, order)
    return kill, "小盾投影杀%s(%s)" % (dim_name, " ".join(parts))


def _xd_bs_kill(rows, gi):
    """小盾·投影杀大小（衍生）：三票投影大小，杀 1 个大小组。"""
    return _xd_proj_kill(rows, gi, lambda t: t[0], _XD_BS_ORDER, "大小")


def _xd_oe_kill(rows, gi):
    """小盾·投影杀单双（衍生）：三票投影单双，杀 1 个单双组。"""
    return _xd_proj_kill(rows, gi, lambda t: t[1], _XD_OE_ORDER, "单双")


def _xdqy_one_kill(rows, gi):
    """盾鱼·融合杀一组（衍生）：六票取票王杀 1 个组合组，下 3 组。"""
    hist = _xd_hist(rows, gi)
    if len(hist) < 10:
        return None, ""
    votes, parts = _xd_six_votes(hist, rows, gi)
    if not votes:
        return None, ""
    kill = _xd_pick_one(votes, XD_GROUPS)
    return kill, "盾鱼杀一组(" + " ".join(parts) + ")"


# ---------------------------------------------------------------------------
# 【秋刀鱼·动态π】移植自「秋刀鱼公益杀组」动态π算法版：
#   末两期号码拼值比值 × π 再乘比值，取小数前 6 位；前3位/后3位数字和各映射
#   一个形态组（两候选组）；近10期最冷组（并列按固定循环序取后者）参与杀组，
#   否则两候选中杀近10期出现次数更少者；推荐下注2组按原版 next_in_cycle +
#   fix_combo 兜底逻辑生成，写入卡片说明。
#   命中口径与 group_combo 回测口径等价（开奖组 != 杀组即赢），无未来函数。
#   说明：原版返回结构里的 confidence（85+当前毫秒%10）为时间随机数、与预测
#   无关且不可复现，移植时舍弃；其余公式逐位保留（含 .10f 取小数位写法）。
# ---------------------------------------------------------------------------
_QDY_PI = 3.14159265
_QDY_CYCLE = ("小单", "小双", "大双", "大单")
_QDY_CONFLICT = {"大单": "大双", "大双": "大单", "小单": "小双", "小双": "小单"}
_QDY_ALL = ("小单", "小双", "大单", "大双")


def _qdy_weak_group(recent):
    """近10期最冷组；并列按固定循环序取后者（与原版一致）。"""
    cnt = Counter(recent)
    min_f = min(cnt.get(g, 0) for g in _QDY_CYCLE)
    cands = [g for g in _QDY_CYCLE if cnt.get(g, 0) == min_f]
    if len(cands) > 1:
        cands.sort(key=lambda g: _QDY_CYCLE.index(g))
        return cands[-1]
    return cands[0]


def _qdy_next_in_cycle(group):
    i = _QDY_CYCLE.index(group)
    return _QDY_CYCLE[(i + 1) % 4]


def _qdy_fix_combo(combo, kill):
    """原版 fix_combo 逐行移植：把推荐修正为 2 个 != 杀组的下注组。"""
    combo = list(dict.fromkeys(combo))
    if len(combo) == 1:
        kill_size = "大" if kill in ("大单", "大双") else "小"
        combo = ["小单", "小双"] if kill_size == "大" else ["大单", "大双"]
    else:
        combo = [_QDY_CONFLICT[g] if g == kill else g for g in combo]
    combo = list(dict.fromkeys(combo))
    if len(combo) == 1:
        partner = _QDY_CONFLICT.get(combo[0])
        if partner and partner != kill and partner not in combo:
            combo.append(partner)
        else:
            for g in _QDY_ALL:
                if g != combo[0] and g != kill and g not in combo:
                    combo.append(g)
                    break
    final = []
    for g in combo:
        if g == kill:
            g = _QDY_CONFLICT[g]
        if g not in final and g != kill:
            final.append(g)
    if len(final) < 2:
        for g in _QDY_ALL:
            if g != kill and g not in final:
                final.append(g)
            if len(final) >= 2:
                break
    return final[:2]


def _qdy_pi_core(rows, gi, use_sum=False):
    """π 核心：末两期比值 × π 再乘比值 → 小数前6位 → (dec, fs, ls, ga, gb)。
    use_sum=False：号码拼值比值（原版）；use_sum=True：和值比值（衍生πⅡ）。
    数据不足/异常返回 None。"""
    if gi < 12:
        return None
    try:
        prev, curr = rows[gi - 2], rows[gi - 1]
        if use_sum:
            pv = _row_sum(prev)
            cv = _row_sum(curr)
            if pv is None or cv is None:
                return None
        else:
            pv = int(prev["a"]) * 100 + int(prev["b"]) * 10 + int(prev["c"])
            cv = int(curr["a"]) * 100 + int(curr["b"]) * 10 + int(curr["c"])
    except Exception:
        return None
    base = 1.0 if pv == 0 else float(cv) / float(pv)
    step2 = base * (_QDY_PI * base)
    # 与原版一致：:.10f 取小数部分前 6 位，不足补 0
    dec = ("%0.10f" % step2).split(".")[1][:6].ljust(6, "0")
    fs = sum(int(ch) for ch in dec[:3])
    ls = sum(int(ch) for ch in dec[3:])
    # 原版 _value_to_group(0..27) 与 _tg_type 逐值等价
    return dec, fs, ls, _tg_type(fs), _tg_type(ls)


def _qdy_pick_kill(ga, gb, recent, cycle=_QDY_CYCLE):
    """π 家族杀组选择：近10期最冷组参与杀组，否则两候选中杀近10期更少者。"""
    cnt = Counter(recent)
    weak = _qdy_weak_group(recent) if cycle is _QDY_CYCLE else None
    if weak is None:
        min_f = min(cnt.get(g, 0) for g in cycle)
        cands = [g for g in cycle if cnt.get(g, 0) == min_f]
        if len(cands) > 1:
            cands.sort(key=lambda g: cycle.index(g))
            weak = cands[-1]
        else:
            weak = cands[0]
    cands = {ga, gb}
    if weak in cands:
        return weak
    return ga if cnt.get(ga, 0) <= cnt.get(gb, 0) else gb


def _qdy_pi_kill(rows, gi):
    """秋刀鱼·动态π主入口：返回 (杀掉组, 说明)。"""
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core is None:
        return None, ""
    dec, fs, ls, ga, gb = core
    recent = []
    for r in rows[max(0, gi - 10):gi]:
        s = _row_sum(r)
        if s is not None:
            recent.append(_tg_type(s))
    if not recent:
        return None, ""
    kill = _qdy_pick_kill(ga, gb, recent)
    cands = {ga, gb}
    # 推荐下注组：候选余组 + 循环序下一组，fix_combo 兜底修正为 2 组
    recs = [g for g in cands if g != kill]
    curr_s = _row_sum(rows[gi - 1])
    if curr_s is None:
        return kill, "动态π(小数%s fs%d ls%d)" % (dec, fs, ls)
    nxt = _qdy_next_in_cycle(_tg_type(curr_s))
    if nxt not in recs:
        recs.append(nxt)
    if len(recs) < 2:
        nn = _qdy_next_in_cycle(nxt)
        if nn not in recs:
            recs.append(nn)
    final = _qdy_fix_combo(recs[:2], kill)
    return kill, "动态π(小数%s fs%d ls%d) 推荐下注:%s" % (
        dec, fs, ls, "/".join(final))


# ---------------------------------------------------------------------------
# 【衍生·π家族】母算法「秋刀鱼·动态π」的三个变体，共用 _qdy_pi_core：
#   πⅡ：base 由号码拼值比值改为和值比值（更平滑，消除百位跳变）；
#   π杀大小 / π杀单双：把 fs/ls 的形态映射投影到大小/单双子维度，
#   杀对应维度 1 个组（候选退化为 2 元时杀组逻辑与原版一致）。
# ---------------------------------------------------------------------------
_QDY_CYCLE_BS = ("小", "大")
_QDY_CYCLE_OE = ("双", "单")


def _qdy_recent_types(rows, gi, n=10, proj=None):
    """近 n 期形态序列（proj 可投影：str->str，如取首字得大小）。"""
    out = []
    for r in rows[max(0, gi - n):gi]:
        s = _row_sum(r)
        if s is not None:
            t = _tg_type(s)
            out.append(proj(t) if proj else t)
    return out


def _qdy_pi2_kill(rows, gi):
    """秋刀鱼·动态πⅡ（衍生）：和值比值版 π，杀 1 个组合组。"""
    core = _qdy_pi_core(rows, gi, use_sum=True)
    if core is None:
        return None, ""
    dec, fs, ls, ga, gb = core
    recent = _qdy_recent_types(rows, gi)
    if not recent:
        return None, ""
    kill = _qdy_pick_kill(ga, gb, recent)
    return kill, "动态πⅡ和值比(小数%s fs%d ls%d)" % (dec, fs, ls)


def _qdy_pi_dim_kill(rows, gi, cycle, proj, dim_name):
    """π 投影子维度杀组通用入口。"""
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core is None:
        return None, ""
    dec, fs, ls, _ga, _gb = core
    ga, gb = proj(_ga), proj(_gb)
    recent = _qdy_recent_types(rows, gi, proj=proj)
    if not recent:
        return None, ""
    kill = _qdy_pick_kill(ga, gb, recent, cycle=cycle)
    return kill, "π杀%s(小数%s fs%d ls%d)" % (dim_name, dec, fs, ls)


def _qdy_pi_bs_kill(rows, gi):
    """秋刀鱼·π杀大小（衍生）：fs/ls 投影大小，杀 1 个大小组。"""
    return _qdy_pi_dim_kill(rows, gi, _QDY_CYCLE_BS, lambda t: t[0], "大小")


def _qdy_pi_oe_kill(rows, gi):
    """秋刀鱼·π杀单双（衍生）：fs/ls 投影单双，杀 1 个单双组。"""
    return _qdy_pi_dim_kill(rows, gi, _QDY_CYCLE_OE, lambda t: t[1], "单双")


def _qdy_pi_c2_kill(rows, gi):
    """秋刀鱼·π双杀（衍生）：π 双候选全杀、下剩余 2 组；
    候选退化为同组时用近10期最冷组补足第 2 杀（同票按 _QDY_ALL 固定序）。"""
    core = _qdy_pi_core(rows, gi, use_sum=False)
    if core is None:
        return None, ""
    dec, fs, ls, ga, gb = core
    killed = [ga]
    if gb != ga:
        killed.append(gb)
    else:
        recent = _qdy_recent_types(rows, gi)
        cnt = Counter(recent)
        mn = min(cnt.get(g, 0) for g in _QDY_ALL if g != ga)
        for g in _QDY_ALL:
            if g != ga and cnt.get(g, 0) == mn:
                killed.append(g)
                break
    idx = {g: i for i, g in enumerate(XD_GROUPS)}
    killed = sorted(set(killed), key=lambda g: idx.get(g, 9))
    return "+".join(killed), "π双杀(小数%s fs%d ls%d)" % (dec, fs, ls)


def _qdy_pi_3r_kill(rows, gi):
    """秋刀鱼·三比深π（衍生）：近 3 次转移比值几何平均 × π 再乘平均，
    取小数前6位映射形态，杀组逻辑与母算法一致。"""
    if gi < 14:
        return None, ""
    ratios = []
    for j in (1, 2, 3):
        try:
            prev = rows[gi - j - 1]
            curr = rows[gi - j]
            pv = int(prev["a"]) * 100 + int(prev["b"]) * 10 + int(prev["c"])
            cv = int(curr["a"]) * 100 + int(curr["b"]) * 10 + int(curr["c"])
        except Exception:
            return None, ""
        ratios.append(1.0 if pv == 0 else float(cv) / float(pv))
    base = (ratios[0] * ratios[1] * ratios[2]) ** (1.0 / 3.0)
    step2 = base * (_QDY_PI * base)
    dec = ("%0.10f" % step2).split(".")[1][:6].ljust(6, "0")
    fs = sum(int(ch) for ch in dec[:3])
    ls = sum(int(ch) for ch in dec[3:])
    ga, gb = _tg_type(fs), _tg_type(ls)
    recent = _qdy_recent_types(rows, gi)
    if not recent:
        return None, ""
    kill = _qdy_pick_kill(ga, gb, recent)
    return kill, "三比深π(比值%.4f 小数%s fs%d ls%d)" % (base, dec, fs, ls)


def _row_sum(r):
    try:
        return int(r.get("sum"))
    except Exception:
        try:
            return int(r["a"]) + int(r["b"]) + int(r["c"])
        except Exception:
            return None

def _row_groups(r):
    """该期开奖所属的形态组集合 {大小, 单双, 组合, 边中, 龙虎合}"""
    s = _row_sum(r)
    if s is None:
        return set()
    big = s >= 14
    odd = (s % 2 == 1)
    bs = "大" if big else "小"
    oe = "单" if odd else "双"
    g = {bs, oe, bs + oe, ("中" if 10 <= s <= 17 else "边")}
    try:
        n1, n3 = int(r["a"]), int(r["c"])
        g.add("龙" if n1 > n3 else ("虎" if n1 < n3 else "合"))
    except Exception:
        pass
    return g

def _gfreq(rows, gi, gkey, window=40):
    """近 window 期（gi 之前）各候选组出现次数"""
    cands = GROUP_CANDS[gkey]
    seg = rows[max(0, gi - window):gi]
    cnt = {c: 0 for c in cands}
    for r in seg:
        gs = _row_groups(r)
        for c in cands:
            if c in gs:
                cnt[c] += 1
    return cnt

def _gstreak(rows, gi, gkey):
    """各候选组截至 gi 的当前连续开出期数"""
    cands = GROUP_CANDS[gkey]
    st = {c: 0 for c in cands}
    alive = set(cands)
    i = gi - 1
    while i >= 0 and alive:
        gs = _row_groups(rows[i])
        for c in list(alive):
            if c in gs:
                st[c] += 1
            else:
                alive.discard(c)
        i -= 1
    return st

def _gprev(rows, gi, gkey):
    """上期该维度开出的组（开出"合"等候选之外的组时返回 None）"""
    if gi <= 0:
        return None
    gs = _row_groups(rows[gi - 1])
    for c in GROUP_CANDS[gkey]:
        if c in gs:
            return c
    return None

def _gmiss(rows, gi, gkey, window=80):
    """【mk121】各候选组截至 gi 的遗漏期数（上一期开出 = 0）"""
    cands = GROUP_CANDS[gkey]
    miss = {c: window for c in cands}
    for k in range(1, min(gi, window) + 1):
        gs = _row_groups(rows[gi - k])
        for c in cands:
            if c in gs and miss[c] == window:
                miss[c] = k - 1
    return miss

def _stats_flags(flags):
    """【mk121】统一回测统计：近100期胜率、近20期胜率、当前连中/连挂、
    史最高连中(histMaxLg)、史最高连挂(histMaxLz)。
    胜率 = 命中数 / 样本数；连中/连挂取末尾连续段；最高连中/连挂取历史最长段。
    """
    if not flags:
        return {"awardRate": 0.0, "awardRate20": 0.0, "curLg": 0, "curLz": 0,
                "histMaxLz": 0, "histMaxLg": 0, "rounds": 0, "rounds20": 0}
    seg20 = flags[-20:]
    cur_lg = cur_lz = 0
    for f in reversed(flags):
        if f and not cur_lz:
            cur_lg += 1
        elif not f and not cur_lg:
            cur_lz += 1
        else:
            break
    max_lz = run_lz = 0
    max_lg = run_lg = 0
    for f in flags:
        if f:
            run_lg += 1
            run_lz = 0
        else:
            run_lz += 1
            run_lg = 0
        if run_lg > max_lg:
            max_lg = run_lg
        if run_lz > max_lz:
            max_lz = run_lz
    return {"awardRate": round(sum(flags) / len(flags) * 100, 1),
            "awardRate20": round(sum(seg20) / len(seg20) * 100, 1),
            "curLg": cur_lg, "curLz": cur_lz,
            "histMaxLz": max_lz, "histMaxLg": max_lg,
            "rounds": len(flags), "rounds20": len(seg20)}

def _group_scores(algo_key, rows, gi, gkey):
    """返回 ({候选组: 得分}, 说明)。得分越高越倾向杀该组。"""
    cands = GROUP_CANDS[gkey]
    if algo_key == "hot":
        cnt = _gfreq(rows, gi, gkey)
        mx = max(cnt.values()) if cnt else 1
        return {c: float(cnt[c]) / (mx + 1.0) for c in cands}, "近40期热组追杀"
    if algo_key == "cold":
        cnt = _gfreq(rows, gi, gkey)
        mx = max(cnt.values()) if cnt else 1
        return {c: 1.0 - float(cnt[c]) / (mx + 1.0) for c in cands}, "近40期冷组回杀"
    if algo_key == "flip":
        prev = _gprev(rows, gi, gkey)
        return {c: (1.0 if c == prev else 0.0) for c in cands}, "上期开的组反转杀"
    if algo_key == "streak":
        st = _gstreak(rows, gi, gkey)
        mx = max(st.values()) if st else 1
        return {c: float(st[c]) / (mx + 1.0) for c in cands}, "连开越多越杀"
    # 【mk121】新增：长漏追杀（遗漏越久越杀）
    if algo_key == "gap":
        ms = _gmiss(rows, gi, gkey)
        mx = max(ms.values()) if ms else 1
        return {c: float(ms[c]) / (mx + 1.0) for c in cands}, "近80期长漏追杀"
    # 【mk121】新增：均衡回归杀（近40期频次偏离均值越远越杀，超热超冷都杀）
    if algo_key == "balance":
        cnt = _gfreq(rows, gi, gkey)
        vals = [float(cnt[c]) for c in cands]
        mean = sum(vals) / len(vals) if vals else 0.0
        dev = {c: abs(float(cnt[c]) - mean) for c in cands}
        mx = max(dev.values()) if dev else 1.0
        return {c: dev[c] / (mx + 1e-9) for c in cands}, "近40期均衡回归（超热/超冷均杀）"
    return {c: 1.0 for c in cands}, "随机杀组"

def _killed_group(rows, algo_key, gi, gkey, issue, position):
    """确定性判定本期杀哪一组：算法得分 + 期号种子抖动 → 取最高分。
    候选组只有 2 个（大小/单双/龙虎/边中），得分差常被 0.25 抖动盖过 → 每期都锁死同组。
    修正：抖动系数 0.25→0.06，并按候选数自适应（候选多可以稍大）。"""
    scores, desc = _group_scores(algo_key, rows, gi, gkey)
    n_c = max(1, len(scores))
    jw = 0.06 if n_c <= 2 else 0.18
    seed = int(hashlib.sha256(("g|%s|%s|%s" % (issue, position, algo_key)).encode()).hexdigest()[:12], 16)
    r = _rnd.Random(seed)
    scored = {c: float(scores.get(c, 0.0)) + r.uniform(0, jw) for c in scores}
    # 【mk121】按维度决定一次杀几个组（如「杀两组」杀 2 个 → 下剩余 2 个）；
    # 最多杀到候选数-1，保证至少还剩 1 注可下。
    kn = int(GROUP_KILL_N.get(gkey, 1) or 1)
    kn = max(1, min(kn, max(1, len(scored) - 1)))
    if kn <= 1:
        best = max(scored, key=lambda c: (scored[c], c))
        return best, desc
    order = sorted(scored, key=lambda c: (-scored[c], c))[:kn]
    _idx = {c: i for i, c in enumerate(GROUP_CANDS.get(gkey, ()))}
    order.sort(key=lambda c: _idx.get(c, 99))
    return "+".join(order), desc


# ---------------------------------------------------------------------------
# 【增量回测】每一期的判定只依赖「该期之前的历史」，因此结果一旦算出即永久有效。
# 原来数据每刷新一次（rows 是新对象），100 期回测全部重算；
# 现在按 (算法, 维度, 位置, 期号) 缓存单期结果，新一期到来只补算 1 期。
# ---------------------------------------------------------------------------
_FLAG_CACHE = {}
_FLAG_MAX = 400000
_FLAG_INDEX = {}
_FLAG_INDEX_KEY = None
_FLAG_ROWS = {}


def _flag_index(rows):
    """期号 → 行下标；数据集变动时重建（O(n) 一次，可忽略）。"""
    global _FLAG_INDEX, _FLAG_INDEX_KEY
    key = (len(rows), str(rows[-1].get("issue")) if rows else "")
    if key != _FLAG_INDEX_KEY:
        _FLAG_INDEX = {str(r.get("issue")): i for i, r in enumerate(rows)}
        _FLAG_INDEX_KEY = key
        _FLAG_ROWS["rows"] = rows
    return _FLAG_INDEX


def _flag_put(key, val):
    if len(_FLAG_CACHE) > _FLAG_MAX:
        try:
            for k in list(_FLAG_CACHE.keys())[: _FLAG_MAX // 2]:
                _FLAG_CACHE.pop(k, None)
        except Exception:
            _FLAG_CACHE.clear()
    _FLAG_CACHE[key] = val


def _eval_tg_flags(rows, algo_key, gkey, position, lookback, warm):
    """返回逐期命中标记列表；已算过的期直接命中缓存。"""
    total = len(rows)
    start = max(warm, total - lookback - 1)
    idx = _flag_index(rows)
    flags = []
    for i in range(start, total - 1):
        issue = str(rows[i].get("issue"))
        ck = ("tg", algo_key, gkey, position, issue)
        hit = _FLAG_CACHE.get(ck)
        if hit is not None:
            if hit != -1:
                flags.append(hit)
            continue
        i2 = idx.get(issue)
        if i2 is None:
            continue
        killed, _d = _tg_kill_uncached(algo_key, rows, i2)
        _ks = [x for x in str(killed or "").split("+") if x]
        if not _ks or any(k not in GROUP_CANDS[gkey] for k in _ks):
            _flag_put(ck, -1)
            continue
        gs = _row_groups(rows[i2])
        bets = [c for c in GROUP_CANDS[gkey] if c not in _ks]
        flag = 1 if any(c in gs for c in bets) else 0
        _flag_put(ck, flag)
        flags.append(flag)
    return flags


def _eval_group_flags(rows, algo_key, gkey, position, lookback, warm):
    total = len(rows)
    start = max(warm, total - lookback - 1)
    idx = _flag_index(rows)
    flags = []
    for i in range(start, total - 1):
        issue = str(rows[i].get("issue"))
        ck = ("grp", algo_key, gkey, position, issue)
        hit = _FLAG_CACHE.get(ck)
        if hit is not None:
            if hit != -1:
                flags.append(hit)
            continue
        i2 = idx.get(issue)
        if i2 is None:
            continue
        killed, _d = _killed_group(rows, algo_key, i2, gkey, issue, position)
        gs = _row_groups(rows[i2 + 1])
        _ks = [x for x in str(killed or "").split("+") if x]
        bets = [c for c in GROUP_CANDS[gkey] if c not in _ks]
        flag = 1 if any(c in gs for c in bets) else 0
        _flag_put(ck, flag)
        flags.append(flag)
    return flags

def evaluate_group(rows, algo_key, gkey, position, lookback=100, warm=30):
    """组杀回测：每期用之前历史决定杀组，赢 = 开奖组在"下注组"里。"""
    return _stats_flags(_eval_group_flags(rows, algo_key, gkey, position, lookback, warm))

def _evaluate_tg_uncached(rows, algo_key, gkey, position, lookback=100, warm=30):
    """TG 算法回测：每期用「该期之前」的历史按公式算杀组，赢 = 开奖组落在下注组里。
    与 evaluate_group 同口径（lookback 100 期、warm 30 期），保证胜率可比。"""
    return _stats_flags(_eval_tg_flags(rows, algo_key, gkey, position, lookback, warm))
def build_groups(issue=None, algo=None):
    """全部杀组卡片：GROUP_ALGOS × GROUP_DEFS。"""
    rows = _load_rows()
    if not issue:
        issue = str(int(rows[-1]["issue"]) + 1) if rows else "next"
    algos = [a for a in GROUP_ALGOS if algo is None or a[0] == algo]
    gi = len(rows)
    out = []
    for akey, aname in algos:
        for pos, label, gkey, cands, kind in GROUP_DEFS:
            if akey in _TG_DIM:
                # TG 算法：自带维度，只在自己对应的 position 出卡
                if pos != _TG_DIM[akey]:
                    continue
                killed2, desc2 = _tg_kill(akey, rows, gi)
                _ks2 = [x for x in str(killed2 or "").split("+") if x]
                if not _ks2 or any(k not in GROUP_CANDS[gkey] for k in _ks2):
                    continue
                ev = evaluate_tg(rows, akey, gkey, pos)
                spec = spec_for(pos, killed2)
                freq = _gfreq(rows, gi, gkey)
                out.append({
                    "algo": akey, "algoName": aname,
                    "position": pos, "label": label, "series": gkey,
                    "seriesLabel": SERIES_LABEL[gkey],
                    "planName": aname, "prediction": killed2,
                    "issue": str(issue),
                    "awardRate": ev["awardRate"], "awardRate20": ev.get("awardRate20", 0.0),
                    "curLg": ev["curLg"], "curLz": ev["curLz"],
                    "histMaxLz": ev["histMaxLz"], "histMaxLg": ev.get("histMaxLg", 0),
                    "note": spec.get("note") or "", "spec": spec,
                    "trend": {"freq": freq, "desc": desc2}, "group": True,
                })
                continue
            killed, desc = _killed_group(rows, akey, gi, gkey, str(issue), pos)
            ev = evaluate_group(rows, akey, gkey, pos)
            spec = spec_for(pos, killed)
            freq = _gfreq(rows, gi, gkey)
            out.append({
                "algo": akey, "algoName": aname,
                "position": pos, "label": label, "series": gkey,
                "seriesLabel": SERIES_LABEL[gkey],
                "planName": aname, "prediction": killed,
                "issue": str(issue),
                "awardRate": ev["awardRate"], "awardRate20": ev.get("awardRate20", 0.0),
                "curLg": ev["curLg"], "curLz": ev["curLz"],
                "histMaxLz": ev["histMaxLz"], "histMaxLg": ev.get("histMaxLg", 0),
                "note": spec.get("note") or "", "spec": spec,
                "trend": {"freq": freq, "desc": desc}, "group": True,
            })
    return out

def group_algorithms():
    """杀组算法目录"""
    return [{"key": a[0], "label": a[1]} for a in GROUP_ALGOS]


# 【性能】回测只取最近 N 期历史。
# 原实现把全部 6800+ 期都传给每个算法、每期回测都重新按整段历史计算，
# 单次全量构建 85 秒，用户点进大厅必然超时。
# 任何回测/预测都只用「最近 _HIST_WINDOW 期」，单次计算量降到约 1/7，
# 且窗口内数据按原顺序保留、最后一期仍是最新期，期号与结果不错位。
_HIST_WINDOW = int(os.environ.get("N28_HIST_WINDOW") or 1000)

def _load_rows():
    """读开奖数据集（【mk102】按文件签名缓存，避免重复解析 JSON）。"""
    key = _ds_key()
    if key is not None and _DS_CACHE.get("key") == key:
        return _DS_CACHE["rows"]
    try:
        d = json.load(open(DATASET, encoding="utf-8"))
        rows = d.get("rows") or []
        rows = [r for r in rows if all(k in r for k in ("a", "b", "c"))]
        rows.sort(key=lambda x: int(x["issue"]) if str(x["issue"]).isdigit() else 0)
    except Exception:
        return []
    if _HIST_WINDOW > 0 and len(rows) > _HIST_WINDOW:
        rows = rows[-_HIST_WINDOW:]
    if key is not None:
        _DS_CACHE["key"] = key
        _DS_CACHE["rows"] = rows
        # 数据集变了：仅保留按期号命中的缓存，不再整批失效
        with _CACHE_LOCK:
            if len(_BUILD_CACHE) > _CACHE_MAX:
                _BUILD_CACHE.clear()
    return rows


def _rnd_for(issue, position):
    seed = int(hashlib.sha256(("%s|%s" % (issue, position)).encode()).hexdigest()[:12], 16)
    return _rnd.Random(seed)


def _digits(seed, count):
    """从给定随机源抽 count 个数字并升序"""
    r = _rnd.Random(seed)
    return "".join(sorted(r.sample("0123456789", count)))


def kill_digits(issue, position, count):
    """该期该位置随机杀的数字（升序字符串，如 '07'）—— 算法: 随机"""
    return _digits(int(hashlib.sha256(("%s|%s|random" % (issue, position)).encode()).hexdigest()[:12], 16), count)


# ---------------------------------------------------------------------------
# 多算法杀号（每个算法是一种独立的"预测下期不杀什么"策略）
#   每个算法输出：该球该期杀哪 N 个数字。全部用真实历史统计 + 当期期号做种子，
#   保证每期会变、同期固定可查。真实回测胜率由 evaluate 对每种算法单独算。
# ---------------------------------------------------------------------------
def _freq(rows, ball, window):
    """近 window 期该球各数字出现频次 {d: n}"""
    seg = rows[-window:] if window else rows
    cnt = {str(d): 0 for d in range(10)}
    for rr in seg:
        v = rr.get(ball)
        if v is not None:
            cnt[str(v)] += 1
    return cnt


def _miss(rows, ball):
    """各数字当前遗漏期数 {d: n}"""
    n = len(rows)
    last = {d: n for d in map(str, range(10))}
    for i in range(n - 1, max(0, n - 500) - 1, -1):
        v = rows[i].get(ball)
        if v is not None and last[str(v)] == n:
            last[str(v)] = i
    return {d: (n - 1 - last[d]) for d in map(str, range(10))}


# ---------------------------------------------------------------------------
# 每个算法返回"应杀得分"字典 {数字: 得分}（得分越高越倾向被杀）。
# 再由 _killed_with_issue 用当期期号做种子，对得分加确定性抖动后排序取前 N，
# 从而：真正用算法逻辑算（得分体现冷/热/周期倾向）+ 每期结果不同 + 同期固定。
# ---------------------------------------------------------------------------
def algo_cold(rows, i, ball, n, window=30):
    cnt = _freq(rows[:i], ball, window)
    mx = max(cnt.values()) if cnt else 1
    # 越冷得分越高（倾向杀冷）
    return {d: float(mx - cnt[d]) / (mx + 1.0) for d in cnt}, "近%d期出最少的号" % window


def algo_hot(rows, i, ball, n, window=30):
    cnt = _freq(rows[:i], ball, window)
    mx = max(cnt.values()) if cnt else 1
    # 越热得分越高（倾向杀热，热极必反）
    return {d: float(cnt[d]) / (mx + 1.0) for d in cnt}, "近%d期出最多的号" % window


def algo_overdue(rows, i, ball, n):
    m = _miss(rows[:i], ball)
    mx = max(m.values()) if m else 1
    # 遗漏越久得分越高（倾向杀长遗漏回补）
    return {d: float(m[d]) / (mx + 1.0) for d in m}, "长遗漏回补"


def algo_coldhot(rows, i, ball, n, window=30):
    cnt = _freq(rows[:i], ball, window)
    mx = max(cnt.values()) if cnt else 1
    cold_s = {d: float(mx - cnt[d]) / (mx + 1.0) for d in cnt}
    hot_s = {d: float(cnt[d]) / (mx + 1.0) for d in cnt}
    return {d: (cold_s[d] + hot_s[d]) for d in cnt}, "冷热混合"


def algo_overdue_cold(rows, i, ball, n, window=30):
    cnt = _freq(rows[:i], ball, window)
    m = _miss(rows[:i], ball)
    mx = max(m.values()) if m else 1
    score = {d: 0.6 * (m[d] / (mx + 1.0)) + 0.4 * (1.0 - (cnt[d] / (cnt[d] + 1.0))) for d in cnt}
    return score, "遗漏+冷混合"


def algo_weighted(rows, i, ball, n, window=60):
    """近 window 期频率加权：频率越低得分越高（偏杀冷），仍带随机扰动"""
    cnt = _freq(rows[:i], ball, window)
    return {d: 1.0 / (cnt[d] + 0.5) for d in cnt}, "频率加权随机"


def algo_markov(rows, i, ball, n):
    """马尔可夫转移：用上期号码，统计该号历史上下一期开出各数字的频次，杀出现最少的转移"""
    up = str(rows[i - 1][ball])
    cnt = {d: 0 for d in map(str, range(10))}
    for k in range(1, len(rows[:i]) - 1):
        if str(rows[k - 1][ball]) == up:
            cnt[str(rows[k][ball])] += 1
    if sum(cnt.values()) == 0:
        return algo_weighted(rows, i, ball, n)
    mn = min(cnt.values()) if cnt else 0
    return {d: float(cnt[d]) for d in cnt if True}, "马尔可夫转移"


def algo_cycle(rows, i, ball, n):
    """周期回算：以"周期相位"为回归键，相位相似度加权 + 冷回补，杀相位下走向最少的号"""
    up = str(rows[i - 1][ball]) if i else ""
    cnt = {d: 0 for d in map(str, range(10))}
    for k in range(1, len(rows[:i]) - 1):
        prev = str(rows[k - 1][ball])
        if prev == up or (prev and up and abs(int(prev) - int(up)) <= 2):
            weight = 1.5 if prev == up else 1.0
            cnt[str(rows[k][ball])] += weight
    if sum(cnt.values()) < n * 2:
        cold = {d: 0 for d in map(str, range(10))}
        for k in range(max(0, i - 30), i):
            cold[str(rows[k][ball])] += 1
        for d in map(str, range(10)):
            cnt[d] += 10.0 + (30.0 - cold.get(d, 0))
    if sum(cnt.values()) == 0:
        return algo_weighted(rows, i, ball, n)
    return dict(cnt), "周期相位回算"


def algo_bigsmall(rows, i, ball, n, window=40):
    """大小区：近 window 期偏大则倾向杀大号的号（赌回小），偏小反之"""
    cnt = _freq(rows[:i], ball, window)
    ssum = sum(cnt[d] for d in "01234")
    bsum = sum(cnt[d] for d in "56789")
    score = {d: 0.0 for d in cnt}
    if bsum >= ssum:  # 偏大 -> 大号得分高（倾向杀大）
        for d in "56789":
            score[d] += 1.0
    else:
        for d in "01234":
            score[d] += 1.0
    return score, "大小区切换"


def algo_oddeven(rows, i, ball, n, window=40):
    """奇偶区：近 window 期偏奇则倾向杀奇号（赌回偶），偏偶反之"""
    cnt = _freq(rows[:i], ball, window)
    odd = sum(cnt[d] for d in "13579")
    even = sum(cnt[d] for d in "02468")
    score = {d: 0.0 for d in cnt}
    if odd >= even:  # 偏奇 -> 奇号得分高
        for d in "13579":
            score[d] += 1.0
    else:
        for d in "02468":
            score[d] += 1.0
    return score, "奇偶区切换"


# 算法目录：key -> (函数, 显示名, 是否需要上一期记录以便评估)
ALGORITHMS = [
    ("random",  kill_digits,      "随机杀号"),
    ("cold",    algo_cold,        "冷号回补"),
    ("hot",     algo_hot,         "热号追踪"),
    ("overdue", algo_overdue,     "长遗漏回补"),
    ("coldhot", algo_coldhot,     "冷热混合"),
    ("odcold",  algo_overdue_cold,"遗漏+冷混合"),
    ("weighted",algo_weighted,    "频率加权"),
    ("markov",  algo_markov,      "马尔可夫"),
    ("cycle",   algo_cycle,       "周期回算"),
    ("bigsmall",algo_bigsmall,    "大小区切换"),
    ("oddeven", algo_oddeven,     "奇偶区切换"),
]
ALGO_FN = {a[0]: a[1] for a in ALGORITHMS}

def _scores_of(fn, rows, i, ball, count):
    """调用算法，返回 (得分字典, 说明)。算法现在返回 (scores, desc)。"""
    res = fn(rows[:i], i, ball, count)
    if isinstance(res, tuple) and len(res) == 2 and isinstance(res[0], dict):
        return res
    # 容错：若某算法仍返回旧字符串格式，转成等分字典
    return {d: 1.0 for d in "0123456789"}, "算法杀号"



def _select(scores, count, rng=None):
    """纯确定性地选出应杀号：按得分从高到低取前 N 个（算法\"算\"出来的结果）。
    不做随机抽样——这样每个算法的预测是确定的、可解释的。"""
    order = sorted(scores, key=lambda d: (-float(scores[d]), int(d)))
    picked = [d for d in order[:count]]
    return "".join(sorted(picked))


def kill_by_algo(rows, algo_key, issue_idx, ball, count):
    """用指定算法杀当期（回测/纯算法用，不加期号扰动）。"""
    fn = ALGO_FN[algo_key]
    if algo_key == "random":
        issue = rows[issue_idx]["issue"] if issue_idx < len(rows) else ""
        return kill_digits(str(issue), "p|%s|%d" % (ball, count), count), "纯随机"
    rows_hist = rows[:issue_idx]
    if not rows_hist:
        return _digits(int(hashlib.sha256(("empty|%s" % ball).encode()).hexdigest()[:12], 16), count), "随机"
    scores, desc = _scores_of(fn, rows, issue_idx, ball, count)
    return _select(scores, count, _rnd), desc or "算法杀号"


def _kill_at(rows, algo_key, issue_idx, ball, count, position):
    """统一按算法杀当期（evaluate 用），返回 (杀号字符串, 说明)。"""
    return kill_by_algo(rows, algo_key, issue_idx, ball, count)


def _killed_with_issue(rows, algo_key, ball, count, issue, position):
    """当期杀号：真正用算法逻辑算得"应杀得分"，再用当期期号做确定性抖动取前 N。
    保证：每期结果不同、同期固定、保留算法特色。"""
    fn = ALGO_FN[algo_key]
    if algo_key == "random":
        return kill_digits(str(issue), "p|%s|%d" % (ball, count), count), "纯随机"
    rows_hist = rows[:len(rows)]
    scores, desc = _scores_of(fn, rows, len(rows) - 1, ball, count)
    if not scores:
        return kill_digits(str(issue), "p|%s|%d" % (ball, count), count), desc or "随机"
    seed = int(hashlib.sha256(("%s|%s|c=%d" % (issue, ball, count)).encode()).hexdigest()[:12], 16)
    return _select(scores, count, _rnd.Random(seed)), (desc or "算法杀号")


def spec_for(position, killed):
    """杀号 -> 下注规格 {kind, items, note}"""
    gentry = next((x for x in GROUP_DEFS if x[0] == position), None)
    if gentry:
        _pos, label, gkey, cands, kind = gentry
        # 【mk121】killed 可能是 "大单+小双" 形式（杀两组）
        ks = [x for x in str(killed).split("+") if x]
        if not ks or any(k not in cands for k in ks):
            return {"kind": "custom", "items": [], "note": "未知杀组"}
        if len(ks) == 1:
            bets = list(GROUP_BETS.get(ks[0]) or [c for c in cands if c != ks[0]])
        else:
            bets = [c for c in cands if c not in ks]
        items = [{"content": c} for c in bets]
        if len(ks) == 1:
            note = "%s：杀「%s」→ 下 %s（%d 注）" % (label, ks[0], "/".join(bets), len(bets))
        else:
            note = "%s：杀「%s」→ 下 %s（%d 注）" % (label, " + ".join(ks), "/".join(bets), len(bets))
        return {"kind": kind, "items": items, "note": note}
    if position.startswith(("a_kill", "b_kill", "c_kill")):
        ball = position[0].upper()
        cover = [n for n in "0123456789" if n not in killed]
        items = [{"content": "%s%s" % (ball, n)} for n in cover]
        note = "杀 %s → %s 位不下 %s，覆盖 %s（%d 码）" % (
            ",".join(killed), ball, ",".join(killed), "".join(cover), len(cover))
        return {"kind": "ballnum", "items": items, "note": note}
    if position.startswith("combo_kill"):
        items = []
        for ball in "ABC":
            for n in "0123456789":
                if n not in killed:
                    items.append({"content": "%s%s" % (ball, n)})
        note = "组合杀 %s → 三球均不下 %s（%d 码）" % (
            ",".join(killed), ",".join(killed), len(items))
        return {"kind": "ballnum", "items": items, "note": note}
    return {"kind": "custom", "items": [], "note": "未知位置"}


def ball_trend(rows, ball, window=30):
    """该球近 window 期的冷/热/遗漏走势标签：
    返回 {cold:[..], hot:[..], overdue:[..], last:[{d,n}]}
    - cold      : 出现次数最少的 3 个号（冷号）
    - hot       : 出现次数最多的 3 个号（热号）
    - overdue   : 距上次开出最久的 3 个号（长遗漏）
    - miss      : 每号当前遗漏期数
    """
    seg = rows[-window:] or rows
    cnt = {str(d): 0 for d in range(10)}
    for r in seg:
        val = r.get(ball)
        if val is not None:
            cnt[str(val)] += 1
    order = sorted(cnt, key=lambda d: (-cnt[d], d))
    cold = sorted(cnt, key=lambda d: (cnt[d], d))[:3]
    hot = order[:3]
    # 遗漏：从尾部往回数，找到每号上次出现位置
    last = {}
    n = len(rows)
    for d in map(str, range(10)):
        last[d] = n
    for i in range(n - 1, max(0, n - 300) - 1, -1):
        v = rows[i].get(ball)
        if v is not None and last[str(v)] == n:
            last[str(v)] = i
    miss = {d: (n - 1 - last[d]) for d in map(str, range(10))}
    overdue = sorted(miss, key=lambda d: -miss[d])[:3]
    return {"cold": cold, "hot": hot, "overdue": overdue, "miss": miss}


def evaluate(rows, position, count, balls, algo="random", lookback=100, warm=30):
    """用真实历史回放该位置，对指定算法单独回测（使用 issue_idx 之前的历史，不偷看当期）

    【mk102】结果按 (数据集签名, algo, position, count, balls, lookback, warm) 缓存：
    回测只依赖历史，与当期无关，换期不需要重算。
    """
    _ck = (_ds_key(), algo, position, count, tuple(balls), lookback, warm)
    _hit = _EVAL_CACHE.get(_ck)
    if _hit is not None:
        return _hit
    total = len(rows)
    start = max(warm, total - lookback - 1)
    flags = []
    for i in range(start, total - 1):
        killed, _d = _kill_at(rows, algo, i, balls[0], count, position)
        drawn = [rows[i + 1][b] for b in balls]
        ok = all(str(x) not in killed for x in drawn)
        flags.append(1 if ok else 0)
    _res = _stats_flags(flags)
    _cache_put(_EVAL_CACHE, _ck, _res)
    return _res


def build(issue=None, algo=None):
    """生成当期预测卡片：每种算法 × 每个位置 一张独立卡。
    - algo=None : 全部算法（默认）
    - algo=key  : 只出该算法的卡片

    【mk102】结果按 (数据集签名, issue, algo) 缓存：
    同期号重复请求（刷新/多标签/重试）直接命中，避免每次 2.3s 的 CPU 计算
    阻塞整个 Flask 进程。换期或数据更新后自动失效。
    """
    rows = _load_rows()
    if not issue:
        issue = str(int(rows[-1]["issue"]) + 1) if rows else "next"
    # 缓存键不再含数据集签名：同一期号的结果只取决于该期之前的历史，
    # 数据文件刷新（+100 期）不会改变旧期的结论，无需整批重算。
    _bkey = ("issue", str(issue), algo)
    _bhit = _BUILD_CACHE.get(_bkey)
    if _bhit is not None:
        return _bhit
    algos = [a for a in ALGORITHMS if algo is None or a[0] == algo]
    out = []
    for akey, _fn, aname in algos:
        for pos, label, series, count, balls in KILL_POSITIONS:
            # 每期(期号)决定杀号：保留算法特色 + 确定性抽取，保证每期变、同期固定
            killed, _d = _killed_with_issue(rows, akey, balls[0], count, str(issue), pos)
            ev = evaluate(rows, pos, count, balls, algo=akey)
            spec = spec_for(pos, killed)
            # 走势标签
            trend = {}
            if series == "combo_kill":
                tr = [ball_trend(rows, b) for b in balls]
                trend = {"cold": sorted(set(sum([t["cold"] for t in tr], [])), key=int)[:4],
                         "hot": sorted(set(sum([t["hot"] for t in tr], [])), key=int)[:4],
                         "overdue": sorted(set(sum([t["overdue"] for t in tr], [])), key=int)[:4]}
            else:
                trend = ball_trend(rows, balls[0])
            out.append({
                "algo": akey, "algoName": aname,
                "position": pos, "label": label, "series": series,
                "seriesLabel": SERIES_LABEL[series],
                "planName": aname, "prediction": killed,
                "issue": str(issue),
                "awardRate": ev["awardRate"], "awardRate20": ev.get("awardRate20", 0.0),
                "curLg": ev["curLg"], "curLz": ev["curLz"],
                "histMaxLz": ev["histMaxLz"], "histMaxLg": ev.get("histMaxLg", 0),
                "note": spec["note"],
                "trend": trend,
                "spec": spec,
            })
    try:
        out.extend(build_groups(issue, algo))
    except Exception:
        pass
    out.sort(key=lambda x: (x["algo"], x["series"], x["position"]))
    _bval = {"issue": str(issue), "basedOn": rows[-1]["issue"] if rows else None,
             "algos": [a[0] for a in algos],
             "algoNames": {a[0]: a[2] for a in algos},
             "total": len(out), "list": out}
    _cache_put(_BUILD_CACHE, _bkey, _bval)
    return _bval


def build_one(algo_key, position):
    """只算「指定算法 × 指定位置」的单张卡（自定义玩法联调用，避免全量 170 位置回测拖慢）。
    返回卡片 dict 或 None。"""
    rows = _load_rows()
    if not rows:
        return None
    issue = str(int(rows[-1]["issue"]) + 1)
    entry = next((x for x in KILL_POSITIONS if x[0] == position), None)
    gentry_probe = next((x for x in GROUP_DEFS if x[0] == position), None)
    if not entry and not gentry_probe:
        return None
    gentry = next((x for x in GROUP_DEFS if x[0] == position), None)
    if gentry:
        _pos, label, gkey, cands, kind = gentry
        killed, _d = _killed_group(rows, algo_key, len(rows), gkey, issue, position)
        ev = evaluate_group(rows, algo_key, gkey, position)
        spec = spec_for(position, killed)
        freq = _gfreq(rows, len(rows), gkey)
        return {
            "algo": algo_key,
            "algoName": next((a[1] for a in GROUP_ALGOS if a[0] == algo_key), algo_key),
            "position": position, "label": label, "series": gkey,
            "seriesLabel": SERIES_LABEL[gkey],
            "planName": next((a[1] for a in GROUP_ALGOS if a[0] == algo_key), algo_key),
            "prediction": killed, "issue": issue,
            "awardRate": ev["awardRate"], "awardRate20": ev.get("awardRate20", 0.0),
            "curLg": ev["curLg"], "curLz": ev["curLz"],
            "histMaxLz": ev["histMaxLz"], "histMaxLg": ev.get("histMaxLg", 0),
            "note": spec.get("note") or "", "spec": spec,
            "trend": {"freq": freq, "desc": _d}, "group": True,
        }
    _pos, label, series, count, balls = entry
    killed, _d = _killed_with_issue(rows, algo_key, balls[0], count, issue, position)
    ev = evaluate(rows, position, count, balls, algo=algo_key)
    spec = spec_for(position, killed)
    # 走势标签
    if series == "combo_kill":
        tr = [ball_trend(rows, b) for b in balls]
        trend = {"cold": sorted(set(sum([t["cold"] for t in tr], [])), key=int)[:4],
                 "hot": sorted(set(sum([t["hot"] for t in tr], [])), key=int)[:4],
                 "overdue": sorted(set(sum([t["overdue"] for t in tr], [])), key=int)[:4]}
    else:
        trend = ball_trend(rows, balls[0])
    return {
        "algo": algo_key,
        "algoName": next((a[2] for a in ALGORITHMS if a[0] == algo_key), algo_key),
        "position": position, "label": label, "series": series,
        "seriesLabel": SERIES_LABEL[series],
        "planName": next((a[2] for a in ALGORITHMS if a[0] == algo_key), algo_key),
        "prediction": killed, "issue": issue,
        "awardRate": ev["awardRate"], "awardRate20": ev.get("awardRate20", 0.0),
        "curLg": ev["curLg"], "curLz": ev["curLz"],
        "histMaxLz": ev["histMaxLz"], "histMaxLg": ev.get("histMaxLg", 0),
        "note": spec["note"], "trend": trend, "spec": spec,
    }


# ---------------------------------------------------------------------------
# 【mk122】「自动选算法」模式表：算法大厅实时筛选。
#   metric=rate → 按近 N 期胜率挑最高；metric=hit → 按连胜挑最高。
#   key 直接存在 bet_config / pair_config 的 algo 字段里，向后兼容旧值
#   （auto / rate / best / "" 等价 rate100）。
# ---------------------------------------------------------------------------
AUTO_SPECS = {
    "rate20":  {"metric": "rate", "lookback": 20,  "label": "近 20 期胜率最高"},
    "rate50":  {"metric": "rate", "lookback": 50,  "label": "近 50 期胜率最高"},
    "rate100": {"metric": "rate", "lookback": 100, "label": "近 100 期胜率最高"},
    "hitmax":  {"metric": "hit",  "lookback": 100, "label": "连胜最高"},
}
# 旧值 → 新 key（历史配置兼容）
AUTO_ALIAS = {"": "rate100", "auto": "rate100", "rate": "rate100", "best": "rate100"}

def auto_spec(mode):
    """【mk122】模式 key → spec；未知模式返回 None（表示按自定义算法处理）。"""
    k = AUTO_ALIAS.get(str(mode or "").strip(), None)
    if k:
        return AUTO_SPECS[k], k
    k2 = str(mode or "").strip()
    if k2 in AUTO_SPECS:
        return AUTO_SPECS[k2], k2
    return None, None

def _metric_value(ev, metric):
    """【mk122】从回测结果取排序指标：
    rate → 近 N 期胜率；hit → 当前连中优先，最高连中次之（真正意义上的「连胜」）。
    """
    if metric == "hit":
        return (float(ev.get("curLg") or 0), float(ev.get("histMaxLg") or 0))
    return (float(ev.get("awardRate") or 0),)

def best_algo(position, lookback=100, metric="rate"):
    """【mk89/mk122/mk184】自动选最优算法（本地 + 与28合并）。
    position : 杀号位置（数字位或组盘位）
    lookback : 回测口径期数（20 / 50 / 100）
    metric   : rate=按胜率最高 / hit=按连胜最高
    返回 (algo_key, value)；value 为胜率(%) 或连胜期数。
    数字位用 ALGORITHMS，组盘位用 GROUP_ALGOS（TG 算法走自身维度口径）。
    """
    rows = _load_rows()
    if not rows:
        return None, 0.0
    try:
        gentry = next((x for x in GROUP_DEFS if x[0] == position), None)
        if gentry:
            gkey = gentry[2]
            best, best_v = None, None
            for a in GROUP_ALGOS:
                # 【mk91】维度过滤：TG 算法只在指定维度有效（如 tg_sz4 只服务 group_combo），
                # 否则会选出在该位置根本不存在的算法 → 杀值取不到。
                _d = _TG_DIM.get(a[0])
                if _d and _d != gkey:
                    continue
                try:
                    # 【mk122】TG 算法走自身公式回测（evaluate_tg），非 TG 走组杀回测；
                    # 旧实现在此处把 TG 算法当普通算法回测会退化成随机，故分开处理。
                    if a[0] in _TG_DIM:
                        ev = evaluate_tg(rows, a[0], gkey, position, lookback=lookback)
                    else:
                        ev = evaluate_group(rows, a[0], gkey, position, lookback=lookback)
                    v = _metric_value(ev, metric)
                except Exception:
                    continue
                if best_v is None or v > best_v:
                    best, best_v = a[0], v
            return best, (float(best_v[0]) if best_v else 0.0)
        entry = next((x for x in KILL_POSITIONS if x[0] == position), None)
        if not entry:
            return None, 0.0
        _pos, _label, _series, count, balls = entry
        best, best_v = None, None
        for a in ALGORITHMS:
            try:
                ev = evaluate(rows, position, count, balls, algo=a[0], lookback=lookback)
                v = _metric_value(ev, metric)
            except Exception:
                continue
            if best_v is None or v > best_v:
                best, best_v = a[0], v
        return best, (float(best_v[0]) if best_v else 0.0)
    except Exception:
        return None, 0.0

def best_algo_of(position, mode):
    """【mk122】按「自动模式」选算法。
    mode 为 AUTO_SPECS 的 key（含旧别名）；非自动模式返回 (None, 0.0, None)。
    返回 (algo_key, value, label)。
    """
    spec, key = auto_spec(mode)
    if not spec:
        return None, 0.0, None
    algo, v = best_algo(position, lookback=spec["lookback"], metric=spec["metric"])
    return algo, v, spec["label"]

def auto_modes():
    """【mk122】自动模式目录（前端下拉分区块用）。"""
    return [{"key": k, "label": v["label"], "metric": v["metric"],
             "lookback": v["lookback"]} for k, v in AUTO_SPECS.items()]

def is_auto(mode):
    """【mk122】判断是否自动模式（含旧别名）。"""
    return auto_spec(mode)[1] is not None

# ---------------------------------------------------------------------------
# 【mk123】双下拉：模式（胜率最高/连胜最高/自定义）+ 参数（期数 / 具体算法）
#   存储值仍是一个 key（rate20/rate50/rate100/hitmax/具体算法），
#   只是前端拆成两个窗口，选「连胜最高」时第二个窗口不出现。
# ---------------------------------------------------------------------------
_RATE_PARAMS = [
    {"key": "rate20", "label": "近 20 期"},
    {"key": "rate50", "label": "近 50 期"},
    {"key": "rate100", "label": "近 100 期"},
]

def auto_ui_modes():
    """【mk123】模式列表（前端第一个下拉）。params 为第二个下拉的可选项，
    空列表 = 不需要第二个下拉（如「连胜最高」）。
    """
    return [
        {"key": "rate", "label": "胜率最高", "paramLabel": "统计期数",
         "params": [dict(x) for x in _RATE_PARAMS], "paramType": "period"},
        {"key": "hit", "label": "连胜最高", "paramLabel": "",
         "params": [], "paramType": None},
        {"key": "custom", "label": "自定义算法", "paramLabel": "选择算法",
         "params": [], "paramType": "algo"},   # params 由调用方填入具体算法
    ]

def split_mode(v):
    """【mk123】存储值 → (模式, 参数)。
    rate20/rate50/rate100 → ("rate", 原值)；hitmax → ("hit", "")；其余 → ("custom", 算法key)。
    旧值（auto/rate/best/空）等价 rate100。
    """
    _spec, key = auto_spec(v)
    if key in ("rate20", "rate50", "rate100"):
        return "rate", key
    if key == "hitmax":
        return "hit", ""
    return "custom", str(v or "").strip()

def join_mode(mode, param):
    """【mk123】(模式, 参数) → 存储值。非法组合回退到 rate100。"""
    mode = str(mode or "").strip()
    param = str(param or "").strip()
    if mode == "rate":
        return param if param in ("rate20", "rate50", "rate100") else "rate100"
    if mode == "hit":
        return "hitmax"
    return param or "rate100"


def catalog():
    """随机杀号的系列 -> 玩法 两级目录（自定义玩法编辑器的下拉数据）"""
    series = []
    for skey in ("a_kill", "b_kill", "c_kill", "combo_kill"):
        positions = [{"position": p, "label": l} for p, l, s, _n, _b in KILL_POSITIONS if s == skey]
        series.append({"key": skey, "label": SERIES_LABEL[skey], "positions": positions})
    for gpos, glabel, gkey, _c, _k in GROUP_DEFS:
        series.append({"key": gkey, "label": SERIES_LABEL[gkey],
                       "positions": [{"position": gpos, "label": glabel}]})
    return series


def algorithms():
    """算法目录（前端下拉/分组）"""
    out = [{"key": a[0], "label": a[2]} for a in ALGORITHMS]
    # 【TG 算法导入】TG 杀组算法也进下拉，便于用户单独筛选（否则只能靠"全部算法"里翻卡片）
    out += [{"key": a[0], "label": a[1]} for a in GROUP_ALGOS if a[0] in _TG_DIM]
    return out


if __name__ == "__main__":
    import sys
    r = build(sys.argv[1] if len(sys.argv) > 1 else None)
    print("期号:", r["issue"], "基于:", r["basedOn"], "算法数:", len(r["algos"]), "卡片数:", r["total"])
    for x in r["list"]:
        print("  [%s] %-10s %s  胜率%5.1f%% 连中%d 连挂%d 史挂%d" % (
            x["algoName"], x["label"], x["prediction"], x["awardRate"], x["curLg"], x["curLz"], x["histMaxLz"]))
    if "--catalog" in sys.argv:
        print("catalog:", json.dumps(catalog(), ensure_ascii=False))
# Same immutable dataset and prefix share pure computations across hall/report readers.
from functools import lru_cache as _perf_lru
_PERF_ROWS = {}
_PERF_LOCK = threading.RLock()
def _perf_rows_key(rows):
    key=(id(rows),len(rows),str(rows[-1].get('issue') if rows else ''))
    with _PERF_LOCK:
        if key not in _PERF_ROWS:
            if len(_PERF_ROWS)>=4:
                _hist_cached.cache_clear();_kill_cached.cache_clear();_eval_cached.cache_clear()
                _PERF_ROWS.clear()
            _PERF_ROWS[key]=rows
    return key
@_perf_lru(maxsize=512)
def _hist_cached(key,gi):
    return _xd_hist_uncached(_PERF_ROWS[key],gi)
def _xd_hist(rows,gi):
    return _hist_cached(_perf_rows_key(rows),gi)
@_perf_lru(maxsize=8192)
def _kill_cached(key,algo,gi):
    return _tg_kill_uncached(algo,_PERF_ROWS[key],gi)
def _tg_kill(algo_key,rows,gi):
    return _kill_cached(_perf_rows_key(rows),algo_key,gi)
@_perf_lru(maxsize=1024)
def _eval_cached(key,algo,gkey,position,lookback,warm):
    return _evaluate_tg_uncached(_PERF_ROWS[key],algo,gkey,position,lookback,warm)
def evaluate_tg(rows,algo_key,gkey,position,lookback=100,warm=30):
    return dict(_eval_cached(_perf_rows_key(rows),algo_key,gkey,position,lookback,warm))

# A cold build must run once, rather than each concurrent request rebuilding it.
import functools as _perf_ft
# 增量缓存后单次计算已降到毫秒级，不再用全局锁串行化：
# 全局锁会让冷启动时所有大厅请求排队等待，反而造成“卡一辈子”。
# 这里只在「同一 key 正在计算」时去重，其余请求并行读缓存。
_INFLIGHT = {}
_INFLIGHT_LK = threading.RLock()


def _dedup_compute(fn):
    @_perf_ft.wraps(fn)
    def wrapped(*args, **kwargs):
        key = (getattr(fn, "__name__", "f"),) + tuple(map(str, args)) + tuple(
            "%s=%s" % (k, kwargs[k]) for k in sorted(kwargs))
        with _INFLIGHT_LK:
            ev = _INFLIGHT.get(key)
            if ev is None:
                ev = threading.Event()
                _INFLIGHT[key] = ev
                owner = True
            else:
                owner = False
        if not owner:
            ev.wait()
            try:
                return fn(*args, **kwargs)
            except Exception:
                raise
        try:
            return fn(*args, **kwargs)
        finally:
            with _INFLIGHT_LK:
                _INFLIGHT.pop(key, None)
            ev.set()
    return wrapped


build = _dedup_compute(build)
build_groups = _dedup_compute(build_groups)
best_algo = _dedup_compute(best_algo)
# All derived algorithms use the same transition/cold votes for a given prefix.
_hist_refs = {}
def _memo_hist_vote(fn):
    cache = {}
    @_perf_ft.wraps(fn)
    def wrapped(history,*args,**kwargs):
        key=(id(history),len(history),args,tuple(sorted(kwargs.items())))
        hit=cache.get(key)
        if hit is not None and hit[0] is history:
            return hit[1]
        value=fn(history,*args,**kwargs)
        if len(cache)>512:cache.clear()
        cache[key]=(history,value)
        return value
    return wrapped
_xd_trend_kill = _memo_hist_vote(_xd_trend_kill)
_xd_hotcold_kill = _memo_hist_vote(_xd_hotcold_kill)
