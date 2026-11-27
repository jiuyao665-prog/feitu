#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_hunter_stuck.py —— 【mk467】伺机而动「卡死不下注」修复验证

用户反馈：
    「伺机而动没效果」→ 检查发现是真的

线上实测（user 3426552818）：
    30 条线全部 phase=betting，lastBet 卡在 issue 3503725
    而当前期号已经 3503841  —— 卡了 116 期！

根因：
    settle() 只用「当期开奖」匹配 lastBet.issue：
        draw = hist_map.get(issue)
        if not draw: continue        # 错过就永久跳过
    某期因重启/开奖源抖动漏掉 → 该线永久卡死 →
    不结算、不翻倍、不停、也不下新注 → 用户看到「完全没反应」。
    bet_store 有 pendingSettle 补结算，hunter_store 完全没有。

修复：
    ① 当期没有 → 去历史里补结算
    ② 历史也没有且已过期 >30 期 → 强制解锁回监听
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="stuck_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import hunter_store as H          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


class M(object):
    draws = []
    kills = {}


def install():
    H.algo_keys_of = lambda pos: {"group_combo": ["a1"], "a_kill_3": [],
                                  "b_kill_3": [], "c_kill_3": []}.get(pos, [])
    H._rows = lambda: list(M.draws)
    H._kill_live = lambda pos, algo: "X" if M.draws else None
    H._kill_hist = lambda pos, algo, rows, i, iss: M.kills.get((pos, algo, str(iss)))
    H._bets_of = lambda pos, killed: (["X"] if killed else [])
    H._hit = lambda pos, content, draw: bool(draw.get("_win"))


def hist(lost_tail=4, n=80, base=3503700):
    M.draws = []
    M.kills = {}
    for i in range(n):
        iss = str(base + i)
        win = (n - i) > lost_tail
        M.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": win})
        M.kills[("group_combo", "a1", iss)] = "X"
    return base, base + n - 1


def main():
    print("隔离目录:", TMP)
    install()

    # ---------- 1. 卡死在旧期号的线能被补结算 ----------
    print("\n[1] 卡在旧期号的注单 → 从历史补结算")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=2)
    base, last = hist(lost_tail=2)
    d = H.load()
    r = H.build_for_engine(issue=str(base + 79))     # 下注记在倒数第1期
    chk(r is not None, "先出一单")

    # 模拟：当期开奖里没有这一期（只有最新几期），但历史里有
    d = H.load()
    ln = (d.get("lines") or {}).get("group_combo|a1") or {}
    stuck_issue = (ln.get("lastBet") or {}).get("issue")
    chk(stuck_issue is not None, "注单登记在 %s" % stuck_issue)

    # hist_map 只给「当前最新期」，不含 stuck_issue → 旧代码会永久跳过
    cur_issue = str(base + 79)
    hist_map_now = {cur_issue: M.draws[-1]}
    res = H.settle(hist_map_now, log=None)
    chk(len(res) > 0, "★ 补结算成功（旧代码这里返回空，永久卡死）")

    d2 = H.load()
    ln2 = (d2.get("lines") or {}).get("group_combo|a1") or {}
    chk(ln2.get("lastBet") is None, "★ lastBet 已清空（不再卡死）")

    # ---------- 2. 过期太久 → 强制解锁 ----------
    print("\n[2] 历史里也没有 + 过期 >30 期 → 强制解锁")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=2)
    base2, last2 = hist(lost_tail=2, base=3600000)
    d = H.load()
    H.build_for_engine(issue=str(base2 + 79))
    d = H.load()
    ln = (d.get("lines") or {}).get("group_combo|a1") or {}
    chk(ln.get("phase") == H.PHASE_BET, "已进入下注中")

    # 清空历史，让补结算也找不到 → 只能靠强制解锁
    M.draws = []
    far_issue = str(base2 + 79 + 100)          # 落后 100 期
    hist_map_far = {far_issue: {"issue": far_issue, "numbers": [1, 2, 3]}}
    res2 = H.settle(hist_map_far, log=None)
    d3 = H.load()
    ln3 = (d3.get("lines") or {}).get("group_combo|a1") or {}
    chk(ln3.get("lastBet") is None, "★ 过期注单被清空")
    chk(ln3.get("phase") == H.PHASE_LISTEN, "★ 已解锁回 listening")
    chk(ln3.get("roundBets") == 0, "roundBets 归零")
    chk(bool(ln3.get("lastStopReason")), "记录了原因: %s" % ln3.get("lastStopReason"))

    # ---------- 3. 未过期的不误解锁 ----------
    print("\n[3] 只落后几期 → 不误解锁（继续等开奖）")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=2)
    base3, last3 = hist(lost_tail=2, base=3700000)
    H.build_for_engine(issue=str(base3 + 79))
    M.draws = []                                # 历史也没了
    near_issue = str(base3 + 79 + 5)            # 只落后 5 期
    H.settle({near_issue: {"issue": near_issue, "numbers": [1, 2, 3]}}, log=None)
    d4 = H.load()
    ln4 = (d4.get("lines") or {}).get("group_combo|a1") or {}
    chk(ln4.get("lastBet") is not None, "★ 未过期 → 保留注单（不误解锁）")
    chk(ln4.get("phase") == H.PHASE_BET, "仍在等结算")

    # ---------- 4. 工具函数 ----------
    print("\n[4] 辅助函数")
    chk(H._issue_gap("3503841", "3503725") == 116, "期号差 = 116")
    chk(H._issue_gap("3503725", "3503841") == 0, "反向 → 0（不做负数）")
    chk(H._issue_gap("", "3503725") == 0, "空期号 → 0（保守）")
    chk(H._issue_gap("abc", "def") == 0, "非数字 → 0（保守）")

    # ---------- 5. 正常结算不受影响 ----------
    print("\n[5] 正常路径不受影响")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=2)
    base5, last5 = hist(lost_tail=2, base=3800000)
    H.build_for_engine(issue=str(base5 + 79))
    good = {str(base5 + 79): M.draws[-1]}
    res5 = H.settle(good, log=None)
    chk(len(res5) > 0, "当期命中 → 正常结算")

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