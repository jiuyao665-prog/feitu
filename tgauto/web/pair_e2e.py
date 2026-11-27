# -*- coding: utf-8 -*-
"""特殊杀组 pair_store 单测（v2 · 杀组固定对接算法大厅）

规则：杀 XY → 下 [X'Y, Y']
    杀 小单 → 大单 + 双 ｜ 杀 小双 → 大双 + 单
    杀 大双 → 小双 + 单 ｜ 杀 大单 → 小单 + 双
金额：组合注与单双注分开设置；建议组合注 = 单双注 × 50%
杀组：固定取自「算法大厅」（group_combo 位置），本卡无手选
盘口 n32：大单/小双 = 6.5；大双/小单 = 7.0；单/双 = 3.2
"""
import os, sys, tempfile, json

sys.path.insert(0, "/sdcard/Download/tgauto/web")
sys.path.insert(0, "/sdcard/Download/tgauto")
import pair_store as PS

tmp = os.path.join(tempfile.gettempdir(), "pair_ut2.json")
if os.path.exists(tmp):
    os.remove(tmp)
PS.STORE = tmp

# 算法大厅打桩：空 = 大厅默认；各算法给一个固定杀组
_ALGO_MAP = {"": "小单", "cold": "小单", "hot": "大双", "flip": "小双", "streak": "大单"}
PS.algo_kill = lambda algo=None: _ALGO_MAP.get(algo or "", None)

P = F = 0
def ck(n, c, e=""):
    global P, F
    if c: P += 1; print(" PASS | %s" % n)
    else: F += 1; print(" FAIL | %s%s" % (n, (" | " + str(e)) if e else ""))

LOG = lambda *a, **k: None


def base(algo="", **kw):
    d = PS.load()
    d["enabled"] = True
    d["algo"] = algo
    d["betOE"] = 100.0
    d["betCombo"] = 50.0
    d["chase"] = {"enabled": False, "factor": 2, "maxLevel": 5, "maxStake": 0, "resetOnHit": True}
    d["state"]["level"] = 0
    d["state"]["lastBet"] = None
    for k, v in kw.items():
        d[k] = v
    PS.save(d)
    return d


# ============ 1) 映射规则（用户对照表，纯函数） ============
ck("杀小单 → 大单+双", PS.bets_of_kill("小单") == ["大单", "双"], PS.bets_of_kill("小单"))
ck("杀小双 → 大双+单", PS.bets_of_kill("小双") == ["大双", "单"], PS.bets_of_kill("小双"))
ck("杀大双 → 小双+单", PS.bets_of_kill("大双") == ["小双", "单"], PS.bets_of_kill("大双"))
ck("杀大单 → 小单+双", PS.bets_of_kill("大单") == ["小单", "双"], PS.bets_of_kill("大单"))
for k in PS.COMBOS:
    pr = PS.bets_of_kill(k)
    ck("往返 %s" % k, PS.kill_of_bets(pr[0], pr[1]) == k, (k, pr))
    cv = PS.covers(pr[0], pr[1])
    ck("覆盖 %s 为 3 且不含自身" % k, len(cv) == 3 and k not in cv, (k, cv))
ck("非法组返回 None", PS.bets_of_kill("中") is None and PS.bets_of_kill("小大") is None)

# ============ 2) 固定对接算法大厅（核心改动） ============
base()
ok, msg, view = PS.apply_body({"enabled": True}, log=LOG)
ck("开启成功（杀组来自大厅）", ok, msg)
ck("mode 恒为 kill", view["mode"] == "kill", view["mode"])
ck("algo 为空 = 跟随大厅默认", view["algo"] == "", view["algo"])
ck("algoName = 算法大厅默认", view["algoName"] == "算法大厅默认", view["algoName"])
ck("view.getAlgo = True", view.get("getAlgo") is True, view.get("getAlgo"))
ck("空 algo → 大厅默认杀小单 → 大单/50 双/100", view["betText"] == "大单/50 双/100", view["betText"])
ck("被杀组 killed=小单", view["killed"] == "小单", view["killed"])

ok, msg, view = PS.apply_body({"mode": "manual", "picks": ["大双"]}, log=LOG)
ck("传 mode=manual 不再切换（仍 kill）", view["mode"] == "kill", view["mode"])
ck("picks 不再是杀组来源（仍按大厅小单出注）", view["killed"] == "小单", view["killed"])
ck("apply_body 提示已忽略手选切换", "忽略" in msg or "无改动" in msg, msg)

