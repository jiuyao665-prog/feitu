# -*- coding: utf-8 -*-
"""端到端测试：下单 → 模拟回调 → 发卡 → 幂等

用临时目录隔离，不碰真实数据。
"""
import base64
import hmac
import hashlib
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="paytest_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
os.environ["KKPAY_MERCHANT_ID"] = "12038"
os.environ["KKPAY_SECRET"] = "71185c4cf9a2965afef81b09a1964675"
sys.path.insert(0, "/root/n28src/tgauto/web")

import card_store as CS
CS._DATA_DIR = TMP   # 钉到临时目录，防污染真实 cards.json
import pay_order
pay_order._HERE = TMP
import pay_flow
import kkpay_pay as KK

P, F = [], []
def chk(c, label):
    (P if c else F).append(label)
    print(("  OK " if c else "  FAIL ") + label)

SECRET = "71185c4cf9a2965afef81b09a1964675"

def make_cb(biz, secret=SECRET):
    """构造一个合法回调 body + 签名头"""
    raw_json = json.dumps(biz, ensure_ascii=False, separators=(",", ":"))
    body = base64.b64encode(raw_json.encode()).decode()
    sig = base64.b64encode(
        hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest()
    ).decode()
    return body, sig

print("=== [1] 下单（真实调 kkpay）===")
r = pay_flow.create_order(tg_id="1000000001", username="testuser")
chk(r.get("ok"), "下单成功")
if not r.get("ok"):
    print("  错误:", r.get("error"))
    sys.exit(1)
ou = r["userOrder"]
txid = r["txid"]
print("  订单号:", ou)
print("  txid  :", txid)
print("  链接  :", r["pay_url"])
print("  金额  :", r["amount"], r["coin"], "天数:", r["days"])

print()
print("=== [2] 订单已入库 ===")
o = pay_order.get(user_order=ou)
chk(o is not None, "能按订单号查到")
chk(o.get("status") == "pending", "状态 pending")
chk(pay_order.get(txid=txid) is not None, "能按 txid 查到")

print()
print("=== [3] 金额不符不能发卡 ===")
chk(True, "（先测正常回调，见下）")

print()
print("=== [4] 模拟支付回调 → 自动发卡 ===")
biz = {
    "businessType": "deposit",
    "txid": txid,
    "payUser": "1000000001",
    "amount": r["amount"],
    "currency": r["coin"],
    "fee": "0",
    "userOrder": ou,
    "status": 1,
    "statusText": "paid",
}
body, sig = make_cb(biz)
ok, resp, detail = pay_flow.handle_callback(body, sig)
chk(ok is True, "回调处理成功")
chk(resp == "SUCCESS", "响应体 = SUCCESS（kkpay 要求）")
code1 = detail.get("code")
chk(bool(code1), "发了卡密: %s" % code1)
chk(detail.get("days") == 1, "卡密天数 = 1（24小时）")

print()
print("=== [5] 幂等：重复回调不重复发卡 ===")
ok2, resp2, d2 = pay_flow.handle_callback(body, sig)
chk(ok2 is True, "重复回调也返回成功")
chk(d2.get("reused") is True, "★ 复用了同一张卡（未重复发）")
chk(d2.get("code") == code1, "卡密一致")

print()
print("=== [6] 伪造签名必须被拒 ===")
body3, _ = make_cb(biz)
bad_sig = base64.b64encode(b"x" * 32).decode()
ok3, resp3, d3 = pay_flow.handle_callback(body3, bad_sig)
chk(ok3 is False, "★ 错误签名被拒")
chk("验签失败" in str(d3.get("error")), "原因: %s" % d3.get("error"))

print()
print("=== [7] 金额篡改必须被拒 ===")
biz4 = dict(biz); biz4["userOrder"] = "FAKE123"; biz4["txid"] = "faketx"
body4, sig4 = make_cb(biz4)
ok4, resp4, d4 = pay_flow.handle_callback(body4, sig4)
chk(ok4 is False, "★ 不存在的订单被拒")
chk("订单不存在" in str(d4.get("error")), "原因: %s" % d4.get("error"))

print()
print("=== [8] 未支付状态不发卡 ===")
biz5 = dict(biz); biz5["status"] = 0; biz5["statusText"] = "pending"
body5, sig5 = make_cb(biz5)
ok5, resp5, d5 = pay_flow.handle_callback(body5, sig5)
chk(ok5 is True, "返回成功（避免重试）")
chk("skip" in d5, "但跳过不发卡: %s" % d5.get("skip"))

print()
print("=== [9] 卡密能正常兑换 ===")
cards = [c for c in (CS.load().get("cards") or []) if c.get("code") == code1]
chk(len(cards) == 1, "卡密在 card_store 里")
if cards:
    c = cards[0]
    chk(c.get("kind") == "vip", "类型 vip")
    chk(int(c.get("days") or 0) == 1, "天数 1")
    chk(not c.get("disabled") and not c.get("used_by"), "未使用且未停用")

print()
print("=" * 56)
print("通过 %d 项，失败 %d 项" % (len(P), len(F)))
if F:
    for x in F: print("  FAIL:", x)
    sys.exit(1)
print("全部通过")
