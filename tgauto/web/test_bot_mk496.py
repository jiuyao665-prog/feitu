# -*- coding: utf-8 -*-
"""test_bot_mk496.py —— 赠卡活动结束：入口隐藏 + 老按钮兜底

A. gift_on() 开关语义（N28_BOT_GIFT_AFTER / N28_BOT_GIFT_ENABLED）
B. 活动关：主菜单无「赠卡活动」，其余按钮不受影响
C. 活动关：点老消息里的 gift:show 只显示「没有进行中的赠送活动」
D. 活动关：gift:claim 一律拒绝，不生成卡密、计数不变
E. 活动关：帮助页文案改为「已结束」
F. 活动开：主菜单 / 帮助页 / 领取全部恢复
"""
import importlib
import os
import shutil
import sys
import tempfile

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)
TMP = tempfile.mkdtemp(prefix="mk496_")
os.environ["N28_BOT_DATA_DIR"] = TMP

PASS, FAIL = [], []


def ck(cond, label, extra=""):
    (PASS if cond else FAIL).append(label)
    print(("  OK   " if cond else "  FAIL ") + label
          + (("  " + str(extra)) if extra and not cond else ""))


def load(after="3", enabled=""):
    os.environ["N28_BOT_GIFT_AFTER"] = after
    if enabled:
        os.environ["N28_BOT_GIFT_ENABLED"] = enabled
    else:
        os.environ.pop("N28_BOT_GIFT_ENABLED", None)
    if "tgbot" in sys.modules:
        T = importlib.reload(sys.modules["tgbot"])
    else:
        import tgbot as T
    return T


def prep(T):
    """把发送/编辑都换成记录器，返回记录列表。"""
    import card_store as CS
    CS._DATA_DIR = TMP
    import pay_order as PO
    PO._HERE = TMP
    T.log = lambda *a, **k: None
    T.ACCOUNT_FILE = os.path.join(TMP, "bot_accounts.json")
    T.FREE_CFG_FILE = os.path.join(TMP, "bot_free.json")
    rec = []

    def fake_send(chat_id, text, reply_to=None, markdown=True, keyboard=None):
        rec.append({"how": "send", "text": text, "kb": keyboard})
        return {"ok": True, "result": {"message_id": 1}}

    def fake_edit(chat_id, mid, text, keyboard=None, **kw):
        rec.append({"how": "edit", "text": text, "kb": keyboard})
        return {"ok": True}

    T.send = fake_send
    T.edit_message = fake_edit
    T.answer_cb = lambda *a, **k: {"ok": True}
    return rec


def flat(kb):
    out = []
    for row in (kb or []):
        for b in row:
            out.append((b.get("text") or "", b.get("callback_data") or ""))
    return out


def all_text(rec):
    return "\n".join(x["text"] or "" for x in rec)


print("=" * 60)
print("A. gift_on() 开关语义")
T = load(after="3"); prep(T)
ck(T.gift_on() is True, "N28_BOT_GIFT_AFTER=3 → 开")
T = load(after="0"); prep(T)
ck(T.gift_on() is False, "N28_BOT_GIFT_AFTER=0 → 关")
T = load(after="3", enabled="0"); prep(T)
ck(T.gift_on() is False, "N28_BOT_GIFT_ENABLED=0 → 强关")
T = load(after="5", enabled="1"); prep(T)
ck(T.gift_on() is True, "AFTER=5 + ENABLED=1 → 开")

print("=" * 60)
print("B. 活动关：主菜单")
T = load(after="0"); prep(T)
items = flat(T.kb_menu())
texts = [t for t, _ in items]
cbs = [c for _, c in items]
ck("🎁 赠卡活动" not in texts, "主菜单无「赠卡活动」")
ck("gift:show" not in cbs, "无 gift:show 回调")
ck(any("绑定账号" in t for t in texts), "「绑定账号」仍在")
ck(any("购买卡密" in t for t in texts), "「购买卡密」仍在")
ck(any("我的卡密" in t for t in texts), "「我的卡密」仍在")
ck(any("我的订单" in t for t in texts), "「我的订单」仍在")
ck(any("客服" in t for t in texts), "「客服」仍在")
ck(any("帮助" in t for t in texts), "「帮助」仍在")

print("=" * 60)
print("C. 活动关：老按钮 gift:show 兜底")
rec = prep(T)
T.handle_callback_query({"id": "c1", "data": "gift:show",
                         "message": {"message_id": 9,
                                     "chat": {"id": 123},
                                     "from": {"id": 123, "username": "u"}}})
_t = all_text(rec)
ck("没有进行中的赠送活动" in _t, "旧按钮提示活动已结束", repr(_t[:80]))
ck("满 3 次赠 24 小时卡" not in _t, "不再显示赠卡进度")
_items = flat(rec[-1]["kb"]) if rec else []
_cbs = [c for _, c in _items]
ck("gift:claim" not in _cbs, "旧按钮页面无领取入口")

print("=" * 60)
print("D. 活动关：gift:claim 拒绝")
_before = T._gift_state("123")
r = T.claim_gift("123", "u")
ck(r.get("ok") is False, "claim_gift 返回失败", r)
ck("未开启" in str(r.get("msg") or ""), "提示活动未开启", r.get("msg"))
ck(T._gift_state("123") == _before, "赠卡计数未变")

print("=" * 60)
print("E. 活动关：帮助页文案")
_hp = T.tpl_help_page()
ck("当前活动已结束" in _hp, "帮助页显示活动已结束", repr(_hp[-90:]))
ck("每买满 3 次自动获得" not in _hp, "帮助页不再写满3次赠卡")

print("=" * 60)
print("F. 活动开：全部恢复")
T = load(after="3")
rec = prep(T)
items = flat(T.kb_menu())
texts = [t for t, _ in items]
cbs = [c for _, c in items]
ck("🎁 赠卡活动" in texts, "主菜单恢复「赠卡活动」")
ck("gift:show" in cbs, "恢复 gift:show")
ck(T.gift_on() is True, "gift_on()=True")
_hp = T.tpl_help_page()
ck("赠卡怎么拿" in _hp, "帮助页恢复赠卡说明")
ck("每买满 3 次自动获得 1 张 24h 卡" in _hp, "帮助页恢复满3次文案")
_g = T.gift_status("123")
ck(_g.get("need") == 3, "赠卡状态仍需满 3 次", _g)
ck(T.tpl_gift(_g).count("满 3 次赠 24 小时卡") == 1, "赠卡页正常显示进度")

print()
print("=" * 60)
print("PASS %d / FAIL %d" % (len(PASS), len(FAIL)))
if FAIL:
    for f in FAIL:
        print("  FAILED: " + f)
    sys.exit(1)
print("ALL PASS")
shutil.rmtree(TMP, ignore_errors=True)