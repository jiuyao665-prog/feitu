# -*- coding: utf-8 -*-
"""
投注引擎核心（自研，竞品 ft-28 语义对齐）。

竞品能抄的只有配置契约；下面这段是 tgauto 自己实现的可运行引擎：
- 按配置生成每期投注内容
- 按延迟/间隔/反向/止盈止损/回撤派发
- 维护运行时统计（利润/峰值/期数/启动时间）并触发自动停

设计：纯函数式模块，便于单测。_tick(state, pc28_data, now) 返回 (action, new_state)，
引擎线程每 5 秒拉一次开奖数据，调用一次 _tick。
"""
import time
import copy
import re
from typing import Dict, Any, Tuple, List, Optional
import settings_model as sm

# === mk40：5 玩法真实决策模块（配置字段 → 投注单元）===
try:
    import mk40_play as m40
except Exception:   # 模块缺失时静默降级，旧启发式仍可用
    m40 = None

# mk40：玩法开关 → mk40_play 的实现键（follow/rule 等无独立实现，走旧逻辑或映射）
_MK40_KEY_MAP = {
    "regular": "regular",
    "chase": "chase",
    "algorithm": "algorithm",
    "dragon": "dragon",
    "miss": "miss",
}
# 引擎策略优先级（同刻只挑一个主玩法，与 play_model.STRATEGY_PRIORITY 对齐）
_MK40_PRIORITY = ["algorithm", "dragon", "miss", "chase", "regular"]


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


def _hhmm_to_min(s: str) -> int:
    """'09:30' -> 570"""
    try:
        h, m = s.split(":")[:2]
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def in_schedule(cfg: dict, now_min: int) -> bool:
    """定时运行窗口判定（北京时间）。"""
    if not cfg.get("scheduleEnabled"):
        return True
    a = _hhmm_to_min(cfg.get("scheduleStartTime", "09:00"))
    b = _hhmm_to_min(cfg.get("scheduleStopTime",  "22:00"))
    if a <= b:
        return a <= now_min < b
    # 跨夜 22:00~09:00
    return now_min >= a or now_min < b


def check_stop_conditions(cfg: dict, runtime: dict, balance: float) -> Optional[str]:
    """按竞品 5 条止盈止损条件逐条判停；返回停止原因或 None。
       竞品约定：betDelay+balDelay 总和不能超 140 秒（前端会卡，引擎也兜底）。
    """
    sp_on = bool(cfg.get("spEnabled"));      sp_val = _flt(cfg.get("spValue"))
    sl_on = bool(cfg.get("slEnabled"));      sl_val = _flt(cfg.get("slValue"))
    pr_on = bool(cfg.get("periodEnabled"));  pr_val = _int(cfg.get("periodValue"))
    tm_on = bool(cfg.get("timeEnabled"));    tm_val = _int(cfg.get("timeValue"))
    dd_on = bool(cfg.get("drawdownEnabled")); dd_pct = _flt(cfg.get("drawdownPct"))

    profit = _flt(runtime.get("profit", 0))
    peak = _flt(runtime.get("peak_profit", 0))
    if profit > peak:
        runtime["peak_profit"] = profit
        peak = profit

    if sp_on and profit >= sp_val:
        return "止盈：累计利润 %.2f ≥ %.2f" % (profit, sp_val)
    if sl_on and profit <= -abs(sl_val):
        return "止损：累计亏损 %.2f ≥ %.2f" % (-profit, sl_val)
    if pr_on and _int(runtime.get("rounds", 0)) >= pr_val:
        return "期数上限：已跑 %d 期 ≥ %d" % (runtime.get("rounds", 0), pr_val)
    if tm_on and runtime.get("start_ts"):
        elapsed_min = (time.time() - runtime["start_ts"]) / 60.0
        if elapsed_min >= tm_val:
            return "时长上限：已运行 %.1f 分钟 ≥ %d" % (elapsed_min, tm_val)
    if dd_on and peak > 0:
        drawdown = (peak - profit) / peak * 100.0
        if drawdown >= dd_pct:
            return "回撤：%.1f%% ≥ %.1f%%" % (drawdown, dd_pct)

    # 余额下限 → lowBalanceAction
    bal_lo = _flt(cfg.get("minBalance", 0))
    if bal_lo > 0 and balance < bal_lo:
        if cfg.get("lowBalanceAction", "no_check") == "auto_stop":
            return "余额不足：%.2f < %.2f" % (balance, bal_lo)
        # continue 模式下不暂停
    return None


