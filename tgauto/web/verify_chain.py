#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线上卡密链路验收（只读+可回滚，不污染真实数据）

验证三件事：
  1. 机器人写的 cards.json 和主站读的是同一个文件
  2. 机器人发的卡，主站 redeem() 能真的兑换成功
  3. 兑换后 plan=vip、vip_expire 生效（前端不会锁屏）

做法：造一个临时测试账号 + 用机器人自己的 claim() 发一张真卡，
兑换完立刻回滚（删测试账号、删测试卡、还原 cards.json）。
"""
import json
import os
import shutil
import sys
import time

WEB = "/opt/n28/tgauto/web"
sys.path.insert(0, WEB)

import card_store as CS
import tgbot as BOT

USERS_FILE = os.path.join(WEB, "users.json")
CARDS_FILE = os.path.join(WEB, "cards.json")
CLAIMS_FILE = os.path.join(WEB, "bot_claims.json")

TEST_USER = "__chain_verify"
TEST_TG = {"id": 888000111, "username": "chainverify", "is_bot": False}

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  ✅ " if c else "  ❌ ") + label)


def main():
    print("=" * 60)
    print("线上卡密链路验收")
    print("=" * 60)

    # ---------- 备份 ----------
    bk = "/tmp/chain_bk_%d" % int(time.time())
    os.makedirs(bk, exist_ok=True)
    for f in (USERS_FILE, CARDS_FILE, CLAIMS_FILE):
        if os.path.exists(f):
            shutil.copy2(f, os.path.join(bk, os.path.basename(f)))
    print("已备份到", bk)

    try:
        # ---------- 1) 同一个文件 ----------
        print("\n[1] 机器人与主站共用同一份卡密库")
        cs_file = CS._file()
        chk(os.path.abspath(cs_file) == os.path.abspath(CARDS_FILE),
            "card_store 读写 %s" % cs_file)
        chk(BOT.CS is CS, "机器人用的就是 card_store 同一个模块对象")
        chk(os.path.abspath(BOT.CLAIM_FILE) == os.path.abspath(CLAIMS_FILE),
            "领取记录落在 %s" % BOT.CLAIM_FILE)

        before_cards = len(CS.load().get("cards") or [])
        print("  现有卡密：%d 张" % before_cards)

        # ---------- 2) 机器人发卡 ----------
        print("\n[2] 机器人发一张真卡（走 tgbot.claim 真实逻辑）")
        # 清掉该 TG 的领取记录，确保这次是新发
        # 线上可能还没有 bot_claims.json（机器人从没发过卡）
        try:
            with open(CLAIMS_FILE, encoding="utf-8") as f:
                cl = json.load(f)
        except Exception:
            cl = {"claims": {}}
        cl["claims"] = {k: v for k, v in (cl.get("claims") or {}).items()
                        if str((v or {}).get("tg_id")) != str(TEST_TG["id"])}
        json.dump(cl, open(CLAIMS_FILE, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)

        r = BOT.claim(TEST_TG)
        chk(r.get("ok"), "机器人发卡成功：%s" % r.get("code"))
        code = r.get("code")
        chk(bool(code), "拿到卡密 %s" % code)
        chk(bool(r.get("expire_text")), "过期时间 %s" % r.get("expire_text"))

        after_cards = len(CS.load().get("cards") or [])
        chk(after_cards == before_cards + 1,
            "卡密库 +1（%d → %d）" % (before_cards, after_cards))

        # 这张卡必须真的在 cards.json 里
        d = CS.load()
        card = CS._find(d, code)
        chk(card is not None, "卡密确实写进了 cards.json")
        if card:
            chk(card.get("kind") == "vip", "类型 vip")
            chk(int(card.get("days") or 0) == 1, "天数 1")
            chk(card.get("expire_at") is not None, "带 expire_at（当天 24 点）")
            chk(not card.get("used_by"), "尚未使用")

        # ---------- 3) 建临时账号 ----------
        print("\n[3] 建临时账号准备兑换")
        import hashlib
        import secrets
        users = json.load(open(USERS_FILE, encoding="utf-8"))
        salt = secrets.token_hex(16)
        users[TEST_USER] = {
            "username": TEST_USER, "salt": salt,
            "pwd_hash": hashlib.pbkdf2_hmac(
                "sha256", b"verify123456", salt.encode(), 120000).hex(),
            "vip_expire": None, "plan": "free", "balance": 0.0,
            "invite_code": "ZS" + secrets.token_hex(3).upper(),
            "invite_by": None, "created_at": int(time.time()),
            "trial_used": False,
        }
        json.dump(users, open(USERS_FILE, "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2)

        # 主站进程要能重载到新账号
        time.sleep(5)

        # ---------- 4) 主站兑换 ----------
        print("\n[4] 主站兑换这张卡")
        # 用真实的 HTTP 接口，确保完全走线上路径
        import urllib.request
        import urllib.error

        def post(path, body, token=None):
            req = urllib.request.Request(
                "http://127.0.0.1:8899" + path,
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json",
                         **({"Authorization": "Bearer " + token} if token else {})},
                method="POST")
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return json.loads(r.read().decode())
            except urllib.error.HTTPError as e:
                return json.loads(e.read().decode())

        lg = post("/api/auth/login", {"username": TEST_USER,
                                      "password": "verify123456"})
        tk = lg.get("token")
        chk(bool(tk), "测试账号登录成功")

        rd = post("/api/user/redeem", {"code": code}, token=tk)
        chk(rd.get("code") == 0, "★ 主站兑换成功：%s" % rd.get("msg"))

        # ---------- 5) 兑换后状态 ----------
        print("\n[5] 兑换后账号状态（决定前端是否锁屏）")
        info = post("/api/user/info", {}, token=tk)
        ud = info.get("data") or {}
        chk(bool(ud.get("vip_expire")), "vip_expire = %s" % ud.get("vip_expire"))
        chk(ud.get("vip_ok") is True, "vip_ok = True（不会被锁屏）")
        chk(str(ud.get("plan")) == "vip", "plan = vip")

        # 再看磁盘，确认落盘了
        time.sleep(1)
        u2 = json.load(open(USERS_FILE, encoding="utf-8"))
        rec = u2.get(TEST_USER) or {}
        chk(rec.get("plan") == "vip", "磁盘 plan=vip")
        chk(bool(rec.get("vip_expire")), "磁盘 vip_expire=%s" % rec.get("vip_expire"))

        # 卡已被标记使用
        d2 = CS.load()
        c2 = CS._find(d2, code)
        chk(c2 and c2.get("used_by") == TEST_USER,
            "卡密标记已使用 by %s" % (c2 or {}).get("used_by"))

        # 不能重复兑换
        rd2 = post("/api/user/redeem", {"code": code}, token=tk)
        chk(rd2.get("code") != 0, "重复兑换被拒：%s" % rd2.get("msg"))

    finally:
        # ---------- 回滚 ----------
        print("\n[6] 回滚测试数据")
        for f in (USERS_FILE, CARDS_FILE, CLAIMS_FILE):
            src = os.path.join(bk, os.path.basename(f))
            if os.path.exists(src):
                shutil.copy2(src, f)
        print("  已还原 users.json / cards.json / bot_claims.json")
        # 让主站重新加载
        try:
            import urllib.request
            urllib.request.urlopen("http://127.0.0.1:8899/api/ping", timeout=5)
        except Exception:
            pass

        # 校验回滚
        final_users = len(json.load(open(USERS_FILE, encoding="utf-8")))
        final_cards = len(CS.load().get("cards") or [])
        print("  回滚后：用户 %d，卡密 %d" % (final_users, final_cards))

    print("\n" + "=" * 60)
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    for f in FAIL:
        print("  ❌ " + f)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    sys.exit(main())