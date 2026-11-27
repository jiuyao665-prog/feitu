# -*- coding: utf-8 -*-
"""
strategy_catalog.py —— 核心策略目录（v2，依据最新分析修正）

关键修正（相对上一版）：
1. sullmu 用的是「动态回本公式 + 取整」，不是固定倍数
     本档注额 = (累计亏损 ÷ (赔率 − 押码数)) × 安全系数 c ，再取整
     其中 赔率 − 押码数 = 9.98 − 7 = 2.98
2. 引入安全系数 c：c = 本档注额 ÷ 回本所需注额，c > 1 才能回本
     sullmu 第 6/7 档 c = 0.869 / 0.343 → 已破线（资金不足，硬接但接不回）
     有效边界只到第 5 档
3. 真实倍率分布：中位 3.500，均值 4.474，含 ×12.9 跳档
"""
ODDS_DIGIT = 9.98
import copy


def _ladder_detail(ladder, cover, odds=ODDS_DIGIT):
    """按「动态回本公式」还原每一档：累计亏损 / 回本所需 / 安全系数 c"""
    diff = odds - cover            # 9.98 - 7 = 2.98
    rows = []
    cum = 0.0
    for i, per in enumerate(ladder):
        total = per * cover
        required = (cum / diff) if diff > 0 else 0.0     # 回本所需「每码」注额
        c = (per / required) if required > 0 else None
        rows.append({
            "lv": i + 1,
            "perBet": int(per),
            "total": int(round(total)),
            "cumBefore": int(round(cum)),
            "requiredPerBet": int(round(required)),
            "c": (round(c, 3) if c is not None else None),
            "ok": (True if c is None else c > 1),
        })
        cum += total
    return rows


# ---- sullmu 真实阶梯（7 档，实测值）----
_SULL_LADDER = [2000, 7000, 25800, 95000, 360000, 1000000, 1200000]
_SULL_DETAIL = _ladder_detail(_SULL_LADDER, 7)
_SULL_EFFECTIVE = max((r["lv"] for r in _SULL_DETAIL if r["ok"]), default=0)

