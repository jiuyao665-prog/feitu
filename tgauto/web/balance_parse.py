# -*- coding: utf-8 -*-
"""
余额回复解析器 —— KkPay 加拿大pc28 群「余额」机器人回复专用。

机器人回复原文样例：
    昵称: 灭!
    ID: 1000000001

    USDT : 0.000
    CNY : 0.056
    KKCOIN : 0.213
    TRX : 0.000
    积分(POINTS): 3 (🤖 今日:53; 总:53)

    KkPay 官方频道：@kkpayChannel

解析策略：
- 逐行匹配 `币种 : 金额`，币种允许中英文、括号注释（如 积分(POINTS)）。
- 金额取该行第一个数字（支持千分位逗号、小数点）。
- 额外提取 昵称 / ID，便于确认查的是不是本人账号。
- 同时给出 `main`（优先币种的金额）供下注判断余额够不够用。

主币种优先级：KKCOIN > USDT > CNY > TRX（可被调用方覆盖）。
"""

import re

# 币种别名归一化（原文写法 -> 标准 key）
_ALIAS = {
    "USDT": "USDT",
    "CNY": "CNY",
    "RMB": "CNY",
    "人民币": "CNY",
    "KKCOIN": "KKCOIN",
    "KK": "KKCOIN",
    "TRX": "TRX",
    "TRON": "TRX",
    "POINTS": "POINTS",
    "积分": "POINTS",
}

# 只认这 4 种货币，其余（POINTS/积分等）一律忽略
COIN_WHITELIST = ("USDT", "CNY", "KKCOIN", "TRX")

# 主币种判定优先级（从上到下第一个有值且 > 0 的胜出）
MAIN_PRIORITY = ("KKCOIN", "USDT", "CNY", "TRX")

# 一行形如：  💰 USDT : 0.000
#             🧩 积分(POINTS): 3 (今日:53; 总:53)
# 注意：机器人每行前面带 emoji 前缀（💰 👤 🔑 🧩 等），需先吞掉
_LINE_RE = re.compile(
    r"^[^A-Za-z\u4e00-\u9fa5]*"                        # 前缀：emoji/符号/空格
    r"(?P<name>[A-Za-z\u4e00-\u9fa5]{2,12})"          # 币种名（英文或中文，2~12 字）
    r"(?:\s*[（(][^）)]*[）)])?"                      # 可选括号注释 (POINTS)
    r"\s*[:：]\s*"                                    # 冒号（中英文）
    r"(?P<amount>-?[\d,]+(?:\.\d+)?)"                 # 金额（支持千分位）
)

_NICK_RE = re.compile(r"昵称\s*[:：]\s*(.+)")
_ID_RE = re.compile(r"\bID\s*[:：]\s*(\d+)", re.IGNORECASE)

# 这些行首词不是币种，忽略（ID/昵称/今日/总 等）
_SKIP_NAMES = {"ID", "昵称", "今日", "总", "总计", "合计", "NAME"}

# 【mk169】下注后机器人自动回的余额回执照：
#     💰余额：5023864.70 KKCOIN
#   —— 与上面「币种 : 金额」格式**相反**：冒号前是「余额」（不是币种名、不在
#      白名单），币种名在金额**之后**。_LINE_RE 逐行扫必然跳过该行，所以单独给
#      一条专用正则，不动 _LINE_RE（避免影响原 4 币种解析与既有用例）。
_BET_RE = re.compile(
    r"余额\s*[:：]\s*"
    r"(?P<amount>-?[\d,]+(?:\.\d+)?)"
    r"(?:\s*(?P<coin>[A-Za-z]{2,12}))?"
)


def _to_float(s):
    try:
        return float(str(s).replace(",", ""))
    except Exception:
        return None


