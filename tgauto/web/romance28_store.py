# -*- coding: utf-8 -*-
"""2.8 伺机而动（mk315）

原理
----
2.8 模式（满赔 2.8 盘口）有「返本金」规则：
   和值 13/14、对子、顺子、豹子 —— 这四类开出来时，注单只退本金，不输不赢。

所以这四类可以理解为「白玩一期」，真正决定输赢的只有「杂」（其余开奖）。

伺机逻辑（用户口径）
--------------------
  监听中 → 连续 N 次都是「杂」 → 开始下注
  下注中 → 一旦开出回本类型（13/14/对子/顺子/豹子）→ 停止，回到监听

下注内容：2.8 盘口的高赔组合（大单 6.31 / 小双 6.31 等），用户自选。

配置：romance28_config.json（多用户隔离）
"""

import json
import os
import time

try:
    import user_ctx as _uc
except Exception:
    _uc = None

try:
    import betfmt
except Exception:
    betfmt = None

HERE = os.path.dirname(os.path.abspath(__file__))

# 2.8 盘口的可选下注项（高赔组合优先）
BET_OPTIONS = [
    {"key": "大单", "odds": 6.31},
    {"key": "小双", "odds": 6.31},
    {"key": "大双", "odds": 6.77},
    {"key": "小单", "odds": 6.77},
]

MAX_TRIGGER = 50          # 连开次数上限
PHASE_LISTEN = "listening"
PHASE_BET = "betting"


def _store():
    """当前用户的配置文件路径"""
    try:
        if _uc is not None:
            p = _uc.user_path("romance28_config.json")
            if p:
                return p
    except Exception:
        pass
    return os.path.join(HERE, "romance28_config.json")


# ---------------------------------------------------------------------------
# 返本判定
# ---------------------------------------------------------------------------
def is_refund_draw(draw):
    """【核心】这一期是否属于「2.8 返本类型」= 13/14 / 对子 / 顺子 / 豹子。
    返回 (bool, 原因)。口径与 ev_store.refund_hit 保持一致（顺子含环绕）。
    """
    try:
        a = int(draw.get("num1"))
        b = int(draw.get("num2"))
        c = int(draw.get("num3"))
    except Exception:
        return False, ""
    s = a + b + c
    vs = sorted((a, b, c))

    # 1) 和值 13 / 14
    if s in (13, 14):
        return True, "和值%d" % s
    # 2) 豹子（三个一样）
    if len({a, b, c}) == 1:
        return True, "豹子"
    # 3) 对子（恰好两个一样）
    if len({a, b, c}) == 2:
        return True, "对子"
    # 4) 顺子（含环绕：890 / 190 也算）
    _s = set(vs)
    if _s == {0, 8, 9} or _s == {0, 1, 9}:
        return True, "顺子"
    if vs[1] - vs[0] == 1 and vs[2] - vs[1] == 1:
        return True, "顺子"
    return False, ""


def is_misc_draw(draw):
    """是否为「杂」= 不属于任何返本类型"""
    hit, _why = is_refund_draw(draw)
    return not hit


# ---------------------------------------------------------------------------
# 结构
# ---------------------------------------------------------------------------
def _blank_state():
    return {
        "phase": PHASE_LISTEN,     # listening / betting
        "miscStreak": 0,           # 监听中：已连续开了几次杂
        "roundBets": 0,            # 本轮已下注期数
        "bets": 0,                 # 累计下注期数
        "refunds": 0,              # 累计遇到回本次数
        "profit": 0.0,             # 本次会话盈亏
        "histProfit": 0.0,         # 历史盈亏
        "totalBet": 0.0,
        "lastDraw": None,          # 最近一期开奖 {issue,sum,isRefund,why}
        "lastStopReason": None,
        "startedAt": None,
        "pendingSettle": [],       # 待结算注单（防丢）
    }


def _blank():
    return {
        "enabled": False,
        "amount": 100.0,           # 每注金额
        "trigger": 3,              # 连开几次「杂」才下注
        "betOn": "大单",           # 下注内容（2.8 高赔组合）
        "state": _blank_state(),
    }


