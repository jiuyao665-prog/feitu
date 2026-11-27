# -*- coding: utf-8 -*-
"""test_mk431_fixes.py —— 本轮安全/逻辑修复的回归测试

覆盖：
  A1/A2  长龙形态（alt 方向、abb 断裂）        → 见 test_dragon_patterns.py
  A3     ip_guard 三件套（hit/login_fail/_whitelisted）
  A4     明文口令不再落盘 + 旧数据清洗
  A5     is_admin 不可经 HTTP 写入
  B1     PUBLIC_READ 只对 GET 生效
  B2     公式白名单禁止幂运算
  B5     user_ctx 线程局部不残留
  B6     抢红包去重/暂停/统计按用户隔离
  C1     engine_state/report/dragon 原子写
  C2     mgPer 不得放宽资金风控

跑法：cd tgauto/web && python test_mk431_fixes.py
"""
import json
import os
import sys
import tempfile
import time

sys.path.insert(0, ".")

# 必须在 import 任何项目模块之前设好隔离目录，避免污染真实 users.json
os.environ.setdefault("TGAUTO_USERDATA_DIR", tempfile.mkdtemp(prefix="mk431_"))

FAILS = []


def _ok(name, cond, detail=""):
    if cond:
        print("  [OK]   %s %s" % (name, detail))
    else:
        print("  [FAIL] %s %s" % (name, detail))
        FAILS.append(name)


# --------------------------------------------------------------------- A3
def test_ip_guard():
    print("\n== A3 ip_guard 三件套（原来这三个函数根本不存在）==")
    import ip_guard as IG

    for fn in ("hit", "login_fail", "login_ok", "_whitelisted", "counters"):
        _ok("存在 %s()" % fn, hasattr(IG, fn))

    for ip in ("127.0.0.1", "10.1.2.3", "192.168.1.5", "172.20.0.1", ""):
        _ok("豁免 %r" % (ip or "空"), IG._whitelisted(ip) is True)
    for ip in ("8.8.8.8", "45.33.12.9", "1.1.1.1"):
        _ok("不豁免 %r" % ip, IG._whitelisted(ip) is False)

    tmpd = tempfile.mkdtemp(prefix="ipg_")
    old_file = IG._FILE
    IG._FILE = os.path.join(tmpd, "ip_bans.json")
    IG._CACHE["mtime"] = 0
    IG._CACHE["data"] = {}
    _orig = (IG.RATE_MAX, IG.ERR_MAX, IG.LOGIN_MAX)
    try:
        IG.RATE_MAX = 5
        ig_ip = "203.0.113.77"
        banned, reason = False, ""
        for _ in range(6):
            b, reason = IG.hit(ig_ip, "/api/ping", 200)
            banned = banned or b
        _ok("请求量超限会封禁", banned, "reason=%r" % (reason,))
        _ok("封禁已落盘", IG.is_banned(ig_ip)[0] is True)
        IG.unban(ig_ip)

        IG.RATE_MAX = 10 ** 9
        IG.ERR_MAX = 3
        ig_ip2 = "203.0.113.88"
        banned = False
        for _ in range(4):
            b, _r = IG.hit(ig_ip2, "/api/x", 500)
            banned = banned or b
        _ok("异常量超限会封禁", banned)
        IG.unban(ig_ip2)

        IG.LOGIN_MAX = 3
        ig_ip3 = "203.0.113.99"
        banned = False
        for _ in range(4):
            b, _r = IG.login_fail(ig_ip3)
            banned = banned or b
        _ok("登录失败超限会封禁", banned)
        IG.login_ok(ig_ip3)
        _ok("login_ok 清掉计数", IG.counters()["loginFails"] == 0)
        IG.unban(ig_ip3)
    finally:
        IG.RATE_MAX, IG.ERR_MAX, IG.LOGIN_MAX = _orig
        IG._FILE = old_file
        IG._CACHE["mtime"] = 0
        IG._CACHE["data"] = {}


