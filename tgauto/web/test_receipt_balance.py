#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_receipt_balance.py —— 【mk463】下注回执余额校准 专项测试

背景（用户反馈）：
    「机器人回复我消息下面有个余额，这个余额就是我下注后的余额。
      你做的那个显示计算都不准。」

根因：
    原实现只靠 balance_watch_open 挂**实时监听**。一旦注册失败
    （TG 未授权 / worker 刚启动还没连上 / 机器人回复比注册更快），
    就永远拿不到回执 → 余额只能靠本地加减法推算 → 越算越偏。

修复：
    新增 tg.fetch_bet_receipt_balance()，发注后**主动拉取**群里最近消息，
    找出带「余额」的下注回执并解析，天然可以每期校准。

本测试验证：
  1. 用户截图里的真实回执能被解析出正确余额
  2. 干扰消息（群公告/期号行/下注行单独）不会被误判为余额
  3. 期号匹配：对得上优先，对不上也接受
  4. 完整链路：拉取逻辑能选中正确的那条消息（打桩模拟 Telegram）
"""
import os
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="rcpt_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

from balance_parse import parse_balance   # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


# 用户截图里的真实回执
REAL = """👤顺风【8810041254】
🎲 期号: 1f456a388c737bab261a2a4826d3dd0c
极小 -17290 KKCOIN - ✅ 投注成功
——————————————————
💰余额：11500000.29 KKCOIN"""


def main():
    print("隔离目录:", TMP)

    # ---------- 1. 真实回执解析 ----------
    print("\n[1] 用户真实回执解析")
    r = parse_balance(REAL, main_coin="KKCOIN")
    chk(r.get("ok") is True, "解析 ok=True")
    chk(r.get("found") is True, "found=True")
    chk(abs(float(r.get("main_amount")) - 11500000.29) < 0.01,
        "余额 = %.2f（应为 11500000.29）" % float(r.get("main_amount")))
    chk(r.get("main") == "KKCOIN", "主币种 = KKCOIN")

    # ---------- 2. 干扰消息不误判 ----------
    print("\n[2] 干扰消息不应被当成余额")
    bad = {
        "群公告": "👏 欢迎 凛辞 加入群组!!!",
        "只有期号": "🎲 期号: 1f456a388c737bab261a2a4826d3dd0c",
        "只有下注行": "极小 -17290 KKCOIN - ✅ 投注成功",
        "切换货币按钮": "切换货币",
        "庄家信息": "庄家信息",
    }
    for name, txt in bad.items():
        rr = parse_balance(txt, main_coin="KKCOIN")
        chk(rr.get("found") is not True, "%s → 未识别为余额" % name)

    # ---------- 3. 只有余额行也能解析 ----------
    print("\n[3] 单独余额行可解析")
    r3 = parse_balance("💰余额：11500000.29 KKCOIN", main_coin="KKCOIN")
    chk(r3.get("found") is True, "单独余额行 → found=True")
    chk(abs(float(r3.get("main_amount")) - 11500000.29) < 0.01, "金额正确")

    # ---------- 4. 完整拉取链路（打桩） ----------
    print("\n[4] fetch_bet_receipt_balance 拉取链路")

    import tg_api as tg

    class FakeMsg(object):
        def __init__(self, text):
            self.raw_text = text

    # 模拟群聊最近消息：干扰在前，真回执在后
    FEED = [
        FakeMsg("👏 欢迎 凛辞 加入群组!!!"),
        FakeMsg("🎲 期号: 1f456a388c737bab261a2a4826d3dd0c"),
        FakeMsg(REAL),
        FakeMsg("💰余额：999.99 KKCOIN"),        # 旧的余额消息
    ]

    class FakeClient(object):
        def __init__(self):
            self._ent = None

        async def is_user_authorized(self):
            return True

        async def get_entity(self, e):
            return "ENT"

        def iter_messages(self, ent, limit=10):
            class _It(object):
                def __init__(self, items):
                    self.items = items
                    self.i = 0

                def __aiter__(self):
                    return self

                async def __anext__(self):
                    if self.i >= len(self.items):
                        raise StopAsyncIteration
                    v = self.items[self.i]
                    self.i += 1
                    return v
            return _It(FEED[:limit])

    class FakeWorker(object):
        """直接复用 TGWorker 的异步实现，但换掉 client。"""

        def __init__(self):
            self.client = FakeClient()
            self._ent_cache = {}

        async def is_user_authorized(self):
            return True

        async def _is_authorized(self):
            return True

    w = FakeWorker()
    # 复用真实实现
    import asyncio
    res = None
    try:
        loop = asyncio.new_event_loop()
        res = loop.run_until_complete(
            tg.TGWorker._fetch_bet_receipt_async(
                w, "https://t.me/test", 12, "KKCOIN", None))
        loop.close()
    except Exception as e:
        res = {"ok": False, "error": repr(e)}

    chk(isinstance(res, dict), "返回 dict")
    if isinstance(res, dict) and res.get("ok"):
        chk(abs(float(res.get("amount")) - 11500000.29) < 0.01,
            "★ 拉到正确余额 %.2f" % float(res.get("amount")))
    else:
        chk(False, "★ 拉取失败: %r" % (res.get("error") if isinstance(res, dict) else res,))

    # ---------- 5. 期号匹配 ----------
    print("\n[5] 期号过滤")
    FEED2 = [FakeMsg(REAL)]
    w2 = FakeWorker()
    w2.client.iter_messages = (
        lambda ent, limit=10: FakeClient().iter_messages(ent, limit))
    loop = asyncio.new_event_loop()
    res2 = loop.run_until_complete(
        tg.TGWorker._fetch_bet_receipt_async(
            w2, "t", 12, "KKCOIN", "1f456a388c737bab261a2a4826d3dd0c"))
    loop.close()
    chk(res2.get("ok") is True, "期号能对上 → 命中")

    loop = asyncio.new_event_loop()
    res3 = loop.run_until_complete(
        tg.TGWorker._fetch_bet_receipt_async(
            w2, "t", 12, "KKCOIN", "不存在的期号"))
    loop.close()
    chk(res3.get("ok") is False, "期号对不上 → 跳过（避免用旧余额）")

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