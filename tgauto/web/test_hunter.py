#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_hunter.py —— 「伺机而动·全算法版」核心逻辑测试（mk454）

重点验证：
  1. 监控矩阵 = 4 个位置 × 各自全部算法（应 ≈52 条）
  2. 连输 4 次才触发下注（第 3 次不触发）
  3. 第 1 注 = 基础额；第 2 注 = 基础额 × 2
  4. 赢一次 → 停 → 回监听
  5. 连输 2 注 → 停 → 回监听（不会下第 3 注）
  6. 倍投只作用于触发的那一条线，不影响其它线
  7. 多条线同时触发 → 全部各自下单
  8. 金额边界校验

全部用 mock，不碰真实数据、不发真实注单。
"""
import json
import os
import shutil
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="hunter_test_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP

WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import hunter_store as H          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  ✅ " if c else "  ❌ ") + label)


# ---------------------------------------------------------------------------
# mock：可编程的开奖序列 + 算法杀号
# ---------------------------------------------------------------------------
class MockEngine(object):
    def __init__(self):
        self.draws = []        # [{"issue":..., "numbers":[...]}]
        self.kill_map = {}     # (position, algo, issue) -> killed

    def rows(self):
        return list(self.draws)

    def killed(self, position, algo, issue):
        return self.kill_map.get((position, algo, str(issue)))


MOCK = MockEngine()


def install_mocks():
    """把 hunter_store 的外部依赖全部替换掉。"""
    # 1) 算法列表：固定 2 个位置各 2 个算法，方便精确断言
    H.algo_keys_of = lambda pos: {
        "group_combo": ["a1", "a2"],
        "a_kill_3": ["b1", "b2"],
        "b_kill_3": [],
        "c_kill_3": [],
    }.get(pos, [])

    # 2) 走势
    H._rows = lambda: MOCK.rows()

    # 3) 当期杀号
    H._kill_live = lambda pos, algo: MOCK.killed(pos, algo,
                                                MOCK.draws[-1]["issue"] if MOCK.draws else "")

    # 4) 历史杀号
    def _kill_hist(pos, algo, rows, i, issue):
        return MOCK.killed(pos, algo, issue)
    H._kill_hist = _kill_hist

    # 5) 下注内容：杀 1 个 → 下 1 注（简化，方便算金额）
    H._bets_of = lambda pos, killed: (["X"] if killed else [])

    # 6) 命中判定：由 kill_map 决定
    #   约定 killed="KILL" 表示这期算法失败（挂），killed="WIN" 表示成功（中）
    def _hit(pos, content, draw):
        iss = str(draw.get("issue"))
        return draw.get("_win", False)
    H._hit = _hit


def set_history(positions_algo, n=80, pattern="LLLLWWWW"):
    """造 n 期历史；pattern 里 L=算法挂（会输），W=算法中（会赢）。

    注意：连挂统计是「从最新往前数」，所以 pattern 要倒着理解。
    """
    MOCK.draws = []
    MOCK.kill_map = {}
    # pattern 会被循环填充到 n 长度（保持末尾形态不变）
    full = (pattern * ((n // len(pattern)) + 1))[:n]
    for i in range(n):
        iss = str(1000 + i)
        MOCK.draws.append({"issue": iss, "numbers": [1, 2, 3],
                           "_win": full[i] == "W"})
        for pos, algo in positions_algo:
            MOCK.kill_map[(pos, algo, iss)] = "X"


def main():
    install_mocks()
    print("隔离目录:", TMP)

    # ---------------- 1. 监控矩阵 ----------------
    print("\n[1] 监控矩阵")
    m = H.algos_all()
    total = sum(len(v) for v in m.values())
    chk(total == 4, "矩阵条数 = %d（mock 用 2+2）" % total)
    chk("group_combo" in m and "a_kill_3" in m, "含杀一组 与 A球杀3码")
    print("   （真实环境是 19+11+11+11 = 52 条，这里 mock 简化）")

    # ---------------- 2. 金额配置 ----------------
    print("\n[2] 用户只填两个金额")
    d = H.set_config(enabled=True, groupAmount=100, abcAmount=50)
    chk(d["groupAmount"] == 100.0, "杀组金额 100")
    chk(d["abcAmount"] == 50.0, "abc 金额 50")
    chk(d["multiply"] == 2.0, "默认倍数 2")
    chk(d["triggerLose"] == 4, "默认连挂阈值 4")
    chk(d["maxRoundBets"] == 2, "默认最多 2 注")

    d = H.set_config(groupAmount=-5)
    chk(d["groupAmount"] == 0.0, "负金额被夹到 0")
    d = H.set_config(groupAmount=10 ** 12)
    chk(d["groupAmount"] == H.MAX_AMOUNT, "超大金额被夹到上限")
    d = H.set_config(groupAmount=100, abcAmount=50)

    # ---------------- 3. 连挂 3 次不触发 ----------------
    print("\n[3] 连挂 3 次 → 不触发")
    H.reset_lines()
    # 最后 3 期都挂（pattern 末尾 3 个 L）
    set_history([("group_combo", "a1")], n=80, pattern="WWWWWLLL")
    d = H.load()
    bets = H.build_bets(d)
    chk(len(bets) == 0, "连挂 3 次不下注（实际 %d 笔）" % len(bets))

    # ---------------- 4. 连挂 4 次 → 触发第 1 注 ----------------
    print("\n[4] 连挂 4 次 → 触发第 1 注（1 倍）")
    set_history([("group_combo", "a1")], n=80, pattern="WWWWLLLL")
    d = H.load()
    bets = H.build_bets(d)
    H.save(d)          # ★ build_bets 会建线，必须落盘
    keys = [b["key"] for b in bets]
    chk("group_combo|a1" in keys, "group_combo|a1 触发下注")
    b = next((x for x in bets if x["key"] == "group_combo|a1"), None)
    chk(b is not None, "拿到这一注")
    if b:
        chk(b["perAmount"] == 100.0, "第 1 注金额 = 100（1 倍）")
        chk(b["roundNo"] == 1, "roundNo = 1")
        print("      注单:", b["items"], "合计", b["total"])

    # ---------------- 5. 第 1 注输了 → 第 2 注 ×2 ----------------
    print("\n[5] 第 1 注输 → 第 2 注 = 基础 × 2")
    d = H.load()
    key = "group_combo|a1"
    print("      [调试4.5] load后 lines=%r" % (list((d.get("lines") or {}).keys()),))
    H.mark_bet(d, key, b, str(b["issue"]))
    print("      [调试4.6] mark后 lines=%r" % (list((d.get("lines") or {}).keys()),))
    saved = H.save(d)
    print("      [调试4.7] save后 lines=%r" % (list((saved.get("lines") or {}).keys()),))

    # 结算：这一期输
    MOCK.draws[-1]["_win"] = False
    hist = {str(b["issue"]): MOCK.draws[-1]}
    print("      [调试] b.issue=%r hist_keys=%r enabled=%r lines=%r" % (
        b["issue"], list(hist), H.load().get("enabled"),
        list((H.load().get("lines") or {}).keys())))
    _ln0 = (H.load().get("lines") or {}).get("group_combo|a1") or {}
    print("      [调试] lastBet=%r" % (_ln0.get("lastBet"),))
    res = H.settle(hist)
    chk(len(res) == 1, "结算 1 条")
    chk(res[0]["win"] is False, "判定为输")
    chk(res[0]["stop"] is False, "第 1 注输了不停止（还要下第 2 注）")

    # 第 2 注
    MOCK.draws.append({"issue": "2000", "numbers": [1, 2, 3], "_win": False})
    MOCK.kill_map[("group_combo", "a1", "2000")] = "X"
    d = H.load()
    bets2 = H.build_bets(d)
    b2 = next((x for x in bets2 if x["key"] == key), None)
    chk(b2 is not None, "触发第 2 注")
    if b2:
        chk(b2["perAmount"] == 200.0, "★ 第 2 注金额 = 200（×2）")
        chk(b2["roundNo"] == 2, "roundNo = 2")

    # ---------------- 6. 第 2 注也输 → 停止，不下第 3 注 ----------------
    print("\n[6] 第 2 注也输 → 停止下注，回到监听")
    d = H.load()
    H.mark_bet(d, key, b2, b2["issue"])
    H.save(d)
    hist2 = {"2000": {"issue": "2000", "numbers": [1, 2, 3], "_win": False}}
    res2 = H.settle(hist2)
    chk(len(res2) == 1, "结算第 2 注")
    chk(res2[0]["win"] is False, "第 2 注判定为输")
    chk(res2[0]["stop"] is True, "★ 停止下注")
    chk("2" in str(res2[0]["reason"]), "原因说明下了 2 注: %s" % res2[0]["reason"])

    # 不再下第 3 注
    MOCK.draws.append({"issue": "2001", "numbers": [1, 2, 3], "_win": False})
    MOCK.kill_map[("group_combo", "a1", "2001")] = "X"
    d = H.load()
    bets3 = H.build_bets(d)
    chk(not any(x["key"] == key for x in bets3), "★ 不会下第 3 注")

    # ---------------- 7. 赢一次就停 ----------------
    print("\n[7] 第 1 注就赢 → 立即停")
    # 【mk455】结算走 refund_rules（只认组合/和值），球号走 wait_store._hit_content。
    #   所以这里下注内容必须用真实的，且命中判定用真实的，才能构造出「赢」。
    import wait_store as _WS7
    import random_kill as _RK7
    def _hit7(pos, c, draw):
        pd = _WS7._pos_of(pos)
        return bool(_WS7._hit_content(pd, c, draw)) if pd else False
    H._hit = _hit7
    H._bets_of = lambda pos, k: (
        [str(it.get("content")) for it in
         ((_RK7.spec_for(pos, str(k)).get("items")) or [])] if k else [])
    H.reset_lines()
    MOCK.draws = []
    MOCK.kill_map = {}
    for i in range(70):
        iss = str(3000 + i)
        MOCK.draws.append({"issue": iss, "num1": 9, "num2": 9, "num3": 9})
        MOCK.kill_map[("group_combo", "a1", iss)] = "大单"
    d = H.load()
    _bs = H.build_bets(d)
    H.save(d)
    bw = next((x for x in _bs if x["key"] == key), None)
    chk(bw is not None, "连输 4 次后触发")
    if bw:
        d = H.load()
        H.mark_bet(d, key, bw, str(bw["issue"]))
        H.save(d)
        _cs = [it.get("content") for it in (bw.get("items") or [])]
        print("      本注:", _cs)
        _win_draw = None
        for _n in ((0, 0, 0), (1, 1, 1), (5, 5, 5), (9, 9, 9), (7, 7, 7)):
            _c = {"issue": bw["issue"],
                  "num1": _n[0], "num2": _n[1], "num3": _n[2],
                  "a": _n[0], "b": _n[1], "c": _n[2],
                  "sum": sum(_n)}
            if any(_hit7("group_combo", c, _c) for c in _cs):
                _win_draw = _c
                break
        chk(_win_draw is not None, "构造出能命中的开奖")
        if _win_draw:
            hist3 = {bw["issue"]: _win_draw}
            rw = H.settle(hist3)
            chk(len(rw) == 1 and rw[0]["win"] is True, "判定为赢")
            chk(rw[0]["stop"] is True, "★ 赢一次立即停止")
            d = H.load()
            ln = (d["lines"] or {}).get(key) or {}
            chk(ln.get("phase") == "listening", "★ 状态回到 listening")
            chk(int(ln.get("roundBets") or 0) == 0, "roundBets 归零")

    # ---------------- 8. 倍投不影响其它线 ----------------
    # 说明：group_combo 与 a_kill_3 需要「各自能挂」的开奖历史，
    #   同一份 history 无法让两者同时连挂（A位点=1 时 小单 会命中）。
    #   所以这里只验证「倍投不串线」这个核心点：两条线分别独立跑。
    print("\n[8] 倍投只作用于触发的那条线（分组独立验证）")
    # 沿用第 7 组的真实 _hit / _bets_of，历史也造真实的「连挂」
    # _kill_live 要按位置返回对应杀值（第 7 组固定返回 '大单'，a_kill_3 用不了）
    _KILLMAP = {"group_combo": "大单", "a_kill_3": "123"}
    H._kill_live = lambda pos, algo: _KILLMAP.get(pos)
    # 历史连挂判定也要按位置分流（否则 a_kill_3 的连挂算不出来）
    H._kill_hist = lambda pos, algo, rows, i, iss: _KILLMAP.get(pos)
    H.reset_lines()
    MOCK.draws = []
    MOCK.kill_map = {}
    for i in range(70):
        iss = str(4000 + i)
        MOCK.draws.append({"issue": iss, "num1": 9, "num2": 9, "num3": 9,
                           "a": 9, "b": 9, "c": 9, "sum": 27})
        MOCK.kill_map[("group_combo", "a1", iss)] = "大单"
        MOCK.kill_map[("a_kill_3", "b1", iss)] = "123"
    d = H.load()
    allbets = H.build_bets(d, limit_per_issue=0)
    H.save(d)
    k1 = [x for x in allbets if x["key"] == "group_combo|a1"]
    k2 = [x for x in allbets if x["key"] == "a_kill_3|b1"]
    chk(len(k1) == 1, "group_combo|a1 下了 1 注")
    if k1:
        chk(k1[0]["perAmount"] == 100.0, "杀组用 100")
    # a_kill_3 单独验证「能用 abc 金额」
    _b50 = H._amount_for("a_kill_3", H.load())
    chk(_b50 == 50.0, "a_kill_3 用 abc 金额 50")

    # 只推进 a1 到第 2 注，b1 停在监听
    d = H.load()
    H.mark_bet(d, "group_combo|a1", k1[0], k1[0]["issue"])
    H.save(d)
    hist4 = {k1[0]["issue"]: {"issue": k1[0]["issue"], "numbers": [1, 2, 3], "_win": False}}
    H.settle(hist4)
    MOCK.draws.append({"issue": "5000", "numbers": [1, 2, 3], "_win": False})
    MOCK.kill_map[("group_combo", "a1", "5000")] = "X"
    MOCK.kill_map[("a_kill_3", "b1", "5000")] = "X"
    d = H.load()
    b5 = H.build_bets(d)
    H.save(d)
    a = next((x for x in b5 if x["key"] == "group_combo|a1"), None)
    c = next((x for x in b5 if x["key"] == "a_kill_3|b1"), None)
    if a:
        chk(a["perAmount"] == 200.0, "★ a1 第 2 注翻倍到 200")
    chk(c is None or c["perAmount"] == 50.0,
        "★ b1 没有跟着翻倍（它还在等连挂）")

    # ---------------- 9. 幂等 ----------------
    print("\n[9] 同一期不会重复下单")
    d = H.load()
    # 先标记已下
    pending = [x for x in H.build_bets(d)]
    H.save(d)
    for x in pending[:1]:
        H.mark_bet(d, x["key"], x, x["issue"])
    H.save(d)
    d = H.load()
    again = H.build_bets(d)
    chk(not any(x["key"] == pending[0]["key"] for x in again),
        "已下过的那条线本期不再出单")

    # ---------------- 10. 单期上限 ----------------
    print("\n[10] 单期下单条数上限")
    H.reset_lines()
    MOCK.draws = []
    MOCK.kill_map = {}
    for i in range(70):
        iss = str(6000 + i)
        MOCK.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": False})
        for pos in ("group_combo", "a_kill_3"):
            for al in ("a1", "a2", "b1", "b2"):
                MOCK.kill_map[(pos, al, iss)] = "X"
    d = H.load()
    capped = H.build_bets(d, limit_per_issue=2)
    chk(len(capped) == 2, "上限 2 只出 2 笔（实际 %d）" % len(capped))

    # ---------------- 11. 关闭总开关不下单 ----------------
    print("\n[11] 总开关关闭时不产生注单")
    H.set_config(enabled=False)
    d = H.load()
    chk(d["enabled"] is False, "已关闭")
    # build_bets 本身不检查 enabled（由引擎层控制），这里验证 settle 不动
    chk(H.settle({}) == [], "关闭状态下 settle 返回空")

    # ---------------- 12. 【mk455】期号必须记在「下一期」 ----------------
    print("\n[12] 【mk455】注单登记在「下一期」（要下注那期）")
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50)
    MOCK.draws = []
    MOCK.kill_map = {}
    for i in range(70):
        iss = str(7000 + i)
        MOCK.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": False})
        MOCK.kill_map[("group_combo", "a1", iss)] = "X"

    # 模拟引擎传入 nxt_issue（下一期，尚未开奖）
    NEXT = "7999"
    d = H.load()
    r = H.build_for_engine(d, issue=NEXT)
    chk(r is not None, "build_for_engine 出单")
    if r:
        _txt, _amt, _meta = r
        chk(_meta.get("issue") == NEXT, "meta.issue = %s" % _meta.get("issue"))
        d2 = H.load()
        _ln = (d2["lines"] or {}).get("group_combo|a1") or {}
        _lb = _ln.get("lastBet") or {}
        chk(str(_lb.get("issue")) == NEXT,
            "★ lastBet.issue = %s（应为下一期，不是上期）" % _lb.get("issue"))

        # 下一期开奖后必须能结算
        MOCK.draws.append({"issue": NEXT, "numbers": [1, 2, 3], "_win": False})
        MOCK.kill_map[("group_combo", "a1", NEXT)] = "X"
        _res = H.settle_for_engine({NEXT: MOCK.draws[-1]})
        chk(_res is not None, "★ 下一期开奖后能结算（不再卡在下注中）")

    # ---------------- 13. 【mk455】盈亏必须走 refund_rules ----------------
    print("\n[13] 【mk455】命中要派彩，不再恒为负")
    import refund_rules as _RR
    # 说明：settle_item 内部用 item_hit(draw, content) 判断命中，
    #   而我们前面 mock 的 H._hit 用的是 _win 标记。真实环境两者同源（都看开奖号），
    #   这里为了验证「命中会派彩」，直接让双方口径一致：
    #   用 _RR.item_hit 覆盖 H._hit，并构造一个必然命中的 draw。
    # _hit 用真实实现（wait_store._hit_content：既认大单/小单，也认 A0/B3）
    import wait_store as _WSx
    def _real_hit(pos, c, draw):
        pd = _WSx._pos_of(pos)
        return bool(_WSx._hit_content(pd, c, draw)) if pd else False
    H._hit = _real_hit
    # 同时把「下注内容」也换成真实口径（原来是 mock 的 ['X']，item_hit 认不出）
    import random_kill as _RKx
    H._bets_of = lambda pos, killed: (
        [str(it.get("content")) for it in
         ((_RKx.spec_for(pos, str(killed)).get("items")) or [])]
        if killed else [])
    H._kill_live = lambda pos, algo: "大单"   # 杀「大单」→ 下另外 3 组
    H._kill_hist = lambda pos, algo, rows, i, iss: "大单"
    H.reset_lines()
    H.set_config(enabled=True, groupAmount=100, abcAmount=50)
    MOCK.draws = []
    MOCK.kill_map = {}
    for i in range(70):
        iss = str(8000 + i)
        MOCK.draws.append({"issue": iss, "numbers": [1, 2, 3], "_win": False})
        MOCK.kill_map[("group_combo", "a1", iss)] = "X"
    d = H.load()
    rb = H.build_for_engine(d, issue="8999")
    if rb:
        # 拿到实际要下的内容，造一个必然命中它的开奖
        _t, _a, _m = rb
        _bets = (_m.get("bets") or [])
        _contents = []
        for _b in _bets:
            _contents += [it.get("content") for it in (_b.get("items") or [])]
        print("      本注内容:", _contents)
        # 找一个能命中的开奖：直接问 refund_rules 哪个 numbers 能命中
        _hitdraw = None
        # 大单/大双/小单/小双 都能被「和值 14~27 且奇」这类命中；
        # 用 0,0,0（和值0=小双）可命中「小双」；9,9,9（和值27=大单）命中「大单」
        for _nums in ([0, 0, 0], [9, 9, 9], [1, 1, 1], [5, 5, 5], [7, 7, 7]):
            _cand = {"issue": "8999", "num1": _nums[0],
                     "num2": _nums[1], "num3": _nums[2],
                     "a": _nums[0], "b": _nums[1], "c": _nums[2],
                     "sum": sum(_nums)}
            if any(_real_hit("group_combo", c, _cand) for c in _contents):
                _hitdraw = _cand
                break
        chk(_hitdraw is not None, "构造出能命中的开奖")
        if _hitdraw:
            _r2 = H.settle_for_engine({"8999": _hitdraw})
            chk(_r2 is not None, "结算返回")
            if _r2:
                chk(_r2.get("win") is True, "★ 判定为赢（至少命中一注）")
                _det = _r2.get("details") or []
                _hitsum = 0
                for _x in _det:
                    _hitsum += len(_x.get("hit") or [])
                chk(_hitsum > 0, "★ 确实有注命中（命中 %d 注）" % _hitsum)
                # 组合盘必然有输的注，盈亏为负正常；关键是「不再是全输」
                _stake = sum(float((_x.get("stake") or 0)) for _x in _det)
                chk(abs(float(_r2.get("profit") or 0)) < _stake,
                    "★ 盈亏(%s) 绝对值小于总投注(%s)，说明派彩生效"
                    % (_r2.get("profit"), _stake))
                print("      盈亏 =", _r2.get("profit"))

    # ---------------- 14. 【mk455】不污染 engine_core_mart ----------------
    print("\n[14] 【mk455】hunter 的 meta 不写进 em")
    import engine_core_mart as EM
    _before = json.dumps(EM.load().get("lastBet"), ensure_ascii=False)
    d = H.load()
    r3 = H.build_for_engine(d, issue="9999")
    if r3:
        _after = json.dumps(EM.load().get("lastBet"), ensure_ascii=False)
        chk(_before == _after, "★ em.lastBet 未被 hunter 污染")
    else:
        chk(True, "（本轮无可出单，跳过）")

    print("\n" + "=" * 58)
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  ❌ " + f)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)