# --------------------------------------------------------------------- A4
def test_plain_pwd():
    print("\n== A4 明文口令不再落盘 ==")
    src = open("api.py", encoding="utf-8").read()
    # 注意：源码里仍有注释提到 pwd_plain（说明历史），
    # 所以这里只断言「不存在真正的赋值语句」
    import re as _re
    # 逐行检查，跳过注释行（源码注释里保留了历史说明）
    _writes = []
    for _ln in src.split("\n"):
        _s = _ln.strip()
        if _s.startswith("#"):
            continue
        if _re.search(r'\[\s*"pwd_plain"\s*\]\s*=', _ln):
            _writes.append(_s)
    _ok("api.py 没有写 pwd_plain 的赋值", len(_writes) == 0,
        "找到 %d 处：%s" % (len(_writes), _writes[:2]))
    _ok("有 _scrub_plain_pwd", "def _scrub_plain_pwd" in src)
    _ok("_save_users 里调用清洗",
        "_scrub_plain_pwd()" in src.split("def _save_users")[1][:900])

    adm = open("admin_site.py", encoding="utf-8").read()
    seg = adm.split("def user_pwd")[1][:2000]
    _ok("后台不再返回明文", 'u.get("pwd_plain")' not in seg)

    import api
    fake = {"a": {"username": "a", "pwd_plain": "123456", "pwd_plain_at": 1},
            "b": {"username": "b"}}
    n = api._scrub_plain_pwd(fake)
    _ok("清洗 1 个用户", n == 1, "n=%d" % n)
    _ok("字段已删除", "pwd_plain" not in fake["a"])


# --------------------------------------------------------------------- A5
def test_is_admin_readonly():
    print("\n== A5 is_admin 不可经 HTTP 写入 ==")
    src = open("admin_api.py", encoding="utf-8").read()
    _ok("admin_api 不再写 is_admin",
        'api.USERS[name]["is_admin"] = ' not in src)

    adm = open("admin_site.py", encoding="utf-8").read()
    seg = adm.split('@app.route("/admin/api/user/save"')[1][:220]
    _ok("admin_site 的 save 有独立 adm 鉴权", "@require_adm" in seg)


# --------------------------------------------------------------------- B1
def test_public_read_method():
    print("\n== B1 PUBLIC_READ 只对 GET 生效 ==")
    src = open("api.py", encoding="utf-8").read()
    _ok("闸门里检查了 request.method",
        'request.method in ("GET", "HEAD", "OPTIONS")' in src)
    seg = src.split("def _global_auth_gate")[1][:8000]
    _ok("AUTH_WHITELIST 单独放行", "if p in AUTH_WHITELIST:" in seg)
    _ok("PUBLIC_READ 非 GET 返回 401", "该操作需要登录" in src)


# --------------------------------------------------------------------- B2
def test_formula_guard():
    print("\n== B2 公式白名单禁止幂运算 ==")
    import algo_store as AS

    bad = ["9**9**9**9", "7**(10**8)", "9**2", "1//0", "1++1", "((",
           "(1))("]
    for f in bad:
        ok, why = AS._formula_ok(f)
        _ok("拒绝 %-14s" % f, ok is False, "→ %s" % why)
    # 未知变量由 _safe_eval 的后续校验负责（_formula_ok 只管字符/结构），
    # 这里单独验证 add_algo 路径会拒绝
    try:
        AS._safe_eval("a9+1", 0, [])
        _ok("拒绝未知变量 a9+1", False, "没抛异常")
    except Exception as e:
        _ok("拒绝未知变量 a9+1", True, "→ %s" % e)

    good = ["(a1+b1+c1+d1)%28", "(a1*2+b1*3+c1*5)%28",
            "(d3*a2)%10+(a1*a3)%10+(c2*a2)%10",
            "(a1+b1+c1+d1*3.14159265358979)*7.30548851"]
    for f in good:
        ok, why = AS._formula_ok(f)
        _ok("放行 %-46s" % f[:46], ok is True, "" if ok else why)

    import pc28_ai as PA
    n_bad = 0
    for cat, arr in PA.BUILTIN_FORMULAS.items():
        for it in arr:
            ok, _w = AS._formula_ok(it.get("formula", ""))
            if not ok:
                n_bad += 1
                print("       内置公式被拒: %s %s" % (cat, it.get("formula")))
    _ok("全部内置公式仍可用", n_bad == 0, "被拒 %d 条" % n_bad)


# --------------------------------------------------------------------- B5
def test_user_ctx_isolation():
    print("\n== B5 user_ctx 不跨请求残留 ==")
    src = open("api.py", encoding="utf-8").read()
    _ok("有 before_request 重置", "def _bind_user_ctx" in src)
    _ok("有 teardown_request 清理", "def _unbind_user_ctx" in src)
    _ok("teardown 里调 clear_current",
        "clear_current" in src.split("def _unbind_user_ctx")[1][:500])

    import user_ctx as UC
    UC.set_current("alice")
    _ok("设置后读 alice", UC.get_current() == "alice")
    UC.clear_current()
    _ok("清空后回落默认", UC.get_current() == UC.DEFAULT_USER)


