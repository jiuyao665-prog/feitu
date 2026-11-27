# -*- coding: utf-8 -*-
"""
竞品 ft-28.com（战神飞投）投注配置数据模型 —— 原样搬入 tgauto 作为引擎配置契约。

来源：竞品 `0.3fi9dc4161a.js` 的默认对象 `d` + 合并函数 `f()`。
后端保存协议：POST /api/settings/save  body = {"bet_settings": "<本对象 JSON 字符串>"}
回读：JSON.parse 后与 DEFAULT 合并（缺字段用默认补齐），校验锚点 = 必须含 "betMethod"。
"""

import json
import copy

# ============ 竞品默认配置对象（逐字段原样对齐，键名/取值不改） ============
DEFAULT = {
    # --- 运行控制 ---
    "betMethod": "merge",          # merge=合并投注 / newline=换行投注 / single=单条投注
    "reverseBet": "off",           # off / all=全部反向 / bs=只反大小 / oe=只反单双
    "betJudge": "draw",            # draw / loss  （倍投识别基准）
    "lowBalanceAction": "no_check",  # mk71: no_check(不查直接下注) / continue(不足也下注) / auto_stop(不足停止)
    "mainCoin": "KKCOIN",          # 主币种（USDT/CNY/KKCOIN/TRX），默认 KK 币

    # --- 投注格式 ---
    "sepSpecial": "押",
    "sepBall": "/",
    # 【mk100】下注文案格式（两种新格式 + 原格式）：
    #   slash = 大单/100 （原格式，默认）
    #   plain = 大单100   （无分隔符，内容与金额直接相连）
    #   ya    = 大单押100 （"押"字连接）
    "betFormat": "slash",
    "specialOrder": "num_first",
    "ballOrder": "num_first",
    "sepAbcCommon": "",
    "abcCommonOrder": "num_first",
    "sepSpecialCommon": "",
    "specialCommonOrder": "num_first",
    "roundAmount": True,

    # --- 结构化投注（自研增强：号码+金额 竞品式文案） ---
    "useStructuredBet": False,     # True=走 assemble_bet_content 结构化链路
    "amount": "10",                # 单注金额（结构化链路使用）
    "orderMode": "num_first",      # num_first=号码在前 / amount_first=金额在前

    # --- 延迟设置 ---
    "balDelayMin": "5", "balDelayMax": "5",       # 余额查询间隔（秒）
    "betDelayMin": "80", "betDelayMax": "81",     # 投注延迟（秒），限 60~160
    "autoDelMin": "0", "autoDelMax": "0",         # mk72 消息自毁（秒），0=关闭，否则 3~20
    "intervalMin": "0", "intervalMax": "0",       # 多窗口间隔（秒）

    # --- 投注时机 ---
    # 【mk3】距开奖剩余多少秒触发下发。调大=更早下（推荐 150，留足余量给多群+重试）
    "preBetSec": "150",
    "closeAheadSec": "30",         # 开奖前多少秒封盘（仅用于时间预算，不参与触发）
    "minBalance": "0",             # 低余额保护：主币种低于此值则本期跳注（0=不限制）

    # --- 止盈止损条件 ---
    "spEnabled": False, "spValue": "0",           # 止盈
    "slEnabled": False, "slValue": "0",           # 止损
    "periodEnabled": False, "periodValue": "0",   # 下注期数
    "timeEnabled": False, "timeValue": "0",       # 运行分钟
    "drawdownEnabled": False, "drawdownPct": "20",  # 回撤%，限 5~80

    # --- 拆分格式：杀组 ---
    "killFormat": "c3",              # c3=组合三组 / sc=单注+组合 / none=不杀
    "killScSmallOdd": "随机选择",
    "killScBigEven": "单+小双",
    "killScSmallEven": "随机选择",
    "killScBigOdd": "双+小单",
    "killScSinglePct": "70",
    "killScComboPct": "30",

    # --- 拆分格式：组合 ---
    "comboFormat": "ss",             # ss=单注+单注 / sc=单注+组合 / rk3=反杀三组 / whole=不拆
    "comboSegSize": "50",
    "comboSegOdd": "50",
    "comboScSmallEven": "随机选择",
    "comboScBigOdd": "随机选择",
    "comboScSmallOdd": "单+小双",
    "comboScBigEven": "双+大单",
    "comboScSinglePct": "70",
    "comboScComboPct": "30",

    # --- 定时运行 ---
    "scheduleEnabled": False,
    "scheduleStartTime": "09:00",
    "scheduleStopTime": "22:00",
}

# 支持的货币白名单（游戏只用这 4 种，其余忽略）
MAIN_COINS = ("USDT", "CNY", "KKCOIN", "TRX")

