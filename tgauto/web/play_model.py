# -*- coding: utf-8 -*-
"""
12 玩法配置模型 —— 照 ft-28（战神飞投）卡片结构复刻。

竞品卡片统一结构：
    头部 = 图标 + 标题 + 开关(tgl)
    中部 = 若干「标签 chip」显示配置摘要
    底部 = 状态徽章(未启用/已启用) + 紫色齿轮「配置」按钮

本模型只定义【每个玩法的配置字段 + 默认值 + 枚举 + 数值边界】，
策略执行逻辑后续单独接入（用户明确：先做 UI，策略后置）。
"""

import json
import copy

# ============ 玩法清单（顺序即页面展示顺序，双列网格） ============
# mk66: 仅保留 5 个在用玩法，其余 9 个已物理删除
PLAYS = [
    # mk64: 恢复 regular（常规投注）—— 用户明确要求，回到 5 卡
    {"key": "regular",   "no": "02", "icon": "📝", "title": "常规投注"},
    {"key": "chase",     "no": "01", "icon": "📡", "title": "跟投模式"},
    {"key": "algorithm", "no": "04", "icon": "🏛️", "title": "算法大厅"},
    {"key": "dragon",    "no": "07", "icon": "🐉", "title": "长龙捕手"},
    {"key": "miss",      "no": "08", "icon": "🎯", "title": "遗漏追号"},
]

# ============ 通用枚举（按 PC28 标准玩法维度） ============
# PC28 = 三骰子和值 0~27；大/小以 14 为界（>=14 大，<=13 小）；单双看和值奇偶。
E_BET_TYPE   = {"flat": "平注", "fixed": "定投"}          # 注型
E_BALL_GROUP = {"A": "A组", "B": "B组", "C": "C组"}        # 球组（三个骰子位）
# 跟开/球类等的基础玩法类型：PC28 主流四类
E_PLAY_BS    = {"bs": "大小", "oe": "单双", "lh": "龙虎", "abc": "ABC球",
                "combo": "组合盘(大单/大双/小单/小双)",
                "special": "特殊盘(对子/豹子/顺子/半顺/杂六)",
                "num": "数字盘(和值0-27)",
                "ball": "单球盘(A0-A9/A大A小/A单A双)"}
# 长龙捕手的玩法组：PC28 全玩法维度
E_DRAGON_GROUP = {
    "bs":    "大小",          # 和值 >=14 大 / <=13 小
    "oe":    "单双",          # 和值奇偶
    "combo": "组合",          # 大单/大双/小单/小双
    "lh":    "龙虎合",        # 首骰 vs 尾骰 与 和值
    "edge":  "边中",          # 边（和值 0~9 / 18~27 两端，占比 44%）/ 中（和值 10~17，占比 56%）
}
E_DRAGON_SHAPE = {"long": "长龙", "jump": "跳龙", "any": "任意龙"}
E_RULE_SCOPE = {"all": "全部齐备", "part": "部分齐备"}
# 跟开的跟随方式
E_FOLLOW_MODE = {"same": "跟同", "opposite": "跟反"}
# 跟投的金额模式【mk53】：ratio=1:1 全额跟投 · multiple=按倍率缩放（与 follow_watch 对齐）
E_FOLLOW_PAY  = {"ratio": "1:1 跟投", "multiple": "倍率跟投"}
E_BALANCE_CHECK = {"off": "不查余额直接下注", "continue": "余额不足继续下注", "skip": "余额不足停止下注"}  # mk70
# 智能类型
E_SMART_TYPE = {"trend": "趋势", "momentum": "动能", "mix": "混合"}
# 算法类型
E_ALGO_TYPE = {"markov": "马尔可夫", "weight": "加权", "random": "随机"}
# ===== 【mk81】算法大厅·同步大厅专属枚举 =====
# 投注类型（多选）：label = 竞品「大小/单双/组合/杀组/双组」，cat = 算法广场分类键
# 说明：算法广场现有 cat 为 dx(大小)/ds(单双)/sz(杀组)/dz(双组)/q4(单组)；
#       「组合」在算法广场无独立分类，用 q4(单组/四组) 作为其算法源。
E_ALGO_HALL_CATS = [
    {"v": "dx", "label": "大小", "cat": "dx"},
    {"v": "ds", "label": "单双", "cat": "ds"},
    {"v": "combo", "label": "组合", "cat": "q4"},
    {"v": "sz", "label": "杀组", "cat": "sz"},
    {"v": "dz", "label": "双组", "cat": "dz"},
]
# 排序口径：按胜率 / 按连中 / 按连挂
E_ALGO_SORT = {"rate": "按胜率", "hit": "按连中", "miss": "按连挂"}
# 统计窗口：近 20 期 / 近 100 期
E_ALGO_WINDOW = {"20": "近 20 期", "100": "近 100 期"}
# 投注模式：平注 / 倍投 / 333模式
E_ALGO_BETMODE = {"flat": "平注", "multi": "倍投", "m333": "333模式"}
# 平注金额模式：固定金额 / 顺序金额 / 百分比
E_ALGO_AMT_MODE = {"fixed": "固定金额", "seq": "顺序金额", "percent": "百分比"}
# 追号倍投方式（跟投/遗漏/关联 共用）
E_CHASE_UP = {"fixed": "固定金额", "double": "翻倍", "fib": "斐波那契", "custom": "自定义倍投"}

# ==================== mk17：各玩法差异化控件枚举 ====================
# 触发模式（常规投注）
E_TRIGGER_MODE = {"period": "按期触发", "miss": "按连挂触发", "manual": "手动触发", "loop": "循环触发"}
# 【mk32】伺机模式（常规投注·伺机功能）：连挂入场 / 连胜入场
E_AMBUSH_MODE = {"lose": "连挂入场", "win": "连胜入场"}
# 玩法种类（跟开）
E_PLAY_KIND = {"follow": "跟开", "reverse": "反开", "mix": "混合"}
# 追号模式（遗漏追号）
E_CHASE_MODE = {"always": "一直追", "limit": "只投N期", "loop": "循环追号"}
# 球位（算法大厅）
E_BALL_SLOT = {"all": "三个球位全部投注", "A": "A球位", "B": "B球位", "C": "C球位", "pick": "指定球位"}
# 冷热球
E_HOT_COLD = {"hot": "热球", "cold": "冷球", "none": "不区分"}
# 取号模式（算法大厅）
E_NUMBER_MODE = {"all": "全部号码", "bs": "只取大小单双", "num": "只取具体号码", "mix": "混合"}
# 类别模式（算法大厅）
E_CATEGORY_MODE = {"auto": "自动分类", "manual": "手动分类", "none": "不分类"}
# 挑选策略（球类策略）
E_PICK_STRATEGY = {"longest": "最长龙优先", "most": "出现最多优先", "random": "随机挑选", "balanced": "均衡挑选"}
# 停止模式（长龙捕手）
E_STOP_MODE = {"win": "中奖停", "period": "追满期数停", "manual": "手动停", "never": "不停"}
# 触发类型（遗漏追号）
E_TRIGGER_TYPE = {"miss": "按连未中", "hit": "按连中", "both": "连中连挂都触发"}
# 执行方式（遗漏追号）
E_EXEC_MODE = {"always": "一直追", "period": "只投N期", "loop": "循环追号"}
# 杀号模式（规则策略）
E_KILL_MODE = {"manual": "手动选择", "random": "随机", "hot": "热球", "cold": "冷球"}
# 位置模式（规则策略）
E_POSITION_MODE = {"forward": "前移", "backward": "后移", "fixed": "固定不动"}
# 排序模式（规则策略）
E_SORT_MODE = {"hit": "按连中", "rate": "按胜率", "miss": "按连挂", "recent": "按最近出现"}
# 均值模式（均值策略）
E_MEAN_MODE = {"gte": "已开均值≥", "lte": "已开均值≤", "close": "贴近均值"}