def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in ("enabled", "amount", "trigger", "betOn"):
                if k in raw:
                    d[k] = raw[k]
            if isinstance(raw.get("state"), dict):
                d["state"].update({k: v for k, v in raw["state"].items()
                                   if k in d["state"]})
    except Exception:
        pass
    return d


def save(d):
    try:
        p = _store()
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False


def _clamp(d):
    try:
        d["amount"] = round(max(0.0, float(d.get("amount") or 0)), 2)
    except Exception:
        d["amount"] = 100.0
    try:
        d["trigger"] = max(1, min(MAX_TRIGGER, int(d.get("trigger") or 3)))
    except Exception:
        d["trigger"] = 3
    if d.get("betOn") not in [o["key"] for o in BET_OPTIONS]:
        d["betOn"] = "大单"
    d["enabled"] = bool(d.get("enabled"))
    return d


# ---------------------------------------------------------------------------
# 状态机：喂入最新开奖
# ---------------------------------------------------------------------------
def feed_draw(d, draw):
    """【核心】把最新一期开奖喂进状态机，推进监听/下注状态。
    返回 dict 描述本次发生了什么。
    """
    st = d.setdefault("state", _blank_state())
    out = {"changed": False, "action": "none", "why": ""}
    if not draw:
        return out

    issue = str(draw.get("issue") or draw.get("qishu") or "")
    if st.get("lastDraw") and str(st["lastDraw"].get("issue") or "") == issue:
        return out                                  # 同一期不重复处理

    refund, why = is_refund_draw(draw)
    try:
        s = int(draw.get("sum"))
    except Exception:
        s = sum(int(draw.get(k) or 0) for k in ("num1", "num2", "num3"))

    st["lastDraw"] = {
        "issue": issue, "sum": s,
        "isRefund": bool(refund), "why": why or "杂",
        "ts": int(time.time()),
    }
    out["changed"] = True

    if refund:
        # —— 回本类型：停止下注，回到监听 ——
        st["refunds"] = int(st.get("refunds") or 0) + 1
        if st.get("phase") == PHASE_BET:
            st["phase"] = PHASE_LISTEN
            st["roundBets"] = 0
            st["lastStopReason"] = "开出%s，本轮结束" % (why or "回本")
            out["action"] = "stop"
            out["why"] = st["lastStopReason"]
        st["miscStreak"] = 0
    else:
        # —— 杂：累计连开次数，够了就开注 ——
        st["miscStreak"] = int(st.get("miscStreak") or 0) + 1
        if st.get("phase") != PHASE_BET:
            trig = int(d.get("trigger") or 3)
            if st["miscStreak"] >= trig:
                st["phase"] = PHASE_BET
                st["roundBets"] = 0
                st["lastStopReason"] = None
                if not st.get("startedAt"):
                    st["startedAt"] = int(time.time())
                out["action"] = "start"
                out["why"] = "连开 %d 次杂，开始下注" % st["miscStreak"]
    return out


def should_bet(d):
    """当前这一期是否应该出单。返回 (bool, reason)"""
    if not d.get("enabled"):
        return False, "未开启"
    st = d.get("state") or {}
    if st.get("phase") != PHASE_BET:
        return False, "监听中（连开 %d/%d 次杂）" % (
            int(st.get("miscStreak") or 0), int(d.get("trigger") or 3))
    try:
        amt = float(d.get("amount") or 0)
    except Exception:
        amt = 0.0
    if amt <= 0:
        return False, "金额为 0"
    return True, "下注中"


def bet_item(d):
    """当前应下的注单（单注）"""
    bet_on = d.get("betOn") or "大单"
    kind = "combo"
    odds = 0.0
    for o in BET_OPTIONS:
        if o["key"] == bet_on:
            odds = o["odds"]
            break
    return {
        "group": "r28", "label": "2.8伺机", "taskId": "r28",
        "taskName": "2.8伺机", "content": bet_on, "kind": kind,
        "amount": round(float(d.get("amount") or 0), 2),
        "odds": odds,
    }


