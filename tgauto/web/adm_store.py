#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""adm_store.py —— 独立后台管理员账号存储（与主站 users.json 完全隔离）

设计要点：
  * 独立文件 admins.json，与 users.json 同级但**互不相通**
  * 后台账号不能登录主站；主站账号不能登录后台
  * 独立密码哈希 sha256(salt+pwd)，不复用主站 _hash_pwd
  * 记录每个后台管理员的登录流水（成功/失败、IP、UA、时间）
  * 原子写（.tmp + os.replace）
"""
import hashlib
import hmac        # 【mk431】后台口令校验改用 hmac.compare_digest（防时序侧信道）
import json
import os
import secrets
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()
# 【mk431】后台口令用 PBKDF2（与主站同强度）。原为单轮 sha256，太弱。
PBKDF2_ROUNDS = 120000
try:
    import user_ctx as _uc
except Exception:
    _uc = None
# 【mk169 修复】原实现读 `_uc.DATA_DIR`（该属性不存在，正确的是 USERS_DIR）
#   → 永远回落到 _HERE。看起来「碰巧对」，但意味着 TGAUTO_USERDATA_DIR
#   隔离对 admins.json **完全无效**——测试会写坏真实后台账号文件。
#   修法：**默认位置不变**（_HERE，线上 /opt/n28/tgauto/web/admins.json），
#   只在显式给了 TGAUTO_USERDATA_DIR 时才重定向。
_DATA_DIR = os.environ.get("TGAUTO_USERDATA_DIR") or _HERE
if not _DATA_DIR:
    _DATA_DIR = _HERE
# 保留 _uc 引用（其它代码可能依赖），但不再用它推导目录
_ = _uc

# 首次运行时自动创建的最高管理员
DEFAULT_USER = "admin"
# 【mk161 安全加固】原为 DEFAULT_PWD = "419ft@admin"，已随源码泄露。
#   改为从 /opt/n28/_ADM_BOOTSTRAP（600 权限）读取随机口令；
#   文件不存在时生成一枚并写入，代码里不再保留任何明文口令。
def _bootstrap_pwd():
    """后台 bootstrap 口令：优先读 600 权限文件，其次生成。"""
    _p = "/opt/n28/_ADM_BOOTSTRAP"
    try:
        with open(_p, encoding="utf-8") as _f:
            _v = _f.read().strip()
        if _v:
            return _v
    except Exception:
        pass
    import secrets as _s
    _v = _s.token_urlsafe(18)
    try:
        with open(_p, "w", encoding="utf-8") as _f:
            _f.write(_v)
        import os as _o
        _o.chmod(_p, 0o600)
    except Exception:
        pass
    return _v


DEFAULT_PWD = _bootstrap_pwd()
MAX_LOGS = 100          # 每个后台管理员保留的登录流水条数


def _file():
    return os.path.join(_DATA_DIR, "admins.json")


def hash_pwd(pwd, salt):
    """【mk431 安全加固】后台口令哈希从 sha256(salt|pwd) 升级为 PBKDF2。

    原实现是**单轮 sha256**：离线爆破成本极低（一张 GPU 每秒能试上亿次），
    而后台账号权限比主站更高（能改任意用户密码/VIP/余额/删号）。
    主站早就用 PBKDF2 120000 轮，后台反而更弱，属于典型的"最弱的环节在最高权限处"。

    兼容策略：
      · 新写入的记录带 algo="pbkdf2"，走 PBKDF2
      · 老记录（只有 pwd_hash、无 algo）继续用 sha256 校验
      · 校验成功且是旧格式 → 自动升级成 PBKDF2（透明迁移）
    """
    return hashlib.pbkdf2_hmac("sha256", str(pwd).encode("utf-8"),
                               str(salt).encode("utf-8"), PBKDF2_ROUNDS).hex()


def hash_pwd_legacy(pwd, salt):
    """旧格式：sha256(salt + "|" + pwd)。仅用于校验历史记录。"""
    return hashlib.sha256((str(salt) + "|" + str(pwd)).encode("utf-8")).hexdigest()


def _new_rec(username, pwd, note=""):
    salt = secrets.token_hex(16)
    return {
        "username": username,
        "salt": salt,
        "pwd_hash": hash_pwd(pwd, salt),
        "algo": "pbkdf2",          # 【mk431】标记哈希算法，便于透明迁移
        "note": note or "",
        "enabled": True,
        "created_at": int(time.time()),
        "last_login": 0,
        "login_count": 0,
        "login_logs": [],
    }


def _load():
    p = _file()
    d = {}
    try:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f) or {}
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    if not d:
        d = {DEFAULT_USER: _new_rec(DEFAULT_USER, DEFAULT_PWD, "初始最高管理员")}
        _save(d)
    return d


def _save(d):
    p = _file()
    tmp = p + ".tmp"
    # 【mk431】原子写 + 600 权限（原文件是 644，同机其他用户可读，
    #   而这里存的是**后台管理员**的哈希与 salt，权限应比主站更高）
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.flush()
        try:
            os.fsync(f.fileno())
        except Exception:
            pass
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, p)
    try:
        os.chmod(p, 0o600)
    except Exception:
        pass
    return d


# ------------------------------------------------------------------ 查询
def get(username):
    with _LOCK:
        return (_load().get(str(username or "").strip()) or None)


def public(rec):
    if not rec:
        return None
    return {
        "username": rec.get("username"),
        "note": rec.get("note") or "",
        "enabled": bool(rec.get("enabled", True)),
        "created_at": rec.get("created_at") or 0,
        "last_login": rec.get("last_login") or 0,
        "login_count": rec.get("login_count") or 0,
    }


def list_admins():
    with _LOCK:
        d = _load()
    out = [public(v) for v in d.values()]
    out.sort(key=lambda x: (x["username"] != DEFAULT_USER, x["username"]))
    return out


def count_enabled():
    with _LOCK:
        d = _load()
    return sum(1 for v in d.values() if v.get("enabled", True))


# ------------------------------------------------------------------ 校验
def verify(username, pwd):
    """返回 (是否通过, 记录或None, 失败原因)。

    【mk431】兼容两种哈希格式：
      · algo="pbkdf2"（新）→ PBKDF2 校验
      · 无 algo（旧）      → sha256(salt|pwd) 校验，通过后**自动升级**到 PBKDF2
    """
    u = str(username or "").strip()
    rec = get(u)
    if not rec:
        return False, None, "账号或密码错误"
    if not rec.get("enabled", True):
        return False, rec, "该后台账号已被停用"
    salt = rec.get("salt") or ""
    want = rec.get("pwd_hash") or ""
    algo = str(rec.get("algo") or "").strip().lower()
    if algo == "pbkdf2":
        got = hash_pwd(pwd, salt)
        ok = hmac.compare_digest(got, want)
    else:
        # 旧格式：sha256。校验通过后立刻迁移成 PBKDF2
        got = hash_pwd_legacy(pwd, salt)
        ok = hmac.compare_digest(got, want)
        if ok:
            try:
                with _LOCK:
                    d = _load()
                    cur = (d.get(u) or {})
                    cur["salt"] = secrets.token_hex(16)
                    cur["pwd_hash"] = hash_pwd(pwd, cur["salt"])
                    cur["algo"] = "pbkdf2"
                    d[u] = cur
                    _save(d)
            except Exception:
                pass
    if not ok:
        return False, rec, "账号或密码错误"
    return True, rec, ""


def mark_login(username, ip, ua):
    with _LOCK:
        d = _load()
        rec = d.get(str(username or "").strip())
        if not rec:
            return
        rec["last_login"] = int(time.time())
        rec["login_count"] = int(rec.get("login_count") or 0) + 1
        rec["login_logs"] = (rec.get("login_logs") or [])[-MAX_LOGS + 1:]
        rec["login_logs"].append({
            "ts": int(time.time()), "ip": ip, "ua": (ua or "")[:120], "ok": True,
        })
        _save(d)


def mark_fail(username, ip, ua, reason):
    """记录失败尝试（账号不存在也记在 __unknown__ 下）。"""
    u = str(username or "").strip() or "__unknown__"
    with _LOCK:
        d = _load()
        rec = d.get(u)
        if not rec:
            return
        rec["login_logs"] = (rec.get("login_logs") or [])[-MAX_LOGS + 1:]
        rec["login_logs"].append({
            "ts": int(time.time()), "ip": ip, "ua": (ua or "")[:120],
            "ok": False, "reason": str(reason or "")[:60],
        })
        _save(d)


def logs_of(username, limit=50):
    rec = get(username)
    if not rec:
        return []
    rows = list(rec.get("login_logs") or [])
    return rows[::-1][:max(1, int(limit))]


# ------------------------------------------------------------------ 变更
def save(username, pwd="", note=None, enabled=None):
    """新建或更新。返回 (ok, msg)。"""
    u = str(username or "").strip()
    if not (1 <= len(u) <= 32) or any(c in u for c in " \t\r\n/"):
        return False, "后台账号名不合法（1-32 位，不含空格和斜杠）"
    with _LOCK:
        d = _load()
        rec = d.get(u)
        if rec is None:
            if len(str(pwd or "")) < 6:
                return False, "新后台账号密码至少 6 位"
            d[u] = _new_rec(u, pwd, note or "")
            _save(d)
            return True, "已创建后台账号 %s" % u
        if pwd:
            if len(str(pwd)) < 6:
                return False, "密码至少 6 位"
            rec["salt"] = secrets.token_hex(16)
            rec["pwd_hash"] = hash_pwd(pwd, rec["salt"])
            rec["algo"] = "pbkdf2"      # 【mk431】标明新格式
        if note is not None:
            rec["note"] = str(note or "")
        if enabled is not None:
            ne = bool(enabled)
            if not ne and rec.get("enabled", True) and count_enabled() <= 1:
                return False, "这是最后一个启用的后台账号，停用后将无法登录后台"
            rec["enabled"] = ne
        _save(d)
        return True, "已更新后台账号 %s" % u


def delete(username, force=False):
    """删除后台账号。默认拒删最后一个可用账号，force=True 才允许。"""
    u = str(username or "").strip()
    with _LOCK:
        d = _load()
        if u not in d:
            return False, "后台账号不存在"
        if d[u].get("enabled", True) and count_enabled() <= 1 and not force:
            return False, "这是最后一个启用的后台账号，删除后将无法登录后台（如确认请重试并勾选强制）"
        d.pop(u, None)
        _save(d)
    return True, "已删除后台账号 %s" % u


def ip_summary():
    """汇总所有后台管理员登录过的 IP。"""
    with _LOCK:
        d = _load()
    agg = {}
    for rec in d.values():
        for r in (rec.get("login_logs") or []):
            ip = r.get("ip") or "-"
            it = agg.setdefault(ip, {"ip": ip, "count": 0, "users": set(),
                                     "fail": 0, "last_ts": 0})
            it["count"] += 1
            it["users"].add(rec.get("username"))
            if not r.get("ok"):
                it["fail"] += 1
            it["last_ts"] = max(it["last_ts"], r.get("ts") or 0)
    out = []
    for it in agg.values():
        it["users"] = sorted(x for x in it["users"] if x)
        out.append(it)
    out.sort(key=lambda x: -x["count"])
    return out