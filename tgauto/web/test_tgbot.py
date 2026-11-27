#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_tgbot.py —— 每日卡密机器人隔离测试（mk445）

铁律：绝不碰真实 users.json / cards.json / bot_claims.json。
全部数据指到临时目录。

当前规则：
  · 北京时间 0 点重置，每天 1 张
  · 同一 TG 账户当天重复领取 → 永远返回第一张
  · **不替用户建账号**（用户自己注册）
  · 机器人的卡带 expire_at = 领取当天北京时间 24 点，过点作废
  · 后台手动生成的卡没有 expire_at → 永久有效，行为不变
"""
import json
import os
import shutil
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="tgbot_test_")
os.environ["N28_BOT_DATA_DIR"] = TMP

WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)

with open(os.path.join(TMP, "users.json"), "w", encoding="utf-8") as f:
    json.dump({}, f)
with open(os.path.join(TMP, "cards.json"), "w", encoding="utf-8") as f:
    json.dump({"cards": []}, f)

import card_store as CS          # noqa: E402
import tgbot as BOT              # noqa: E402

CS._DATA_DIR = TMP
BOT.CLAIM_FILE = os.path.join(TMP, "bot_claims.json")

PASS = 0
FAIL = []


def chk(cond, label):
    global PASS
    if cond:
        PASS += 1
        print("  ✅ " + label)
    else:
        FAIL.append(label)
        print("  ❌ " + label)


def cards():
    with open(os.path.join(TMP, "cards.json"), encoding="utf-8") as f:
        return json.load(f).get("cards") or []


TG_A = {"id": 1000000001, "username": "testuser01", "is_bot": False}
TG_B = {"id": 8918545713, "username": "FG78887", "is_bot": False}


def main():
    import datetime as _dt
    print("隔离目录:", TMP)

    # ------------------------------------------------------------ 时区
    print("\n[1] 北京时间口径")
    chk(BOT.TZ_HOURS == 8, "默认时区 UTC+8")
    d = BOT.bj_today()
    chk(len(d) == 10 and d[4] == "-", "bj_today 格式: %s" % d)
    now_utc = _dt.datetime.now(_dt.timezone.utc).replace(tzinfo=None)
    now_bj = BOT.bj_now().replace(tzinfo=None)
    diff = (now_bj - now_utc).total_seconds() / 3600
    chk(abs(diff - 8) < 0.1, "bj_now 比 UTC 快 %.2f 小时" % diff)

    # ------------------------------------------------ 24 点过期的时间点
    print("\n[2] 「当天 24 点」算得准不准")
    bjtz = _dt.timezone(_dt.timedelta(hours=8))
    end = CS._day_end_ts("2026-11-07", 8)
    dt = _dt.datetime.fromtimestamp(end, bjtz)
    chk(dt.strftime("%Y-%m-%d %H:%M:%S") == "2026-11-08 00:00:00",
        "2026-11-07 的 24 点 = %s" % dt.strftime("%Y-%m-%d %H:%M:%S"))
    end2 = CS._day_end_ts("2026-11-30", 8)
    dt2 = _dt.datetime.fromtimestamp(end2, bjtz)
    chk(dt2.strftime("%Y-%m-%d %H:%M") == "2026-12-01 00:00",
        "11-30 的 24 点 = %s（跨月正确）" % dt2.strftime("%Y-%m-%d %H:%M"))
    start = int(_dt.datetime(2026, 11, 7, 0, 0, tzinfo=bjtz).timestamp())
    chk(CS._day_end_ts("2026-11-07", 8) - start == 86400,
        "当天的有效窗口正好 24 小时")

    # ------------------------------------------------------------ 首次领取
    print("\n[3] 首次领取")
    r1 = BOT.claim(TG_A)
    chk(r1.get("ok"), "领取成功: %s" % r1.get("msg"))
    chk(bool(r1.get("code")), "拿到卡密: %s" % r1.get("code"))
    chk(r1.get("reused") is False, "首次 reused=False")
    chk("username" not in r1, "★ 不再返回账号（用户自己注册）")
    chk("password" not in r1, "★ 不再返回密码")
    cs = cards()
    chk(len(cs) == 1, "cards.json 里有 1 张卡")
    c0 = cs[0]
    chk(c0.get("kind") == "vip", "类型 vip")
    chk(int(c0.get("days") or 0) == 1, "天数 1")
    chk(c0.get("used_by") is None, "未使用")
    chk(c0.get("code") == r1["code"], "卡密一致")
    chk(c0.get("expire_at") is not None, "★ 有 expire_at（当天 24 点）")
    today_end = CS._day_end_ts(BOT.bj_today(), 8)
    chk(int(c0["expire_at"]) == int(today_end),
        "expire_at == 今天 24 点（%s）" % CS.expire_of(c0))
    chk(r1.get("expire_text") == CS.expire_of(c0), "返回体带了过期时间")

    # -------------------------------------------------- 没给用户建账号
    print("\n[4] ★ 没有替用户创建主站账号")
    with open(os.path.join(TMP, "users.json"), encoding="utf-8") as f:
        u = json.load(f)
    chk("gm469" not in u, "users.json 里没有 gm469")
    chk(len(u) == 0, "users.json 仍然是空的")

    # ------------------------------------------------------------ 重复领取
    print("\n[5] 同一天重复领取 → 永远第一张")
    r2 = BOT.claim(TG_A)
    chk(r2["code"] == r1["code"], "第二次还是同一张")
    chk(r2.get("reused") is True, "第二次 reused=True")
    chk(len(cards()) == 1, "卡密没有变多")
    ok_loop = True
    for _ in range(5):
        if BOT.claim(TG_A)["code"] != r1["code"]:
            ok_loop = False
    chk(ok_loop, "连领 7 次都是同一张")
    chk(len(cards()) == 1, "连领 7 次仍只有 1 张卡")

    # ---------------------------------------------------------- 不同用户
    print("\n[6] 换一个 TG 用户 → 自己的卡")
    rb = BOT.claim(TG_B)
    chk(rb.get("ok"), "B 领取成功")
    chk(rb["code"] != r1["code"], "B 的卡不同")
    chk(len(cards()) == 2, "卡密总数 2")

    # ------------------------------------------------- 跨天重置
    print("\n[7] 跨天后领新卡，过期时间跟着换天")
    real_today = BOT.bj_today
    # 【mk466】原来这里硬编码 "2026-11-08"，一旦当天正好是 11-08，
    #   「跨天」就变成了同一天 → claim 走幂等分支返回旧卡 → 测试假失败。
    #   改成「今天 +1 天」，永远能真正跨天。
    _real = BOT.bj_today()
    _d = _dt.datetime.strptime(_real, "%Y-%m-%d") + _dt.timedelta(days=1)
    NEXT_DAY = _d.strftime("%Y-%m-%d")
    BOT.bj_today = lambda: NEXT_DAY
    try:
        r9 = BOT.claim(TG_A)
    finally:
        BOT.bj_today = real_today
    chk(r9.get("ok"), "新的一天领取成功")
    chk(r9["code"] != r1["code"], "拿到新卡（跨天 %s → %s）" % (_real, NEXT_DAY))
    chk(r9.get("reused") is False, "reused=False")
    newc = [c for c in cards() if c["code"] == r9["code"]][0]
    chk(int(newc["expire_at"]) == CS._day_end_ts(NEXT_DAY, 8),
        "新卡过期时间 = %s 的 24 点" % NEXT_DAY)

    # ------------------------------------------------ 过期卡不能兑换
    print("\n[8] ★ 机器人的卡过了 24 点 → 兑换被拒")
    import types
    fake_users = {"tester": {"username": "tester", "salt": "s", "pwd_hash": "h",
                             "vip_expire": None, "plan": "free", "balance": 0.0}}
    fake = types.ModuleType("api")
    fake.USERS = fake_users
    fake.log = lambda *a, **k: None
    fake._save_users = lambda: None
    sys.modules["api"] = fake
    sys.modules["__main__"] = fake

    past_end = int(time.time()) - 60
    r_exp = CS.create_batch(kind="vip", days=1, count=1,
                            batch="TEST-EXPIRED", expire_at=past_end)
    code_exp = r_exp["codes"][0]
    ok_exp, msg_exp, _ = CS.redeem(code_exp, "tester")
    chk(ok_exp is False, "过期卡兑换失败: %s" % msg_exp)
    chk("过期" in str(msg_exp), "提示里说明了过期")
    chk(fake_users["tester"]["vip_expire"] is None, "用户 VIP 没有被写入")

    # ------------------------------------------------- 未过期能正常兑换
    print("\n[9] 未过期的机器人卡能正常兑换")
    future_end = CS._day_end_ts(BOT.bj_today(), 8)
    r_ok = CS.create_batch(kind="vip", days=1, count=1,
                           batch="TEST-OK", expire_at=future_end)
    ok2, msg2, _ = CS.redeem(r_ok["codes"][0], "tester")
    chk(ok2, "兑换成功: %s" % msg2)
    chk(fake_users["tester"]["vip_expire"] is not None, "VIP 已写入")
    chk(fake_users["tester"]["plan"] == "vip", "★ 兑换后 plan=vip（不会锁屏）")
    del sys.modules["api"]
    del sys.modules["__main__"]

    # ------------------------------------- 手动卡完全不受影响
    print("\n[10] ★ 后台手动生成的卡：无 expire_at，永久有效")
    r_man = CS.create_batch(kind="vip", days=30, count=1, batch="MANUAL")
    man = [c for c in cards() if c["code"] == r_man["codes"][0]][0]
    chk("expire_at" not in man, "手动卡没有 expire_at 字段")
    chk(CS._is_expired(man) is False, "手动卡不过期")
    chk(CS._status_of(man) == "unused", "状态是 unused（不是 expired）")
    import unittest.mock as _mock
    future = time.time() + 3650 * 86400
    with _mock.patch("time.time", return_value=future):
        chk(CS._is_expired(man) is False, "十年后手动卡依然不过期")
        chk(CS._status_of(man) == "unused", "十年后状态仍是 unused")

    # ------------------------------------------------------- 状态显示
    print("\n[11] 后台状态显示")
    exp_card = [c for c in cards() if c["code"] == code_exp][0]
    chk(CS._status_of(exp_card) == "expired", "过期卡状态 = expired")
    st = CS.stats()
    chk(st.get("expired", 0) >= 1, "stats() 有 expired 计数 = %s" % st.get("expired"))
    lst = CS.list_cards(status="expired")
    chk(lst["total"] >= 1, "按 expired 能筛出来")
    chk(bool(lst["list"][0].get("expire_text")), "列表带可读过期时间")

    # ------------------------------------------------ 并发连点
    print("\n[12] 并发连点 8 次 → 只发 1 张")
    import threading
    TG_C = {"id": 999888777, "username": "racer", "is_bot": False}
    BOT.bj_today = lambda: "2099-01-01"
    got = []
    glock = threading.Lock()

    def worker():
        r = BOT.claim(TG_C)
        with glock:
            got.append(r.get("code"))

    try:
        ts = [threading.Thread(target=worker) for _ in range(8)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
    finally:
        BOT.bj_today = real_today
    uniq = set(x for x in got if x)
    chk(len(got) == 8, "8 个请求都有返回")
    chk(len(uniq) == 1, "只产生 1 张不同卡密（实际 %d）" % len(uniq))
    n_racer = len([c for c in cards() if "999888777" in str(c.get("memo") or "")])
    chk(n_racer == 1, "racer 只落 1 张卡（实际 %d）" % n_racer)

    # ------------------------------------- 卡被删了 → 补发
    print("\n[13] 记录里的卡被删 → 补发")
    BOT.bj_today = lambda: "2099-01-01"
    try:
        d = CS.load()
        d["cards"] = [c for c in d["cards"] if c["code"] not in uniq]
        CS.save(d)
        rr = BOT.claim(TG_C)
    finally:
        BOT.bj_today = real_today
    chk(rr.get("ok"), "补发成功")
    chk(rr["code"] not in uniq, "拿到的是新卡")
    chk(any(c["code"] == rr["code"] for c in cards()), "新卡写进了 cards.json")

    # ------------------------------------------------ 频道校验
    print("\n[14] ★ 必须已加入两个频道才发卡")
    import unittest.mock as _m

    orig_call = BOT.tg_call

    def fake_call(method, payload=None, timeout=30, retries=0):
        """所有频道都返回 member。

        【mk458】tg_call 新增了 retries 参数（网络失败快速重连），
        打桩必须跟上签名，否则 check_join 里传 retries=0 会 TypeError。
        """
        if method == "getChatMember":
            return {"ok": True, "result": {"status": "member"}}
        return orig_call(method, payload, timeout)

    BOT.tg_call = fake_call
    try:
        ok_j, miss_j, err_j = BOT.check_join(123456)
    finally:
        BOT.tg_call = orig_call
    chk(ok_j is True, "全部已加入 → 放行")
    chk(miss_j == [], "没有缺失频道")
    chk(err_j == "", "没有校验错误")

    # 状态矩阵：哪些算已加入
    # 【mk458】tg_call 签名新增 retries，打桩统一用 **_kw 兜住，
    #          以后再给 tg_call 加参数也不会把测试打崩。
    def make_mock(status):
        def _f(method, payload=None, timeout=30, **_kw):
            if method == "getChatMember":
                return {"ok": True, "result": {"status": status}}
            return orig_call(method, payload, timeout)
        return _f

    for st in ("creator", "administrator", "member"):
        BOT.tg_call = make_mock(st)
        try:
            o, _, _ = BOT.check_join(1, use_cache=False)
        finally:
            BOT.tg_call = orig_call
        chk(o is True, "status=%-14s → 视为已加入" % st)

    # 只缺一个频道
    def one_missing(method, payload=None, timeout=30, **_kw):
        if method == "getChatMember":
            if str(payload.get("chat_id")) == BOT.REQUIRED_CHATS[1]["id"]:
                return {"ok": True, "result": {"status": "left"}}
            return {"ok": True, "result": {"status": "member"}}
        return orig_call(method, payload, timeout)

    BOT.tg_call = one_missing
    try:
        o, miss, _ = BOT.check_join(1, use_cache=False)
    finally:
        BOT.tg_call = orig_call
    chk(o is False, "缺一个频道 → 不放行")
    chk(len(miss) == 1, "只报缺失的那一个")
    chk(miss[0][0] == BOT.REQUIRED_CHATS[1]["title"],
        "缺的是「%s」" % miss[0][0])

    # left / kicked 都算未加入
    for st in ("left", "kicked"):
        BOT.tg_call = make_mock(st)
        try:
            o, miss, _ = BOT.check_join(1, use_cache=False)
        finally:
            BOT.tg_call = orig_call
        chk(o is False and len(miss) == 2, "status=%-8s → 两个都算未加入" % st)

    # API 报错（机器人没权限）→ 不放行，但记 err
    def api_fail(method, payload=None, timeout=30, **_kw):
        if method == "getChatMember":
            return {"ok": False, "description": "Forbidden: bot is not a member"}
        return orig_call(method, payload, timeout)

    BOT.tg_call = api_fail
    try:
        o, miss, err = BOT.check_join(1, use_cache=False)
    finally:
        BOT.tg_call = orig_call
    chk(o is False, "API 失败 → 不放行")
    chk(err != "", "err 里有说明（供日志排查）")
    chk(miss == [], "不会误报成「用户没加入」")

    # 文案
    txt = BOT.tpl_need_join([("419飞投频道", "https://t.me/pc28_419ft")])
    chk("https://t.me/pc28_419ft" in txt, "未加入提示里带链接")
    # 【mk447】已全部加入时，/start 不能再提"需先加入"
    h_ok = BOT.tpl_help([])
    chk("https://t.me/siyaojiu" not in h_ok, "★ 已加入全部 → /start 不提交流群")
    chk("https://t.me/pc28_419ft" not in h_ok, "★ 已加入全部 → /start 不提频道")
    chk("需先加入" not in h_ok and "还需加入" not in h_ok,
        "★ 已加入全部 → 完全没有「需先加入」字样")
    chk("发送 /get 领取" in h_ok, "已加入全部 → 仍提示怎么领")

    # 缺一个时只列缺的那个
    h_one = BOT.tpl_help([("419飞投频道", "https://t.me/pc28_419ft")])
    chk("https://t.me/pc28_419ft" in h_one, "缺频道 → 列出该频道")
    chk("https://t.me/siyaojiu" not in h_one, "★ 缺频道 → 不列已加入的群")

    # 两个都缺
    h_two = BOT.tpl_help([(c["title"], c["url"]) for c in BOT.REQUIRED_CHATS])
    chk("https://t.me/siyaojiu" in h_two and "https://t.me/pc28_419ft" in h_two,
        "两个都缺 → 两个都列")

    # 校验失败（missing 未知）→ 不提频道
    h_err = BOT.tpl_help()
    chk("https://t.me/siyaojiu" not in h_err, "校验失败 → 不猜、不提频道")

    # ------------------------------------------------ 数据安全
    print("\n[15] 全程没动过真实数据")
    for fn in ("users.json", "cards.json"):
        p = os.path.join(WEB, fn)
        chk(os.path.getmtime(p) < time.time() - 120,
            "真实 %s 最近 120 秒没被改过" % fn)

    print("\n" + "=" * 56)
    print("通过 %d 项，失败 %d 项" % (PASS, len(FAIL)))
    if FAIL:
        for f in FAIL:
            print("  ❌ " + f)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    sys.exit(code)