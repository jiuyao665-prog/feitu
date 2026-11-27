#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_hunter_dualswitch.py —— 【mk462】双开关陷阱修复验证

真实故障（用户反馈「开启功能不下注」）：
    user_demo1 的现象：
        engine_state.core_strategy.enabled = true    （UI 上开关是开的）
        engine_running = true                        （日志在刷 pre-hunter-no-trigger）
        hunter_config.enabled = false                （隐藏的第二道闸门，UI 看不到）
        hunter_config.lines = {}                     （从没创建过监控线）
    → 每次 build_for_engine() 一进门就 `return None`
    → 引擎打 `pre-hunter-no-trigger`，一注都不下

修复：build_for_engine() 不再因 hunter_config.enabled=false 直接返回，
      以 UI 上的 core_strategy.enabled 为唯一真相。

本测试验证：
  1. hunter_config.enabled=false 时，build_for_engine 仍能出单
  2. 未达到 triggerLose 时仍然不出单（不能变成无脑下注）
  3. 达到 triggerLose 后正常出单，且金额正确
  4. lines 会被自动创建（不再永远空）
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="dual_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import hunter_store as H          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


class Mock(object):
    def __init__(self):
        self.draws = []
        self.kills = {}


M = Mock()


def install():
    H.algo_keys_of = lambda pos: {"group_combo": ["a1"], "a_kill_3": [],
                                  "b_kill_3": [], "c_kill_3": []}.get(pos, [])
    H._rows = lambda: list(M.draws)
    H._kill_live = lambda pos, algo: "X" if M.draws else None
    H._kill_hist = lambda pos, algo, rows, i, iss: M.kills.get((pos, algo, str(iss)))
    H._bets_of = lambda pos, killed: (["X"] if killed else [])
    H._hit = lambda pos, content, draw: bool(draw.get("_win"))


def history(n_lose_tail, n=60):
    M.draws = []
    M.kills = {}
    for i in range(n):
        iss = str(40000 + i)
        win = (n - i) > n_lose_tail          # 末尾 n_lose_tail 期挂
        M.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": win})
        M.kills[("group_combo", "a1", iss)] = "X"


def main():
    print("隔离目录:", TMP)
    install()

    # ---------- 1. enabled=false 时仍能出单 ----------
    print("\n[1] hunter_config.enabled = false 不再拦截")
    H.reset_lines()
    d = H.set_config(enabled=False, groupAmount=100, abcAmount=50, triggerLose=2)
    chk(H.load()["enabled"] is False, "磁盘上 enabled 确实是 false（模拟故障态）")

    history(2)                                # 连输 2 次，正好到阈值
    r = H.build_for_engine(issue="40999")
    chk(r is not None, "★ build_for_engine 仍然出单（修复前这里返回 None）")
    if r:
        txt, amt, meta = r
        chk(bool(txt), "出单文案非空: %r" % (txt[:30] if txt else ""))
        chk(meta.get("hunter") is True, "meta 带 hunter 标记")
        chk(meta.get("issue") == "40999", "期号正确 = %s" % meta.get("issue"))

    # ---------- 2. 未达阈值仍不出单 ----------
    print("\n[2] 未达阈值 → 仍然不出单（不能变成无脑下注）")
    H.reset_lines()
    H.set_config(enabled=False, groupAmount=100, abcAmount=50, triggerLose=5)
    history(2)                                # 只连输 2 次，阈值 5
    r2 = H.build_for_engine(issue="41999")
    chk(r2 is None, "连输 2 < 阈值 5 → 不出单（正确）")

    # ---------- 3. 达阈值出单且金额正确 ----------
    print("\n[3] 达阈值出单，金额 = groupAmount")
    H.reset_lines()
    H.set_config(enabled=False, groupAmount=40000, abcAmount=17000, triggerLose=3)
    history(3)
    r3 = H.build_for_engine(issue="42999")
    chk(r3 is not None, "连输 3 >= 阈值 3 → 出单")
    if r3:
        _t, amt, _m = r3
        chk(abs(float(amt) - 40000.0) < 1e-6,
            "金额 = %.2f（应为 40000，用户实际配置值）" % float(amt))

    # ---------- 4. lines 被自动创建 ----------
    print("\n[4] lines 不再永远为空")
    d4 = H.load()
    lines = d4.get("lines") or {}
    chk(len(lines) > 0, "★ 已创建 %d 条监控线（修复前恒为 0）" % len(lines))
    k = "group_combo|a1"
    chk(k in lines, "包含 group_combo|a1 这条线")
    if k in lines:
        ln = lines[k]
        chk(ln.get("phase") == H.PHASE_BET,
            "该线进入下注状态（phase=%s）" % ln.get("phase"))
        chk(isinstance(ln.get("lastBet"), dict), "已登记待结算注单")

    # ---------- 5. 幂等：同期不重复 ----------
    print("\n[5] 同一期不重复出单")
    d5 = H.load()
    again = H.build_bets(d5)
    chk(len(again) == 0, "上一注未结算 → 本期不再出单")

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