# ============ 下注字符串规则（以用户 TG 机器人真实注单为唯一权威） ============
# 真实注单样本（两种写法等价）：
#   写法A 裸序列：大双159 小单509 大单312 小双732 对子172 a0/1700 a大18 a小504
#   写法B 斜杠式：大双/238 小单/189 大单/959 小双/274 对子/1297 A0/1025 A大/219
# 结论：
#   1) 组间以「单个真空格」分隔；
#   2) 内容与金额之间：无分隔符 或 「/」；注单中不出现「押」字；
#   3) 金额为「尾随连续数字」，内容词长度可变 → 从右往左切；
#   4) 字母大小写不敏感（a0 == A0、a大 == A大）。
BET_CONTENT_RULES = {
    "separator": " ",                      # 组间分隔：单个真空格
    "pair_sep": ["/", ""],                 # 内容与金额分隔：斜杠 或 紧贴
    "amount": {"integer": True, "min": 1, "max": 1000000},
    "case_insensitive": True,              # 首字母 A/B/C 大小写不敏感
    "cut_direction": "right",              # 从右取数字为金额，剩余为内容词
    "forbid_words": ["押"],                # 真实注单中不出现
    "examples": [
        "大/100 小/200",
        "大单/100 小双/158000",
        "大双159 小单509 大单312 小双732 对子172",
        "a0/1700 A1/1603 a大18 a小504",
        "27/9999 0/88888",
    ],
}
# 【mk32】竞品 5 tab 选择器分组（供前端投注内容选择器使用）
#   tab1 ABC      -> ball_num + ball_size + ball_oe（A0..C9 / A大 / A单 ...）
#   tab2 特码     -> sum_num（0~27 具体和值）
#   tab3 大小单双 -> base + combo（大/小/单/双 + 大单/大双/小单/小双）
#   tab4 组合or杀组 -> combo 全部（含杀大单/杀大双/杀小单/杀小双 等可反选）
#   tab5 特殊     -> special + lh + edge（对子/豹子/顺子/龙/虎/合/边/中）
BET_CONTENT_TABS = [
    {"key": "abc",      "label": "ABC",
     "groups": ["ball_num", "ball_size", "ball_oe"]},
    {"key": "sum",      "label": "特码",
     "groups": ["sum_num"]},
    {"key": "dxds",     "label": "大小单双",
     "groups": ["base", "combo"]},
    {"key": "kill",     "label": "组合or杀组",
     "groups": ["combo"]},   # 实际渲染时由前端补一组「杀…」反选
    {"key": "special",  "label": "特殊",
     "groups": ["special", "lh", "edge"]},
]
# 组合or杀组 tab 额外补的「杀组」前缀（前端按需渲染）
BET_CONTENT_KILL = ["杀大单", "杀大双", "杀小单", "杀小双"]

# 合法内容词全集（由真实注单提取）
BET_CONTENT_WORDS = {
    "base":   ["大", "小", "单", "双"],
    "combo":  ["大单", "大双", "小单", "小双"],
    "special": ["对子", "豹子", "顺子", "半顺", "杂六"],
    "lh":     ["龙", "虎", "合"],
    "edge":   ["边", "中"],
    "ball_size": ["A大", "A小", "B大", "B小", "C大", "C小"],
    "ball_oe":   ["A单", "A双", "B单", "B双", "C单", "C双"],
    "ball_num":  [f"{p}{i}" for p in ("A", "B", "C") for i in range(10)],
    "sum_num":   [str(i) for i in range(28)],
}

# ============ 每玩法默认配置（字段名 = 前端 data-cfg 的 key） ============
PLAY_DEFAULT = {
    # 00 最优组合【mk107】：EV 最优配比下注（正期望盘口 + 资金管理 + 风控）
    "bestcombo": {
        "plan": "m28",           # m28/m20/wangpan
        "mode": "optimal",       # combo/base/optimal/custom
        "weightText": "",        # custom 模式的「内容/权重」串
        "amtMode": "percent",    # percent 按本金比例 / fixed 固定金额
        "bankroll": "2000000",   # 本金
        "riskPct": "1",          # 每期投入比例 %
        "baseAmount": "10000",   # 固定金额
        "minPerBet": "100",      # 单项最小金额
        "enabled": False,
    },
    # 01 常规投注【mk64 恢复】
    "regular": {
        "betKind": "flat",       # flat=平注 / fixed=定投（旧字段，保留兼容）
        "betMode": "flat",       # 【mk90】投注模式 flat 平注 / multi 倍投 / m333 333模式
        "betString": "",         # 投注内容（如 大/小/单/双 或 号码串）
        "contentCount": "1",     # 内容条数
        "fixedAmount": "100",    # 固定金额（旧字段，保留兼容）
        "flatAmtMode": "fixed",  # 【mk90】平注金额模式 fixed/seq/percent
        "flatAmt": "",           # 【mk90】平注金额值
        "baseAmount": "100",     # 【mk90】倍投基础金额
        "riseOnMiss": False,     # 【mk90】连挂倍投
        "riseOnHit": False,      # 【mk90】连胜倍投
        "m333Groups": [""],      # 【mk90】333模式分组金额（每组一串，用 / 分隔）
        "ambushEnabled": False,
        "ambushMode": "lose",
        "ambushPeriods": "5",
        "ambushChaseWin": False,
    },
    # 02 跟开模式：跟随维度(大小/单双/龙虎/ABC球) · 跟随方式(跟同/跟反) · 注型
    # 01 跟投模式【mk53 重构】：改接 follow_watch 实时监听，字段对齐用户给的竞品图
    #   monitorGroup 监控群 · monitorUser 监控用户 · followMode 跟投方式 · ratio 倍率
    #   target 下发目标（空=自动取投注窗口群） · maxAmount/minAmount 金额边界
    "chase": {
        "monitorGroup": "",      # 监控群（群链接/@用户名）
        "monitorUser": "",       # 监控用户（@用户名/数字 ID）
        "followMode": "ratio",   # ratio=1:1跟投 / multiple=倍率跟投
        "ratio": "100",          # 倍率百分比（100 = 原额）
        "target": "",            # 下发目标群（空=投注窗口群）
        "minAmount": "0",        # 最小跟投金额（0=不限）
        "maxAmount": "0",        # 最大跟投金额（0=不限）
        "balanceCheck": "off",   # mk70 余额策略 off/continue/skip
        "enabled": True,         # 监听开关
        "ambushEnabled": False,
        "ambushMode": "lose",
        "ambushPeriods": "5",
        "ambushChaseWin": False,
    },
    # 04 算法大厅：选取模式 · 同步大厅(投注类型/排序/窗口/投注模式) / 自定义算法
    "algorithm": {
        "pickMode": "sync",      # 【mk81】默认同步大厅
        "betTypes": ["dx"],      # 投注类型（多选，默认勾选「大小」）
        "syncSortBy": "rate",    # 排序口径：rate 按胜率 / hit 按连中 / miss 按连挂
        "statWindow": "20",      # 统计窗口：20 / 100
        "betMode": "flat",       # 投注模式：flat 平注 / multi 倍投 / m333 333模式
        "amountMode": "fixed",   # 平注金额模式：fixed/seq/percent（金额值后续再改）
        "flatAmtMode": "fixed",  # 【mk82】平注金额模式 fixed/seq/percent
        "flatAmt": "",           # 【mk82】平注金额值（seq 时为 10/20/30 串）
        "baseAmount": "100",     # 【mk82】倍投基础金额
        "riseOnMiss": False,     # 【mk82】连挂倍投
        "riseOnHit": False,      # 【mk82】连胜倍投
        "m333Groups": [""],      # 【mk82】333模式分组金额（每组一串，用 / 分隔）
        "betType": "flat",
        "algoType": "markov",    # markov/weight/random
        "fixedAmount": "100",
        "ambushEnabled": False,  # 【mk33】伺机入场
        "ambushMode": "lose",    # lose=连挂入场 / win=连胜入场
        "ambushPeriods": "5",    # 伺机期数 N
        "ambushChaseWin": False, # 连胜继续
    },
    # 05 智能预测：类型 · 注型 · 状态(全部齐备) · 固定金额
    # 06 球类投注：任务数 · 启用数 · 球组(A0·B0·C0) · 固定金额
    # 07 长龙捕手：龙形(长龙/跳龙/任意) · 玩法组(大小/单双/组合/龙虎合/边中) · 最小连开 · 注型
    "dragon": {
        "shape": "long",         # long/jump/any
        "playGroup": "bs",       # bs/oe/combo/lh/edge
        "minLen": "3",           # 最小连开长度（长龙判定期数）
        "betType": "flat",
        "fixedAmount": "100",
        "ambushEnabled": False,  # 【mk33】伺机入场
        "ambushMode": "lose",    # lose=连挂入场 / win=连胜入场
        "ambushPeriods": "5",    # 伺机期数 N
        "ambushChaseWin": False, # 连胜继续
    },
    # 08 遗漏追号：任务数 · 启用数 · 最小遗漏 · 倍投方式
    "miss": {
        "taskCount": "1",
        "enabledCount": "1",
        "missMin": "5",          # 最小遗漏期数
        "chaseUp": "double",     # fixed/double/fib/custom
        "fixedAmount": "100",
        "ambushEnabled": False,  # 【mk33】伺机入场
        "ambushMode": "lose",    # lose=连挂入场 / win=连胜入场
        "ambushPeriods": "5",    # 伺机期数 N
        "ambushChaseWin": False, # 连胜继续
    },
    # 09 规则引擎：任务数 · 启用数 · 观察条数 · 下注条数
    # 10 多规则模式：任务数 · 规则条数
    # 11 均值策略：任务数 · 启用数 · 下注条数
    # 12 关联追号：触发条件(出xx之后) · 注型 · 范围(前5个)
    # 13 计划玩法：计划编号 + 伺机
    # 14 追号玩法：倍投方式 + 累计上限 + 伺机
}

