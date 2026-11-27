# -*- coding: utf-8 -*-
"""
mk40 · 5 玩法真实决策模块
==================================================
把前端 5 个玩法的配置字段真正接进引擎决策链。

覆盖玩法（PLAYS 中未注释的 5 个）：
  01 regular   常规投注   → betKind / betString / contentCount / fixedAmount
  03 chase     追号玩法   → triggerLose / chaseUp / maxTotal / chaseMode / missStreak
  04 algorithm 算法大厅   → tasks[]（betTypes / syncSortBy / statWindow / betMode）
                            + algo_store 算法广场真实算法
  07 dragon    长龙捕手   → shape / playGroup / minLen / betType / fixedAmount
  08 miss      遗漏追号   → taskCount / enabledCount / missMin / chaseUp / fixedAmount

统一出口：predict_units(play_key, mod, history, ctx) -> [unit, ...]
  unit = {"kind": "special|ball|abc", "shape": "大单", "content": "大单",
          "amount": 100.0, "num": 21, "src": "regular|chase|..."}

引擎侧无需再判断文案，本模块直接产出「内容 + 金额」，交给
engine_core.assemble_bet_content / _norm_bet_message 出口统一。
"""
import re
import time
from typing import Dict, Any, List, Optional, Tuple

# ---------------------------------------------------------------- 基础工具
BIG_THRESHOLD = 14          # 和值 >= 14 为大


def _int(v, d=0):
    try:
        return int(v)
    except (TypeError, ValueError):
        return d


