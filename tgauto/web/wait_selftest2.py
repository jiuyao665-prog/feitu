# -*- coding: utf-8 -*-
"""wait_store 触发链路自测（注入可控连败序列，不依赖网络/实时杀值）。"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wait_store as W

SEQ = {"list": []}


def fake_recent(algo, position, rpos, allitems, rows, limit=60):
    return list(SEQ["list"])


def fake_live(d, with_preview=True):
    """固定「杀大 → 下小」，便于结算验证。"""
    return ["小"], "大", ["stub"]


def mk(**kw):
    d = W._blank()
    d["enabled"] = True          # build() 要求模块已开启
    d.update(kw)
    return W._clamp(d)


def run_advance(d):
    W._recent_results = fake_recent
    return W._advance(d, rows=[{"issue": "1"}], log=None)


def case_trigger_flow():
    # 连败 2 次，N=3 → 还在监听
    SEQ["list"] = [("100", False), ("101", True), ("102", True)]
    d = mk(triggerLose=3, maxWin=5, position="bs", amount=100)
    run_advance(d)
    assert d["state"]["phase"] == W.PHASE_LISTEN, d["state"]
    assert d["state"]["failStreak"] == 2, d["state"]["failStreak"]
    print("OK 连败 2 < N=3 → 继续监听（failStreak=2）")

    # 再加一次失败 → 达到 3 → 开始下注
    SEQ["list"] = [("101", True), ("102", True), ("103", True)]
    run_advance(d)
    assert d["state"]["phase"] == W.PHASE_BET, d["state"]
    assert d["state"]["winStreak"] == 0
    print("OK 连败达到 N=3 → 开始下注（phase=betting）")

    # 下注中：build 应出单（stub 掉实时杀值）
    W._live_items = fake_live
    out = W.build(d)
    assert out is not None, "下注中应出单"
    text, amt, meta = out
    print("   出单:", text, amt)
    assert text.startswith("小"), text

    # mark_sent → 结算：开 18（大双，含「大」不含「小」）→ 「小」输 → 停止
    W.mark_sent("200", meta, d)
    r = W._settle_core({"200": {"num1": 9, "num2": 9, "num3": 0, "sum": 18}}, None, d)
    assert r and r["win"] is False, r
    assert d["state"]["phase"] == W.PHASE_LISTEN, d["state"]
    assert d["state"]["failStreak"] == 0 and d["state"]["winStreak"] == 0
    assert d["state"]["resetAfterIssue"] == "200"
    print("OK 下注中输 1 次 → 停止下注并清零计数")

    # 停止后即使历史「最近仍连挂」也不能用旧的连败立刻重触发
    SEQ["list"] = [("198", True), ("199", True), ("200", True)]
    run_advance(d)
    assert d["state"]["phase"] == W.PHASE_LISTEN, "清零点应阻断旧连败"
    print("OK 停手后旧连败不计入新监听（清零点生效）")

    # 清零点之后的新连败才重新计数
    SEQ["list"] = [("200", True), ("201", True), ("202", True)]
    run_advance(d)
    assert d["state"]["failStreak"] == 2, d["state"]["failStreak"]
    assert d["state"]["phase"] == W.PHASE_LISTEN
    print("OK 清零点之后重新累计（failStreak=2）")

    SEQ["list"] = [("201", True), ("202", True), ("203", True)]
    run_advance(d)
    assert d["state"]["phase"] == W.PHASE_BET, d["state"]
    print("OK 第二轮连败达到 N=3 → 再次开始下注")


def case_win_path():
    W._live_items = fake_live
    SEQ["list"] = [("300", True), ("301", True)]
    d = mk(triggerLose=2, maxWin=3, position="bs", amount=100)
    run_advance(d)
    assert d["state"]["phase"] == W.PHASE_BET

    # 连赢到 M=3 → 停止
    for i in range(3):
        out = W.build(d)
        assert out is not None
        text, amt, meta = out
        W.mark_sent(400 + i, meta, d)
        # 开 3（小单）→ 含「小」→ 赢
        r = W._settle_core({str(400 + i): {"num1": 1, "num2": 1, "num3": 1,
                                          "sum": 3}}, None, d)
        assert r and r["win"] is True, r
        print("   赢第%d次 → winStreak=%d phase=%s" % (
            i + 1, d["state"]["winStreak"], d["state"]["phase"]))
    assert d["state"]["phase"] == W.PHASE_LISTEN
    assert d["state"]["winStreak"] == 0 and d["state"]["failStreak"] == 0
    print("OK 连赢达到 M=3 → 停止下注并清零计数")


def case_win_below_m():
    W._live_items = fake_live
    SEQ["list"] = [("500", True), ("501", True)]
    d = mk(triggerLose=2, maxWin=5, position="bs", amount=100)
    run_advance(d)
    for i in range(4):
        out = W.build(d)
        text, amt, meta = out
        W.mark_sent(600 + i, meta, d)
        W._settle_core({str(600 + i): {"num1": 1, "num2": 1, "num3": 1,
                                       "sum": 3}}, None, d)
    assert d["state"]["phase"] == W.PHASE_BET, d["state"]
    assert d["state"]["winStreak"] == 4
    print("OK 连赢 4 < M=5 → 继续下注中")


if __name__ == "__main__":
    case_trigger_flow()
    case_win_path()
    case_win_below_m()
    print("\nALL PASS (trigger chain)")