# ============ 每个玩法的枚举选项（供前端渲染下拉/多选） ============
PLAY_ENUMS = {
    "regular":   {"betKind": E_BET_TYPE,
                  "betMode": E_ALGO_BETMODE, "flatAmtMode": E_ALGO_AMT_MODE},  # mk90
    "chase":     {"followMode": E_FOLLOW_PAY, "balanceCheck": E_BALANCE_CHECK},  # mk53/mk70
    "algorithm": {"betType": E_BET_TYPE, "algoType": E_ALGO_TYPE,
                  "betMode": E_ALGO_BETMODE, "syncSortBy": E_ALGO_SORT,
                  "statWindow": E_ALGO_WINDOW, "amountMode": E_ALGO_AMT_MODE},  # mk81
    "dragon":    {"shape": E_DRAGON_SHAPE, "playGroup": E_DRAGON_GROUP, "betType": E_BET_TYPE},
    "miss":      {"chaseUp": E_CHASE_UP},
    "bestcombo": {"plan": {"m28": "满赔 2.8", "m20": "满赔 2.0", "wangpan": "网盘 1.998"},
                  "mode": {"combo": "主推组合", "base": "稳健", "optimal": "最优配比", "custom": "自定义"},
                  "amtMode": {"percent": "按本金比例", "fixed": "固定金额"}},
}

# ============ 数值边界（字符串数字，越界夹紧） ============
PLAY_RANGES = {
    "regular":   {"contentCount": (1, 99), "fixedAmount": (1, 1000000)},
    "chase":     {"ratio": (1, 10000), "minAmount": (0, 100000000), "maxAmount": (0, 100000000)},  # mk53
    "algorithm": {"fixedAmount": (1, 1000000)},
    "dragon":    {"minLen": (2, 30), "fixedAmount": (1, 1000000)},
    "miss":      {"taskCount": (1, 99), "enabledCount": (1, 99),
                  "missMin": (1, 100), "fixedAmount": (1, 1000000)},
    "bestcombo": {"riskPct": (0, 100), "bankroll": (0, 1000000000000),
                  "baseAmount": (0, 1000000000), "minPerBet": (0, 1000000000)},
}

# 布尔字段（前端复选框）
PLAY_BOOLS = {
    # 【mk81】syncHall 已废弃（同步大厅由 pickMode 决定）
}

# 摘要标签模板：用于卡片中部的「标签 chip」文案
# 每项 = (字段key, 显示名, 后缀)
SUMMARY_FIELDS = {
    "regular":   [("betMode", "投注模式"), ("flatAmtMode", "平注金额"), ("baseAmount", "基础金额")],  # mk90
    "chase":     [("monitorGroup", "监控"), ("monitorUser", "用户"), ("followMode", "方式")],  # mk53
    "algorithm": [("pickMode", "选取模式"), ("betTypes", "投注类型"),
                  ("syncSortBy", "排序口径"), ("statWindow", "统计窗口")],
    "dragon":    [("playGroup", "玩法组"), ("minLen", "最小长度"), ("shape", "龙形")],
    "bestcombo": [("plan", "盘口"), ("mode", "模式"), ("riskPct", "每期%")],
    "miss":      [("taskCount", "任务数"), ("enabledCount", "启用数"), ("missMin", "遗漏"), ("chaseUp", "倍投")],
}
# ============ 配置弹层每字段的中文名（label） ============
# 前端浮层按 fields[].label 显示字段名；缺省回落到字段 key。
FIELD_LABELS = {
    "regular": {
        "betKind": "投注方式", "betMode": "投注模式", "betString": "投注内容",
        "flatAmtMode": "平注金额", "flatAmt": "金额",
        "baseAmount": "基础金额", "riseOnMiss": "连挂倍投", "riseOnHit": "连胜倍投",
        "m333Groups": "333模式分组",
        "contentCount": "内容条数", "fixedAmount": "固定金额",
    },
    "chase": {
        "monitorGroup": "监控群", "monitorUser": "监控用户",
        "followMode": "跟投方式", "ratio": "倍率(%)",
        "minAmount": "最小金额", "maxAmount": "最大金额",
        "balanceCheck": "余额不足处理",
        "enabled": "启用监听",
    },
    "algorithm": {
        "syncHall": "同步大厅", "betType": "投注方式",
        "algoType": "算法类型", "fixedAmount": "固定金额",
    },
    "dragon": {
        "shape": "龙形", "betType": "投注方式", "playGroup": "玩法组",
        "minLen": "最小长度", "fixedAmount": "固定金额",
    },
    "miss": {
        "taskCount": "任务数", "enabledCount": "启用数",
        "missMin": "最小遗漏", "chaseUp": "倍投方式", "fixedAmount": "固定金额",
    },
}
def _num(v, lo, hi, fallback):
    try:
        n = float(v)
    except (TypeError, ValueError):
        return fallback
    if n < lo:
        n = lo
    if n > hi:
        n = hi
    return str(int(n)) if n == int(n) else str(n)

def default_all():
    """返回 5 玩法完整默认配置对象。"""
    return copy.deepcopy(PLAY_DEFAULT)

def parse_play(key, raw):
    """解析单个玩法的配置：白名单合并 + 边界夹紧 + 枚举兜底。"""
    if key not in PLAY_DEFAULT:
        return None
    if not isinstance(raw, dict):
        raw = {}
    merged = copy.deepcopy(PLAY_DEFAULT[key])

    # 白名单字段合并
    for k in PLAY_DEFAULT[key]:
        if k in raw:
            merged[k] = raw[k]

    # 数值夹紧
    for k, (lo, hi) in PLAY_RANGES.get(key, {}).items():
        if k in merged:
            merged[k] = _num(merged[k], lo, hi, PLAY_DEFAULT[key].get(k, "0"))

    # 布尔规范化
    for k in PLAY_BOOLS.get(key, []):
        merged[k] = bool(merged.get(k, PLAY_DEFAULT[key].get(k, False)))

    # 枚举兜底
    for k, allowed in PLAY_ENUMS.get(key, {}).items():
        if k == "groups":
            continue
        if merged.get(k) not in allowed:
            merged[k] = PLAY_DEFAULT[key].get(k)

        merged["groups"] = gs or ["A"]

    return merged