def derive_predictions(cfg: dict, strategies: dict, history: list) -> List[str]:
    """按已开启的策略 + 近 N 期走势推导本期投注内容。

    竞品的"跑算法"在服务器侧，这里用 tgauto 自己的可解释算法补齐：
      - regular   : 近 10 期均值大小
      - algorithm : 均值 + 遗漏加权
      - dragon    : 龙虎
      - chase     : 连挂反打
      - miss      : 遗漏反打
    mk66: 已删除 follow/ball/rule/average/associate 五个废弃玩法分支。
    返回文案列表（每项即一条投注内容），单双/大小用竞品格式。
    """
    preds: List[str] = []
    sums: List[int] = []
    for it in (history or []):
        try:
            sums.append(int(it.get("sum", 0)))
        except Exception:
            pass

    def _dir(s: int) -> str:
        return "大" if s >= 14 else "小"

    def _oe(s: int) -> str:
        return "单" if s % 2 else "双"

    last = sums[0] if sums else 13
    n10 = sums[:10]
    avg10 = (sum(n10) / len(n10)) if n10 else 13.5

    if strategies.get("regular"):
        preds.append("%s%s" % (_dir(avg10), _oe(avg10)))
    if strategies.get("algorithm"):
        # 遗漏加权：近 5 期未出的形态优先
        recent = set(("%s%s" % (_dir(s), _oe(s))) for s in sums[:5])
        for cand in ("大单", "大双", "小单", "小双"):
            if cand not in recent:
                preds.append(cand)
                break
        else:
            preds.append("%s%s" % (_dir(avg10), _oe(avg10)))
    if strategies.get("dragon") and history:
        try:
            b1 = int(history[0].get("num1", 0))
            b3 = int(history[0].get("num3", 0))
            preds.append("龙" if b1 >= b3 else "虎")
        except Exception:
            pass
    if strategies.get("chase") and sums:
        preds.append("%s%s" % (_dir(last), "双" if _oe(last) == "单" else "单"))
    # 去重保序
    seen, out = set(), []
    for p in preds:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return out


def derive_play_units(play_cfg: dict, strategies: dict, history: list,
                      cfg: dict = None, ctx: dict = None) -> List[Dict[str, Any]]:
    """mk40：用真实玩法配置推导【带单元级金额】的投注单元。

    这是配置生效的唯一入口：前端 5 个玩法（regular/chase/algorithm/dragon/miss）
    的字段全部经 mk40_play 消费，产出 {kind,shape,content,amount,num,index}。
    未命中任何玩法时返回 []（调用方回退 derive_bet_units 旧逻辑）。
    """
    if not m40 or not play_cfg:
        return []
    strategies = strategies or {}
    enabled = [k for k in _MK40_PRIORITY
               if strategies.get(k) and play_cfg.get(k)]
    if not enabled:
        return []
    # 取首个「已开启且有配置」的玩法为主的决策源，其余作为补充
    primary = enabled[0]
    try:
        units = m40.predict_units(primary, play_cfg.get(primary) or {},
                                  history or [], ctx or {})
    except Exception as e:
        warn("mk40 predict_units(%s) 异常: %s" % (primary, e))
        units = []
    if not units:
        return []
    # 金额兜底：单元未带金额时用全局 amount
    base = _flt((cfg or {}).get("amount", 1)) or 1.0
    for i, u in enumerate(units):
        if not u.get("amount"):
            u["amount"] = round(base, 2)
        u.setdefault("index", i)
    return units


