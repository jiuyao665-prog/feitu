#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_vip_expire.py —— VIP 到期自动全停 隔离测试（mk448）

铁律：不碰真实 users.json / data/users。
全部指向临时目录。
"""
import json
import os
import shutil
import sys
import tempfile
import time
from datetime import datetime, timedelta

TMP = tempfile.mkdtemp(prefix="vipexp_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP

WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)

USERDIR = os.path.join(TMP, "u1")
os.makedirs(USERDIR, exist_ok=True)

# 假 api 模块（避免 import 真的 api.py 拉起整个 Flask）
import types
fake = types.ModuleType("api")


class _FakeStates(object):
    def __init__(self):
        self.d = {}

    def of(self, u):
        return self.d.setdefault(u, {})


fake._STATES = _FakeStates()
fake.USERS = {}
fake.log = lambda *a, **k: None
sys.modules["api"] = fake

import maintenance as MT          # noqa: E402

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


def write(fn, data):
    with open(os.path.join(USERDIR, fn), "w", encoding="utf-8") as f:
        json.dump(data, f)


def read(fn):
    p = os.path.join(USERDIR, fn)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def setup_running():
    """造一个「引擎在跑 + 各种自动开关全开」的用户。"""
    write("engine_state.json", {
        "engine_running": True,
        "engine_started_at": int(time.time()) - 60,
        "runtime": {"stopped_reason": ""},
        "records": [],
    })
    write("report_config.json", {"enabled": True})
    write("chase_config.json", {"enabled": True})
    write("dragon_config.json", {"enabled": True})
    write("pair_config.json", {"enabled": True})
    write("follow_config.json", {"enabled": True})
    write("redpacket.json", {"enabled": True})
    write("service_notice.json", {"enabled": True})


def main():
    import unittest.mock as mock

    # 让 maintenance 认为 u1 的数据目录就是 USERDIR
    real_user_dir = None
    try:
        import user_ctx as uc
        real_user_dir = uc.user_dir
        # 只把 u1 映射到 USERDIR，其它名字返回不存在的路径
        def _fake_ud(name=None, create=True):
            if str(name) == 'u1':
                return USERDIR
            return os.path.join(TMP, 'not_exist_' + str(name))
        uc.user_dir = _fake_ud
    except Exception:
        pass

    print("隔离目录:", TMP)
    print("\n[1] halt_user 只停这一个用户")
    setup_running()
    fake._STATES.d.clear()
    fake._STATES.of("u1")["engine_running"] = True
    fake._STATES.of("other")["engine_running"] = True   # 别人的引擎

    before_other = dict(fake._STATES.of("other"))
    r = MT.halt_user("u1", reason="VIP 到期自动停止")
    chk(r.get("ok"), "halt_user 返回 ok")
    chk("引擎" in (r.get("what") or []), "停止了引擎")
    chk("自动报数" in (r.get("what") or []), "停止了自动报数")
    chk("自动抢红包" in (r.get("what") or []), "停止了自动抢红包")

    # 磁盘
    es = read("engine_state.json")
    chk(es.get("engine_running") is False, "磁盘 engine_running=False")
    chk(es.get("runtime", {}).get("stopped_reason") == "VIP 到期自动停止",
        "磁盘记了停止原因: %s" % es.get("runtime", {}).get("stopped_reason"))
    for fn, label in (("report_config.json", "自动报数"),
                      ("chase_config.json", "自动追号"),
                      ("pair_config.json", "特殊杀组"),
                      ("follow_config.json", "跟投"),
                      ("redpacket.json", "抢红包")):
        d = read(fn)
        chk(d.get("enabled") is False, "%s 已关闭（文件 %s）" % (label, fn))

    # 内存
    chk(fake._STATES.of("u1").get("engine_running") is False,
        "★ 内存里 engine_running 也被置 False（正在跑的线程会立刻停）")
    chk(fake._STATES.of("u1").get("runtime", {}).get("stopped_reason")
        == "VIP 到期自动停止", "内存里也记了停止原因")

    print("\n[2] 绝不误伤其他用户")
    chk(fake._STATES.of("other").get("engine_running") is True,
        "other 用户的引擎仍在运行")

    print("\n[3] 重复调用是幂等的")
    r2 = MT.halt_user("u1")
    chk(r2.get("ok") is True, "第二次调用不报错")
    chk(r2.get("what") == [], "第二次没有可停的（已是全停状态）")

    print("\n[4] 不存在的用户不炸")
    r3 = MT.halt_user("no_such_user")
    chk(r3.get("ok") is False, "返回失败而不是抛异常")
    chk("目录不存在" in str(r3.get("msg")), "提示目录不存在")

    print("\n[5] 空用户名不炸")
    r4 = MT.halt_user("")
    chk(r4.get("ok") is False, "空用户名返回失败")

    if real_user_dir:
        try:
            import user_ctx as uc
            uc.user_dir = real_user_dir
        except Exception:
            pass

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