d = PS.load()
d["mode"] = "manual"
PS.save(d)
ck("旧配置 mode=manual 被强制 kill", PS.load()["mode"] == "kill", PS.load()["mode"])

_keep = _ALGO_MAP[""]
_ALGO_MAP[""] = None
d = PS.load(); d["enabled"] = False; d["algo"] = ""; PS.save(d)
ok, msg, _ = PS.apply_body({"enabled": True}, log=LOG)
ck("大厅杀组取不到 → 拒开", (not ok) and "算法大厅" in msg, msg)
_ALGO_MAP[""] = _keep

ok, msg, _ = PS.apply_body({"algo": "nope"}, log=LOG)
ck("未知算法拦截", (not ok) and "未知" in msg, msg)

# ============ 3) 分开金额：出注 ============
base()
ok, msg, view = PS.apply_body({"enabled": True}, log=LOG)
ck("betOE 回填 100", abs(view["betOE"] - 100) < 0.01, view["betOE"])
ck("betCombo 回填 50", abs(view["betCombo"] - 50) < 0.01, view["betCombo"])
ck("注单 = 大单/50 双/100", view["betText"] == "大单/50 双/100", view["betText"])
ck("总额 = 150", abs(view["amountTotal"] - 150) < 0.01, view["amountTotal"])
ck("amountOE=100", abs(view["amountOE"] - 100) < 0.01, view["amountOE"])
ck("amountCombo=50", abs(view["amountCombo"] - 50) < 0.01, view["amountCombo"])

rc = view["ratioCheck"]
ck("ratioCheck.ok = True（正好 50%）", rc["ok"] is True, rc)
ck("ratioCheck.text 含「符合建议」", "符合建议" in rc["text"], rc["text"])
ck("ratioSuggest = 0.5", abs(view["ratioSuggest"] - 0.5) < 1e-9, view["ratioSuggest"])

base(betCombo=200.0)
ok, msg, view = PS.apply_body({"enabled": True}, log=LOG)
ck("组合注 200 / 单双注 100 → ok=False", view["ratioCheck"]["ok"] is False, view["ratioCheck"])
ck("提示含「建议组合注金额为单双注的 50%」",
   "建议" in view["ratioCheck"]["text"] and "50%" in view["ratioCheck"]["text"], view["ratioCheck"]["text"])
ck("note 里带建议提示", any("建议" in n for n in view["notes"]), view["notes"])
ck("hints 含建议说明", any("建议组合注" in h for h in view["hints"]), view["hints"])
ck("hints 含「分开设置」", any("分开设置" in h for h in view["hints"]), view["hints"])
ck("hints 说明杀组取自算法大厅", any("算法大厅" in h for h in view["hints"]), view["hints"])

ok, msg, view = PS.apply_body({"applySuggest": True}, log=LOG)
ck("applySuggest → 组合注变 50", abs(view["betCombo"] - 50) < 0.01, view["betCombo"])
ck("对齐后 ok = True", view["ratioCheck"]["ok"] is True, view["ratioCheck"])

# ============ 4) build 契约 ============
base()
text, amt, meta = PS.build()
ck("build 文案 大单/50 双/100", text == "大单/50 双/100", text)
ck("build 总额 150", abs(amt - 150) < 0.01, amt)
ck("meta.items 金额分别 50 / 100", [i["amount"] for i in meta["items"]] == [50.0, 100.0],
   [i["amount"] for i in meta["items"]])
ck("meta.amountCombo=50 / amountOE=100",
   abs(meta["amountCombo"] - 50) < 0.01 and abs(meta["amountOE"] - 100) < 0.01)
ck("meta.killed = 小单", meta["killed"] == "小单", meta["killed"])
ck("meta 说明含「算法大厅」", any("算法大厅" in n for n in meta["notes"]), meta["notes"])

# ============ 5) 结算 ============
PS.mark_sent("1001", meta)
r = PS.settle({"1001": {"sum": 15, "nbr": "1001"}}, log=LOG)
ck("开15(大单) → 命中组合注", r and r["win"] is True and r["hit"] == ["大单"], (r and r["win"], r and r["hit"]))
ck("盈亏 = 50×5.5 − 100 = +175", r and abs(r["profit"] - 175) < 0.01, r and r["profit"])

