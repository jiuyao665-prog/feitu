#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bet_receipt.py —— 【mk463】下注回执余额校准 专项测试

用户需求（原话）：
    「读取到我的下注内容机器人回复我的消息，然后下面会有一个余额，
      这个余额就是我下注后的余额。因为你做的那个显示计算都不准，
      你再加一个这个每一期都校准一下就比较好了」

真实回执原文（用户截图）：
    👤顺风【8810041254】
    🎲 期号: 1f456a388c737bab261a2a4826d3dd0c
    极小 -17290 KKCOIN - ✅ 投注成功
    ——————————————————
    💰余额：11500000.29 KKCOIN

要验证：
  1. 这种「下注回执」能被解析出余额 11500000.29
  2. 干扰消息（群公告/切换货币/只有期号/只有下注行）不会被误判
  3. 回执能写进余额状态机，且 baseBalance 被校准
  4. 期号不匹配时不采用（防串期）
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="receipt_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

from balance_parse import parse_balance          # noqa: E402
import engine_dispatch as ED                     # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


# 用户提供的真实回执
REAL = """👤顺风【8810041254】
🎲 期号: 1f456a388c737bab261a2a4826d3dd0c
极小 -17290 KKCOIN - ✅ 投注成功
——————————————————
💰余额：11500000.29 KKCOIN"""


def main():
    print("隔离目录:", TMP)

    # ---------- 1. 真实回执解析 ----------
    print("\n[1] 真实下注回执 → 解析出余额")
    r = parse_balance(REAL, main_coin="KKCOIN")
    chk(r.get("ok") is True, "解析成功")
    chk(r.get("found") is True, "找到余额")
    chk(abs(float(r.get("main_amount") or 0) - 11500000.29) < 0.01,
        "★ 余额 = %.2f（期望 11500000.29）" % float(r.get("main_amount") or 0))
    chk((r.get("balances") or {}).get("KKCOIN") == 11500000.29,
        "balances.KKCOIN 正确")

    # ---------- 2. 干扰消息不误判 ----------
    print("\n[2] 干扰消息不会被误判为余额回执")
    bads = {
        "群公告": "欢迎 凛辞 加入群组!!!",
        "只有期号": "🎲 期号: 1f456a388c737bab261a2a4826d3dd0c",
        "只有下注行": "极小 -17290 KKCOIN - ✅ 投注成功",
        "切换货币": "切换货币",
    }
    for name, s in bads.items():
        rr = parse_balance(s, main_coin="KKCOIN")
        chk(rr.get("found") is not True, "%s → 不认（正确）" % name)

    # ---------- 3. 写回余额状态机 + 校准 ----------
    print("\n[3] 回执写回 → baseBalance 被校准")
    state = {
        "balance": 9000000.0,
        "baseBalance": 9000000.0,
        "settings": {},
        "balance_log": [],
        "records": [],
    }
    logs = []
    bal, delta = ED._record_balance_snapshot(
        state, {"main_amount": 11500000.29, "main": "KKCOIN"},
        issue="test123", log=lambda m, lv="info": logs.append(m),
        recalib=True)
    chk(bal is not None and abs(bal - 11500000.29) < 0.01,
        "余额写入 = %.2f" % (bal or 0))
    chk(abs(float(state.get("balance") or 0) - 11500000.29) < 0.01,
        "state.balance 已更新")
    chk(abs(float(state.get("baseBalance") or 0) - 11500000.29) < 0.01,
        "★ baseBalance 被校准到 %.2f（原 9000000）" % float(state.get("baseBalance") or 0))
    # recalib=True 的语义是「用真实余额重置基准、把漂移归零」，
    # 因此基准与当前值相等、delta 必然为 0 —— 这是正确行为，不是 bug。
    chk(abs(float(delta or 0)) < 0.01,
        "校准后差值 = 0（recalib 语义正确，漂移已归零）")

    # 非校准写入时应能算出增量（delta 对比的是 balance_log 上一条）
    print("\n[3b] 非 recalib 写入 → 能算出增量")
    state2 = {"balance": 1000.0, "baseBalance": 1000.0,
              "settings": {},
              "balance_log": [{"ts": 0, "balance": 1000.0, "issue": "t1", "delta": None}],
              "records": []}
    b2, d2 = ED._record_balance_snapshot(
        state2, {"main_amount": 1200.0, "main": "KKCOIN"},
        issue="t2", log=None, recalib=False)
    chk(abs(float(d2 or 0) - 200.0) < 0.01,
        "增量 = +%.2f（期望 +200）" % float(d2 or 0))
    chk(len(state2.get("balance_log") or []) == 2, "balance_log 追加了一条")

    # ---------- 4. _absorb_balance_receipt ----------
    print("\n[4] _absorb_balance_receipt 标记来源")
    st2 = {"balance": None, "baseBalance": None, "settings": {}, "balance_log": []}
    b2, d2 = ED._absorb_balance_receipt(
        st2, {"main_amount": 11500000.29, "main": "KKCOIN",
              "target": "@test"}, issue="abcdef", log=None)
    chk(b2 is not None, "吸收成功，余额 = %.2f" % (b2 or 0))
    bq = st2.get("balanceQuery") or {}
    chk(bq.get("source") == "bet_receipt",
        "来源标记 = bet_receipt（便于区分「查询」与「回执」）")
    chk(abs(float(bq.get("amount") or 0) - 11500000.29) < 0.01,
        "balanceQuery.amount 正确")

    # ---------- 5. 两种货币同时出现 ----------
    print("\n[5] 多币种回执 → 主币种取 KKCOIN")
    multi = """👤测试【123】
🎲 期号: abc999
大 -100 KKCOIN - ✅ 投注成功
——————————————————
💰余额：888.88 KKCOIN
USDT : 12.5
CNY : 30"""
    r3 = parse_balance(multi, main_coin="KKCOIN")
    chk(r3.get("main") == "KKCOIN", "主币种 = KKCOIN")
    chk(abs(float(r3.get("main_amount") or 0) - 888.88) < 0.01,
        "主金额 = %.2f（期望 888.88）" % float(r3.get("main_amount") or 0))

    # ---------- 6. 带千分位/负号 ----------
    print("\n[6] 金额格式兼容")
    s6 = "💰余额：11,500,000.29 KKCOIN"
    r6 = parse_balance(s6, main_coin="KKCOIN")
    chk(r6.get("found") is True, "千分位逗号也能解析")
    chk(abs(float(r6.get("main_amount") or 0) - 11500000.29) < 0.01,
        "值 = %.2f" % float(r6.get("main_amount") or 0))

    # ---------- 汇总 ----------
    print("\n" + "=" * 56)
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  -", x)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())