# --------------------------------------------------------------------- B6
def test_redpacket_isolation():
    print("\n== B6 抢红包去重/暂停/统计按用户隔离 ==")
    import redpacket_grab as RP

    chat, mid = -1001234567890, 777
    RP.mark_done(0, chat, mid, "alice")
    _ok("alice 记为已抢", RP.already_done(0, chat, mid, "alice") is True)
    _ok("bob 不受影响（原来会串号）",
        RP.already_done(0, chat, mid, "bob") is False)

    RP._set_pause("alice", time.time() + 600)
    _ok("alice 处于暂停", RP._pause_of("alice") > time.time())
    _ok("bob 不受 alice 限流影响", RP._pause_of("bob") == 0)
    RP._set_pause("alice", 0)

    RP._stat_of("alice")["ok"] += 5
    _ok("alice 统计 5", RP._stat_of("alice")["ok"] == 5)
    _ok("bob 统计 0", RP._stat_of("bob")["ok"] == 0)

    c1 = RP.cached_config("alice")
    c2 = RP.cached_config("alice")
    _ok("配置走缓存（同一对象）", c1 is c2)
    c1["enabled"] = True
    RP.save_config(c1, "alice")
    _ok("save 后缓存已同步", RP.cached_config("alice").get("enabled") is True)


# --------------------------------------------------------------------- C1
def test_atomic_write():
    print("\n== C1 原子写 ==")
    for fn, name, width in (("api.py", "def _save_state", 3200),
                            ("report_store.py", "def save(d)", 1600),
                            ("dragon_store.py", "def save(d)", 1600)):
        src = open(fn, encoding="utf-8").read()
        seg = src.split(name)[1][:width]
        _ok("%-18s 用 os.replace" % fn, "os.replace(" in seg)
        _ok("%-18s 无裸 open(...,'w')" % fn,
            'open(_store(), "w"' not in seg
            and 'open(_state_file(), "w"' not in seg)


# --------------------------------------------------------------------- C2
def test_mgper_no_bypass():
    print("\n== C2 mgPer 不得放宽资金风控 ==")
    import chase_store as C

    d = C._blank()
    d["martingale"] = True
    d["mgEvery"] = 40
    d["mgStep"] = 10
    d["mgMaxStake"] = 500
    d["mgMaxLevel"] = 5

    d["mgPer"] = {"13": {"maxStake": 99999999, "maxLevel": 30}}
    every, step, maxlv, cap = C._mg_cfg_of(d, 13)
    _ok("maxStake 仍为全局 500（不能放宽）", cap == 500, "cap=%s" % cap)
    _ok("maxLevel 仍为全局 5（不能放宽）", maxlv == 5, "maxlv=%s" % maxlv)

    d["mgPer"] = {"13": {"maxStake": 100, "maxLevel": 2}}
    every, step, maxlv, cap = C._mg_cfg_of(d, 13)
    _ok("maxStake 可收紧到 100", cap == 100, "cap=%s" % cap)
    _ok("maxLevel 可收紧到 2", maxlv == 2, "maxlv=%s" % maxlv)

    d["mgPer"] = {"13": {"every": 20, "step": 100}}
    every, step, maxlv, cap = C._mg_cfg_of(d, 13)
    _ok("every 可逐号覆盖", every == 20, "every=%s" % every)
    _ok("step 可逐号覆盖", step == 100.0, "step=%s" % step)

    d["mgPer"] = {"13": {"maxStake": 99999999}}
    amt = C._mg_stake(d, 10, 400, num=13)
    _ok("注额不超过 cap", amt <= 500, "amt=%s" % amt)


# --------------------------------------------------------------------- run
def main():
    for fn in (test_ip_guard, test_plain_pwd, test_is_admin_readonly,
               test_public_read_method, test_formula_guard,
               test_user_ctx_isolation, test_redpacket_isolation,
               test_atomic_write, test_mgper_no_bypass):
        try:
            fn()
        except Exception as e:
            import traceback
            traceback.print_exc()
            FAILS.append("%s 抛异常: %r" % (fn.__name__, e))
    print("\n" + "=" * 60)
    if FAILS:
        print("失败 %d 项：" % len(FAILS))
        for f in FAILS:
            print("  -", f)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())