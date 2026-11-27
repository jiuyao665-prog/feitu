# -*- coding: utf-8 -*-
"""test_pay_buttons.py — /buy 按钮式选择支付渠道（隔离测试）"""
import json
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="btn_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
os.environ["KKPAY_MERCHANT_ID"] = "12038"
os.environ["KKPAY_SECRET"] = "71185c4cf9a2965afef81b09a1964675"
os.environ["OKPAY_APP_ID"] = "44931"
os.environ.setdefault("OKPAY_TOKEN", "")
sys.path.insert(0, "/root/n28src/tgauto/web")

import card_store as CS
CS._DATA_DIR = TMP
import pay_order
pay_order._HERE = TMP
import tgbot as T

P, F = [], []
def chk(c, label):
    (P if c else F).append(label)
    print(("  OK " if c else "  FAIL ") + label)

# 捕获发出去的消息
sent = []
def fake_send(chat_id, text, reply_to=None, markdown=True, keyboard=None):
    sent.append({"text": text, "kb": keyboard})
    return {"ok": True, "result": {"message_id": 1}}
T.send = fake_send
T.log = lambda *a, **k: None

print("=== [1] /buy 弹出两个按钮 ===")
sent.clear()
msg = {"chat": {"id": "100", "type": "private"},
       "from": {"id": 888, "username": "u1"}, "text": "/buy",
       "message_id": 5}
T.handle_message(msg)
chk(len(sent) == 1, "发出 1 条消息")
kb = sent[0].get("kb") if sent else None
chk(kb is not None, "★ 带 inline keyboard")
if kb:
    flat = [b for row in kb for b in row]
    chk(len(flat) == 2, "两个按钮")
    texts = [b.get("text") for b in flat]
    datas = [b.get("callback_data") for b in flat]
    chk(all("5CNY24H" in str(t) for t in texts), "按钮名含 5CNY24H: %s" % texts)
    chk(set(datas) == {"buy:okpay", "buy:kkpay"}, "callback_data 正确: %s" % datas)

print()
print("=== [2] 点 OKPAY 按钮 → 下单 ===")
sent.clear()
cq = {"id": "cb1", "data": "buy:okpay",
      "from": {"id": 888, "username": "u1"},
      "message": {"message_id": 5, "chat": {"id": "100", "type": "private"}}}
T.answer_cb = lambda *a, **k: {"ok": True}
T.edit_message = lambda *a, **k: {"ok": True}
T.handle_callback_query(cq)
chk(len(sent) >= 1, "发出了订单消息")
if sent:
    txt = sent[0]["text"]
    chk("5CNY24H" in txt, "商品名 = 5CNY24H")
    chk("OKPAY" in txt, "渠道 = OKPAY")
    chk("OkayPayBot" in txt, "★ 含 OKPAY 支付链接")
    chk("等待付款" in txt, "状态 = 等待付款")

print()
print("=== [3] 点 KKPAY 按钮 → 下单 ===")
sent.clear()
cq2 = {"id": "cb2", "data": "buy:kkpay",
       "from": {"id": 889, "username": "u2"},
       "message": {"message_id": 6, "chat": {"id": "101", "type": "private"}}}
T.handle_callback_query(cq2)
chk(len(sent) >= 1, "发出了订单消息")
if sent:
    txt = sent[0]["text"]
    chk("KKPAY" in txt, "渠道 = KKPAY")
    chk("t.me/kkpay" in txt.lower(), "★ 含 kkpay 支付链接")

print()
print("=== [4] 未知 callback 不崩 ===")
sent.clear()
cq3 = {"id": "cb3", "data": "unknown:x",
       "from": {"id": 888}, "message": {"message_id": 7, "chat": {"id": "100"}}}
try:
    T.handle_callback_query(cq3)
    chk(True, "未知 callback 未抛异常")
except Exception as e:
    chk(False, "未知 callback 抛异常: %r" % (e,))

print()
print("=== [5] 直接 /buy okpay 也能用 ===")
sent.clear()
msg2 = {"chat": {"id": "102", "type": "private"},
        "from": {"id": 890, "username": "u3"}, "text": "/buy okpay",
        "message_id": 8}
T.handle_message(msg2)
chk(len(sent) >= 1, "直接下单成功")
if sent:
    chk("OKPAY" in sent[0]["text"], "渠道正确")

print()
print("=" * 56)
print("通过 %d 项，失败 %d 项" % (len(P), len(F)))
if F:
    for x in F: print("  FAIL:", x)
    sys.exit(1)
print("全部通过")
