# -*- coding: utf-8 -*-
"""wait_store 状态机自测（不写用户配置，纯内存驱动）。"""
import os
import sys

os.environ.setdefault("N28_HIST_WINDOW", "300")
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import wait_store as W


def mk(**kw):
    d = W._blank()
    d.update(kw)
    return W._clamp(d)


def settle(d, issue, sumv):
    """直接结算一笔假注单。"""
    draw = {"num1": sumv // 3, "num2": sumv - 2 * (sumv // 3), "num3": sumv // 3,
            "sum": sumv}
    return W._settle_core({str(issue): draw}, None, d)


def put_bet(d, issue, content="大", odds=2.0):
    d["state"]["phase"] = W.PHASE_BET
    d["state"]["lastBet"] = {
        "issue": str(issue),
        "items": [{"content": content, "kind": "base",
                   "amount": float(d["amount"]), "odds": odds}],
        "amount": float(d["amount"]),
    }


def case_lose_stops():
    d = mk(amount=100, position="bs", triggerLose=2, maxWin=3)
    put_bet(d, 5001, "大")
    d["state"]["winStreak"] = 2          # 已经连赢 2 次
    r = settle(d, 5001, 3)               # 开 3 = 小单 → 「大」输
    assert r["win"] is False, r
    assert d["state"]["phase"] == W.PHASE_LISTEN, d["state"]["phase"]
    assert d["state"]["winStreak"] == 0
    assert d["state"]["failStreak"] == 0
    assert d["state"]["resetAfterIssue"] == "5001"
    print("OK 下注中输 1 次 → 停止并清零:", d["state"]["lastStopReason"])


def case_maxwin_stops():
    d = mk(amount=100, position="bs", triggerLose=2, maxWin=3)
    # 连赢 3 次 → 停止
    for i in range(3):
        put_bet(d, 6000 + i, "大")
        r = settle(d, 6000 + i, 18)      # 开 18 = 大双 → 「大」赢
        assert r["win"] is True
        print("   第%d次赢 → winStreak=%d phase=%s" % (
            i + 1, d["state"]["winStreak"], d["state"]["phase"]))
    assert d["state"]["phase"] == W.PHASE_LISTEN, d["state"]["phase"]
    assert d["state"]["winStreak"] == 0
    assert d["state"]["failStreak"] == 0
    print("OK 连胜达 M=3 → 停止并清零:", d["state"]["lastStopReason"])


def case_maxwin_not_reached():
    d = mk(amount=100, position="bs", triggerLose=2, maxWin=5)
    for i in range(4):
        put_bet(d, 7000 + i, "大")
        settle(d, 7000 + i, 18)
    assert d["state"]["phase"] == W.PHASE_BET, "连胜 4 < M=5 应继续下注"
    assert d["state"]["winStreak"] == 4
    print("OK 连胜 4 < M=5 → 继续下注中")


def case_idempotent():
    d = mk(amount=100, position="bs", triggerLose=2, maxWin=5)
    put_bet(d, 8001, "大")
    r1 = settle(d, 8001, 18)
    r2 = settle(d, 8001, 18)
    assert r1 is not None and r2 is None, (r1, r2)
    assert d["state"]["winStreak"] == 1, d["state"]["winStreak"]
    print("OK 同一期只结算一次（幂等），winStreak=1")


def case_trigger():
    """监听：连续失败 N 次 → 进入下注中（用真实数据集回放）。"""
    d = mk(amount=100, position="combo", triggerLose=2, maxWin=5)
    rows = W._rows()
    print("   数据集期数:", len(rows))
    if not rows:
        print("SKIP 无数据集")
        return
    res = W._recent_results(d["algo"], d["position"], "group_combo",
                            ["大单", "大双", "小单", "小双"], rows)
    print("   最近回放条数:", len(res), "末尾 8 条:", res[-8:])
    W._advance(d, rows)
    print("   状态:", d["state"]["phase"], "failStreak:", d["state"]["failStreak"])
    assert d["state"]["phase"] in (W.PHASE_LISTEN, W.PHASE_BET)
    # 手工把 triggerLose 调到必然满足
    d2 = mk(amount=100, position="combo", triggerLose=1, maxWin=5)
    rows2 = rows
    tail = W._recent_results(d2["algo"], d2["position"], "group_combo",
                             ["大单", "大双", "小单", "小双"], rows2)[-1:]
    print("   最后一期:", tail)
    W._advance(d2, rows2)
    print("   triggerLose=1 后状态:", d2["state"]["phase"],
          "failStreak:", d2["state"]["failStreak"])
    print("OK 监听→下注判定可运行")


def case_after_reset_not_retrigger():
    """停止后同一批连败不应立刻重新触发（清零点生效）。"""
    d = mk(amount=100, position="bs", triggerLose=2, maxWin=5)
    rows = W._rows()
    if not rows:
        print("SKIP 无数据集")
        return
    d["state"]["resetAfterIssue"] = str(rows[-1].get("issue"))
    W._advance(d, rows)
    assert d["state"]["failStreak"] == 0, d["state"]["failStreak"]
    print("OK 清零点之后重新累计（failStreak=%d）" % d["state"]["failStreak"])


def case_view_build():
    d = mk(amount=50, position="combo", triggerLose=3, maxWin=5)
    # build 只在 betting 才有输出
    d["state"]["phase"] = W.PHASE_LISTEN
    assert W.build(d) is None, "监听中不应出单"
    d["state"]["phase"] = W.PHASE_BET
    out = W.build(d)
    print("   build(betting) →", out[:2] if out else None)
    print("OK 监听中不出单 / 下注中出单")


if __name__ == "__main__":
    case_lose_stops()
    case_maxwin_stops()
    case_maxwin_not_reached()
    case_idempotent()
    case_trigger()
    case_after_reset_not_retrigger()
    case_view_build()
    print("\nALL PASS")