text, amt, meta = PS.build()
PS.mark_sent("1002", meta)
r = PS.settle({"1002": {"sum": 2, "nbr": "1002"}}, log=LOG)
ck("开2(双) → 命中单双注", r and r["win"] is True and r["hit"] == ["双"], (r and r["win"], r and r["hit"]))
ck("盈亏 = 100×2.2 − 50 = +170", r and abs(r["profit"] - 170) < 0.01, r and r["profit"])

text, amt, meta = PS.build()
PS.mark_sent("1003", meta)
r = PS.settle({"1003": {"sum": 1, "nbr": "1003"}}, log=LOG)
ck("开1(小单=被杀) → 全挂", r and r["win"] is False, r and r["win"])
ck("全挂盈亏 = −(50+100) = −150", r and abs(r["profit"] + 150) < 0.01, r and r["profit"])

print("     ---- 穷举：每个被杀组的必挂和值 + 其余 3 组命中（杀组由大厅给） ----")
smap = {"大单": 15, "大双": 14, "小单": 13, "小双": 12}
for k in PS.COMBOS:
    _ALGO_MAP[""] = k
    base()
    _t, _a, _m = PS.build()
    ck("大厅杀%s：注单含同下两注" % k, _m is not None and len(_m["items"]) == 2, _t)
    PS.mark_sent("Z1", _m)
    rr = PS.settle({"Z1": {"sum": smap[k], "nbr": "Z1"}}, log=LOG)
    ck("大厅杀%s：开%s(被杀) → 全挂，盈亏 −150" % (k, smap[k]),
       rr and rr["win"] is False and abs(rr["profit"] + 150) < 0.01, rr)
    hits = 0
    for c2, s2 in smap.items():
        if c2 == k:
            continue
        base()
        _t2, _a2, _m2 = PS.build()
        PS.mark_sent("Z2", _m2)
        rr2 = PS.settle({"Z2": {"sum": s2, "nbr": "Z2"}}, log=LOG)
        if rr2 and rr2["win"]:
            hits += 1
    ck("大厅杀%s：其余 3 组全部命中" % k, hits == 3, hits)
_ALGO_MAP[""] = "小单"

# ============ 6) 倍投 ============
base()
d = PS.load()
d["chase"] = {"enabled": True, "factor": 2, "maxLevel": 3, "maxStake": 0, "resetOnHit": True}
PS.save(d)
_t, _a, _m = PS.build()
ck("首档 大单/50 双/100 共150", _t == "大单/50 双/100" and abs(_a - 150) < 0.01, (_t, _a))
PS.mark_sent("2001", _m)
r = PS.settle({"2001": {"sum": 1, "nbr": "2001"}}, log=LOG)
ck("挂后 1 档", r and r["level"] == 1, r and r["level"])
ck("1 档单双注 200", abs(PS._amount_kind(PS.load(), PS.KIND_OE) - 200) < 0.01)
ck("1 档组合注 100", abs(PS._amount_kind(PS.load(), PS.KIND_COMBO) - 100) < 0.01)
_t, _a, _m = PS.build()
ck("1 档注单 大单/100 双/200 共300", _t == "大单/100 双/200" and abs(_a - 300) < 0.01, (_t, _a))
PS.mark_sent("2002", _m)
r = PS.settle({"2002": {"sum": 1, "nbr": "2002"}}, log=LOG)
ck("连挂 2 → 2 档", r and r["level"] == 2, r and r["level"])
_t, _a, _m = PS.build()
PS.mark_sent("2003", _m)
r = PS.settle({"2003": {"sum": 1, "nbr": "2003"}}, log=LOG)
ck("连挂 3 → 封顶 3 档", r and r["level"] == 3, r and r["level"])
ck("3 档单双注 800", abs(PS._amount_kind(PS.load(), PS.KIND_OE) - 800) < 0.01)
ck("3 档组合注 400", abs(PS._amount_kind(PS.load(), PS.KIND_COMBO) - 400) < 0.01)
_t, _a, _m = PS.build()
PS.mark_sent("2004", _m)
r = PS.settle({"2004": {"sum": 1, "nbr": "2004"}}, log=LOG)
ck("超上限仍保持 3 档", r and r["level"] == 3, r and r["level"])
_t, _a, _m = PS.build()
PS.mark_sent("2005", _m)
r = PS.settle({"2005": {"sum": 15, "nbr": "2005"}}, log=LOG)
ck("命中 → 档位归零", r and r["level"] == 0, r and r["level"])
ck("命中后单双注回 100 / 组合注回 50",
   abs(PS._amount_kind(PS.load(), PS.KIND_OE) - 100) < 0.01 and abs(PS._amount_kind(PS.load(), PS.KIND_COMBO) - 50) < 0.01)