def derive_bet_units(cfg: dict, strategies: dict, history: list,
                     amount: float = 1.0) -> List[Dict[str, Any]]:
    """把已开启策略推导为【结构化投注单元】，供 assemble_bet_content 拼文案。

    单元结构: {"kind": "special"|"ball"|"abc", "num": int,
               "shape": str, "amount": float, "index": int}
    - special : 特码，取形态对应代表号（大单/大双/小单/小双 → 1~27 代表号）
    - ball    : 球单双/龙虎，取代表球号
    - abc     : 关联位，取代表号
    与 derive_predictions 同源，保证旧逻辑不丢：它仍是权威预测来源。
    """
    preds = derive_predictions(cfg, strategies or {}, history or [])
    if not preds:
        return []

    # 修复 v5：形态白名单（非法值不再静默映射）
    BALL_SHAPE_NUM = {"单": 5, "双": 6}
    ABC_SHAPE_NUM = {"单": 3, "双": 4}

    # 形态 → 代表号码（竞品 1~27 展示位）
    SHAPE_NUM = {
        "大单": 21, "大双": 22, "小单": 11, "小双": 12,
        "大": 20, "小": 10, "单": 21, "双": 22,
        "龙": 7, "虎": 14,
    }

    units: List[Dict[str, Any]] = []
    for i, p in enumerate(preds):
        kind = "special"
        shape = p
        num = None

        if p.startswith("球"):
            kind, shape = "ball", p[1:]
            # 修复 v5#1：球形态白名单校验，非法形态直接丢弃（原先静默落到"双"）
            if shape not in BALL_SHAPE_NUM:
                warn("derive_bet_units 丢弃非法球形态: %r" % (p,))
                continue
            num = BALL_SHAPE_NUM[shape]
        elif p.startswith("位"):
            kind, shape = "abc", p[1:]
            # 修复 v5#1：ABC 位形态白名单校验
            if shape not in ABC_SHAPE_NUM:
                warn("derive_bet_units 丢弃非法位形态: %r" % (p,))
                continue
            num = ABC_SHAPE_NUM[shape]
        elif p in ("龙", "虎"):
            kind, shape = "ball", p
            num = SHAPE_NUM[p]
        else:
            num = SHAPE_NUM.get(p)
            # 修复 v5#2：未知形态不再哈希兜底（会产出无意义号码），直接丢弃并告警
            if num is None:
                warn("derive_bet_units 丢弃未知形态: %r" % (p,))
                continue

        units.append({
            "kind": kind,
            "num": num,
            "shape": shape,
            "amount": round(float(amount or 0), 2),
            "index": i,
        })
    return units


# ===================== mk19b 标准下注格式统一层 =====================
_SHAPE_PREFIXES = ("球", "位", "组", "盘")
_SHAPE_WHITELIST = ("大单", "大双", "小单", "小双", "大", "小", "单", "双",
                    "龙", "虎", "龙单", "龙双", "虎单", "虎双",
                    "小单大双", "小双大单", "大单小双", "大双小单")


def _norm_shape(shape: str) -> str:
    """剥掉球/位/组/盘 前缀，返回标准内容词。

    球单 -> 单   位双 -> 双   龙 -> 龙   大单 -> 大单
    """
    s = (shape or "").strip()
    for pre in _SHAPE_PREFIXES:
        if s.startswith(pre) and len(s) > len(pre):
            s = s[len(pre):]
            break
    return s


def _fmt_amt(amount) -> str:
    """金额格式化：整数去掉 .0。"""
    if amount in (None, "", 0):
        return ""
    try:
        fv = float(amount)
        return "%d" % int(fv) if fv == int(fv) else ("%g" % fv)
    except (TypeError, ValueError):
        return str(amount)


# 【mk100】下注文案格式解析：betFormat 三选一 → 内容与金额之间的分隔符
#   slash = 大单/100 （默认，兼容旧配置）
#   plain = 大单100   （空串：内容与金额直接相连）
#   ya    = 大单押100 （"押"字连接）
BET_FORMAT_SEP = {
    "slash": "/",
    "plain": "",
    "ya": "押",
}


def resolve_sep(cfg: dict) -> str:
    """按 cfg 决定「内容↔金额」的分隔符。

    【mk100】优先看 betFormat；未设置时回落到旧的 sepBall。
    注意：plain 格式的分隔符是**空串**，不能用 `or "/"` 兜底，
    否则空串会被当成缺失值替换成 "/"，导致新格式失效。
    """
    fmt = (cfg or {}).get("betFormat")
    if fmt in BET_FORMAT_SEP:
        return BET_FORMAT_SEP[fmt]
    # 兼容旧配置：只有 sepBall 时按它走，sepBall 为空串也尊重（= plain）
    sp = (cfg or {}).get("sepBall", "/")
    if sp is None:
        return "/"
    return sp


