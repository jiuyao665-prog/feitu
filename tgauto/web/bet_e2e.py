# -*- coding: utf-8 -*-
"""杀组算法 bet_store 回归测试（独立临时 STORE，不含特殊杀组）

盘口 n32：大/小/单/双 = 3.2；大单/小双 = 6.5；大双/小单 = 7.0
"""
import os, sys, tempfile

sys.path.insert(0, "/sdcard/Download/tgauto/web")
sys.path.insert(0, "/sdcard/Download/tgauto")
import bet_store as BS

tmp = os.path.join(tempfile.gettempdir(), "bet_reg.json")
if os.path.exists(tmp):
    os.remove(tmp)
BS.STORE = tmp

KILL = {"group_bs": "小", "group_oe": "单", "group_combo": "大单"}
BS.kill_of = lambda algo, pos: KILL.get(pos)

P = F = 0
def ck(n, c, e=""):
    global P, F
    if c: P += 1; print(" PASS | %s" % n)
    else: F += 1; print(" FAIL | %s%s" % (n, (" | " + str(e)) if e else ""))

LOG = lambda *a, **k: None


def fresh(**kw):
    d = BS.load()
    d["enabled"] = False
    d["perBet"] = 100
    for k in BS.GROUP_DEFS:
        d["groups"][k[0]] = {"enabled": False, "mode": "manual", "picks": [], "algo": "cold"}
    d["chase"] = {"enabled": False, "factor": 2, "maxLevel": 5, "maxStake": 0, "resetOnHit": True}
    d["state"]["level"] = 0
    d["state"]["lastBet"] = None
    for k, v in kw.items():
        d["groups"][k] = v
    BS.save(d)
    return d


# ============ 1) 三组结构 ============
d = BS.load()
ck("只有 bs/oe/combo 三组", [g[0] for g in BS.GROUP_DEFS] == ["bs", "oe", "combo"], [g[0] for g in BS.GROUP_DEFS])
ck("无 pair 概念（特殊杀组已独立）", not hasattr(BS, "pair_kill") and "pair" not in d["groups"], list(d["groups"].keys()))
ck("无 comboRatio（50% 规则已撤）", "comboRatio" not in d, list(d.keys()))

# ============ 2) 三组齐开 ============
fresh(
    bs={"enabled": True, "mode": "kill", "picks": [], "algo": "cold"},
    oe={"enabled": True, "mode": "manual", "picks": ["单"], "algo": "cold"},
    combo={"enabled": True, "mode": "kill", "picks": [], "algo": "cold"},
)
ok, msg, view = BS.apply_body({"enabled": True}, log=LOG)
ck("三组齐开成功", ok, msg)
ck("注数 5（杀小→大 / 手选单 / 杀大单→3注）", view["betCount"] == 5, view["betCount"])
ck("每期共 500（每注 100 同额）", abs(view["amountTotal"] - 500) < 0.01, view["amountTotal"])
ck("betText 5 项", len(view["betText"].split()) == 5, view["betText"])
ck("组合盘杀大单：下 大双/小单/小双，不含大单",
   "大双/100" in view["betText"] and "小单/100" in view["betText"]
   and "小双/100" in view["betText"] and "大单/100" not in view["betText"], view["betText"])

# ============ 3) 结算 ============
text, amt, meta = BS.build()
ck("build 金额 = 500", abs(amt - 500) < 0.01, amt)
BS.mark_sent("1001", meta)
r = BS.settle({"1001": {"sum": 15, "nbr": "1001"}}, log=LOG)
ck("开15(大·单·大单) 命中 大/单", r and r["win"] is True and sorted(r["hit"]) == ["single", "大"] or (r and r["win"] and "大" in r["hit"] and "单" in r["hit"]), r and r["hit"])
ck("盈亏 = 220+220−300 = +140", r and abs(r["profit"] - 140) < 0.01, r and r["profit"])
ck("命中后档位归零", r and r["level"] == 0, r and r["level"])

