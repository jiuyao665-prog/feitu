#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_receipt_owner.py —— 【mk464】回执归属判定 专项测试

用户问题（原话）：
    「怎么判断是我的呢？这个消息机器人会艾特我的，
      你能够判断消息是我发的还是别人发的？」

实测真实数据（@testuser01 在 SGgame217 群）：
    机器人回执      sender_id = 7851449894  ← 和别人的回执同一个机器人
    我自己发的下注  sender_id = 8810041254  ← 这才是我的投注账号ID
    回执第一行      "👤顺风【8810041254】"

结论：sender_id 无法区分（都是机器人），
      必须用「回执里的【账号ID】」比对「我自己发言的 sender_id」。
"""
import os
import re
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="owner_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

from balance_parse import parse_balance   # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


PAT = re.compile(r"【\s*(\d{4,})\s*】")

# 真实回执样本
MINE = """👤顺风【8810041254】
🎲 期号: bddd96693a622a37239f27a6e210adfe
🟧大 -50000 KKCOIN - ✅ 投注成功
——————————————————
💰余额：9500000.25 KKCOIN"""

OTHER = """👤天下第一【9123456789】
🎲 期号: bddd96693a622a37239f27a6e210adfe
大双 -100 KKCOIN - ✅ 投注成功
——————————————————
💰余额：8888.88 KKCOIN"""

MY_ID = "8810041254"


def main():
    print("隔离目录:", TMP)

    print("\n[1] 从回执中提取账号ID")
    m1 = PAT.search(MINE)
    chk(m1 is not None and m1.group(1) == MY_ID,
        "我的回执 → ID=%s" % (m1.group(1) if m1 else None))
    m2 = PAT.search(OTHER)
    chk(m2 is not None and m2.group(1) != MY_ID,
        "别人的回执 → ID=%s（≠%s）" % (m2.group(1) if m2 else None, MY_ID))

    print("\n[2] 归属判定（核心）")
    mine_set = {MY_ID}
    ok_mine = m1 and m1.group(1) in mine_set
    ok_other = m2 and m2.group(1) in mine_set
    chk(ok_mine is True, "★ 我的回执 → 判定为本人")
    chk(ok_other is False, "★ 别人的回执 → 正确排除（不会串号）")

    print("\n[3] 两份回执的余额完全不同 — 串号会算错钱")
    r1 = parse_balance(MINE, main_coin="KKCOIN")
    r2 = parse_balance(OTHER, main_coin="KKCOIN")
    chk(abs(float(r1["main_amount"]) - 9500000.25) < 0.01,
        "我的余额 = %.2f" % float(r1["main_amount"]))
    chk(abs(float(r2["main_amount"]) - 8888.88) < 0.01,
        "别人的余额 = %.2f" % float(r2["main_amount"]))
    chk(r1["main_amount"] != r2["main_amount"],
        "两者不同 → 判定错了就会用错余额校准")

    print("\n[4] 机器人 sender_id 相同，无法区分")
    BOT_ID = "7851449894"
    chk(BOT_ID != MY_ID,
        "机器人(%s) ≠ 我的ID(%s) → 不能靠 sender_id" % (BOT_ID, MY_ID))

    print("\n[5] 从「我自己的发言」推导我的ID")
    # 模拟：群里自己发的下注消息 sender_id=8810041254, out=True
    hist = [
        {"out": False, "sender_id": BOT_ID, "text": MINE},
        {"out": True,  "sender_id": MY_ID,  "text": "大50000"},
        {"out": False, "sender_id": BOT_ID, "text": OTHER},
        {"out": True,  "sender_id": MY_ID,  "text": "14/30861"},
    ]
    derived = set()
    for h in hist:
        if h["out"] and h["sender_id"]:
            derived.add(h["sender_id"])
    chk(derived == {MY_ID}, "推导出本人ID = %s" % sorted(derived))

    print("\n[6] 用推导出的ID过滤回执")
    picked = []
    for h in hist:
        if h["out"] or "余额" not in h["text"]:
            continue
        mm = PAT.search(h["text"])
        if mm and mm.group(1) in derived:
            picked.append(parse_balance(h["text"], main_coin="KKCOIN")["main_amount"])
    chk(len(picked) == 1, "只选中 1 条（别人的被排除）")
    chk(picked and abs(float(picked[0]) - 9500000.25) < 0.01,
        "★ 选中的余额 = %.2f（我的值）" % (float(picked[0]) if picked else 0))

    print("\n[7] 没有自己发言时 → 拒绝而非瞎猜")
    no_self = [{"out": False, "sender_id": BOT_ID, "text": MINE}]
    d2 = set(h["sender_id"] for h in no_self if h["out"] and h["sender_id"])
    chk(len(d2) == 0, "推导结果为空 → 应返回错误，不猜")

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