def _norm_one_group(txt: str, amount, sep: str) -> str:
    """规范化单组：内容[sep]金额。
    【mk100】sep 可能为空串（plain 格式：大单100），正则需按实际 sep 构造。
    """
    s = (txt or "").strip()
    if not s:
        return ""
    # 去掉老格式残留
    s = s.replace(" | ", " ").replace("|", " ")
    s = re.sub(r"[\s]+", " ", s).strip()
    # 已有 「内容+分隔符+金额」形式 → 保留（但确保金额一致）
    # sep 为空时，匹配 末尾数字前的一切内容（如「大单100」→ 内容「大单」金额 100）
    _pat = (r"^([^/]+)/(\d+(?:\.\d+)?)$" if sep == "/"
            else (r"^([^\d]+)(\d+(?:\.\d+)?)$" if sep == ""
                  else r"^(.+?)" + re.escape(sep) + r"(\d+(?:\.\d+)?)$"))
    m = re.match(_pat, s)
    if m:
        _c = m.group(1).strip()
        # mk19g：内容侧为纯数字（如 06100/14100）→ 旧格式号码对，整组丢弃
        if not re.match(r"^\d+$", _c):
            return "%s%s%s" % (_c, sep, m.group(2))
        # plain 格式下内容为空（如纯「100」）→ 丢弃
        return ""
    # 去掉 '押' 前缀
    if s.startswith("押"):
        s = s[1:]
    # 去掉裸号码（3 位以上数字；金额已单独用 sep 拼，不会误伤）
    s = re.sub(r"\d{3,}", "", s)
    # 去掉残留分隔符
    s = s.strip("/ ")
    # mk19f：内容清洗后为空 → 整组无效，丢弃（避免产出 '/100' 这类残片）
    if not s:
        return ""
    a = _fmt_amt(amount)
    if a:
        return "%s%s%s" % (s, sep, a)
    return s


def _norm_bet_message(contents, amount, sep: str = "/"):
    """把文案列表统一成 [内容/金额 空格循环]。

    mk19c：按空白 token 逐个切，每个 token 独立规范化后空格拼回。
    这样旧格式（押号+形态 / 竖线分隔）和标准格式（内容/金额 单空格循环）都能吃。
    """
    groups = []
    for c in (contents or []):
        c = (c or "").strip()
        if not c:
            continue
        # 先把竖线统一成空格，再按任意空白切 token
        c = c.replace("|", " ")
        for part in c.split():
            part = part.strip()
            if not part:
                continue
            g = _norm_one_group(part, amount, sep)
            if g:
                groups.append(g)
    if not groups:
        return []
    return [" ".join(groups)]


def build_bet_message(cfg: dict, issue: dict,
                      strategies: dict = None, history: list = None,
                      play_cfg: dict = None, ctx: dict = None
                      ) -> List[Dict[str, Any]]:
    """按配置 + 当前期号 → 生成投注动作列表。
       mk40：优先消费前端 5 玩法的真实配置（play_cfg），命中则用其单元与单元级金额；
       未命中再回退旧的 derive_predictions 启发式，保证空配置时行为不变。
    """
    # === mk40 出口统一层前置：任何分支返回值都强制成「内容+金额 空格循环」 ===
    _amt = _flt(cfg.get("amount", 1)) or 1.0
    # 【mk100】按 betFormat（slash/plain/ya）解析分隔符，支持空串
    _sep = resolve_sep(cfg)
    method = cfg.get("betMethod", "merge")
    rev = cfg.get("reverseBet", "off")

    def _unify(_items):
        _out = []
        for _it in (_items or []):
            _c = _it.get("content", "")
            _g = _norm_bet_message([_c], _amt, _sep)
            if not _g:
                continue
            _nit = dict(_it)
            _nit["content"] = _g[0]
            _out.append(_nit)
        return _out

    # --- mk40 分支：真实玩法配置驱动（含单元级金额）---
    play_units = derive_play_units(play_cfg or {}, strategies or {}, history or [],
                                   cfg, ctx)
    if play_units:
        if rev and rev != "off":
            for u in play_units:
                s = u.get("shape") or u.get("content") or ""
                if rev == "all":
                    s = _reverse_all(s)
                elif rev == "bs":
                    s = _reverse_bs(s)
                elif rev == "oe":
                    s = _reverse_oe(s)
                u["shape"] = s
                u["content"] = s
        contents = assemble_bet_content(cfg, play_units)
        items = [{"issue": issue.get("qishu"), "content": t, "method": method}
                 for t in contents]
        if method == "merge" and items:
            items = [items[0]]
        return _unify(items)

    predictions: List[str] = derive_predictions(
        cfg, strategies or {}, history or [])   # 接算法/策略模块
    if not predictions:
        return []

    # --- 结构化分支：把形态翻译成 号码+金额 的竞品式文案 ---
    if cfg.get("useStructuredBet"):
        amt = _flt(cfg.get("amount", 1)) or 1.0
        units = derive_bet_units(cfg, strategies or {}, history or [], amt)
        if rev and rev != "off":
            for u in units:
                s = u.get("shape") or ""
                if rev == "all":
                    s = _reverse_all(s)
                elif rev == "bs":
                    s = _reverse_bs(s)
                elif rev == "oe":
                    s = _reverse_oe(s)
                u["shape"] = s
        contents = assemble_bet_content(cfg, units)
        items = [{"issue": issue.get("qishu"), "content": t, "method": method}
                 for t in contents]
        if method == "merge" and items:
            items = [items[0]]
        return _unify(items)

    items = []
    for pred in predictions:
        text = pred
        if rev == "all":
            text = _reverse_all(text)
        elif rev == "bs":
            text = _reverse_bs(text)
        elif rev == "oe":
            text = _reverse_oe(text)
        items.append({
            "issue": issue.get("qishu"),
            "content": text,
            "method": method,
        })
    if method == "merge":
        joined = " ".join(it["content"] for it in items)
        items = [{"issue": items[0]["issue"], "content": joined, "method": method}]
    elif method == "single":
        pass
    return _unify(items)