PS.apply_body({"chase": {"maxStake": 250}}, log=LOG)
d = PS.load(); d["state"]["level"] = 3; PS.save(d)
ck("单注上限 250 对单双注生效", abs(PS._amount_kind(PS.load(), PS.KIND_OE) - 250) < 0.01)
ck("单注上限 250 对组合注生效", abs(PS._amount_kind(PS.load(), PS.KIND_COMBO) - 250) < 0.01)
PS.apply_body({"chase": {"maxStake": 0}}, log=LOG)

# ============ 7) 指定大厅算法（不是手选） ============
for ak, exp in (("cold", "大单/50 双/100"), ("hot", "小双/50 单/100"),
                ("flip", "大双/50 单/100"), ("streak", "小单/50 双/100")):
    base(algo=ak)
    ok, msg, view = PS.apply_body({"algo": ak, "enabled": True}, log=LOG)
    ck("指定大厅算法 %s → %s" % (ak, exp), view["betText"] == exp, view["betText"])
    ck("指定算法后 algoName 非空", view["algoName"] not in ("", "算法大厅默认"), view["algoName"])
base()
ok, msg, view = PS.apply_body({"algo": "", "enabled": True}, log=LOG)
ck("切回空 algo → 算法大厅默认", view["algoName"] == "算法大厅默认", view["algoName"])
ck("algos 列表仍供参考（5 个）", len(view["algos"]) == 5, len(view["algos"]))

# ============ 8) 校验 ============
ok, msg, _ = PS.apply_body({"betOE": -1}, log=LOG)
ck("负单双注金额拦截", (not ok) and "单双注" in msg, msg)
ok, msg, _ = PS.apply_body({"betCombo": -1}, log=LOG)
ck("负组合注金额拦截", (not ok) and "组合注" in msg, msg)
ok, msg, _ = PS.apply_body({"chase": {"factor": 0.5}}, log=LOG)
ck("倍数<1 拦截", (not ok) and "倍数" in msg, msg)

base(betOE=0.0)
ok, msg, _ = PS.apply_body({"enabled": True}, log=LOG)
ck("单双注 0 → 拒开", (not ok) and "单双注" in msg, msg)
base(betCombo=0.0)
ok, msg, _ = PS.apply_body({"enabled": True}, log=LOG)
ck("组合注 0 → 拒开", (not ok) and "组合注" in msg, msg)

base(picks=[])
ok, msg, view = PS.apply_body({"enabled": True}, log=LOG)
ck("picks 留空仍能开（不再依赖手选）", ok and len(view["willBet"]) == 2, (ok, msg, view.get("willBet")))

# ============ 9) 旧配置迁移 ============
with open(tmp, "w", encoding="utf-8") as f:
    json.dump({"enabled": False, "perBet": 300, "mode": "manual",
               "picks": ["小单"], "algo": "cold"}, f, ensure_ascii=False)
d = PS.load()
ck("旧 perBet 300 → betOE 300", abs(d["betOE"] - 300) < 0.01, d["betOE"])
ck("旧 perBet 300 → betCombo 300（不擅改，仅提示）", abs(d["betCombo"] - 300) < 0.01, d["betCombo"])
ck("兼容字段 perBet 反映单双注", abs(d["perBet"] - 300) < 0.01, d["perBet"])
ck("旧 mode=manual → 强制 kill", d["mode"] == "kill", d["mode"])
ck("旧 algo=cold 保留", d["algo"] == "cold", d["algo"])
with open(tmp, "w", encoding="utf-8") as f:
    json.dump({"enabled": False, "algo": "bogus"}, f, ensure_ascii=False)
ck("非法 algo → 退回跟随大厅", PS.load()["algo"] == "", PS.load()["algo"])

# ============ 10) 与普通下注独立 ============
import bet_store as BS
ck("pair_store ≠ bet_store", PS is not BS)
ck("两个 STORE 不同", PS.STORE != BS.STORE, (PS.STORE, BS.STORE))
ck("bet_store 无 betCombo", "betCombo" not in BS._blank(), list(BS._blank().keys()))
ck("bet_store 未引入 algoName", "algoName" not in BS._blank(), list(BS._blank().keys()))

if os.path.exists(tmp):
    os.remove(tmp)
print("== %s (%d/%d) ==" % ("ALL PASS" if F == 0 else "FAILURES: %d" % F, P, P + F))
sys.exit(0 if F == 0 else 1)