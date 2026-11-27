#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_join_restricted.py —— 【mk466】「明明进群了却说没进群」修复验证

用户反馈：
    「tg机器人也有问题，用户明明进群了机器人还提示用户没有进群」

实测真实数据（线上日志里被拒的三个用户，直接调 getChatMember）：
    1000000012 → 419飞投交流群 status = "restricted"
    1000000014 → 419飞投交流群 status = "restricted"
    8699519039 → 419飞投交流群 status = "left"   （这个是真的没进）

原白名单只有 creator/administrator/member，于是 restricted 被当成「未加入」，
把正经群成员挡在门外。restricted = 受限成员（人在群里，只是被限制发言等）。

修复：
  1) restricted 加入白名单
  2) 改为**黑名单式**判定：只有 left/kicked/空 才算未加入
  3) 未加入结果的缓存从 90 秒缩短到 15 秒（刚进群的人不用等）
"""
import os
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="join_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import tgbot as T          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def make_mock(status):
    """伪造 _one_chat_member：所有频道都返回给定 status。"""
    def _f(ch, uid):
        return ch, status, ""
    return _f


def main():
    print("隔离目录:", TMP)

    # ---------- 1. restricted 必须算已加入 ----------
    print("\n[1] restricted（受限成员）→ 算已加入")
    chk("restricted" in T._JOINED_STATUS,
        "restricted 在 _JOINED_STATUS 白名单里")

    orig = T._one_chat_member
    T._one_chat_member = make_mock("restricted")
    T._JOIN_CACHE.clear()
    try:
        ok, miss, err = T.check_join(111, use_cache=False)
    finally:
        T._one_chat_member = orig
    chk(ok is True, "★ restricted → 放行（修复前会被拒）")
    chk(miss == [], "没有缺失频道")

    # ---------- 2. 其它正常状态 ----------
    print("\n[2] 各种成员状态判定")
    for st, expect_ok in (("creator", True), ("administrator", True),
                          ("member", True), ("restricted", True),
                          ("left", False), ("kicked", False)):
        T._one_chat_member = make_mock(st)
        T._JOIN_CACHE.clear()
        try:
            ok, miss, _ = T.check_join(222, use_cache=False)
        finally:
            T._one_chat_member = orig
        chk(ok is expect_ok,
            "status=%-14s → %s" % (st, "放行" if expect_ok else "拒绝"))

    # ---------- 3. 未知状态不误挡 ----------
    print("\n[3] 未知状态 → 放行而非误挡")
    T._one_chat_member = make_mock("some_future_status")
    T._JOIN_CACHE.clear()
    try:
        ok, miss, _ = T.check_join(333, use_cache=False)
    finally:
        T._one_chat_member = orig
    chk(ok is True, "★ 未知状态按已加入处理（宁可放行也不误挡）")

    # ---------- 4. 空状态算未加入 ----------
    print("\n[4] 空状态 → 未加入（保守）")
    T._one_chat_member = make_mock("")
    T._JOIN_CACHE.clear()
    try:
        ok, miss, _ = T.check_join(444, use_cache=False)
    finally:
        T._one_chat_member = orig
    chk(ok is False, "空状态 → 拒绝（无法确认身份）")
    chk(len(miss) == len(T.REQUIRED_CHATS), "两个频道都算缺失")

    # ---------- 5. 缓存：成功 90s / 失败 15s ----------
    print("\n[5] 缓存时长区分（刚进群的人不用等 90 秒）")
    T._JOIN_CACHE.clear()
    T._one_chat_member = make_mock("restricted")
    try:
        T.check_join(555)                      # 成功 → 默认 TTL
        ent = T._JOIN_CACHE.get(555)
        chk(ent is not None and abs(float(ent[2]) - T._JOIN_CACHE_TTL) < 0.1,
            "成功结果缓存 %ss" % T._JOIN_CACHE_TTL)

        T._JOIN_CACHE.clear()
        T._one_chat_member = make_mock("left")
        T.check_join(556)                      # 失败 → 15s
        ent2 = T._JOIN_CACHE.get(556)
        chk(ent2 is not None and abs(float(ent2[2]) - 15.0) < 0.1,
            "★ 未加入结果只缓存 15s（实际 %ss）" % (float(ent2[2]) if ent2 else None))
    finally:
        T._one_chat_member = orig

    # ---------- 6. 缓存命中/过期 ----------
    print("\n[6] 缓存读写（兼容二元组与三元组）")
    T._JOIN_CACHE.clear()
    T._cache_put(777, (True, [], ""), ttl=60.0)
    chk(T._cache_get(777) == (True, [], ""), "三元组缓存可读")

    # 模拟旧格式二元组
    T._JOIN_CACHE[778] = (time.time(), (True, [], ""))
    chk(T._cache_get(778) == (True, [], ""), "★ 二元组旧格式也兼容（不崩）")

    # 过期
    T._JOIN_CACHE[779] = (time.time() - 999, (True, [], ""), 5.0)
    chk(T._cache_get(779) is None, "超过 TTL → 失效")

    # ---------- 7. 并发查询仍走 2 个频道 ----------
    print("\n[7] 两个频道都参与判定")
    calls = {"n": 0}
    def counting(ch, uid):
        calls["n"] += 1
        return ch, "member", ""
    T._one_chat_member = counting
    T._JOIN_CACHE.clear()
    try:
        T.check_join(888, use_cache=False)
    finally:
        T._one_chat_member = orig
    chk(calls["n"] == len(T.REQUIRED_CHATS),
        "查询了 %d 个频道（实际 %d）" % (len(T.REQUIRED_CHATS), calls["n"]))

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