# ============ 枚举（前端选项 & 后端校验共用） ============
ENUMS = {
    "betMethod": {"merge": "合并投注", "newline": "换行投注", "single": "单条投注"},
    "reverseBet": {"off": "关闭", "all": "全部反向", "bs": "只反大小", "oe": "只反单双"},
    "killFormat": {"c3": "组合三组", "sc": "单注+组合", "none": "不杀"},
    "comboFormat": {"ss": "单注+单注", "sc": "单注+组合", "rk3": "反杀三组", "whole": "不拆"},
    "lowBalanceAction": {"no_check": "不查余额直接下注", "continue": "余额不足也继续投注", "auto_stop": "余额不足自动停止"},
    "betJudge": {"draw": "开奖结果", "loss": "亏损"},
    "orderMode": {"num_first": "号码在前", "amount_first": "金额在前"},
    # 【mk100】下注文案格式（三选一）
    "betFormat": {
        "slash": "大单/100（斜杠分隔）",
        "plain": "大单100（无分隔）",
        "ya": "大单押100（押字连接）",
    },
}

# 【mk100】betFormat → 实际分隔符映射
#   plain 用空串（内容与金额直接相连），其余用字面量
BET_FORMAT_SEP = {
    "slash": "/",
    "plain": "",
    "ya": "押",
}

# ============ 校验边界（竞品前端保持一致） ============
RANGES = {
    "betDelayMin": (60, 160), "betDelayMax": (60, 160),
    "autoDelMin": (0, 20), "autoDelMax": (0, 20),   # mk72: 0=不自动删除
    "intervalMin": (0, 600), "intervalMax": (0, 600),
    "closeAheadSec": (0, 180),      # 【mk2】开奖前封盘提前量
    "preBetSec": (5, 195),          # 【mk3】距开奖多少秒触发（越大越早下）
    "balDelayMin": (1, 600), "balDelayMax": (1, 600),
    "drawdownPct": (5, 80),
    "killScSinglePct": (0, 100), "killScComboPct": (0, 100),
    "comboScSinglePct": (0, 100), "comboScComboPct": (0, 100),
}

TABS = [
    {"key": "delay",  "title": "延迟设置",     "subtitle": "投注延迟、消息删除"},
    {"key": "run",    "title": "运行控制",     "subtitle": "打包方式、反向投注、倍投识别"},
    {"key": "format", "title": "投注格式",     "subtitle": "特码/球类/ABC格式与取整"},
    {"key": "stop",   "title": "止盈止损条件", "subtitle": "止盈、止损、回撤、下注、运行"},
    {"key": "kill",   "title": "拆分格式",     "subtitle": "杀组/组合拆分方式"},
]


def _num(v, lo, hi, fallback):
    """竞品风格：字符串数字、越界回落默认。"""
    try:
        n = float(v)
    except (TypeError, ValueError):
        return fallback
    if n < lo:
        n = lo
    if n > hi:
        n = hi
    # 整数就返回 int 形态的字符串
    return str(int(n)) if n == int(n) else str(n)


def parse(raw):
    """把 /api/settings/save 传进来的 bet_settings 解析成完整对象。

    - raw 可为 JSON 字符串（竞品原协议）或 dict（前端可能直接给对象）
    - 校验锚点沿用竞品：必须含 betMethod
    - 缺字段用 DEFAULT 补齐；数值字段按 RANGES 夹紧
    """
    if isinstance(raw, dict):
        obj = raw
    else:
        if not raw:
            return None
        try:
            obj = json.loads(raw)
        except (ValueError, TypeError):
            return None
    if not isinstance(obj, dict) or "betMethod" not in obj:
        return None

    merged = copy.deepcopy(DEFAULT)
    # 白名单合并：只认模型里定义过的键，未知字段直接丢弃（对齐竞品行为）
    for k in DEFAULT:
        if k in obj:
            merged[k] = obj[k]

    # 数值边界夹紧
    for k, (lo, hi) in RANGES.items():
        if k in merged:
            merged[k] = _num(merged[k], lo, hi, DEFAULT.get(k, "0"))

    # 布尔字段规范化
    for k in ("roundAmount", "spEnabled", "slEnabled", "periodEnabled",
              "timeEnabled", "drawdownEnabled", "scheduleEnabled"):
        merged[k] = bool(merged.get(k, DEFAULT[k]))

    # 枚举字段兜底
    for k, allowed in ENUMS.items():
        if merged.get(k) not in allowed:
            merged[k] = DEFAULT[k]

    return merged


def dump(obj):
    """序列化回竞品协议字符串。"""
    return json.dumps(obj, ensure_ascii=False)