def parse_balance(text, main_priority=None, main_coin=None):
    """解析余额回复文本。

    参数：
        text: 机器人回复原文
        main_priority: 主币种优先级（覆盖默认）
        main_coin: 用户指定的主币种（优先于 main_priority，如 "USDT"）

    返回：
        {
          "ok": True/False,
          "error": "..." (失败时),
          "raw": 原文,
          "nick": "灭!" | "",
          "tg_id": "1000000001" | "",
          "balances": {"USDT": 0.0, "CNY": 0.056, "KKCOIN": 0.213, ...},  # 仅白名单 4 币种
          "main": "KKCOIN",          # 主币种名
          "main_amount": 0.213,      # 主币种金额
          "found": True/False        # 是否至少解析出一个币种
        }
    """
    out = {
        "ok": False, "error": "", "raw": text or "",
        "nick": "", "tg_id": "", "balances": {},
        "main": "", "main_amount": None, "found": False,
    }
    if not text:
        out["error"] = "回复为空"
        return out

    # 昵称 / ID
    m = _NICK_RE.search(text)
    if m:
        out["nick"] = m.group(1).strip()
    m = _ID_RE.search(text)
    if m:
        out["tg_id"] = m.group(1)

    # 【mk463 修复】下注回执「💰余额：<金额> <币种>」必须**优先**解析。
    #
    # 原来这里是「只在逐行扫描一个币种都没捞到时才兜底」（if not out["balances"]），
    # 实测会导致严重问题：回执里若同时出现其他币种行，比如
    #     💰余额：888.88 KKCOIN
    #     USDT : 12.5
    #     CNY : 30
    # 逐行扫描会先把 USDT/CNY 塞进 balances，使 balances 非空 →
    # 兜底分支被跳过 → **真正的余额 KKCOIN 反而丢了**，
    # 主币种还会错误地选成 USDT。用户看到的余额因此完全不准。
    # 现在改为：先认「余额：」这一行（它就是下注后的真实余额，优先级最高），
    # 再去扫其它币种行补充。
    _hit_receipt = False
    _bm = _BET_RE.search(text)
    if _bm:
        _amt = _to_float(_bm.group("amount"))
        _raw = (_bm.group("coin") or "").strip().upper()
        _coin = _ALIAS.get(_raw, _raw)
        if not _coin:
            _coin = (main_coin or "").strip().upper()
        if _amt is not None and _coin in COIN_WHITELIST:
            out["balances"][_coin] = _amt
            _hit_receipt = True

    # 逐行扫币种（回执已命中的币种不覆盖，保证「余额」行优先）
    for line in text.splitlines():
        mm = _LINE_RE.match(line)
        if not mm:
            continue
        raw_name = mm.group("name").strip()
        if raw_name.upper() in _SKIP_NAMES or raw_name in _SKIP_NAMES:
            continue
        key = _ALIAS.get(raw_name.upper()) or _ALIAS.get(raw_name) or raw_name.upper()
        if key not in COIN_WHITELIST:      # 非白名单币种（POINTS/积分等）一律忽略
            continue
        if _hit_receipt and key in out["balances"]:
            # 已被「余额：」行占位 → 不让逐行扫描覆盖真实余额
            continue
        amt = _to_float(mm.group("amount"))
        if amt is None:
            continue
        out["balances"][key] = amt

    if not out["balances"]:
        out["error"] = "未匹配到任何「币种: 金额」行"
        return out

    # 主币种：用户指定优先；否则按优先级取第一个 > 0 的；若都 <= 0，取优先级里存在的第一个
    chosen, chosen_amt = "", None
    mc = (main_coin or "").strip().upper()
    if mc and mc in out["balances"]:
        chosen, chosen_amt = mc, out["balances"][mc]
    if not chosen:
        prio = main_priority or MAIN_PRIORITY
        for k in prio:
            if k in out["balances"] and out["balances"][k] > 0:
                chosen, chosen_amt = k, out["balances"][k]
                break
        if not chosen:
            for k in prio:
                if k in out["balances"]:
                    chosen, chosen_amt = k, out["balances"][k]
                    break
    if not chosen:
        chosen = next(iter(out["balances"]))
        chosen_amt = out["balances"][chosen]

    out["main"] = chosen
    out["main_amount"] = chosen_amt
    out["found"] = True
    out["ok"] = True
    return out


if __name__ == "__main__":  # pragma: no cover
    sample = """昵称: 灭!
ID: 1000000001

USDT : 0.000
CNY : 0.056
KKCOIN : 0.213
TRX : 0.000
积分(POINTS): 3 (🤖 今日:53; 总:53)

KkPay 官方频道：@kkpayChannel"""
    import json
    print(json.dumps(parse_balance(sample), ensure_ascii=False, indent=2))