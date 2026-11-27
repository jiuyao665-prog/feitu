#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_tgbot_perf.py —— 【mk458】TG 机器人响应速度优化 专项测试

验证 5 件事：
  1. Session 复用：两次以上调用不会重建连接（连接池命中）
  2. tg_call 网络异常会重连重试，且重试后能成功
  3. check_join 结果缓存：命中时 0 次网络调用
  4. check_join 出错时**不缓存**（避免一次抖动让用户 90 秒不能用）
  5. 两个频道是并发查询，不是串行（耗时 ≈ 1×RTT，而非 2×）

全部打桩，不碰真实网络、不发真实请求。
"""
import os
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="tgbot_perf_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import tgbot as T          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def main():
    print("隔离目录:", TMP)

    # ---------------- 1. Session 复用 ----------------
    print("\n[1] Session 复用（不重复握手）")
    T._session = None
    s1 = T._get_session()
    s2 = T._get_session()
    chk(s1 is s2, "两次 _get_session() 返回同一对象（连接池复用）")
    chk(T._session is not None, "_session 已缓存")

    # ---------------- 2. 网络异常重试 ----------------
    print("\n[2] tg_call 网络异常 → 重连重试")
    calls = {"n": 0}

    class FakeResp(object):
        def json(self):
            return {"ok": True, "result": {"username": "testbot"}}

    class FlakySession(object):
        """第一次抛异常，第二次成功。"""
        def post(self, *a, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise IOError("connection reset by peer")
            return FakeResp()

        def close(self):
            pass

    T._session = FlakySession()
    r = T.tg_call("getMe", retries=1)
    chk(r.get("ok") is True, "重试后成功（共 %d 次调用）" % calls["n"])
    chk(calls["n"] == 2, "确实重试了 1 次")

    # 失败不重试业务错误
    print("\n[2b] Telegram 明确报错时不重试（省额度）")
    biz = {"n": 0}

    class BizSession(object):
        def post(self, *a, **kw):
            biz["n"] += 1

            class R(object):
                def json(self_inner):
                    return {"ok": False, "description": "Bad Request: chat not found"}
            return R()

        def close(self):
            pass

    T._session = BizSession()
    r = T.tg_call("sendMessage", retries=2)
    chk(r.get("ok") is False, "业务错误返回 ok=False")
    chk(biz["n"] == 1, "业务错误只调 1 次（不浪费重试）")

    # ---------------- 3. 缓存命中 = 0 网络 ----------------
    print("\n[3] check_join 缓存命中 → 0 次网络调用")
    T._JOIN_CACHE.clear()
    T.REQUIRE_JOIN = True
    net = {"n": 0}

    def fake_one(ch, uid):
        net["n"] += 1
        time.sleep(0.04)
        return ch, "member", ""

    T._one_chat_member = fake_one

    t = time.time()
    ok1, m1, e1 = T.check_join(424242)
    d1 = (time.time() - t) * 1000
    chk(net["n"] == 2, "首次：2 个频道各查 1 次（网络调用 %d）" % net["n"])

    t = time.time()
    ok2, m2, e2 = T.check_join(424242)
    d2 = (time.time() - t) * 1000
    chk(net["n"] == 2, "第二次：0 新增网络调用（仍为 %d）" % net["n"])
    chk(d2 < 1.0, "第二次耗时 %.3f ms（应 < 1ms）" % d2)
    chk(d1 > d2, "首次 %.0f ms > 缓存 %.3f ms" % (d1, d2))
    chk(ok1 == ok2 and m1 == m2, "两次结果一致")

    # ---------------- 4. 出错不缓存 ----------------
    print("\n[4] 校验出错 → 不写缓存（可立即重试）")
    T._JOIN_CACHE.clear()
    net2 = {"n": 0}

    def fail_one(ch, uid):
        net2["n"] += 1
        return ch, None, "Forbidden: bot is not a member"

    T._one_chat_member = fail_one
    o, _, err = T.check_join(555)
    chk(o is False and err != "", "出错返回 ok=False + err")
    chk(T._cache_get(555) is None, "★ 出错结果没有被缓存")

    net2["n"] = 0
    T.check_join(555)
    chk(net2["n"] == 2, "再查一次仍真实走网络（%d 次）" % net2["n"])

    # ---------------- 5. 并发不是串行 ----------------
    print("\n[5] 两个频道并发查询（耗时 ≈ 1 个 RTT，不是 2 个）")
    T._JOIN_CACHE.clear()
    SLOW = 0.30

    def slow_one(ch, uid):
        time.sleep(SLOW)
        return ch, "member", ""

    T._one_chat_member = slow_one
    t = time.time()
    T.check_join(88888, use_cache=False)
    cost = time.time() - t
    chk(cost < SLOW * 1.7,
        "总耗时 %.2fs（串行会是 %.2fs，并发应接近 %.2fs）"
        % (cost, SLOW * 2, SLOW))

    # ---------------- 6. 缓存过期 ----------------
    print("\n[6] 缓存 TTL 生效")
    T._JOIN_CACHE.clear()
    T._one_chat_member = fake_one
    T.check_join(99999)
    hit = T._cache_get(99999)
    chk(hit is not None, "刚写入 → 能命中")
    # 手动把时间戳往前拨，模拟过期
    # 【mk466】缓存结构已从二元组升级为三元组 (ts, val, ttl)，
    #          测试要兼容两种形态，否则解包会炸。
    _ent = T._JOIN_CACHE[99999]
    if len(_ent) >= 3:
        T._JOIN_CACHE[99999] = (_ent[0] - T._JOIN_CACHE_TTL - 1, _ent[1], _ent[2])
    else:
        T._JOIN_CACHE[99999] = (_ent[0] - T._JOIN_CACHE_TTL - 1, _ent[1])
    chk(T._cache_get(99999) is None, "超过 TTL → 失效")

    # ---------------- 汇总 ----------------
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