STRATEGIES = [
    {
        "id": "martingale_7code",
        "name": "七码覆盖马丁（动态回本）",
        "author": "@sullmu",
        "type": "martingale",
        "risk": "medium",
        "riskText": "7 码覆盖 · 动态回本公式 · 有效仅到第 5 档",
        "summary": "三个位置各独立跑状态机，各押 7 码（命中率 70%）。打偏后按「动态回本公式」重算注额，非固定倍数。",
        "positions": [
            {"pos": "A 位", "codes": [2, 3, 4, 5, 6, 7, 8], "exclude": [0, 1, 9]},
            {"pos": "B 位", "codes": [1, 2, 3, 4, 5, 6, 7], "exclude": [0, 8, 9]},
            {"pos": "C 位", "codes": [1, 2, 3, 4, 5, 7, 8], "exclude": [0, 6, 9]},
        ],
        "params": {
            "coverPerPosition": 7,
            "hitRate": 0.70,
            "baseBet": 2000,
            "diff": 2.98,
            "formula": "本档注额 = (累计亏损 ÷ 2.98) × 安全系数c → 取整",
            "resetRule": "命中回基础档",
            "raiseRule": "打偏按动态公式重算",
            "levelCount": 7,
            "effectiveLevels": _SULL_EFFECTIVE,
            "medianMult": 3.500,
            "meanMult": 4.474,
        },
        "ladder": _SULL_LADDER,
        "ladderDetail": _SULL_DETAIL,
        "multDist": [
            {"mult": "×3.500", "count": 255, "pct": "68.2%", "note": "主倍率"},
            {"mult": "×3.686", "count": 63, "pct": "16.8%", "note": "7千→25800 段"},
            {"mult": "×3.682", "count": 16, "pct": "4.3%", "note": "主倍率"},
            {"mult": "×12.900", "count": 12, "pct": "3.2%", "note": "跳档（连输两次合并）"},
            {"mult": "×1.500", "count": 5, "pct": "1.3%", "note": "试探性加码"},
            {"mult": "×3.789", "count": 4, "pct": "1.1%", "note": "—"},
            {"mult": "其它", "count": 19, "pct": "5.1%", "note": "1.163 ~ 62.016"},
        ],
        "evidence": {
            "window": "8 天",
            "roi": "+14.67%",
            "net": "+2352 万 KK ≈ 1680 元",
            "caution": "蒙特卡洛落在第 91.19 百分位（z=+1.14），统计不显著；该账户真实收入来自承兑返点。",
            "extra": "三位置独立：284/471 期（60%）注额不同，如 {A:2000, B:7000, C:95000}。",
        },
    },
    # ===== 最优组合【mk107】：精确枚举求出的正期望配比 =====
    {
        "id": "ev_optimal",
        "name": "高概率混合（顺子+中）",
        "author": "@419ft",
        "type": "ev",
        "risk": "low",
        "riskText": "盈利概率 58.6% · 整体 EV +1.76% · 唯一正期望来源=顺子",
        "summary": "以「顺子」（全场唯一正期望玩法）为主仓，配「中」（命中率 56%）抬升命中率。顺子 25% + 中 75%：整体盈利概率 58.6%、组合 EV +1.76%。",
        "positions": [],
        "params": {
            "coverPerPosition": 6,
            "hitRate": 0.3173,
            "baseBet": 20000,
            "formula": "配比 = argmax EV / 波动率（6 万次随机 + 爬山搜索）",
            "resetRule": "无倍投（可选开启）",
            "raiseRule": "固定比例下注（1/4 Kelly）",
            "levelCount": 4,
            "effectiveLevels": 4,
            "medianMult": 0.0,
            "meanMult": 0.0,
            "evTotal": 1.7600,
            "evCombo": 8.0,
            "evBase": -0.32,
            "riskPct": 0.76,
            "backtestPeriods": 1538,
            "backtestNet": 80.55,
            "backtestDD": 16.69,
            "plan": "m28",
            "planLabel": "满赔 2.0（顺子赔 18）",
            "mode": "optimal",
            "modeName": "高概率混合（推荐）",
            "rebate": 0.0,
            "rebateNote": "所有盘口均无返水。顺子/中/边等特殊盘不受返本规则影响"
                       "（返本仅作用于大小单双与四组合）。",
            "mixRule": "顺子占比区间 5.56% ~ 43.82%：顺子中时盈利、中中时也盈利，双赢区间。",
        },
        "ladder": [],
        "ladderDetail": [],
        "multDist": [],
        "evMix": [
            {"content": "顺子", "weight": "25.00%", "odds": 18.0, "hitRate": "6.00%", "ev": "+8.0000%"},
            {"content": "中", "weight": "75.00%", "odds": 1.78, "hitRate": "56.00%", "ev": "-0.3200%"},
        ],
        "winRate": {"overall": "58.64%", "formula": "顺子中(6%) 或 中中(52.64%)"},
        "mixRange": "顺子占比 5.56% ~ 43.82%",
        "bestPlay": {
            "content": "顺子", "plan": "正常 2.0 / 满赔 2.0", "odds": 18.0,
            "hitRate": "6.00%", "ev": "+8.0000%",
            "note": "全场唯一正期望玩法（顺子含环绕口径）。命中率仅 6%，波动极大。",
        },
        "planTable": [
            {"plan": "满赔 2.0 / 正常 2.0", "evBase": "-0.275%", "evCombo": "—", "note": "★ 顺子赔 18 → +8.00%（本策略采用）"},
            {"plan": "网盘 1.998", "evBase": "-0.100%", "evCombo": "—", "note": "顺子赔 17 → +2.00%（次选）"},
            {"plan": "满赔 2.8", "evBase": "-0.320%", "evCombo": "—", "note": "顺子赔 16.6 → -0.40%（不建议）"},
        ],
        "evidence": {
            "window": "1538 期",
            "roi": "+80.55%",
            "net": "200 万 → 361 万（每期 1%）",
            "caution": "本策略唯一正期望来源是「顺子」（赔 18 > 公平值 16.67）。若庄家把顺子赔率降到 16.6 以下，"
                       "该策略立即失效（满赔 2.8 的顺子赔 16.6 已是负 EV）。",
            "extra": "全玩法 × 全盘口扫描结论：唯一正期望项是「顺子」玩法本身（公平赔率 16.67，2.0 系赔 18 → +8.00%；网盘赔 17 → +2.00%）。1591 期实测顺子 5.59%%（z=-0.68，与理论 6%% 无显著差异）。混入「中」（命中率 56%%、EV -0.32%%）后：整体盈利概率 58.64%%，组合 EV +1.76%%。",
            "rebate": "所有盘口均无返水（含网盘 1.998）。收益仅剩赔率本身，不再有任何外部来源。",
            "critical": "m28 押大盈亏平衡点 = 覆盖 228.3 组。顺子不环绕→224 组→+0.784%；"
                        "顺子含环绕 890/190→230 组→−0.320%。差 4 组，结论翻转，需按实际规则确认。",
        },
    },
    # ======================================================================
    # 【mk454】伺机而动·全算法整合
    #   与「投注引擎」页那个伺机而动卡片不同：这里是整合版，
    #   一次启用即监控 4 个位置 × 各自全部算法（约 52 条独立线），
    #   连输 4 次触发、最多连下 2 注（第 2 注 ×2）、赢一次就停。
    #   用户只需填「杀组金额」和「abc 金额」。
    # ======================================================================
    {
        "id": "hunter_all",
        "name": "伺机而动（全算法整合）",
        "author": "@419ft",
        "type": "hunter",
        "risk": "medium",
        "riskText": "52 条独立线 · 连挂 4 次触发 · 最多 2 注（第 2 注 ×2）",
        "summary": "一次性监控算法大厅全部「杀一组」与「A/B/C 球杀 3 码」算法（约 52 条），"
                   "每条独立统计连挂：连输 4 次开始下注，赢一次立即停；"
                   "输了就下第 2 注（金额 ×2），第 2 注仍输也停，然后继续监听。",
        "positions": [],
        "params": {
            "coverPerPosition": 0,
            "hitRate": 0.0,
            "baseBet": 100,
            "formula": "连挂 N 次触发 → 第 1 注 = 基础额 → 输 → 第 2 注 = 基础额 × 2 → 输则停",
            "resetRule": "赢 1 次 或 连下 2 注 → 停止下注，回到监听",
            "raiseRule": "连输 4 次后开始，第 2 注翻倍",
            "levelCount": 2,
            "effectiveLevels": 2,
            "medianMult": 0.0,
            "meanMult": 2.0,
            "evTotal": 0.0,
            "evCombo": 0.0,
            "evBase": 0.0,
            "riskPct": 0.0,
            "backtestPeriods": 0,
            "backtestNet": 0.0,
            "backtestDD": 0.0,
            "plan": "",
            "planLabel": "杀一组 / A·B·C 球杀 3 码",
            "mode": "hunter",
            "modeName": "伺机而动（全算法整合）",
            "rebate": 0.0,
            "rebateNote": "结算走主站统一返本规则（refund_rules），与其它模块同口径。",
            "mixRule": "4 个位置 × 各自全部算法 = 约 52 条独立监控线，互不干扰；"
                       "多条线同时到 4 挂会同时下单。",
        },
        "ladder": [1, 2],
        "ladderDetail": [
            {"lv": 1, "mult": 1, "note": "连挂 4 次后的第 1 注，金额 = 基础额"},
            {"lv": 2, "mult": 2, "note": "第 1 注输了才下，金额 = 基础额 × 2；再输即停"},
        ],
        "multDist": [],
        "evMix": [],
        "winRate": {"overall": "—", "formula": "按算法实时命中率，无固定值"},
        "mixRange": "",
        "bestPlay": {},
    },
]



