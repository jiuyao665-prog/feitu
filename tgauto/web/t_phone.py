#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""t_phone.py —— 手机号规范化回归测试

锁定一个真实线上 bug：
    旧实现用 r"^(\\+\\d{1,4})0+(\\d+)$" 猜区号，对「区号本身以 0 结尾」的号码切错：
        +15550000001（孟加拉，区号 880）
        -> 被切成 +88 + 0 + 1710918515
        -> +881710918515（印度号段，号码变废）
    结果：+880 用户永远收不到验证码，而 +62/+86（区号后无 0）却正常。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tg_api as T

PASS = 0
FAIL = 0


def ck(name, cond, extra=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print("  [OK] %s" % name)
    else:
        FAIL += 1
        print("  [FAIL] %s  %s" % (name, extra))


def norm(s):
    return T._norm_phone_number(s)


print("=" * 62)
print("1) 区号表加载")
print("=" * 62)
codes = T._cc_set()
ck("区号表非空", len(codes) > 100, "count=%d" % len(codes))
for c in ("880", "62", "86", "1", "852", "886", "44", "81"):
    ck("含区号 +%s" % c, c in codes)

print("")
print("=" * 62)
print("2) 核心回归：+880 孟加拉（曾被切坏）")
print("=" * 62)
out, err = norm("+15550000001")
ck("+15550000001 保持不变", out == "+15550000001" and not err, "got=%s" % out)
out, err = norm("+88001710918515")
ck("+880 01710918515 -> +15550000001", out == "+15550000001" and not err, "got=%s" % out)
out, err = norm("+880 1710-918515")
ck("带空格/连字符也能规范", out == "+15550000001" and not err, "got=%s" % out)

print("")
print("=" * 62)
print("3) 其它区号不被误伤")
print("=" * 62)
cases = [
    ("+628123456789", "+628123456789"),
    ("+6208123456789", "+628123456789"),
    ("+8613800138000", "+8613800138000"),
    ("+86013800138000", "+8613800138000"),
    ("+14155552671", "+14155552671"),
    ("+85212345678", "+85212345678"),
    ("15550000001", "+15550000001"),
    ("+880 1710 918515", "+15550000001"),
]
for src, want in cases:
    out, err = norm(src)
    ck("%-20s -> %s" % (src, want), out == want and not err, "got=%s err=%s" % (out, err))

print("")
print("=" * 62)
print("4) 边界与错误处理")
print("=" * 62)
out, err = norm("")
ck("空号码报错", bool(err), "got=%s/%s" % (out, err))
out, err = norm("abc")
ck("纯字母报错", bool(err), "got=%s/%s" % (out, err))
out, err = norm("+88012")
ck("过短号码报错", bool(err), "out=%s err=%s" % (out, err))
out, err = norm("+1555000000112345")
ck("过长号码报错", bool(err), "out=%s err=%s" % (out, err))

print("")
print("=" * 62)
print("5) 无区号表时的保守回退")
print("=" * 62)
_old = T._CC_CACHE
T._CC_CACHE = set()
out, err = norm("+15550000001")
ck("无区号表也不把号码改坏", out.startswith("+880") or out == "+15550000001",
   "got=%s" % out)
T._CC_CACHE = _old

print("")
print("=" * 62)
print("结果：%d 通过 / %d 失败" % (PASS, FAIL))
print("=" * 62)
sys.exit(1 if FAIL else 0)