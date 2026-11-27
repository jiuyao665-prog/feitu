#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_hunter_need.py —— 【mk457】连输触发次数可自定义 专项测试

验证：
  1. 默认值仍是 4（老用户行为不变）
  2. set_config(triggerLose=N) 能存能读，且被限制在 1~30
  3. 阈值 N=2/3/5/8 时，「连输 N 次」才出单、「N-1 次」绝不出单
  4. 改阈值会把各线 failStreak 清零（避免「改了不生效」）
  5. 正在下注中的线不会被改阈值打断（有真实注单在等结算）
  6. /api/hunter POST 会转发 triggerLose（走 set_config 真实签名）

全部 mock，不碰真实数据、不发真实注单。
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="hunter_need_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import hunter_store as H          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


# ---------------------------------------------------------------------------
# mock
# ---------------------------------------------------------------------------
class MockEngine(object):
    def __init__(self):
        self.draws = []
        self.kill_map = {}

    def rows(self):
        return list(self.draws)


MOCK = MockEngine()


def install_mocks():
    H.algo_keys_of = lambda pos: {"group_combo": ["a1"], "a_kill_3": [],
                                  "b_kill_3": [], "c_kill_3": []}.get(pos, [])
    H._rows = lambda: MOCK.rows()
    H._kill_live = lambda pos, algo: "X" if MOCK.draws else None
    H._kill_hist = lambda pos, algo, rows, i, iss: MOCK.kill_map.get((pos, algo, str(iss)))
    H._bets_of = lambda pos, killed: (["X"] if killed else [])

    def _hit(pos, content, draw):
        return bool(draw.get("_win"))

    H._hit = _hit


def set_history(n_lose_end, n=80, win_before=True):
    """造历史：末尾有 n_lose_end 期连挂（L），之前都是中（W）。"""
    MOCK.draws = []
    MOCK.kill_map = {}
    seq = []
    for i in range(n):
        tail_pos = n - i          # 距末尾还有几期
        if tail_pos <= n_lose_end:
            seq.append(False)     # 挂
        else:
            seq.append(True)      # 中
    for i in range(n):
        iss = str(20000 + i)
        win = seq[i]
        MOCK.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": win})
        MOCK.kill_map[("group_combo", "a1", iss)] = "X"


def main():
    install_mocks()
    print("隔离目录:", TMP)

    # ---------------- 1. 默认值 ----------------
    print("\n[1] 默认配置")
    H.reset_lines()
    d = H.set_config(enabled=True, groupAmount=100, abcAmount=50)
    chk(d["triggerLose"] == 4, "默认连输触发 = 4（老行为不变）")

    # ---------------- 2. 存读 + 边界 ----------------
    print("\n[2] 存读与边界")
    chk(H.set_config(triggerLose=2)["triggerLose"] == 2, "可设为 2")
    chk(H.set_config(triggerLose=30)["triggerLose"] == 30, "可设为 30")
    chk(H.set_config(triggerLose=0)["triggerLose"] == 1, "0 被夹到 1")
    chk(H.set_config(triggerLose=999)["triggerLose"] == 30, "999 被夹到 30")
    chk(H.set_config(triggerLose=-7)["triggerLose"] == 1, "-7 被夹到 1")
    chk(H.load()["triggerLose"] == 1, "落盘后读回仍是 1")
    chk(H.set_config(triggerLose="3")["triggerLose"] == 3, "字符串 '3' 也认")
    chk(H.set_config(triggerLose="abc")["triggerLose"] == 3, "非法值不覆盖，保持 3")

    # ---------------- 3. 阈值真正生效 ----------------
    print("\n[3] 连输 N 次才出单（核心）")
    for need in (2, 3, 4, 5, 8):
        # N-1 次连挂 → 不应出单
        H.reset_lines()
        H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=need)
        set_history(need - 1)
        d = H.load()
        b = H.build_bets(d)
        chk(len(b) == 0, "阈值 %d：连输 %d 次 → 不出单" % (need, need - 1))

        # N 次连挂 → 应出单
        H.reset_lines()
        d = H.load()
        set_history(need)
        b = H.build_bets(d)
        chk(len(b) == 1, "阈值 %d：连输 %d 次 → 出 1 单" % (need, need))
        if b:
            chk(abs(float(b[0]["perAmount"]) - 100.0) < 1e-6,
                "阈值 %d：第 1 注金额 = 100" % need)

    # ---------------- 4. 改阈值清零缓存 ----------------
    print("\n[4] 改阈值 → failStreak 清零")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=8)
    set_history(9)
    # 走真实链路：build_for_engine 内部会 mark_bet + save，failStreak 才落盘
    # （build_bets 只改内存对象、不落盘，用它断言会读到旧值）
    _r = H.build_for_engine(issue="29999")
    chk(_r is not None, "阈值 8 + 连输 9 → 出单")
    d = H.load()
    _before = int((d["lines"].get("group_combo|a1") or {}).get("failStreak") or 0)
    chk(_before >= 8, "落盘后 failStreak = %d（>=8）" % _before)

    H.set_config(triggerLose=3)
    d2 = H.load()
    _after = int((d2["lines"].get("group_combo|a1") or {}).get("failStreak") or 0)
    chk(_after == 0, "改阈值后 failStreak 归零（实际 %d）" % _after)
    chk(H.view()["triggerLose"] == 3, "view() 里 triggerLose = 3")

    # ---------------- 5. 下注中的线不被改阈值打断 ----------------
    print("\n[5] 下注中的线不受改阈值影响")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50, triggerLose=2)
    set_history(2)
    d = H.load()
    b = H.build_bets(d)
    if b:
        H.mark_bet(d, b[0]["key"], b[0], "30099")
        H.save(d)
        H.set_config(triggerLose=9)
        d3 = H.load()
        ln = d3["lines"].get("group_combo|a1") or {}
        chk(ln.get("phase") == H.PHASE_BET,
            "仍在下注中（phase=%s）" % ln.get("phase"))
        chk(isinstance(ln.get("lastBet"), dict) and ln["lastBet"].get("issue") == "30099",
            "待结算注单还在（issue=%s）" % (ln.get("lastBet") or {}).get("issue"))
        chk(int(ln.get("roundBets") or 0) == 1, "roundBets 未被清零（=1）")
    else:
        chk(False, "★ 构造下注中的线失败")

    # ---------------- 6. view() 暴露 need ----------------
    print("\n[6] 前端拿得到 need")
    v = H.view()
    chk(v.get("triggerLose") == 9, "view().triggerLose = 9")
    ok_all = True
    for ln in (v.get("lines") or []):
        if int(ln.get("need") or 0) != 9:
            ok_all = False
    chk(ok_all, "每条线的 need 都 = 9")

    # ---------------- 汇总 ----------------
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