def _algo_codes_for(pos_key, cover):
    """取该位置当前的算法大厅覆盖码（杀号补集）。

    pos_key: "A" / "B" / "C"
    返回 (codes, info)：codes 为覆盖码列表；info 记录来源（算法名/杀号/期号）。
    取不到时 codes 为 None，调用方回退静态值。
    """
    try:
        import engine_core_mart as em
        import random_kill as rk
        codes = em.algo_kill3_codes(pos_key, cover)
        # 反查是哪张卡/哪个算法给出的（只为展示，失败不影响 codes）
        info = {"source": "算法大厅", "position": "%s球杀3码" % pos_key}
        try:
            best, best_name = None, ""
            for akey, _fn, name in rk.ALGORITHMS:
                row = rk.build_one(akey, "%s_kill_3" % pos_key.lower())
                if row and (best is None or
                            float(row.get("awardRate") or 0) > float(best.get("awardRate") or 0)):
                    best, best_name = row, name
            if best:
                info["algo"] = best.get("algo")
                info["algoName"] = best_name or best.get("algoName") or best.get("algo")
                info["killed"] = str(best.get("prediction") or "")
                info["awardRate"] = best.get("awardRate")
                info["issue"] = best.get("issue")
        except Exception:
            pass
        return list(codes or []), info
    except Exception as _e:
        print("[catalog] algo codes fallback:", repr(_e), flush=True)
        return None, None