# ============ 4) 单组倍投 ============
fresh(oe={"enabled": True, "mode": "manual", "picks": ["单"], "algo": "cold"})
d = BS.load()
d["chase"] = {"enabled": True, "factor": 2, "maxLevel": 3, "maxStake": 0, "resetOnHit": True}
BS.save(d)
BS.apply_body({"enabled": True}, log=LOG)
text, amt, meta = BS.build()
ck("单组首档 单/100 共100", text == "单/100" and abs(amt - 100) < 0.01, (text, amt))
BS.mark_sent("2001", meta)
r = BS.settle({"2001": {"sum": 2, "nbr": "2001"}}, log=LOG)   # 双 → 挂
ck("开2(双) 挂，盈亏 −100", r and r["win"] is False and abs(r["profit"] + 100) < 0.01, (r and r["win"], r and r["profit"]))
ck("挂后 1 档", r and r["level"] == 1, r and r["level"])
ck("1 档每注 200", abs(BS._amount_of(BS.load()) - 200) < 0.01, BS._amount_of(BS.load()))
text, amt, meta = BS.build()
ck("1 档注单 单/200 共200", text == "单/200" and abs(amt - 200) < 0.01, (text, amt))
BS.mark_sent("2002", meta)
r = BS.settle({"2002": {"sum": 4, "nbr": "2002"}}, log=LOG)
ck("连挂 2 → 2 档", r and r["level"] == 2, r and r["level"])
text, amt, meta = BS.build()
BS.mark_sent("2003", meta)
r = BS.settle({"2003": {"sum": 6, "nbr": "2003"}}, log=LOG)
ck("连挂 3 → 封顶 3 档", r and r["level"] == 3, r and r["level"])
ck("3 档每注 800", abs(BS._amount_of(BS.load()) - 800) < 0.01, BS._amount_of(BS.load()))
text, amt, meta = BS.build()
BS.mark_sent("2004", meta)
r = BS.settle({"2004": {"sum": 8, "nbr": "2004"}}, log=LOG)
ck("超上限保持 3 档", r and r["level"] == 3, r and r["level"])
text, amt, meta = BS.build()
BS.mark_sent("2005", meta)
r = BS.settle({"2005": {"sum": 3, "nbr": "2005"}}, log=LOG)   # 单 → 命中
ck("命中 → 档位归零", r and r["level"] == 0, r and r["level"])
ck("命中盈亏 = 800×2.2 = +1760", r and abs(r["profit"] - 1760) < 0.01, r and r["profit"])

# maxStake
BS.apply_body({"chase": {"maxStake": 250}}, log=LOG)
d = BS.load(); d["state"]["level"] = 3; BS.save(d)
ck("单注上限 250 生效", abs(BS._amount_of(BS.load()) - 250) < 0.01, BS._amount_of(BS.load()))
BS.apply_body({"chase": {"maxStake": 0}}, log=LOG)

# ============ 5) 幂等 / 未开奖 ============
d = BS.load(); d["state"]["level"] = 0; BS.save(d)
b0 = BS.load()["state"]["bets"]
BS.settle({"2005": {"sum": 3, "nbr": "2005"}}, log=LOG)
ck("重复结算同期不重复计数", BS.load()["state"]["bets"] == b0, (b0, BS.load()["state"]["bets"]))
text, amt, meta = BS.build()
BS.mark_sent("3001", meta)
ck("未开奖 → settle 返回 None", BS.settle({"9999": {"sum": 3}}, log=LOG) is None)
ck("未开奖 → lastBet 保留", BS.load()["state"]["lastBet"] is not None)

# ============ 6) 关闭 / 校验 ============
BS.apply_body({"enabled": False}, log=LOG)
ck("关闭后 build=None", BS.build() is None)
ck("关闭后 manual_stopped", BS.load()["state"]["status"] == "manual_stopped", BS.load()["state"]["status"])

fresh(oe={"enabled": True, "mode": "manual", "picks": [], "algo": "cold"})
ok, msg, _ = BS.apply_body({"enabled": True}, log=LOG)
ck("手选为空 → 拒开", (not ok) and "单双" in msg, msg)
ok, msg, _ = BS.apply_body({"groups": {"bs": {"mode": "x"}}}, log=LOG)
ck("非法 mode 拦截", (not ok) and "manual" in msg, msg)
ok, msg, _ = BS.apply_body({"groups": {"bs": {"algo": "nope"}}}, log=LOG)
ck("非法 algo 拦截", (not ok) and "算法" in msg, msg)
ok, msg, _ = BS.apply_body({"groups": {"bs": {"picks": ["中"]}}}, log=LOG)
ck("非法选项拦截", (not ok) and "不支持" in msg, msg)
ok, msg, _ = BS.apply_body({"perBet": -5}, log=LOG)
ck("负金额拦截", not ok, msg)
ok, msg, _ = BS.apply_body({"chase": {"factor": 0.3}}, log=LOG)
ck("倍数<1 拦截", (not ok) and "倍数" in msg, msg)
ok, msg, _ = BS.apply_body({"groups": {"pair": {"enabled": True}}}, log=LOG)
ck("未知组 pair 被拒（不属于杀组算法）", (not ok) and "未知组" in msg, msg)

if os.path.exists(tmp):
    os.remove(tmp)
print("== %s (%d/%d) ==" % ("ALL PASS" if F == 0 else "FAILURES: %d" % F, P, P + F))
sys.exit(0 if F == 0 else 1)