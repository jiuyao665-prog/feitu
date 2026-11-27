# -*- coding: utf-8 -*-
"""
martingale_calc.py —— 倍投计划计算器

规则（用户口径）：
  上一局输了 → 下一局命中时的净赢，必须 > 前面所有注的累计亏损，且在此基础上再多下 10%。
即：
  本档注额 S_k 满足   S_k * netRate > BONUS * C_{k-1}
  netRate = 赔率/覆盖码数 - 1        （7 码 / 9.98 → 0.4257）
  BONUS   = 1.1（多下 10%）
  => S_k = BONUS * C_{k-1} / netRate  （取整向上）

等价于恒定倍数 m = 1 + BONUS/netRate（每档都乘同一个数）。
"""

P_DIGIT = 9.98   # 定位数字玩法赔率（1 赔 9.98）


def plan(cover=7, base_bet=2000, levels=8, odds=P_DIGIT, bonus=1.1, mode="digit"):
    """
    cover     : 覆盖码数 n（多注玩法）
    base_bet  : 第一档「每注」金额
    levels    : 计划到第几档
    odds      : 单注赔率
    bonus     : 命中时净赢相对累计亏损的额外比例（1.1 = 多下 10%）
    mode      : digit=定位数字（n 注）| bs=大小单双（单注，n=1）
    """
    n = max(1, int(cover))
    # 单注净赢率
    net = odds / n - 1.0
    if net <= 0:
        return {"ok": False, "error": "该覆盖码数下赔率无法盈利（赔率/码数 ≤ 1）"}

    coef = bonus / net          # 本档注额 = coef × 累计亏损
    mult = 1.0 + coef           # 恒定倍数

    rows = []
    per = float(base_bet)
    cum = 0.0
    diff_val = odds - n            # 9.98 - n
    for k in range(1, levels + 1):
        total = per * n
        win = total * net                  # 命中净赢
        need = bonus * cum                 # 需覆盖（含 10%）
        cumBefore_val = cum                # 未递增前的累计亏损（安全系数口径）
        rows.append({
            "lv": k,
            "perBet": round(per, 2),
            "total": round(total, 2),
            "cumBefore": round(cum, 2),
            "winIfHit": round(win, 2),
            "needCover": round(need, 2),
            "requiredPerBet": (round(cumBefore_val / diff_val, 2) if diff_val else 0),   # 回本所需「每注」(不含加码)
            "c": (round(per / ((cumBefore_val) / diff_val), 3) if cumBefore_val > 0 and diff_val else None),  # 安全系数
            "surplus": round(win - need, 2),
            "recover": round(total - cum, 2),      # 命中后净赚（相对本金）
#             "ratioToPrev": None,
        })
        cum += total
        # 下一档：需要的「总投」= bonus×累计亏损/净赢率，换算成每注要再除以码数
        per = bonus * cum / (net * n)

    # 补：相对上档倍数
    for i, r in enumerate(rows):
        r["ratioToPrev"] = None if i == 0 else round(r["total"] / rows[i - 1]["total"], 4)

    return {
        "ok": True,
        "input": {"cover": n, "baseBet": base_bet, "levels": levels,
                  "odds": odds, "bonus": bonus, "mode": mode},
        "netRate": round(net, 6),
        "coef": round(coef, 6),
        "multiplier": round(mult, 6),
        "rows": rows,
        "effectiveLevels": max([r["lv"] for r in rows if (r["c"] is None or r["c"] > 1)] or [0]),
        "totalCapital": round(cum, 2),
        "summary": "每档注额 = %.4f × 前面累计亏损（= 恒定倍数 ×%.4f）" % (coef, mult),
        "warn": "倍投不改变期望；档位越深所需本金指数级增长，请先确认可承受的 8 连输本金。",
    }


if __name__ == "__main__":
    import json
    print(json.dumps(plan(), ensure_ascii=False, indent=2))