# ---------------------------------------------------------------------------
# 视图
# ---------------------------------------------------------------------------
def view():
    d = _clamp(load())
    st = d.get("state") or _blank_state()
    ok, reason = should_bet(d)
    ld = st.get("lastDraw") or {}

    # 供前端显示：最近 20 期是不是「杂」
    recent = []
    try:
        # n28_engine 在上级目录（api.py 启动时会加进 path，单独跑时要补）
        import sys as _sys
        _parent = os.path.dirname(HERE)
        if _parent not in _sys.path:
            _sys.path.insert(0, _parent)
        import n28_engine as E
        rows = E.load_dataset()[-20:]
        for r in rows:
            # 数据集字段名是 a/b/c/s（不是 num1/num2/num3/sum）
            _a = r.get("num1", r.get("a"))
            _b = r.get("num2", r.get("b"))
            _c = r.get("num3", r.get("c"))
            _sum = r.get("sum", r.get("s"))
            _hit, _w = is_refund_draw({
                "num1": _a, "num2": _b, "num3": _c, "sum": _sum,
            })
            recent.append({
                "issue": str(r.get("issue") or r.get("qishu") or ""),
                "sum": _sum,
                "refund": bool(_hit),
                "why": _w or "杂",
            })
    except Exception:
        recent = []

    return {
        "enabled": bool(d.get("enabled")),
        "amount": float(d.get("amount") or 0),
        "trigger": int(d.get("trigger") or 3),
        "betOn": d.get("betOn") or "大单",
        "options": BET_OPTIONS,
        "phase": st.get("phase") or PHASE_LISTEN,
        "miscStreak": int(st.get("miscStreak") or 0),
        "roundBets": int(st.get("roundBets") or 0),
        "bets": int(st.get("bets") or 0),
        "refunds": int(st.get("refunds") or 0),
        "profit": round(float(st.get("profit") or 0), 2),
        "histProfit": round(float(st.get("histProfit") or 0), 2),
        "totalBet": round(float(st.get("totalBet") or 0), 2),
        "lastDraw": ld or None,
        "lastStopReason": st.get("lastStopReason"),
        "willBet": bool(ok),
        "willBetReason": reason,
        "recent": recent,
    }


def apply_body(body, log=None):
    """处理前端 POST"""
    d = _clamp(load())
    st = d.setdefault("state", _blank_state())
    changed = []

    if "enabled" in body:
        want = bool(body["enabled"])
        if want != d.get("enabled"):
            d["enabled"] = want
            changed.append("开关→%s" % ("已开启" if want else "已关闭"))
            if not want:
                st["phase"] = PHASE_LISTEN
                st["miscStreak"] = 0
                st["roundBets"] = 0
    if "amount" in body:
        try:
            a = round(float(body["amount"]), 2)
            if a < 0:
                return False, "金额不能为负", view()
            if a != d.get("amount"):
                d["amount"] = a
                changed.append("每注→%s" % a)
        except Exception:
            return False, "金额格式无效", view()
    if "trigger" in body:
        try:
            t = int(body["trigger"])
            if t < 1:
                return False, "连开次数至少为 1", view()
            t = min(t, MAX_TRIGGER)
            if t != d.get("trigger"):
                d["trigger"] = t
                changed.append("连开→%d 次" % t)
        except Exception:
            return False, "连开次数无效", view()
    if "betOn" in body:
        v = str(body["betOn"] or "")
        if v not in [o["key"] for o in BET_OPTIONS]:
            return False, "未知下注项：%s" % v, view()
        if v != d.get("betOn"):
            d["betOn"] = v
            changed.append("下注→%s" % v)
    if body.get("reset"):
        st.update(_blank_state())
        changed.append("已复位")

    save(d)
    msg = "；".join(changed) if changed else "无改动"
    if log:
        log("2.8伺机：%s" % msg)
    return True, msg, view()


def reset_round(d):
    st = d.setdefault("state", _blank_state())
    st["phase"] = PHASE_LISTEN
    st["miscStreak"] = 0
    st["roundBets"] = 0
    st["lastStopReason"] = None