def _reverse_all(text: str) -> str:
    # 大小单双全反
    return (text.replace("大", "@@B").replace("小", "大").replace("@@B", "小")
                .replace("单", "@@O").replace("双", "单").replace("@@O", "双"))


def _reverse_bs(text: str) -> str:
    return text.replace("大", "@@B").replace("小", "大").replace("@@B", "小")


def _reverse_oe(text: str) -> str:
    return text.replace("单", "@@O").replace("双", "单").replace("@@O", "双")


def compute_window_delays(cfg: dict, n_windows: int) -> List[float]:
    """按竞品约定：主窗口立即，其余按 intervalMin~intervalMax 秒间隔（默认 2~5 秒）。
       返回每个窗口的发送延迟（秒，相对 t0）。
    """
    if n_windows <= 0:
        return []
    lo = _flt(cfg.get("intervalMin", 0))
    hi = _flt(cfg.get("intervalMax", 0))
    # intervalMin/Max 为 "0" 或空时用安全默认，避免多窗口同时刻发送
    if not lo and not hi:
        lo, hi = 2.0, 5.0
    if hi < lo:
        hi = lo
    delays = [0.0]
    if n_windows == 1:
        return delays
    step = (lo + hi) / 2.0
    for i in range(1, n_windows):
        delays.append(delays[-1] + step)
    return delays



# ===================== 引擎增强 v2（竞品语义对齐） =====================

# sepXxx / xxxOrder 语义：
#   sepSpecial/sepBall/sepAbcCommon : 分隔符（特码/球/ABC 与号码之间，或号码彼此之间）
#   specialOrder/ballOrder/abcCommonOrder : 'num_first'=号码在前 / 'amount_first'=金额在前
_ORDER_TIME_FIRST = "amount_first"

_CN_NUM = {0: "零零", 1: "零一", 2: "零二", 3: "零三", 4: "零四", 5: "零五",
           6: "零六", 7: "零七", 8: "零八", 9: "零九", 10: "一零",
           11: "一一", 12: "一二", 13: "一三", 14: "一四", 15: "一五",
           16: "一六", 17: "一七", 18: "一八", 19: "一九", 20: "二零",
           21: "二一", 22: "二二", 23: "二三", 24: "二四", 25: "二五", 26: "二六", 27: "二七"}


# 修复 v5：轻量告警钩子（可被 api.py 接管写入引擎日志）
_WARN_SINK = []


def warn(msg: str) -> None:
    """记录一条引擎告警。api.py 可注册 sink 转成前端日志。"""
    try:
        _WARN_SINK.append({"ts": time.time(), "msg": msg})
        del _WARN_SINK[:-200]          # 只留最近 200 条
    except Exception:
        pass


