# -*- coding: utf-8 -*-
"""test_pay_okpay.py — OKPay 付费卡密端到端测试（隔离，不污染真实数据）"""
import hashlib
import hmac
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="oktest_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
os.environ["OKPAY_APP_ID"] = "44931"
os.environ.setdefault("OKPAY_TOKEN", "")
sys.path.insert(0, "/root/n28src/tgauto/web")

import card_store as CS
CS._DATA_DIR = TMP          # 钉到临时目录，防污染真实 cards.json
import pay_order
pay_order._HERE = TMP
import okpay_pay as OK
import pay_flow_okpay as POK

P, F = [], []
def chk(c, label):
    (P if c else F).append(label)
    print(("  OK " if c else "  FAIL ") + label)

TOKEN = os.environ.get("OKPAY_TOKEN", "")

print("=== [1] 签名原文与文档示例一致 ===")
demo = {"id": "10001", "amount": "100.5", "coin": "USDT",
        "unique_id": "ORDER-1", "timestamp": "1782680000",
        "nonce": "a1b2c3d4e5"}
expect = "amount=100.5&coin=USDT&id=10001&nonce=a1b2c3d4e5&timestamp=1782680000&unique_id=ORDER-1"
chk(OK.build_sign_base(demo) == expect, "★ 签名原文逐字符一致")

print()
print("=== [2] 真实下单 ===")
r = POK.create_order(tg_id="1000000001", username="testuser")
chk(r.get("ok"), "下单成功")
if not r.get("ok"):
    print("  错误:", r.get("error")); sys.exit(1)
uid, oid = r["unique_id"], r["order_id"]
print("  unique_id:", uid)
print("  order_id :", oid)
print("  pay_url  :", r["pay_url"])
print("  金额/天数:", r["amount"], r["coin"], r["days"])

print()
print("=== [3] 订单入库 ===")
o = pay_order.get(user_order=uid)
chk(o is not None, "能按 unique_id 查到")
chk(o.get("status") == "pending", "状态 pending")
chk(str(o.get("source")) == "okpay", "渠道标记 okpay")

print()
print("=== [4] 模拟回调 → 自动发卡 ===")
data = {"order_id": oid, "unique_id": uid, "pay_user_id": 1000000001,
        "amount": r["amount"], "coin": r["coin"].upper(),
        "status": 1, "type": "deposit"}
body = {"status": "success", "code": 200, "data": data,
        "id": "44931"}
body["sign"] = OK.calc_sign(body)
code, detail = POK.handle_callback(body)
chk(code == 200, "回调返回 200（平台不再重试）")
code1 = detail.get("code")
chk(bool(code1), "发了卡密: %s" % code1)
chk(detail.get("days") == 1, "天数 1（24小时）")

print()
print("=== [5] 幂等：重复回调 ===")
code2, d2 = POK.handle_callback(body)
chk(code2 == 200, "重复回调也返回 200")
chk(d2.get("reused") is True, "★ 复用同一张卡")
chk(d2.get("code") == code1, "卡密一致")

print()
print("=== [6] 伪造签名被拒 ===")
bad = dict(body); bad["sign"] = "A" * 64
code3, d3 = POK.handle_callback(bad)
chk(code3 == 400, "★ 错误签名 → 400")
chk("验签失败" in str(d3.get("error")), "原因: %s" % d3.get("error"))

print()
print("=== [7] 篡改金额被拒 ===")
fake = {"status": "success", "code": 200, "id": "44931",
        "data": {"order_id": oid, "unique_id": uid, "amount": "0.01",
                 "coin": "CNY", "status": 1, "type": "deposit"}}
fake["sign"] = OK.calc_sign(fake)
code4, d4 = POK.handle_callback(fake)
chk(code4 == 400, "★ 金额不足 → 400")
chk("金额不足" in str(d4.get("error")), "原因: %s" % d4.get("error"))

print()
print("=== [8] 未支付状态不发卡 ===")
pending = {"status": "success", "code": 200, "id": "44931",
           "data": {"order_id": oid, "unique_id": uid, "amount": r["amount"],
                    "coin": "CNY", "status": 0, "type": "deposit"}}
pending["sign"] = OK.calc_sign(pending)
code5, d5 = POK.handle_callback(pending)
chk(code5 == 200, "返回 200（避免重试）")
chk("skip" in d5, "但跳过不发卡: %s" % d5.get("skip"))

print()
print("=== [9] 卡密在 card_store 里 ===")
cards = [c for c in (CS.load().get("cards") or []) if c.get("code") == code1]
chk(len(cards) == 1, "卡密存在")
if cards:
    c = cards[0]
    chk(c.get("kind") == "vip", "类型 vip")
    chk(int(c.get("days") or 0) == 1, "天数 1")
    chk(not c.get("disabled") and not c.get("used_by"), "未使用")

print()
print("=" * 56)
print("通过 %d 项，失败 %d 项" % (len(P), len(F)))
if F:
    for x in F: print("  FAIL:", x)
    sys.exit(1)
print("全部通过")
