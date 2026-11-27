#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_chase_double.py —— 【mk465】「输了不翻倍」修复验证

用户反馈（很久的老问题）：
    「咋连挂才翻倍 / 为啥不挂一把就翻倍」
    「当时挂了一把，第二把不翻倍」

根因（两个 bug 叠加）：
  bug1 结算读「全局 chase」，出单却用「任务级 chase」
       bet_store 第 615 行注释早已写明：任务级才有 amount/chase，
       全局仅历史兼容。但 _settle_core 里一直 `ch = d.get("chase")`。
       实测 LSNBV：全局 chase.enabled=False，任务「组合盘」=True
       → 出单按任务级算了 2 倍，结算看到全局 False → level 归零 → 下一注回到基础额。

  bug2 结算改的是「全局 st["level"]」，出单读的是「任务级 t["state"]["level"]」
       两套档位互不相通，只改全局等于没改。

修复：
  1) 新增 _chase_of_task()：按 taskId/taskName 定位注单所属任务的 chase
  2) 新增 _task_of_bet()  + _set_task_level()：把新档位写回任务级 state
  3) mark_sent() 保留 taskId/taskName，让结算能精确定位任务
"""
import copy
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="chase_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import bet_store as BS          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def make_cfg(global_on, task_on, factor=2.0, max_level=5, amount=100.0):
    """构造配置：全局 chase 与任务级 chase 可以不同（这正是 bug 场景）。"""
    return {
        "enabled": True,
        "perBet": 100.0,
        "chase": {"enabled": global_on, "factor": factor,
                  "maxLevel": max_level, "maxStake": 0.0, "resetOnHit": True},
        "tasks": [{
            "id": "bt-combo", "key": "combo", "name": "组合盘",
            "enabled": True, "mode": "kill", "algo": "rate100",
            "amount": amount,
            "chase": {"enabled": task_on, "factor": factor,
                      "maxLevel": max_level, "maxStake": 0.0, "resetOnHit": True},
            "state": {"level": 0, "bets": 0, "lose": 0, "profit": 0.0,
                      "histProfit": 0.0, "hits": 0, "lastStopReason": None,
                      "startedAt": None},
        }],
        "state": {"status": "running", "level": 0, "bets": 0, "lose": 0,
                  "totalBet": 0.0, "profit": 0.0, "histProfit": 0.0,
                  "hits": 0, "lastBet": None, "lastResult": None},
    }


def settle_once(d, win):
    """模拟一次结算：直接调用内部函数，避免依赖开奖源。"""
    lb = d["state"].get("lastBet") or {}
    ch = BS._chase_of_task(d, lb)
    t = BS._task_of_bet(d, lb)
    st = d["state"]
    if win:
        st["lose"] = 0
        if (not ch.get("enabled")) or ch.get("resetOnHit", True):
            st["level"] = 0
            BS._set_task_level(t, 0)
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        if ch.get("enabled"):
            ml = int(ch.get("maxLevel") or 0)
            cur = int(st.get("level") or 0) + 1
            nl = min(cur, ml) if ml > 0 else 0
            st["level"] = nl
            BS._set_task_level(t, nl)
        else:
            st["level"] = 0
            BS._set_task_level(t, 0)
    return ch, t


def main():
    print("隔离目录:", TMP)

    # ---------- 1. bug 场景：全局关、任务开 ----------
    print("\n[1] 核心场景：全局 chase=关，任务 chase=开")
    d = make_cfg(global_on=False, task_on=True, amount=100.0)
    d["state"]["lastBet"] = {
        "issue": "1001", "amount": 100.0,
        "items": [{"group": "combo", "label": "组合盘",
                   "taskId": "bt-combo", "taskName": "组合盘",
                   "content": "大双", "kind": "combo",
                   "amount": 100.0, "odds": 4.7}],
    }
    ch, t = settle_once(d, win=False)
    chk(ch.get("enabled") is True,
        "★ 取到的是「任务级」chase（enabled=True），不是全局的 False")
    chk(t is not None and t.get("id") == "bt-combo",
        "★ 正确定位到任务 bt-combo")
    chk(int(d["state"]["level"]) == 1,
        "全局档位升到 1（实际 %s）" % d["state"]["level"])
    chk(int(t["state"]["level"]) == 1,
        "★ 任务档位也升到 1（实际 %s）— 出单金额读的是它" % t["state"]["level"])

    # 场景：第二注金额应该翻倍
    per2 = BS._task_amount(d, t)
    chk(abs(per2 - 200.0) < 0.01,
        "★ 第二注金额 = %.2f（100 × 2，正确翻倍）" % per2)

    # 再输一次 → 4 倍
    settle_once(d, win=False)
    per3 = BS._task_amount(d, t)
    chk(abs(per3 - 400.0) < 0.01,
        "★ 第三注金额 = %.2f（100 × 2² = 400）" % per3)

    # ---------- 2. 赢了回基础档 ----------
    print("\n[2] 赢了 → 档位归零，金额回基础")
    settle_once(d, win=True)
    per4 = BS._task_amount(d, t)
    chk(int(t["state"]["level"]) == 0, "任务档位归零")
    chk(abs(per4 - 100.0) < 0.01, "★ 金额回到 100.00（实际 %.2f）" % per4)

    # ---------- 3. maxLevel 封顶 ----------
    print("\n[3] maxLevel 封顶（防爆）")
    d2 = make_cfg(global_on=False, task_on=True, max_level=2, amount=100.0)
    d2["state"]["lastBet"] = {
        "issue": "2001", "amount": 100.0,
        "items": [{"taskId": "bt-combo", "group": "combo", "amount": 100.0}],
    }
    t2 = d2["tasks"][0]
    for i in range(5):
        settle_once(d2, win=False)
    chk(int(t2["state"]["level"]) == 2,
        "连输 5 次后档位停在 maxLevel=2（实际 %s）" % t2["state"]["level"])
    chk(abs(BS._task_amount(d2, t2) - 400.0) < 0.01,
        "金额封顶在 400.00（100 × 2²）")

    # ---------- 4. 任务 chase 关闭时不倍投 ----------
    print("\n[4] 任务 chase=关 → 不翻倍（按配置走）")
    d3 = make_cfg(global_on=True, task_on=False, amount=100.0)
    d3["state"]["lastBet"] = {
        "issue": "3001", "amount": 100.0,
        "items": [{"taskId": "bt-combo", "group": "combo", "amount": 100.0}],
    }
    t3 = d3["tasks"][0]
    settle_once(d3, win=False)
    chk(int(t3["state"]["level"]) == 0,
        "任务 chase 关 → 档位不升（实际 %s）" % t3["state"]["level"])
    chk(abs(BS._task_amount(d3, t3) - 100.0) < 0.01,
        "金额保持 100.00（用户没开倍投就不该翻倍）")

    # ---------- 5. 定位任务的各条路径 ----------
    print("\n[5] 任务定位（taskId / label / 单任务兜底）")
    d4 = make_cfg(False, True)
    # 通过 taskId
    lb_id = {"items": [{"taskId": "bt-combo"}]}
    chk(BS._task_of_bet(d4, lb_id) is d4["tasks"][0], "按 taskId 定位 ✓")
    # 通过 label
    lb_lb = {"items": [{"label": "组合盘"}]}
    chk(BS._task_of_bet(d4, lb_lb) is d4["tasks"][0], "按 label 定位 ✓")
    # 通过 group=key
    lb_g = {"items": [{"group": "combo"}]}
    chk(BS._task_of_bet(d4, lb_g) is d4["tasks"][0], "按 group=key 定位 ✓")
    # 空注单 + 单任务 → 兜底
    chk(BS._task_of_bet(d4, {"items": []}) is d4["tasks"][0],
        "空注单 + 只有一条任务 → 兜底命中 ✓")

    # ---------- 6. mark_sent 保留 taskId ----------
    print("\n[6] mark_sent 保留 taskId/taskName")
    d5 = make_cfg(False, True)
    meta = {"items": [{"group": "combo", "label": "组合盘",
                       "taskId": "bt-combo", "taskName": "组合盘",
                       "content": "大双", "kind": "combo",
                       "amount": 100.0, "odds": 4.7}],
            "amount": 100.0, "level": 0, "perAmount": 100.0}
    BS.mark_sent("9001", meta, d=d5)
    lb5 = d5["state"]["lastBet"]
    it5 = (lb5.get("items") or [{}])[0]
    chk(it5.get("taskId") == "bt-combo",
        "★ lastBet.items 带 taskId（修复前被丢弃）")
    chk(it5.get("taskName") == "组合盘", "lastBet.items 带 taskName")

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