def take_warnings() -> List[Dict[str, Any]]:
    """取走并清空告警队列（供 UI/日志轮询）。"""
    out = list(_WARN_SINK)
    _WARN_SINK[:] = []
    return out


def _num2(n) -> str:
    """0~27 号码转竞品展示格式（补零两位）。"""
    try:
        return "%02d" % int(n)
    except (TypeError, ValueError):
        return "00"


def _apply_order(num_text: str, amount, order: str) -> str:
    """按 num_first / amount_first 决定号与额的先后。amount 为空时只输出号。"""
    if amount is None or amount == "" or amount == 0:
        return num_text
    amt = "%g" % float(amount) if isinstance(amount, (int, float)) else str(amount)
    if order == _ORDER_TIME_FIRST:
        return "%s%s" % (amt, num_text)
    return "%s%s" % (num_text, amt)


def assemble_bet_content(cfg: dict, bet_units: List[Dict[str, Any]]) -> List[str]:
    """把结构化投注单元拼成最终文案列表。

    mk19 固定格式：**内容/金额**，多组之间用空格循环。
      - 内容：形态文本（大单/小双/大/小/单/双/龙/虎/球单/球双/位单/位双）
              或退化的号码文本（无形态时用 2 位号码）
      - 金额：该单元的投注额
      - 分隔：内容 与 金额 之间固定用 sepBall（默认 '/'）
      - 组间：固定用空格 ' '

    示例：大单/100 小双/100 龙/50
    返回按 betMethod 决定是否合并后的文案列表（merge 时为单条字符串）。
    """
    if not bet_units:
        return []
    # 内容/金额 之间的分隔符（【mk100】按 betFormat 解析，plain 时为空串）
    sep_ca = resolve_sep(cfg)
    pieces: List[str] = []
    for u in bet_units:
        shape = (u.get("shape") or "").strip()
        num = u.get("num")
        amt = u.get("amount", 0)
        # 内容优先用语义形态，无形态才退回号码
        content = shape if shape else _num2(num)
        # 金额格式化（整数去掉 .0）
        amt_txt = ""
        if amt not in (None, "", 0):
            try:
                fv = float(amt)
                amt_txt = "%d" % int(fv) if fv == int(fv) else ("%g" % fv)
            except (TypeError, ValueError):
                amt_txt = str(amt)
        if not amt_txt:
            pieces.append(content)
        else:
            pieces.append("%s%s%s" % (content, sep_ca, amt_txt))

    if not pieces:
        return []

    method = cfg.get("betMethod", "merge")
    if method == "merge":
        # 多组用单个空格循环
        return [" ".join(pieces)]
    # newline / single：每组单独一条
    return pieces

# ---- 形态词与命中判定（mk73：bet_judge 逐注判定用） ----
_JUDGE_SHAPE_WORDS = ("大单", "大双", "小单", "小双", "大", "小", "单", "双", "龙", "虎")


def _judge_shapes(text: str):
    """从下注文案抽取形态词（长词优先，避免「大单」被拆成「大」「单」）。

    说明：engine_dispatch._extract_shapes 是同一套逻辑，但 engine_dispatch
    依赖 engine_core，此处不能反向 import（会循环依赖），故本地实现一份。
    """
    out, i, n = [], 0, len(text or "")
    while i < n:
        for w in _JUDGE_SHAPE_WORDS:
            if text.startswith(w, i):
                out.append(w)
                i += len(w)
                break
        else:
            i += 1
    return out


def _judge_shape_hit(shape: str, actual_dir: str, actual_oe: str) -> bool:
    """单注形态是否命中。组合形态（大单/大双/小单/小双）需两个维度都对。"""
    sh = str(shape or "")
    if not sh:
        return False
    if sh == "龙" or sh == "虎":
        return False                      # 龙虎需看首球，这里不判（避免误判为赢）
    if sh in ("大单", "大双", "小单", "小双"):
        return sh == (actual_dir + actual_oe)
    if sh in ("大", "小"):
        return sh == actual_dir
    if sh in ("单", "双"):
        return sh == actual_oe
    return False