def parse_all(raw):
    """解析 12 玩法全量配置，缺项用默认补齐。"""
    out = {}
    if not isinstance(raw, dict):
        raw = {}
    for p in PLAYS:
        out[p["key"]] = parse_play(p["key"], raw.get(p["key"]))
    return out

def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2)

# ============ 派生物（供 api.py 使用） ============
PLAYS_BY_KEY = {p["key"]: p for p in PLAYS}

# mk25: 浮层可见字段白名单（未列出的字段一律不显示）
VISIBLE_FIELDS = {}  # mk26: 不再过滤字段，圈选卡片字段全留
# 【mk90】常规投注弹层字段白名单：旧兼容字段 betKind/fixedAmount 已被 betMode/flatAmt/baseAmount 取代，
#         不再出现在浮层（值仍保留在 PLAY_DEFAULT 里供后端读取）
VISIBLE_FIELDS["regular"] = ["betString", "contentCount", "triggerMode", "multiWaitAll",
                             "triggerPeriod", "ambushEnabled"]
# 每个玩法的字段清单，从 PLAY_DEFAULT 推导；类型推断：列表=多选, 布尔=开关, 其余=输入/下拉
# 【mk32】延迟构造：见文件末尾 _build_play_fields()（需在 _MODULE_EXTRA 定义后执行，
#         以剔除由 extra_fields 独占的模块级个性字段，避免 fields / extra_fields 重复渲染）
PLAY_FIELDS = {}

def _build_play_fields():
    """从 PLAY_DEFAULT 推导各玩法 fields；跳过 _MODULE_EXTRA 中已由 extra_fields 提供的键。"""
    PLAY_FIELDS.clear()
    for _k, _d in PLAY_DEFAULT.items():
        _extra_keys = set(_MODULE_EXTRA.get(_k, []) or [])
        _fs = []
        for _fn, _fv in _d.items():
            # 模块级个性字段交由 extra_fields（module_extra_fields）渲染，fields 不再重复
            if _fn in _extra_keys:
                continue
            if isinstance(_fv, list):
                _ft = "multi"
            elif isinstance(_fv, bool):
                _ft = "bool"
            elif _k in PLAY_ENUMS and _fn in PLAY_ENUMS[_k]:
                _ft = "enum"
            elif _k in PLAY_RANGES and _fn in PLAY_RANGES[_k]:
                # 有明确数值边界的字段按数字输入渲染（带 min/max）
                _ft = "num"
            elif _fn in ("betString", "betStringList"):
                # 投注内容这类是自由文本
                _ft = "text"
            elif _fn in ("followMode",):
                _ft = "text"
            else:
                _ft = "text"
            _item = {"name": _fn, "type": _ft}
            # 字段中文名（浮层 label），缺省回落字段 key
            _item["label"] = FIELD_LABELS.get(_k, {}).get(_fn, _fn)
            # 投注内容字段：挂上解析规则 / 示例 / 合法内容词，供前端做模板与实时校验
            if _fn == "betString":
                _item["hint"] = "内容与金额之间可用「/」或直接紧贴；多组用单个空格分隔；金额为尾随数字"
                _item["examples"] = list(BET_CONTENT_RULES["examples"])
                _item["rules"] = {
                    "separator": BET_CONTENT_RULES["separator"],
                    "pair_sep": list(BET_CONTENT_RULES["pair_sep"]),
                    "case_insensitive": BET_CONTENT_RULES["case_insensitive"],
                    "cut_direction": BET_CONTENT_RULES["cut_direction"],
                    "forbid_words": list(BET_CONTENT_RULES["forbid_words"]),
                    "amount": dict(BET_CONTENT_RULES["amount"]),
                }
                _item["words"] = {_wk: list(_wv) for _wk, _wv in BET_CONTENT_WORDS.items()}
                # 【mk32】5 tab 选择器分组 + 上限 50 条
                _item["tabs"] = [
                    {"key": _tb["key"], "label": _tb["label"],
                     "words": [w for _g in _tb["groups"] for w in BET_CONTENT_WORDS.get(_g, [])]}
                    for _tb in BET_CONTENT_TABS
                ]
                if _item["tabs"]:
                    _item["tabs"][3]["words"] = list(BET_CONTENT_KILL) + \
                        list(BET_CONTENT_WORDS.get("combo", []))
                _item["maxPick"] = 50
            if _ft == "enum":
                # 枚举选项统一转成 [{v, label}] 数组，供前端下拉渲染
                _enum_map = PLAY_ENUMS[_k][_fn]
                _opts = []
                if isinstance(_enum_map, dict):
                    for _ev, _el in _enum_map.items():
                        _opts.append({"v": _ev, "label": _el})
                else:
                    for _el in _enum_map:
                        _opts.append({"v": _el, "label": _el})
                _item["options"] = _opts
            elif _ft == "multi":
                # 多选（球组）同样转成 [{v, label}]
                _mmap = PLAY_ENUMS.get(_k, {}).get(_fn)
                if isinstance(_mmap, dict):
                    _item["options"] = [{"v": _mv, "label": _ml} for _mv, _ml in _mmap.items()]
                else:
                    _item["options"] = [{"v": _g, "label": _g} for _g in (PLAY_DEFAULT[_k].get(_fn) or [])]
            if _k in PLAY_RANGES and _fn in PLAY_RANGES[_k]:
                _r = PLAY_RANGES[_k][_fn]
                _item["min"] = _r[0]
                _item["max"] = _r[1]
            # mk25: 白名单过滤
            if _k in VISIBLE_FIELDS and _fn not in VISIBLE_FIELDS[_k]:
                continue
            _fs.append(_item)
        PLAY_FIELDS[_k] = _fs

def summary_of(key, cfg):
    """生成卡片上的标签 chip 摘要：[(label, value_str), ...]"""
    fields = SUMMARY_FIELDS.get(key, [])
    if not isinstance(cfg, dict):
        cfg = {}
    out = []
    for fn, label in fields:
        v = cfg.get(fn)
        if v is None:
            out.append((label, "-"))
            continue
        if isinstance(v, list):
            out.append((label, "·".join(str(x) for x in v)))
        elif isinstance(v, bool):
            out.append((label, "开" if v else "关"))
        elif fn in PLAY_ENUMS.get(key, {}) and str(v) in PLAY_ENUMS[key][fn]:
            out.append((label, PLAY_ENUMS[key][fn][str(v)]))
        else:
            out.append((label, str(v)))
    return out
# ============================================================================
# ft-28 多任务体系 1:1 复刻（功能对齐，UI 自研）
# 对齐 rebuilt/lib/engines.ts：13 模块 / 策略优先级 / betMode 载荷 / *_enabled *_config
# ============================================================================

# 模块 key -> api.py STATE["strategies"] 键的规范名（ft-28 命名，保留本项目短名做别名）
MODULE_ALIAS = {
    "regular": "regular", "follow_bet": "chase",
    "algorithm_hall": "algorithm",
    "dragon_catcher": "dragon", "missing_chase": "miss",
}
# 反查：本项目短名 -> ft-28 模块名
MODULE_ALIAS_REV = {v: k for k, v in MODULE_ALIAS.items()}

# 策略优先级（同一时刻只挑一个主策略），与 ft-28 STRATEGY_PRIORITY 一字对齐
# mk66: 仅保留 5 个在用模块（算法大厅 > 长龙 > 跟投 > 遗漏 > 常规）
STRATEGY_PRIORITY = [
    "algorithm_hall", "dragon_catcher", "follow_bet",
    "missing_chase", "regular",
]

