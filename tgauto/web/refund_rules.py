# -*- coding: utf-8 -*-
"""refund_rules.py —— 统一「返本金」判定（mk336）

背景
----
用户指出的核心问题：原来结算只按名义赔率算，完全没有返本规则，所以盈亏永远是错的。
而且各盘口的返本条件完全不同：

    网盘 1.998    → 任何情况都不返本（正常赔付）
    正常/满赔 2.0 → 只有和值 13 / 14 返本
    正常/满赔 2.8 → 13/14 + 对子 + 顺子 + 豹子 都返本
    正常 3.2      → 13/14 + 任一球开 0 或 9 都返本

判定口径
--------
返本 = 中奖了，但只退本金（净收益 0），不按赔率赔付。
    未中奖          → -注额
    中奖 + 未返本    → +注额 × (赔率 - 1)
    中奖 + 触发返本  → 0（退回本金）

返本只作用于「大小单双 / 四组合」这类基础盘；顺子/对子/中/边等特殊盘不适用。
"""
import os
import json

_HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None


# 各盘口的返本条件（key 与 odds_model.PRESETS 对应）
#   s1314 = 和值 13/14 ｜ pair = 对子 ｜ stra = 顺子 ｜ bao = 豹子 ｜ b09 = 任一球 0/9
REFUND_RULES = {
    "wangpan": [],                                    # 网盘：不返本
    "wp197":   [],
    "n20":     ["s1314"],                             # 2.0 系：只有 13/14
    "m20":     ["s1314"],
    "n28":     ["s1314", "pair", "stra", "bao"],       # 2.8 系
    "m28":     ["s1314", "pair", "stra", "bao"],
    "n32":     ["s1314", "b09"],                      # 3.2
}

# 只有这些内容会触发返本（基础盘）
REFUND_CONTENTS = {"大", "小", "单", "双", "大单", "大双", "小单", "小双"}

DEFAULT_PRESET = "wangpan"


def _odds_file():
    if _uc is not None:
        try:
            return _uc.path_of("odds_config.json")
        except Exception:
            pass
    return os.path.join(_HERE, "odds_config.json")


def current_preset():
    """当前生效盘口 key"""
    try:
        with open(_odds_file(), encoding="utf-8") as f:
            raw = json.load(f) or {}
        k = str(raw.get("preset") or "").strip()
        if k in REFUND_RULES:
            return k
    except Exception:
        pass
    return DEFAULT_PRESET


def rule_of(preset=None):
    return list(REFUND_RULES.get(preset or current_preset(), []))


def rule_text(preset=None):
    k = preset or current_preset()
    rb = REFUND_RULES.get(k, [])
    if not rb:
        return "不返本（中奖按赔率正常赔付）"
    names = {"s1314": "13/14", "pair": "对子", "stra": "顺子",
             "bao": "豹子", "b09": "任一球 0/9"}
    return "遇 " + "、".join(names[x] for x in rb if x in names) + " 返本金"


def _digits(draw):
    try:
        return int(draw.get("num1")), int(draw.get("num2")), int(draw.get("num3"))
    except Exception:
        return None


def draw_flags(draw):
    """一期开奖的特征标记"""
    dg = _digits(draw)
    if dg is None:
        return None
    a, b, c = dg
    s = a + b + c
    vs = sorted((a, b, c))
    uniq = len({a, b, c})
    _set = set(vs)
    is_stra = (_set == {0, 8, 9}) or (_set == {0, 1, 9}) or \
              (vs[1] - vs[0] == 1 and vs[2] - vs[1] == 1)
    return {
        "sum": s,
        "s1314": s in (13, 14),
        "pair": uniq == 2,
        "bao": uniq == 1,
        "stra": is_stra,
        "b09": (0 in (a, b, c)) or (9 in (a, b, c)),
    }


def is_refund(draw, content, preset=None):
    """这一注是否「返本」。返回 (bool, reason)"""
    c = str(content or "").strip()
    if c not in REFUND_CONTENTS:
        return False, ""
    rb = rule_of(preset)
    if not rb:
        return False, ""
    fl = draw_flags(draw)
    if not fl:
        return False, ""
    names = {"s1314": "和值%d" % fl["sum"], "pair": "对子",
             "stra": "顺子", "bao": "豹子", "b09": "球含0/9"}
    for k in rb:
        if fl.get(k):
            return True, names.get(k, k)
    return False, ""


def item_hit(draw, content):
    """该内容这一期是否命中（不考虑返本）"""
    c = str(content or "").strip()
    fl = draw_flags(draw)
    if not fl:
        return False
    s = fl["sum"]
    dg = _digits(draw)
    a, b, cc = dg

    if c in ("大", "小"):
        return (s >= 14) if c == "大" else (s < 14)
    if c in ("单", "双"):
        return (s % 2 == 1) if c == "单" else (s % 2 == 0)
    if c in ("大单", "大双", "小单", "小双"):
        big = s >= 14
        odd = (s % 2 == 1)
        want = {"大单": (True, True), "大双": (True, False),
                "小单": (False, True), "小双": (False, False)}[c]
        return (big, odd) == want
    if c in ("龙", "虎"):
        if a > cc:
            return c == "龙"
        if a < cc:
            return c == "虎"
        return False
    if c in ("中", "边"):
        mid = 10 <= s <= 17
        return mid if c == "中" else (not mid)
    if c == "顺子":
        return fl["stra"]
    if c == "对子":
        return fl["pair"]
    try:
        return s == int(c)
    except Exception:
        return False


def settle_item(draw, content, amount, odds, preset=None):
    """结算单注。返回 (profit, state, reason)

    state: 'lose' | 'win' | 'refund'
    """
    try:
        amt = float(amount or 0)
        od = float(odds or 0)
    except Exception:
        return 0.0, "lose", ""
    if not item_hit(draw, content):
        return round(-amt, 2), "lose", ""
    rf, why = is_refund(draw, content, preset)
    if rf:
        return 0.0, "refund", why
    if od <= 0:
        return round(-amt, 2), "lose", "赔率未定义"
    return round(amt * (od - 1.0), 2), "win", ""