def bet_judge(cfg: dict, last_draw: Optional[dict], runtime: dict) -> bool:
    """betJudge 倍投识别基准：返回'上一注是否判定为输'(True=输，该翻倍)。
    - draw(开奖结果): 以上期开奖结果对上一注形态做命中判定
    - loss(亏损)    : 以累计盈亏是否 < 0 判定

    【mk73 修复「连胜也触发倍投」】
    原实现把提取出的形态词拼成一个字符串再用 endswith 单字比对，例如
    「大双/50 单/100」被拼成 "大双单"，开 11(小单) 时：
      last_bet.endswith("小") -> False（结尾是"单"）
      => 整注被判为「输」，但实际「单」这注命中了 → lose_streak +1 → 误升档。
    现在改为逐注精确判定（与 _settle / _shape_hit 同一套口径）：
      只要有任何一注命中 → 判为「赢」；全部打偏才判「输」。
    """
    mode = cfg.get("betJudge", "draw")
    if mode == "loss":
        # Per-bet result, not lifetime accumulated loss: a winning bet resets chase.
        last = runtime.get("last_settled_profit")
        return _flt(last) < 0 if last is not None else bool(runtime.get("last_is_lose", False))
    # draw 模式：逐注比对上期开奖与上一注形态
    if not last_draw:
        return False
    try:
        s = int(last_draw.get("sum", 0))
    except (TypeError, ValueError):
        return False
    real_dir = "大" if s >= 14 else "小"
    real_oe = "单" if s % 2 else "双"
    last_bet = (runtime.get("last_bet_shape") or "")
    shapes = _judge_shapes(last_bet) if last_bet else []
    if not shapes:
        return False
    # 任一注命中即视为「赢」（不升档）；全部打偏才视为「输」（升档）
    for sh in shapes:
        if _judge_shape_hit(sh, real_dir, real_oe):
            return False
    return True


def compute_dispatch_schedule(cfg: dict, n_windows: int,
                              t0: Optional[float] = None) -> List[Dict[str, float]]:
    """双段延迟派发时间表。

    每个窗口输出:
      {"window": 序号, "offset": 相对 t0 的派发秒数,
       "bet_delay": 发注前等待, "bal_delay": 余额查询等待}
    规则：
      - 首窗口 offset = betDelay（发注前等待，取区间中点）
      - 其余窗口叠加 intervalMin~intervalMax 的间隔
      - balDelay 仅作为余额刷新等待，并行发生，不计入 offset 累加
    """
    if n_windows <= 0:
        return []
    t0 = t0 if t0 is not None else time.time()

    b_lo = _flt(cfg.get("betDelayMin", 0)); b_hi = _flt(cfg.get("betDelayMax", 0))
    if b_hi < b_lo:
        b_lo, b_hi = b_hi, b_lo
    bet_delay = (b_lo + b_hi) / 2.0 if (b_lo or b_hi) else 0.0

    l_lo = _flt(cfg.get("balDelayMin", 0)); l_hi = _flt(cfg.get("balDelayMax", 0))
    bal_delay = (l_lo + l_hi) / 2.0 if (l_lo or l_hi) else 0.0

    i_lo = _flt(cfg.get("intervalMin", 0)); i_hi = _flt(cfg.get("intervalMax", 0))
    if i_hi < i_lo:
        i_lo, i_hi = i_hi, i_lo
    # 关键修复：间隔为 0 时给一个安全默认（2~5s），避免多窗口同时刻发送
    if not i_lo and not i_hi:
        i_lo, i_hi = 2.0, 5.0
    interval = (i_lo + i_hi) / 2.0

    sched = []
    offset = bet_delay
    for i in range(n_windows):
        sched.append({
            "window": i,
            "offset": round(offset, 2),
            "bet_delay": round(bet_delay, 2),
            "bal_delay": round(bal_delay, 2),
        })
        offset += interval
    return sched

def guard_140s(cfg: dict) -> Optional[str]:
    """竞品前端硬规则：betDelay + balDelay 上限不能超 140 秒（否则开奖前到不了）。"""
    bd = max(_flt(cfg.get("betDelayMin", 0)), _flt(cfg.get("betDelayMax", 0)))
    bl = max(_flt(cfg.get("balDelayMin", 0)), _flt(cfg.get("balDelayMax", 0)))
    if bd + bl > 140:
        return ("延迟超限：betDelay(%.0fs) + balDelay(%.0fs) = %.0fs > 140s，"
                "请调整后保存") % (bd, bl, bd + bl)
    return None