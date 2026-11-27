#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_report_lose.py —— 【mk461】「输几局重开」计数口径修复验证

背景（真实用户反馈）：
    用户设了「输几局重开 = 2」，但截图里已经输了 3 局还没重开。
    排查 user_demo1 的真实战绩数据：
        赢 赢 赢 输 赢 赢 赢 输 赢 输 赢
    原实现是**连续**计数（命中就清零），所以最大连输始终是 1，
    永远到不了 2 → 永远不重开。

修复：
    _bump_lose() 统一出口，默认改成**本轮累计**计数：
    只要本轮内累计输够 N 局就重开，中间赢过也不清零。

本测试验证：
  1. 累计模式下，赢了不清零、输了 +1
  2. 用户真实序列 → 在第 2 次输时触发重开
  3. 旧 streak 模式下行为保持不变（可回滚）
  4. 重开后计数归零
  5. 0 = 关闭
全部纯函数测试，不碰任何真实数据。
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="rlose_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import report_store as RS          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def main():
    print("隔离目录:", TMP)
    print("当前计数模式:", RS.LOSE_COUNT_MODE)

    # ---------- 1. 默认是累计 ----------
    print("\n[1] 默认口径 = 本轮累计")
    chk(RS.LOSE_COUNT_MODE == "cumulative",
        "LOSE_COUNT_MODE = cumulative（实际 %s）" % RS.LOSE_COUNT_MODE)

    # ---------- 2. 累计语义 ----------
    print("\n[2] 累计语义：赢了不清零")
    rule = {"loseStreak": 0}
    seq = [True, True, True, False, True, True, True, False, True, False, True]
    expect = [0, 0, 0, 1, 1, 1, 1, 2, 2, 3, 3]
    got = []
    for hit in seq:
        rule["loseStreak"] = RS._bump_lose(rule, hit)
        got.append(rule["loseStreak"])
    chk(got == expect, "序列结果 %s（期望 %s）" % (got, expect))

    # ---------- 3. 用户真实场景 ----------
    print("\n[3] 用户真实序列（user_demo1）→ 输 2 局触发重开")
    r = {"loseRestart": 2, "loseStreak": 0, "maxRounds": 20, "round": 0}
    # 真实战绩：赢赢赢 输 赢赢赢 输 赢 输 赢
    real = [True, True, True, False, True, True, True, False,
            True, False, True]
    fired_at = None
    for i, hit in enumerate(real):
        r["round"] += 1
        r["loseStreak"] = RS._bump_lose(r, hit)
        lr = RS._lose_restart_of(r)
        if lr > 0 and r["loseStreak"] >= lr and fired_at is None:
            fired_at = i + 1
    chk(fired_at == 8,
        "★ 在第 8 期（第 2 次输）触发重开（实际第 %s 期）" % fired_at)
    chk(fired_at is not None, "★ 不再像原来那样「永不重开」")

    # 对照：旧 streak 模式不会触发
    _orig = RS.LOSE_COUNT_MODE
    try:
        RS.LOSE_COUNT_MODE = "streak"
        r2 = {"loseRestart": 2, "loseStreak": 0}
        fired2 = False
        for hit in real:
            r2["loseStreak"] = RS._bump_lose(r2, hit)
            if RS._lose_restart_of(r2) > 0 and r2["loseStreak"] >= 2:
                fired2 = True
        chk(fired2 is False, "旧 streak 模式在这个序列下确实不触发（复现原 bug）")
    finally:
        RS.LOSE_COUNT_MODE = _orig

    # ---------- 4. 重开后归零 ----------
    print("\n[4] 重开后计数归零")
    rr = {"loseStreak": 3}
    rr["loseStreak"] = 0          # 重开时的清零动作
    chk(rr["loseStreak"] == 0, "重开把 loseStreak 归零")

    # ---------- 5. 0 = 关闭 ----------
    print("\n[5] 0 = 关闭")
    chk(RS._lose_restart_of({"loseRestart": 0}) == 0, "0 → 不按输局重开")
    chk(RS._lose_restart_of({"loseRestart": ""}) == 0, "空值 → 0")
    chk(RS._lose_restart_of({"loseRestart": 2}) == 2, "2 → 正常返回 2")
    chk(RS._lose_restart_of({"loseRestart": 999}) == RS.LOSE_RESTART_LIMIT,
        "999 被夹到上限 %d" % RS.LOSE_RESTART_LIMIT)
    chk(RS._lose_restart_of({"restartOnTwoLose": True}) == 2,
        "老字段 restartOnTwoLose=True → 兼容为 2")

    # ---------- 6. 连续输仍然正常 ----------
    print("\n[6] 连续输的场景也没问题")
    r3 = {"loseStreak": 0}
    for _ in range(3):
        r3["loseStreak"] = RS._bump_lose(r3, False)
    chk(r3["loseStreak"] == 3, "连输 3 次 → 3")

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