# 启用位落库字段名（ft-28 原样）
MODULE_FLAG = {
    "algorithm_hall": "algo_hall_enabled", "dragon_catcher": "dragon_catcher_enabled",
    "follow_bet": "follow_bet_enabled",     "missing_chase": "missing_chase_enabled",
    "regular": "regular_bet_enabled",
}

# 模块配置落库字段名（内容是 JSON.stringify(tasks)）
MODULE_CONFIG_FIELD = {
    "algorithm_hall": "algo_hall_config", "dragon_catcher": "dragon_catcher_config",
    "follow_bet": "follow_bet_config",     "missing_chase": "missing_chase_config",
    "regular": "regular_bet_config",
}

# ---- 多任务体系枚举（照 ft-28 字段命名） ----
E_PICK_MODE  = {"sync": "同步大厅", "custom": "自定义算法"}
E_SYNC_SORT  = {"rate20": "按胜率", "streak_win": "按连中", "streak_lose": "按连挂"}
E_STAT_WINDOW= {"20": "近20期", "100": "近100期"}
E_BET_MODE   = {"flat": "平注", "martingale": "倍投", "333": "333模式"}
E_FLAT_AMT   = {"fixed": "固定金额", "percent": "百分比", "sequential": "顺序金额"}
E_TASK_BETYPES = {
    "dx": "大小", "ds": "单双", "sz": "杀组",
    "dz": "双组", "lh": "龙虎", "q4": "组合",
}
TASK_LIMIT = 100          # 每模块任务上限（ft-28 = 100）

# 【mk54】不走任务制的玩法白名单：这些玩法只用 extra_fields 扁平配置，
#         不生成 tasks/pickMode，前端弹层按普通表单渲染（不再出现「任务1」）。
NO_TASK_PLAYS = {"chase"}

# ============================================================================
# 多任务体系（ft-28 1:1 功能对齐）
#   每个模块 = { pickMode, tasks:[{...}] }，tasks 上限 TASK_LIMIT
#   每任务字段：name/enabled/betTypes[]/syncSortBy/statWindow/betMode/flatAmtMode
#               + amount(平注金额) + martingale 相关 + seqAmounts
#   旧版扁平字段全部保留在 legacy 里，读取时自动升级，写入时同步写出
# ============================================================================

# 每模块自带参数（非任务级），沿用原 PLAY_DEFAULT 的个性字段
# 【mk17】按 ft-28.com 各玩法弹层实测字段扩写：每个玩法的独有配置区字段各不相同
_MODULE_EXTRA = {
    "regular": [
        # 【mk90】对齐 ft28：投注模式三选一 -> 平注/倍投/333模式
        "betMode",
        "flatAmtMode", "flatAmt",
        "baseAmount", "riseOnMiss", "riseOnHit",
        "m333Groups",
        "betString", "contentCount", "triggerMode", "multiWaitAll", "triggerPeriod",
        "ambushEnabled", "ambushMode", "ambushPeriods", "ambushChaseWin",
    ],
    # 01 跟投模式【mk53】：不再走 ft28 任务制，改为 follow_watch 监听参数
    # 【mk83】移除 minAmount/maxAmount/balanceCheck 三个项（用户要求删除）：
    #   默认值仍保留在 PLAY_DEFAULT，引擎/监听逻辑读取不受影响，仅弹层不再渲染
    "chase": [
        "monitorGroup", "monitorUser", "followMode", "ratio",
        "ambushEnabled", "ambushMode", "ambushPeriods", "ambushChaseWin",
    ],
    "algorithm": [
        # 【mk81】同步大厅模式字段（pickMode 由 module_extra_fields 注入到最前）
        "betTypes", "syncSortBy", "statWindow", "betMode",
        "flatAmtMode", "flatAmt", "baseAmount", "riseOnMiss", "riseOnHit", "m333Groups",
        # 自定义算法模式字段
        "algoType", "ballSlot", "randomBall",
        "hotCold", "hotColdTopN", "hotColdSwitchStreak", "lockSlot", "lockSlotPeriods",
        "resampleOnMiss", "resamplePeriods", "numberMode", "pickNumbers", "recentCount",
        "categoryMode", "categoryScope", "randomCount", "randomIncludeCategory",
        "randomReverse", "meanEnabled", "meanValue", "meanLockEnabled",
        "percentBetEnabled", "winChaseEnabled",
        "ambushEnabled", "ambushMode", "ambushPeriods", "ambushChaseWin",
    ],
    "dragon": [
        "shape", "playGroup", "minLen", "triggerThreshold", "catchTypes",
        "betContents", "chaseContents", "loopChase", "stopMode", "maxPeriods",
        "stopOnWin", "loopStopOnWin", "mergeOneGroup",
        "ambushEnabled", "ambushMode", "ambushPeriods", "ambushChaseWin",
    ],
    "miss": [
        "missMin", "chaseUp", "hitStreakMin", "missStreakMin", "lastResultNeed",
        "triggerType", "execMode", "execPeriods", "continuousTrigger",
        "loopBetPeriods", "winResetEnabled", "maxChasePeriods", "winChase",
        "ambushEnabled", "ambushMode", "ambushPeriods", "ambushChaseWin",
    ],
}

# 默认单任务
TASK_DEFAULT = {
    "name": "任务1",
    "enabled": True,
    "betTypes": ["dx"],          # 多选：dx/ds/sz/dz/lh/q4
    "syncSortBy": "rate20",       # rate20 / streak_win / streak_lose
    "statWindow": "20",           # 20 / 100
    "betMode": "flat",            # flat / martingale / 333
    "flatAmtMode": "fixed",       # fixed / percent / sequential
    "amount": "100",             # 平注金额 / 基准金额
    "percent": "5",              # percent 模式：余额百分比
    "seqAmounts": ["100", "200", "300"],   # sequential 模式：顺序金额
    "martingale": "2",           # 倍投倍数
    "martingaleMax": "10",        # 倍投最大期数
    "amt333": ["100", "200", "300"],        # 333 模式三档
    "loseEndBehavior": "reset",   # reset
    "winEndBehavior": "reset",
}

TASK_ENUMS = {
    "betTypes":      E_TASK_BETYPES,
    "syncSortBy":    E_SYNC_SORT,
    "statWindow":    E_STAT_WINDOW,
    "betMode":       E_BET_MODE,
    "flatAmtMode":   E_FLAT_AMT,
    "loseEndBehavior": {"reset": "重置"},
    "winEndBehavior":  {"reset": "重置"},
}

TASK_LABELS = {
    "name": "任务名称", "enabled": "启用", "betTypes": "投注类型",
    "syncSortBy": "排序口径", "statWindow": "统计窗口", "betMode": "投注模式",
    "flatAmtMode": "金额模式", "amount": "金额", "percent": "百分比",
    "seqAmounts": "顺序金额", "martingale": "倍投倍数", "martingaleMax": "倍投上限",
    "amt333": "三档金额", "loseEndBehavior": "连挂结束", "winEndBehavior": "连中结束",
}

TASK_RANGES = {
    "amount":      (1, 1000000),
    "percent":     (1, 100),
    "martingale":  (2, 20),
    "martingaleMax": (1, 30),
}

def _parse_task(raw, idx=0):
    """单个任务：白名单合并 + 夹紧 + 枚举兜底。"""
    if not isinstance(raw, dict):
        raw = {}
    t = copy.deepcopy(TASK_DEFAULT)
    for k in TASK_DEFAULT:
        if k in raw:
            t[k] = raw[k]
    # 数值夹紧
    for k, (lo, hi) in TASK_RANGES.items():
        t[k] = _num(t[k], lo, hi, TASK_DEFAULT[k])
    # 布尔
    t["enabled"] = bool(t.get("enabled", True))
    # 枚举兜底
    for k in ("syncSortBy", "statWindow", "betMode", "flatAmtMode",
              "loseEndBehavior", "winEndBehavior"):
        if str(t.get(k)) not in TASK_ENUMS[k]:
            t[k] = TASK_DEFAULT[k]
    # 投注类型多选
    bt = t.get("betTypes")
    if not isinstance(bt, list):
        bt = [bt] if bt else []
    bt = [x for x in bt if x in E_TASK_BETYPES]
    t["betTypes"] = bt or ["dx"]
    # 金额数组
    for k in ("seqAmounts", "amt333"):
        v = t.get(k)
        if not isinstance(v, list):
            v = TASK_DEFAULT[k]
        v = [str(_num(x, 1, 1000000, "100")) for x in v][:10]
        t[k] = v or list(TASK_DEFAULT[k])
    # 名称
    nm = str(t.get("name") or "").strip()
    t["name"] = nm[:24] or ("任务%d" % (idx + 1))
    return t