def _flt(v, d=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


def _sums(history):
    """历史和值序列，newest-first（与 pc28.get_history 一致）。"""
    out = []
    for it in (history or []):
        try:
            out.append(int(it.get("sum", -1)))
        except (TypeError, ValueError):
            continue
    return [s for s in out if 0 <= s <= 27]

# mk41：真实落库结构 = {pickMode, tasks:[{amount,...}], <模块级字段>}
# 模块顶层【没有】fixedAmount，金额只在 tasks[i].amount 里。统一取值口径。
def _task0(mod):
    """取模块首个任务（真实配置的金额/投注类型都挂在这里）。"""
    ts = (mod or {}).get("tasks")
    if isinstance(ts, list) and ts:
        return ts[0] if isinstance(ts[0], dict) else {}
    return {}

def module_base(mod, ctx=None, default=1.0):
    """统一基础金额：模块级 fixedAmount > tasks[0].amount > ctx.amount > default。"""
    mod = mod or {}
    v = _flt(mod.get("fixedAmount"), 0)
    if v > 0:
        return v
    t0 = _task0(mod)
    v = _flt(t0.get("amount"), 0)
    if v > 0:
        return v
    for t in (mod.get("tasks") or []):
        if isinstance(t, dict) and t.get("enabled", True):
            v = _flt(t.get("amount"), 0)
            if v > 0:
                return v
    v = _flt((ctx or {}).get("amount"), 0) or _flt((ctx or {}).get("base_amount"), 0)
    return v if v > 0 else default

def chase_up_of(mod, key="chaseUp", default=2):
    """追号倍数安全取值：真实落库是枚举字符串（fixed/double/fib/...），
    不是数字。枚举值映射为倍数；纯数字直接采用。避免 _int('fixed') 取默认 2
    再被当成 2^N 底数导致金额爆炸。"""
    enums = {"fixed": 1, "double": 2, "triple": 3, "fib": 2,
             "custom": 2, "none": 1}
    raw = (mod or {}).get(key)
    if isinstance(raw, str):
        s = raw.strip().lower()
        if s in enums:
            return max(1, enums[s])
        try:
            return max(1, int(float(s)))
        except (TypeError, ValueError):
            return max(1, _int(default, 2))
    if raw is None:
        return max(1, _int(default, 2))
    return max(1, _int(raw, _int(default, 2)))

MAX_CHASE_TIMES = 20        # 追号期数硬上限，杜绝 2^999 溢出
TASK_LIMIT_SOFT = 100       # 单模块任务数软上限（与 play_model.TASK_LIMIT 对齐）
MAX_BET_AMOUNT = 1000000.0  # 单注金额硬上限（对齐前端示例最大值，防溢出）


def dir_of(s):
    return "大" if _int(s) >= BIG_THRESHOLD else "小"


def oe_of(s):
    return "单" if _int(s) % 2 else "双"


def shape_of(s):
    return dir_of(s) + oe_of(s)


def group_of(s):
    """四组分组：小双=0 小单=1 大双=2 大单=3"""
    s = _int(s)
    if s >= BIG_THRESHOLD:
        return 3 if s % 2 else 2
    return 1 if s % 2 else 0


GROUP_NAME = {0: "小双", 1: "小单", 2: "大双", 3: "大单"}


def reverse_shape(shape, mode="all"):
    """反向投注：all / bs(大小反) / oe(单双反)"""
    t = shape or ""
    if mode == "all":
        return (t.replace("大", "@B").replace("小", "大").replace("@B", "小")
                 .replace("单", "@O").replace("双", "单").replace("@O", "双"))
    if mode == "bs":
        return t.replace("大", "@B").replace("小", "大").replace("@B", "小")
    if mode == "oe":
        return t.replace("单", "@O").replace("双", "单").replace("@O", "双")
    return t


# ---------------------------------------------------------------- 金额层
def amount_for(task, idx=0, win_streak=0, lose_streak=0, base=None):
    """按任务的金额模式算本期金额。
    base      : 兜底基数（任务没填 amount 时用玩法级 fixedAmount）
    betMode   : flat 平注 / martingale 倍投 / 333 三三制
    flatAmtMode: fixed 固定 / percent 百分比 / sequential 顺序金额
    """
    t = task or {}
    mode = t.get("betMode") or "flat"
    unit = _flt(t.get("amount"))
    if unit <= 0:
        unit = _flt(base) or 1.0
    fam = t.get("flatAmtMode") or "fixed"

    # ---- 金额取值 ----
    if mode == "flat":
        if fam == "percent":
            pct = _flt(t.get("percent"))
            val = unit * (pct / 100.0) if pct > 0 else unit
        elif fam == "sequential":
            seq = t.get("seqAmounts") or []
            seq = [_flt(x) for x in seq if _flt(x) > 0]
            val = seq[idx % len(seq)] if seq else unit
        else:
            val = unit
    elif mode == "martingale":
        mul = _int(t.get("martingale"), 2)
        if mul < 2:
            mul = 2
        cap = _int(t.get("martingaleMax"), 30)
        times = min(_int(lose_streak), cap)
        val = unit * (mul ** times)
    elif mode == "333":
        arr = t.get("amt333") or []
        arr = [_flt(x) for x in arr if _flt(x) > 0]
        val = arr[idx % len(arr)] if arr else unit
    else:
        val = unit

    # ---- 连输/连赢结束行为：reset 即回到首档（本函数天然如此） ----
    val = float(val or 0)
    if val <= 0:
        val = 1.0
    if val > MAX_BET_AMOUNT:          # 硬上限，杜绝溢出按天文数字下注
        val = MAX_BET_AMOUNT
    return round(val, 2)


# ---------------------------------------------------------------- 算法源
def _algo_source():
    """惰性导入算法广场，避免循环依赖；失败返回 None。"""
    try:
        import algo_store as AS
        return AS
    except Exception:
        return None


def _hall_top(cat, sort="rate20", window=20, limit=3):
    """从算法广场取 TopN 算法对象。
    sort: rate20|rate100|streak_win|streak_lose|cur_miss|max_hit|new
    """
    AS = _algo_source()
    if not AS:
        return []
    smap = {"rate20": "rate20", "rate100": "rate100",
            "streak_win": "cur_hit", "streak_lose": "cur_miss",
            "cur_miss": "cur_miss", "max_hit": "max_hit", "new": "new"}
    s = smap.get(sort, "rate20")
    try:
        items = AS.list_algos(cat=cat, sort=s, order="desc", limit=max(1, int(limit)))
    except Exception:
        return []
    return items or []


# betTypes 编码 → 算法广场 cat / 形态映射
#   dx 大小  ds 单双  sz 杀组  dz 双组(对角)  lh 龙虎  q4 组合
BET_CATS = {
    "dx": ["dx"],
    "ds": ["ds"],
    "sz": ["sz"],
    "dz": ["dz"],
    "lh": ["dx"],
    "q4": ["dx", "ds", "sz", "dz"],
}


def _algo_predict_text(item):
    """算法对象 → 形态词（大/小/单/双/大单…）。"""
    return (item or {}).get("predict_text") or ""


def _algo_to_shape(item, bet):
    """把算法预测词转成投注形态。
    algo.predict_text 形如「大」「小」「单」「双」「小单」等。
    """
    txt = _algo_predict_text(item)
    if not txt:
        return ""
    d = "大" if "大" in txt else ("小" if "小" in txt else "")
    o = "单" if "单" in txt else ("双" if "双" in txt else "")
    if bet == "dx":
        return d
    if bet == "ds":
        return o
    if bet in ("sz", "dz"):
        return (d + o) if (d and o) else (d or o)
    if bet == "lh":
        return d  # 大小维度代龙虎
    if bet == "q4":
        return (d + o) if (d and o) else (d or o)
    return d + o


# ================================================================ 玩法实现
# ---- 01 常规投注 ---------------------------------------------------------
def play_regular(mod, history, ctx):
    """betKind: 定投(fixed) / 平注(flat)；betString: 用户手写投注内容。
    betString 支持「大单/100 小双/100」这类带金额写法，也支持纯内容。
    """
    mod = mod or {}
    units = []
    raw = (mod.get("betString") or "").strip()
    base = module_base(mod, ctx, 1.0)
    if raw:
        # 先按真空格切组，再逐组拆 内容/金额
        parts = [p for p in re.split(r"\s+", raw) if p.strip()]
        for i, part in enumerate(parts):
            m = re.match(r"^(.+?)[/／](\d+(?:\.\d+)?)$", part)
            if m:
                content, amt = m.group(1).strip(), _flt(m.group(2), base)
            else:
                content, amt = part.strip(), base
            content = content.replace("押", "").strip()
            if not content:
                continue
            units.append({"kind": "special", "shape": content,
                          "content": content, "amount": amt,
                          "src": "regular", "index": i})
        if units:
            return units
    # 没填 betString → 按近 10 期均值兜底
    s = _sums(history)
    n = s[:10]
    avg = (sum(n) / len(n)) if n else 13.5
    cnt = max(1, _int(mod.get("contentCount"), 1))
    sh = shape_of(avg)
    for i in range(cnt):
        units.append({"kind": "special", "shape": sh, "content": sh,
                      "amount": base, "src": "regular-avg", "index": i})
    return units


# ---- 03 追号玩法 ---------------------------------------------------------
def play_chase(mod, history, ctx):
    """triggerLose: 连挂 N 期触发追号；chaseUp: 倍投倍数；maxTotal: 封顶金额。
    chaseMode: fix 固定追 / follow 跟随上一期输的形态反打。
    """
    mod = mod or {}
    s = _sums(history)
    if not s:
        return []
    rt = ctx.get("runtime") or {}
    lose_streak = _int(rt.get("lose_streak"), 0)
    trigger = max(1, _int(mod.get("triggerLose"), 2))
    up = chase_up_of(mod, "chaseUp", 2)
    cap_total = _flt(mod.get("maxTotal"), 0)
    base = module_base(mod, ctx, 1.0)
    # 未达触发条件 → 本玩法不出手（交回主策略）
    if lose_streak < trigger:
        return []

    times = min(lose_streak - trigger + 1, MAX_CHASE_TIMES)
    amt = base * (up ** max(0, times - 1))
    if cap_total > 0:
        amt = min(amt, cap_total)

    mode = mod.get("chaseMode") or "fix"
    if mode == "follow" and rt.get("last_bet_shape"):
        sh = rt.get("last_bet_shape")
    else:
        # 固定追：追近 10 期均值形态
        n = s[:10]
        avg = (sum(n) / len(n)) if n else 13.5
        sh = shape_of(avg)
    return [{"kind": "special", "shape": sh, "content": sh,
             "amount": round(amt, 2), "src": "chase", "index": 0}]


# ---- 04 算法大厅 ---------------------------------------------------------
def play_algorithm(mod, history, ctx):
    """tasks[] 每任务独立：betTypes[] + syncSortBy + statWindow + betMode。
    syncHall=True 时从算法广场取该类型 Top1 的预测作为形态。
    """
    mod = mod or {}
    tasks = mod.get("tasks") or []
    out = []
    fallback_avg = None
    s = _sums(history)
    if s:
        n = s[:10]
        fallback_avg = (sum(n) / len(n)) if n else 13.5

    for ti, t in enumerate(tasks):
        if not t.get("enabled", True):
            continue
        bets = t.get("betTypes") or ["dx"]
        if isinstance(bets, str):
            bets = [bets]
        sort = t.get("syncSortBy") or "rate20"
        win = _int(t.get("statWindow"), 20)
        for bi, bet in enumerate(bets):
            shape = ""
            src = "algorithm"
            if mod.get("syncHall", True):
                cats = BET_CATS.get(bet, ["dx"])
                picked = None
                for cat in cats:
                    top = _hall_top(cat, sort, win, 1)
                    if top:
                        picked = top[0]
                        break
                if picked:
                    shape = _algo_to_shape(picked, bet)
                    src = "algo-hall:" + str(picked.get("name") or picked.get("id"))[:20]
            if not shape and fallback_avg is not None:
                if bet == "dx":
                    shape = dir_of(fallback_avg)
                elif bet == "ds":
                    shape = oe_of(fallback_avg)
                else:
                    shape = shape_of(fallback_avg)
                src = "algorithm-avg"
            if not shape:
                continue
            amt = amount_for(t, idx=bi, lose_streak=_int((ctx.get("runtime") or {}).get("lose_streak")),
                             base=_flt(ctx.get("amount"), 1) or 1.0)
            out.append({"kind": "special", "shape": shape, "content": shape,
                        "amount": amt, "src": src, "index": ti * 10 + bi,
                        "bet": bet})
    return out


# ---- 07 长龙捕手 ---------------------------------------------------------
def play_dragon(mod, history, ctx):
    """真·长龙判定：
      playGroup: bs 大小 / oe 单双 / combo 组合(四组) / lh 龙虎 / edge 首尾
      shape    : long 长龙 / jump 跳龙 / any 任意龙
      minLen   : 龙长度阈值
    """
    mod = mod or {}
    play_group = mod.get("playGroup") or "bs"
    shape = mod.get("shape") or "long"
    min_len = max(2, _int(mod.get("minLen"), 3))
    base = module_base(mod, ctx, 1.0)
    s = _sums(history)
    if len(s) < min_len + 1:
        return []

    # --- 取值序列（newest-first）---
    if play_group == "bs":
        seq = [dir_of(x) for x in s]
    elif play_group == "oe":
        seq = [oe_of(x) for x in s]
    elif play_group == "combo":
        seq = [GROUP_NAME[group_of(x)] for x in s]
    elif play_group == "lh":
        seq = []
        for it in (history or []):
            try:
                seq.append("龙" if _int(it.get("num1")) >= _int(it.get("num3")) else "虎")
            except Exception:
                seq.append("-")
    elif play_group == "edge":
        seq = []
        for it in (history or []):
            try:
                a, d = _int(it.get("num1")), _int(it.get("num3"))
                seq.append("龙" if a >= d else "虎")
            except Exception:
                seq.append("-")
    else:
        seq = [dir_of(x) for x in s]
    seq = [x for x in seq if x != "-"]
    if not seq:
        return []

    # --- 统计当前连续同形态 ---
    cur = seq[0]
    run = 1
    for v in seq[1:]:
        if v == cur:
            run += 1
        else:
            break

    if shape == "long":
        hit = (run >= min_len)
    elif shape == "jump":
        # 跳龙：连续交替，取序列前段交替长度
        alt = 1
        for i in range(1, len(seq)):
            if seq[i] != seq[i - 1]:
                alt += 1
            else:
                break
        hit = (alt >= min_len)
        if hit:
            cur = seq[0]
    else:  # any
        hit = (run >= min_len)

    if not hit:
        return []

    amt = base
    if mod.get("betType") == "percent":
        pct = _flt(mod.get("percent"))
        if pct > 0:
            amt = base * (pct / 100.0)
    return [{"kind": "special", "shape": cur, "content": cur,
             "amount": round(amt, 2), "src": "dragon(%s/%s/%d)" % (shape, play_group, run),
             "index": 0}]


# ---- 08 遗漏追号 ---------------------------------------------------------
def play_miss(mod, history, ctx):
    """missMin: 遗漏达到 N 期才追；chaseUp: 追号倍数；taskCount/enabledCount 控制条数。"""
    mod = mod or {}
    s = _sums(history)
    if not s:
        return []
    miss_min = max(1, _int(mod.get("missMin"), 3))
    up = chase_up_of(mod, "chaseUp", 2)
    base = module_base(mod, ctx, 1.0)
    cnt = max(1, _int(mod.get("enabledCount"), _int(mod.get("taskCount"), 1)))
    cnt = min(cnt, 4, TASK_LIMIT_SOFT)

    out = []
    for cand in ("大单", "大双", "小单", "小双"):
        if len(out) >= cnt:
            break
        # 该形态最近一次出现在第几期（newest-first，0 为最新）
        last_idx = None
        for i, x in enumerate(s[:200]):
            if shape_of(x) == cand:
                last_idx = i
                break
        miss = (last_idx + 1) if last_idx is not None else 999
        if miss < miss_min:
            continue
        times = miss - miss_min + 1
        amt = base * (up ** max(0, times - 1))
        out.append({"kind": "special", "shape": cand, "content": cand,
                    "amount": round(amt, 2), "src": "miss(%d期)" % miss,
                    "index": len(out)})
    return out


# ================================================================ 调度入口
PLAY_IMPL = {
    "regular": play_regular,
    "chase": play_chase,
    "algorithm": play_algorithm,
    "dragon": play_dragon,
    "miss": play_miss,
}


def _ambush_block(mod, history, ctx):
    """mk40：伺机层（ambush）——按配置决定「不出手 / 只出手一注」。

    字段：ambushEnabled(开关) / ambushMode(wait|chase) / ambushPeriods(等待期数)
          / ambushChaseWin(追胜: 命中后是否继续跟)。
    wait  : 必须连续 ambushPeriods 期形态一致才出手，否则本期空仓。
    chase : 上期输 → 本期反打（由玩法本体决定形态，这里只控制开关）。
    返回 None 表示「不拦截」，返回 [] 表示「本期不出手」，返回 units 表示「已决策」。
    """
    mod = mod or {}
    if not mod.get("ambushEnabled"):
        return None
    mode = str(mod.get("ambushMode") or "wait").lower()
    periods = max(1, _int(mod.get("ambushPeriods"), 3))
    if mode in ("wait", "observe", "watch"):
        s = _sums(history)
        if len(s) < periods:
            return []
        sh = [shape_of(x) for x in s[:periods]]
        if len(set(sh)) != 1:      # 未出现连续同形态 → 继续空仓等待
            return []
        return None                # 已满足条件，交回玩法本体出手
    if mode in ("chase", "follow_win"):
        rt = (ctx or {}).get("runtime") or {}
        if mod.get("ambushChaseWin") and not rt.get("last_is_lose"):
            return []              # 追胜模式下只有赢了才继续（输了空仓等）
        return None
    return None


def predict_units(play_key, mod, history, ctx=None):
    """单玩法决策。失败一律返回 []（不影响其它玩法）。

    mk40b：先过伺机层（ambush），命中空仓返回 []，命中放行再走玩法本体。
    """
    ctx = ctx or {}
    try:
        gate = _ambush_block(mod or {}, history or [], ctx)
        if gate is not None:
            return gate
    except Exception:
        pass
    fn = PLAY_IMPL.get(play_key)
    if not fn:
        return []
    try:
        return fn(mod or {}, history or [], ctx) or []
    except Exception:
        return []


def predict_all(play_cfg, enabled_keys, history, ctx=None):
    """按【引擎主策略优先级】依次尝试，返回首个有结果的玩法单元列表。
    play_cfg     : STATE["play_cfg"] 原始 dict（{key: 多任务结构}）
    enabled_keys : 按优先级排好序的玩法键列表
    """
    play_cfg = play_cfg or {}
    ctx = ctx or {}
    for key in (enabled_keys or []):
        mod = play_cfg.get(key)
        if not isinstance(mod, dict):
            continue
        units = predict_units(key, mod, history, ctx)
        if units:
            for u in units:
                u.setdefault("src", key)
            return key, units
    return None, []


def apply_amount_layer(units, play_key, mod, ctx=None):
    """兜底金额：单元自带 amount<=0 时，用玩法 fixedAmount 或其任务配置补齐。"""
    mod = mod or {}
    ctx = ctx or {}
    base = _flt(mod.get("fixedAmount")) or _flt(ctx.get("amount"), 1) or 1.0
    for i, u in enumerate(units or []):
        if _flt(u.get("amount")) <= 0:
            u["amount"] = amount_for(None, idx=i, base=base)
    return units