def _live_positions():
    """把 STRATEGIES 里的静态 positions 换成算法大厅实时值。"""
    _cs = STRATEGIES[0].get("positions") or []
    cover = int(((STRATEGIES[0].get("params") or {}).get("coverPerPosition")) or 7)
    out = []
    for p in _cs:
        label = str(p.get("pos") or "")
        key = label.replace(" ", "")[:1].upper() or "A"      # "A 位" -> "A"
        codes, info = _algo_codes_for(key, cover)
        item = dict(p)
        if codes and len(codes) >= cover:
            item["codes"] = codes[:cover]
            item["exclude"] = sorted(set(range(10)) - set(item["codes"]))
            item["live"] = info or {"source": "算法大厅"}
        else:
            item["live"] = None      # 取不到 -> 前端显示静态兜底值
        out.append(item)
    return out


def _patch_hunter_text(strategies):
    """把 hunter_all 的文案改成用户当前设定的连输次数。

    策略大厅是**按用户隔离**的（hunter_config.json 每用户一份），
    所以不同用户看到的风险文案会不一样，这是预期行为。

    ⚠ 必须 deepcopy 后再改：catalog() 用的是浅拷贝 `dict(x)`，
      直接改 params/ladderDetail 会**污染全局 STRATEGIES**，
      导致一个用户的设置影响所有人（且进程重启前不会恢复）。
    """
    try:
        import hunter_store as HS
        need = int(HS.load().get("triggerLose") or 4)
    except Exception:
        need = 4
    for idx, s in enumerate(strategies):
        if s.get("id") != "hunter_all":
            continue
        s = copy.deepcopy(s)
        strategies[idx] = s
        s["riskText"] = ("52 条独立线 · 连挂 %d 次触发 · 最多 2 注（第 2 注 ×2）" % need)
        s["summary"] = ("一次性监控算法大厅全部「杀一组」与「A/B/C 球杀 3 码」算法（约 52 条），"
                        "每条独立统计连挂：连输 %d 次开始下注，赢一次立即停；"
                        "输了就下第 2 注（金额 ×2），第 2 注仍输也停，然后继续监听。" % need)
        p = s.get("params") or {}
        p["formula"] = ("连挂 N 次触发（当前 N=%d）→ 第 1 注 = 基础额 → 输 → "
                        "第 2 注 = 基础额 × 2 → 输则停" % need)
        p["raiseRule"] = "连输 %d 次后开始，第 2 注翻倍（N 可在引擎页自定义）" % need
        p["mixRule"] = ("4 个位置 × 各自全部算法 = 约 52 条独立监控线，互不干扰；"
                        "多条线同时到 %d 挂会同时下单。" % need)
        s["params"] = p
        lad = copy.deepcopy(s.get("ladderDetail") or [])
        if len(lad) >= 1:
            lad[0]["note"] = "连挂 %d 次后的第 1 注，金额 = 基础额" % need
        s["ladderDetail"] = lad
        return s
    return None


def catalog():
    # 【mk457】必须 deepcopy：下面会按用户改 hunter_all 的文案，
    #   浅拷贝 `dict(x)` 会直接改到全局 STRATEGIES 上 → 一个用户的设置污染所有人。
    _strategies = copy.deepcopy(STRATEGIES)
    try:
        _strategies[0]["positions"] = _live_positions()
        _strategies[0]["positionsLive"] = True
    except Exception as _e:
        print("[catalog] live positions failed:", repr(_e), flush=True)
    # 【mk457】伺机而动的「连输 N 次」改为用户自定义，文案不能写死 4
    try:
        _patch_hunter_text(_strategies)
    except Exception as _e2:
        print("[catalog] hunter text failed:", repr(_e2), flush=True)
    return {
        "strategies": _strategies,
        "math": {
            "breakevenFormula": "m > n / (9.98 - n)",
            "dynamicFormula": "本档注额 = (累计亏损 ÷ (9.98 - n)) × 安全系数c",
            "safetyFormula": "c = 本档注额 ÷ 回本所需注额　（c > 1 才能回本）",
            "note": "倍投不改变期望，只改变盈亏分布；超过有效档位的「加码」已丧失回本能力（c<1）。",
            "breakevenTable": [
                {"cover": 7, "hitRate": "70%", "breakeven": 3.35},
                {"cover": 8, "hitRate": "80%", "breakeven": 5.04},
                {"cover": 9, "hitRate": "90%", "breakeven": 10.18},
            ],
        },
    }