def _legacy_upgrade(key, old):
    """旧扁平配置 -> 多任务结构（首次升级，不丢数据）。"""
    base = copy.deepcopy(TASK_DEFAULT)
    old = old if isinstance(old, dict) else {}
    # 金额
    fa = old.get("fixedAmount")
    if fa is not None:
        base["amount"] = _num(fa, 1, 1000000, "100")
    # 投注方式 -> betMode
    bt = old.get("betType") or old.get("betKind")
    if bt == "flat":
        base["betMode"] = "flat"
    elif bt == "fixed":
        base["betMode"] = "flat"
        base["flatAmtMode"] = "fixed"
    # 倍投方式
    cu = old.get("chaseUp")
    if cu == "double":
        base["betMode"] = "martingale"
    elif cu == "fib":
        base["betMode"] = "333"
    # 任务数 -> 生成 N 个任务
    # enabledCount（实际启用任务数）优先于 taskCount（上限/规划值）：
    # 旧数据里 taskCount 常被写死成 99 这种规划上限，真正启用的是 enabledCount，
    # 若按 taskCount 展开会生成一大把空任务。contentCount/groups 是模块个性字段，
    # 语义是「内容条数/球位分组数」，绝不能当任务数。
    n = 1
    if old.get("enabledCount"):
        try:
            n = max(1, int(float(old["enabledCount"])))
        except Exception:
            pass
    if old.get("taskCount") and not old.get("enabledCount"):
        try:
            n = max(1, int(float(old["taskCount"])))
        except Exception:
            pass
    n = max(1, min(n, TASK_LIMIT))
    tasks = []
    for i in range(n):
        t = copy.deepcopy(base)
        t["name"] = "任务%d" % (i + 1)
        tasks.append(t)
    return {"pickMode": "sync" if old.get("syncHall", True) else "custom", "tasks": tasks}

def parse_module(key, raw):
    """解析单个模块配置；兼容旧扁平结构与新多任务结构。"""
    if key not in PLAY_DEFAULT:
        return None
    if not isinstance(raw, dict):
        raw = {}
    # 【mk54】不走任务制的玩法（chase）：只保留 extra_fields 扁平字段，无 tasks/pickMode
    if key in NO_TASK_PLAYS:
        out = {}
        extra_keys = _MODULE_EXTRA.get(key, [])
        for fn in extra_keys:
            if fn in raw:
                out[fn] = raw[fn]
        flat = _flatten_module(key, out)
        for k, (lo, hi) in PLAY_RANGES.get(key, {}).items():
            if k in flat:
                flat[k] = _num(flat[k], lo, hi, PLAY_DEFAULT[key].get(k, "0"))
        for k in PLAY_BOOLS.get(key, []):
            flat[k] = bool(flat.get(k, PLAY_DEFAULT[key].get(k, False)))
        for k, allowed in PLAY_ENUMS.get(key, {}).items():
            if flat.get(k) not in allowed:
                flat[k] = PLAY_DEFAULT[key].get(k)
        for fn in extra_keys:
            if fn in flat:
                out[fn] = flat[fn]
        return out
    has_tasks = isinstance(raw.get("tasks"), list)
    if has_tasks:
        out = {"pickMode": str(raw.get("pickMode") or "sync")}
        if out["pickMode"] not in E_PICK_MODE:
            out["pickMode"] = "sync"
        tasks = []
        for i, t in enumerate(raw["tasks"][:TASK_LIMIT]):
            tasks.append(_parse_task(t, i))
        out["tasks"] = tasks or [_parse_task({}, 0)]
        # 模块个性字段
        for fn in _MODULE_EXTRA.get(key, []):
            if fn in raw:
                out[fn] = raw[fn]
    else:
        out = _legacy_upgrade(key, raw)
    # 模块个性字段过一遍原有夹紧/枚举（复用 flatten 逻辑）
    flat = _flatten_module(key, out)
    for k, (lo, hi) in PLAY_RANGES.get(key, {}).items():
        if k in flat:
            flat[k] = _num(flat[k], lo, hi, PLAY_DEFAULT[key].get(k, "0"))
    for k in PLAY_BOOLS.get(key, []):
        flat[k] = bool(flat.get(k, PLAY_DEFAULT[key].get(k, False)))
    for k, allowed in PLAY_ENUMS.get(key, {}).items():
        if k == "groups":
            continue
        if flat.get(k) not in allowed:
            flat[k] = PLAY_DEFAULT[key].get(k)
    # 回填进 out（chaseUp 枚举不被 flat 反算覆盖，单独按白名单校验）
    _keep_chase_up = out.get("chaseUp")
    for fn in _MODULE_EXTRA.get(key, []):
        if fn in flat:
            out[fn] = flat[fn]
    if _keep_chase_up is not None:
        if _keep_chase_up in E_CHASE_UP:
            out["chaseUp"] = _keep_chase_up
        elif out.get("chaseUp") not in E_CHASE_UP:
            out["chaseUp"] = PLAY_DEFAULT[key].get("chaseUp", "fixed")
    return out

def _flatten_module(key, mod):
    """多任务模块 -> 旧扁平视图（兼容老前端 / summary）。"""
    flat = copy.deepcopy(PLAY_DEFAULT[key])
    for fn in _MODULE_EXTRA.get(key, []):
        if fn in mod:
            flat[fn] = mod[fn]
    tasks = mod.get("tasks") or []
    flat["taskCount"] = str(len(tasks))
    flat["enabledCount"] = str(sum(1 for t in tasks if t.get("enabled")))
    if key == "algorithm":
        flat["syncHall"] = (mod.get("pickMode", "sync") == "sync")
    if tasks:
        t0 = tasks[0]
        flat["betKind"] = "flat" if t0.get("betMode") == "flat" else "fixed"
        flat["fixedAmount"] = str(t0.get("amount", "100"))
        if key in ("chase", "miss") and "chaseUp" not in mod:
            bm = t0.get("betMode")
            flat["chaseUp"] = {"martingale": "double", "333": "fib"}.get(bm, "fixed")
    return flat

def parse_module_all(raw):
    """解析全部模块（新多任务），缺项用默认升级。"""
    out = {}
    if not isinstance(raw, dict):
        raw = {}
    for p in PLAYS:
        out[p["key"]] = parse_module(p["key"], raw.get(p["key"]))
    return out

# 模块卡片摘要（多任务视图）：任务数 / 启用数 / 模式
MODULE_SUMMARY_FIELDS = {
    "regular":   [("taskCount", "任务数"), ("enabledCount", "启用"), ("pickMode", "选取模式")],
}

def module_summary(key, mod):
    """多任务模块 -> 卡片 chip 摘要。"""
    if not isinstance(mod, dict):
        mod = {}
    # 【mk54】跟投模式：展示监控群/用户/方式，不展示任务数
    if key in NO_TASK_PLAYS:
        g = str(mod.get("monitorGroup") or "").strip() or "未设置"
        u = str(mod.get("monitorUser") or "").strip() or "未设置"
        fm = E_FOLLOW_PAY.get(mod.get("followMode"), "1:1 跟投")
        return [("监控群", g[:14]), ("监控用户", u[:14]), ("方式", fm)]
    tasks = mod.get("tasks") or []
    e = sum(1 for t in tasks if t.get("enabled"))
    pm = E_PICK_MODE.get(mod.get("pickMode", "sync"), "同步大厅")
    bm = "-"
    if tasks:
        bm = E_BET_MODE.get(tasks[0].get("betMode"), "-")
    return [("任务", "%d/%d" % (e, len(tasks))), ("选取", pm), ("投注", bm)]

