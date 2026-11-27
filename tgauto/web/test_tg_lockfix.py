#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_tg_lockfix.py —— 【mk460】`database is locked` 修复验证

背景：mk265 的 hard_close() 在 disconnect 超时后仍直接丢弃 client 引用，
      导致 Telethon 的 SQLite session 留下未提交事务（xxx.session-journal），
      下次重建 worker 时 SQLite 判定被锁 → boot failed: database is locked
      → 前端永远显示「TG 连接已断开」。

本测试验证 4 件事：
  1. _purge_stale_journal() 能删掉残留 journal
  2. journal 不存在时调用不报错、返回 False
  3. _use_session_copy() 能造出独立副本，且 session_path() 会切到副本
  4. _boot() 遇到锁错误会重试并最终成功（打桩模拟）

全部用临时目录，绝不碰线上真实 session。
"""
import os
import sqlite3
import sys
import tempfile

TMP = tempfile.mkdtemp(prefix="tglock_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

import tg_api as tg          # noqa: E402

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def make_fake_session(prefix, rows=1):
    """造一个最小的 Telethon 风格 session（SQLite）。"""
    p = prefix + ".session"
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE IF NOT EXISTS sessions "
              "(dc_id INTEGER PRIMARY KEY, server_address TEXT, port INTEGER, "
              "auth_key BLOB, date INTEGER, takeout_id INTEGER)")
    c.execute("INSERT OR REPLACE INTO sessions VALUES (?,?,?,?,?,?)",
              (2, "149.154.167.51", 443, b"k" * 256, 0, None))
    c.commit()
    c.close()
    return p


def main():
    print("隔离目录:", TMP)
    owner = "locktest"
    slot = 0

    # 准备一份 session
    prefix = tg.session_path_of(owner, slot)
    sp = make_fake_session(prefix)
    chk(os.path.exists(sp), "已创建测试 session")

    w = tg.TGWorker(owner, slot)
    chk(w.owner == owner, "worker owner 正确")

    # ---------- 1. 清理残留 journal ----------
    print("\n[1] _purge_stale_journal 清理残留 journal")
    jp = sp + "-journal"
    with open(jp, "wb") as f:
        f.write(b"J" * 4096)          # 伪造 4KB 残留事务
    chk(os.path.exists(jp), "journal 已伪造")
    r = w._purge_stale_journal()
    chk(r is True, "返回 True 表示确实删了")
    chk(not os.path.exists(jp), "journal 已被删除")
    chk(os.path.exists(sp), "★ 主 session 未被误删")

    # ---------- 2. 无 journal 时不报错 ----------
    print("\n[2] 无 journal 时安全返回")
    r2 = w._purge_stale_journal()
    chk(r2 is False, "返回 False（没有可删的）")

    # ---------- 3. session 副本 ----------
    print("\n[3] _use_session_copy 生成独立副本")
    ok = w._use_session_copy()
    chk(ok is True, "副本创建成功")
    newpath = w.session_path()
    chk(newpath != prefix, "session_path() 已切换到副本")
    chk(os.path.exists(newpath + ".session"), "副本文件真实存在")
    chk(os.path.exists(sp), "★ 原 session 仍在（未破坏）")

    # 副本应是独立的 sqlite，能读能写
    try:
        c = sqlite3.connect(newpath + ".session")
        n = c.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
        c.close()
        chk(n == 1, "副本可正常读取（%d 行）" % n)
    except Exception as e:
        chk(False, "副本读取失败: %r" % (e,))

    # ---------- 4. _boot 遇锁重试 ----------
    print("\n[4] _boot 遇锁定错误会自动重试")
    import asyncio

    w2 = tg.TGWorker("lockretry", 0)
    calls = {"n": 0}

    class FakeClient(object):
        def __init__(self, path, *a, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise sqlite3.OperationalError("database is locked")

        async def connect(self):
            return True

        def is_connected(self):
            return True

        async def disconnect(self):
            return True

    _orig = tg.TelegramClient
    _orig_ok = tg.TELETHON_OK
    tg.TelegramClient = FakeClient
    tg.TELETHON_OK = True
    try:
        asyncio.get_event_loop().run_until_complete(w2._boot())
    except Exception:
        # Python3.12 无默认 loop 时新建一个
        loop = asyncio.new_event_loop()
        loop.run_until_complete(w2._boot())
        loop.close()
    finally:
        tg.TelegramClient = _orig
        tg.TELETHON_OK = _orig_ok

    chk(calls["n"] >= 2, "★ 尝试了至少 2 次（实际 %d）" % calls["n"])
    chk(w2.ready is True, "最终连接成功（ready=True）")
    chk(w2.last_error == "", "last_error 已清空")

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