def all_enabled_modules(mods):
    """按 STRATEGY_PRIORITY 返回已启用模块名（同刻只用第一个）。"""
    if not isinstance(mods, dict):
        return []
    out = []
    for name in STRATEGY_PRIORITY:
        short = MODULE_ALIAS.get(name)
        m = mods.get(short)
        if not isinstance(m, dict):
            continue
        if any(t.get("enabled") for t in (m.get("tasks") or [])):
            out.append(name)
    return out

# ============ 多任务：任务级字段顺序 & 模块个性字段（供前端渲染） ============
# 单任务字段展示顺序（前端折叠卡内按此顺序渲染）
TASK_FIELDS = [
    "name", "enabled", "betTypes", "syncSortBy", "statWindow",
    "betMode", "flatAmtMode", "amount", "percent", "seqAmounts",
    "martingale", "martingaleMax", "amt333",
    "loseEndBehavior", "winEndBehavior",
]

# 任务级字段中文名
TASK_FIELD_LABELS = {
    "name": "任务名",
    "enabled": "启用",
    "betTypes": "投注类型",
    "syncSortBy": "同步排序",
    "statWindow": "统计窗口",
    "betMode": "投注模式",
    "flatAmtMode": "平注金额方式",
    "amount": "金额",
    "percent": "百分比",
    "seqAmounts": "顺序金额",
    "martingale": "倍投基数",
    "martingaleMax": "最大倍数",
    "amt333": "333 金额",
    "loseEndBehavior": "连挂终止",
    "winEndBehavior": "连中终止",
}

# 模块个性字段（非任务级，直接挂在模块上）的中文名
_MODULE_EXTRA_LABELS = {
    "betString": "投注内容",
    "contentCount": "内容条数",
    "triggerMode": "触发模式",
    "multiWaitAll": "多组同时等齐",
    "triggerPeriod": "触发期数",
    "playKind": "玩法种类",
    "followMode": "跟随方式",
    "followTypes": "跟开类型",
    "ruleList": "规则列表",
    "flatAmtMode": "平注金额",
    "flatAmt": "金额",
    "baseAmount": "基础金额",
    "riseOnMiss": "连挂倍投",
    "riseOnHit": "连胜倍投",
    "m333Groups": "333模式分组",
    "longDragonProtect": "长龙保护",
    "dragonProtectPeriods": "保护期数",
    "reverseLose": "连挂反向",
    "reverseLoseStreak": "连挂期数",
    "reverseRandom": "随机反向",
    "reverseFixEnabled": "固定反向",
    "reverseFixStreak": "固定反向期数",
    "triggerLose": "触发连挂",
    "monitorGroup": "监控群",
    "monitorUser": "监控用户",
    "ratio": "跟投倍率(%)",
    "minAmount": "最小跟投金额",
    "maxAmount": "最大跟投金额",
    "balanceCheck": "余额不足处理",
    "chaseUp": "追号倍投方式",
    "maxTotal": "累计金额上限",
    "chaseMode": "追号模式",
    "loopStopOnWin": "循环追号中奖停",
    "missStreak": "连挂期数",
    "winStreak": "连胜继续期数",
    "syncHall": "同步算法广场",
    "pickMode2": "选取模式",
    # ===== 【mk81】算法大厅·同步大厅 =====
    "betTypes": "投注类型",
    "syncSortBy": "排序口径",
    "statWindow": "统计窗口",
    "betMode": "投注模式",
    "amountMode": "平注金额",
    "algoType": "算法类型",
    "ballSlot": "球位",
    "randomBall": "随机球位",
    "hotCold": "冷热球",
    "hotColdTopN": "取近N期",
    "hotColdSwitchStreak": "冷热切换期数",
    "lockSlot": "锁定球位",
    "lockSlotPeriods": "锁定期数",
    "resampleOnMiss": "未中重抽",
    "resamplePeriods": "重抽阈值期数",
    "numberMode": "取号模式",
    "pickNumbers": "指定号码",
    "recentCount": "取近N期号码",
    "categoryMode": "类别模式",
    "categoryScope": "类别范围",
    "randomCount": "随机个数",
    "randomIncludeCategory": "随机含类别",
    "randomReverse": "随机反向",
    "meanEnabled": "均值门控",
    "meanValue": "均值阈值",
    "meanLockEnabled": "均值锁",
    "percentBetEnabled": "百分比投注",
    "winChaseEnabled": "连胜继续",
    "smartType": "智能类型",
    "scope": "作用范围",
    "betTypes": "投注类型",
    "ambushEnabled": "伺机入场",
    "ambushMode": "伺机模式",
    "ambushPeriods": "伺机期数",
    "ambushChaseWin": "连胜继续",
    "lossWaitEnabled": "挂后等待",
    "observeCount": "观察期数",
    "minContent": "最小内容数",
    "groups": "投注球组",
    "enabledShapes": "启用形态",
    "shapeThreshold": "形态阈值",
    "pickStrategy": "挑选策略",
    "onlyLongest": "只跟最长龙",
    "mergeSame": "合并下注",
    "dimensionFilter": "维度过滤",
    "shape": "龙形态",
    "playGroup": "组合/杀组",
    "minLen": "最小龙长",
    "triggerThreshold": "触发阈值",
    "catchTypes": "捕捉类型",
    "betContents": "投注内容",
    "chaseContents": "追号内容",
    "loopChase": "循环追号",
    "stopMode": "停止模式",
    "maxPeriods": "追满期数",
    "stopOnWin": "中奖停",
    "mergeOneGroup": "合并为一组",
    "missMin": "连未中期数",
    "hitStreakMin": "连命中期数",
    "missStreakMin": "连未中期数",
    "lastResultNeed": "上期结果要求",
    "triggerType": "触发类型",
    "execMode": "执行方式",
    "execPeriods": "执行期数",
    "continuousTrigger": "连续触发",
    "loopBetPeriods": "循环投注期数",
    "winResetEnabled": "中奖重置",
    "maxChasePeriods": "最大追号期数",
    "winChase": "中奖继续",
    "watchCount": "观察期数",
    "betCount": "投注期数",
    "observeContents": "观察内容",
    "associateNumbers": "关联号码",
    "avoidKill": "规避杀号",
    "killMode": "杀号模式",
    "positionMode": "位置模式",
    "sortMode": "排序模式",
    "rulePairs": "规则对",
    "statWindow": "统计期数",
    "ruleCount": "规则数",
    "openedMeanMin": "已开均值≥",
    "maxValue": "最大值",
    "maxWinStreak": "最大连中",
    "maxLoseStreak": "最大连挂",
    "meanTarget": "均值目标",
    "meanMode": "均值模式",
    "ruleWait": "规则等待",
    "currentMean": "当前均值",
    "triggerAfter": "出xx之后",
    "range": "范围",
    "assocStatPeriods": "统计期数",
    "assocMinContent": "关联内容不足",
    "excludeCond": "排除条件",
    "reverseEnabled": "连挂反向",
    "reverseFixedEnabled": "固定反向",
    "reverseRandomEnabled": "随机反向",
    "planId": "计划编号",
    "pickMode": "选取模式",
}


# 【mk90】常规投注字段按「投注模式」联动显隐（in = 数组多值匹配）
_R90_DEP = {
    "flatAmtMode": {"field": "betMode", "in": ["flat"]},
    "flatAmt":     {"field": "betMode", "in": ["flat"]},
    "baseAmount":  {"field": "betMode", "in": ["multi"]},
    "riseOnMiss":  {"field": "betMode", "in": ["multi"]},
    "riseOnHit":   {"field": "betMode", "in": ["multi"]},
    "m333Groups":  {"field": "betMode", "in": ["m333"]},
}
# 【mk262】自定义算法选择：只从「算法大厅收藏」里挑
#   字段值形如 ["jw_pi", "jw_pi2"]，对应 algo_fav 里的 key
def _fav_algo_field():
    """返回 customAlgos 字段定义（options 由 api.py 按用户收藏动态填充）。"""
    return {
        "key": "customAlgos",
        "label": "选择算法（仅显示已收藏）",
        "type": "favAlgos",
        "options": [],          # 运行时由 api.py 填
        "hint": "只列出你在「算法大厅」收藏过的算法。先去大厅点 ☆ 收藏，这里才会出现。",
    }


def module_extra_fields(key):
    """返回该模块的非任务级个性字段列表（前端在任务列表上方渲染）。"""
    keys = list(_MODULE_EXTRA.get(key, []))
    # 【mk80】选取模式(pickMode)仅在「算法大厅」保留，其他玩法一律不显示
    if "pickMode" not in keys and key == "algorithm":
        keys = ["pickMode"] + keys
    out = []
    # 模块专属枚举覆盖全局（如 chase 的 followMode=E_FOLLOW_PAY 不应被全局 E_FOLLOW_MODE 覆盖）【mk53】
    play_enum = PLAY_ENUMS.get(key, {})
    for k in keys:
        item = {"key": k, "label": _MODULE_EXTRA_LABELS.get(k, k)}
        if k == "pickMode":
            item["type"] = "radio"
            item["options"] = E_PICK_MODE
        elif k == "betTypes":
            # 【mk81】投注类型多选：label 用竞品文案，value 对应算法广场 cat
            item["type"] = "multi"
            item["options"] = [{"v": c["v"], "label": c["label"]} for c in E_ALGO_HALL_CATS]
            item["cats"] = E_ALGO_HALL_CATS
        elif k in BOOL_FIELDS:
            item["type"] = "bool"
        elif k == "chaseUp":
            item["type"] = "select"
            item["options"] = E_CHASE_UP
        elif k in play_enum:  # 模块专属枚举优先【mk53】
            item["type"] = "select"
            item["options"] = play_enum[k]
        elif k in ENUM_FIELDS and globals().get(ENUM_FIELDS[k]):
            item["type"] = "select"
            item["options"] = globals()[ENUM_FIELDS[k]]
        elif k == "algoType":
            item["type"] = "select"
            item["options"] = E_ALGO_TYPE
        elif k in LIST_FIELDS:
            item["type"] = "list"
        elif k == "betString":
            item["type"] = "betString"
            item["rules"] = BET_CONTENT_RULES
            # 【mk32】5 tab 选择器分组 + 上限 50 条（供前端投注内容选择器渲染）
            item["tabs"] = [
                {"key": _tb["key"], "label": _tb["label"],
                 "words": [w for _g in _tb["groups"] for w in BET_CONTENT_WORDS.get(_g, [])]}
                for _tb in BET_CONTENT_TABS
            ]
            if item["tabs"]:
                item["tabs"][3]["words"] = list(BET_CONTENT_KILL) + \
                    list(BET_CONTENT_WORDS.get("combo", []))
            item["maxPick"] = 50
        elif k in NUM_FIELDS:
            item["type"] = "num"
            rng = PLAY_RANGES.get(key, {}).get(k)
            if rng:
                item["min"], item["max"] = rng[0], rng[1]
            else:
                item["min"], item["max"] = 0, 1000000
        else:
            item["type"] = "text"
        # 【mk53】跟投模块的输入提示
        if key == "chase":
            _hint = {
                "monitorGroup": "群链接 / @用户名 / 数字群ID",
                "monitorUser": "@用户名 或 数字用户ID",
                "ratio": "100 = 1:1 全额跟投",
            }.get(k)
            if _hint:
                item["hint"] = _hint
        # 【mk76】跟投倍率仅在「倍率跟投」下显示，1:1 跟投隐藏
        if key == "chase" and k == "ratio":
            item["showIf"] = {"field": "followMode", "equals": "multiple"}
        # 【mk90】常规投注：按「投注模式」联动显隐（对齐 ft28）
        if key == "regular" and k in _R90_DEP:
            item["showIf"] = _R90_DEP[k]
        out.append(item)
    # 【mk262】算法大厅：追加「选择算法（仅收藏）」字段
    if key == "algorithm":
        out.append(_fav_algo_field())
    return out

# ==================== mk17：差异化字段控件分组（供 module_extra_fields 使用）====================
ENUM_FIELDS = {
    "triggerMode": "E_TRIGGER_MODE",
    "playKind": "E_PLAY_KIND",
    "followMode": "E_FOLLOW_MODE",
    "chaseMode": "E_CHASE_MODE",
    "algoType": "E_ALGO_TYPE",
    "ballSlot": "E_BALL_SLOT",
    "hotCold": "E_HOT_COLD",
    "numberMode": "E_NUMBER_MODE",
    "categoryMode": "E_CATEGORY_MODE",
    "smartType": "E_SMART_TYPE",
    "pickStrategy": "E_PICK_STRATEGY",
    "pickMode2": "E_PICK_MODE",
    "scope": "E_BALL_SLOT",
    "ambushMode": "E_AMBUSH_MODE",
    "shape": "E_DRAGON_SHAPE",
    "playGroup": "E_DRAGON_GROUP",
    "stopMode": "E_STOP_MODE",
    "triggerType": "E_TRIGGER_TYPE",
    "execMode": "E_EXEC_MODE",
    "killMode": "E_KILL_MODE",
    "positionMode": "E_POSITION_MODE",
    "sortMode": "E_SORT_MODE",
    "meanMode": "E_MEAN_MODE",
}
NUM_FIELDS = {
    "baseAmount",
    "contentCount", "maxTotal", "triggerPeriod", "dragonProtectPeriods", "reverseLoseStreak",
    "reverseFixStreak", "missStreak", "winStreak", "hotColdTopN", "hotColdSwitchStreak",
    "lockSlotPeriods", "resamplePeriods", "recentCount", "randomCount", "meanValue",
    "ambushPeriods", "observeCount", "minContent", "shapeThreshold", "minLen",
    "triggerThreshold", "maxPeriods", "missMin", "hitStreakMin", "missStreakMin",
    "execPeriods", "loopBetPeriods", "maxChasePeriods", "winChase", "watchCount",
    "betCount", "ruleCount", "openedMeanMin", "maxValue", "maxWinStreak",
    "maxLoseStreak", "meanTarget", "currentMean", "triggerAfter", "range",
    "assocStatPeriods", "statWindow", "associateNumbers",
    "triggerLose", "ruleWait", "assocMinContent",
}
BOOL_FIELDS = {
    "riseOnMiss", "riseOnHit",
    "multiWaitAll", "longDragonProtect", "reverseLose", "reverseFixEnabled",
    "loopStopOnWin", "randomBall", "lockSlot", "resampleOnMiss",
    "randomIncludeCategory", "meanEnabled", "meanLockEnabled", "percentBetEnabled",
    "winChaseEnabled", "ambushEnabled", "ambushChaseWin", "lossWaitEnabled",
    "onlyLongest", "mergeSame", "loopChase", "stopOnWin", "mergeOneGroup",
    "continuousTrigger", "winResetEnabled", "avoidKill", "reverseEnabled",
    "reverseFixedEnabled", "reverseRandomEnabled", "randomReverse", "syncHall",
}
LIST_FIELDS = {
    "m333Groups",
    "followTypes", "betTypes", "groups", "enabledShapes", "catchTypes",
    "betContents", "chaseContents", "observeContents",
    "pickNumbers", "categoryScope", "ruleList", "rulePairs", "dimensionFilter",
    "lastResultNeed",
}


# 【mk32】延迟构造 PLAY_FIELDS：必须在 _MODULE_EXTRA / ENUM_FIELDS 等全部定义之后调用
_build_play_fields()