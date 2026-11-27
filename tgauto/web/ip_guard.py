# -*- coding: utf-8 -*-
"""ip_guard  IP 封禁模块（mk247 新建）

线上一直缺这个文件，导致：
  · 后台「IP 封禁」页报 No module named 'ip_guard'
  · api.py 全局闸里的 IP 封禁检查永远走 except pass，等于没防护

设计要点：
  · 落盘到同目录 ip_bans.json，原子写
  · ban(ip, reason, seconds) / unban(ip) / is_banned(ip) / list_bans() / stats()
  · 支持永久封禁（seconds<=0 视为永久）
  · 自动清理过期条目
  · 线程安全
"""
import json
import os
import threading
import time

DEFAULT_BAN_SEC = 24 * 3600   # 默认封 24 小时

_DIR = os.path.dirname(os.path.abspath(__file__))
_FILE = os.path.join(_DIR, "ip_bans.json")

_LOCK = threading.RLock()
_CACHE = {"mtime": 0, "data": {}}


def _blank():
    return {"bans": {}, "updated_at": 0}


def _load():
    """读磁盘，带 mtime 缓存。"""
    try:
        st = os.stat(_FILE)
    except FileNotFoundError:
        return _blank()
    except Exception:
        return _blank()
    if _CACHE["mtime"] == st.st_mtime and _CACHE["data"]:
        return _CACHE["data"]
    try:
        with open(_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            d = _blank()
        if not isinstance(d.get("bans"), dict):
            d["bans"] = {}
    except Exception:
        d = _blank()
    _CACHE["mtime"] = st.st_mtime
    _CACHE["data"] = d
    return d


def _save(d):
    """原子写。"""
    d["updated_at"] = int(time.time())
    tmp = _FILE + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, _FILE)
        try:
            os.chmod(_FILE, 0o600)
        except Exception:
            pass
        try:
            _CACHE["mtime"] = os.stat(_FILE).st_mtime
            _CACHE["data"] = d
        except Exception:
            pass
        return True
    except Exception:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except Exception:
            pass
        return False


def _gc(d):
    """清掉已过期的封禁（永久封禁 expires=0 保留）。"""
    now = int(time.time())
    dead = []
    for ip, it in (d.get("bans") or {}).items():
        try:
            exp = int(it.get("expires") or 0)
        except Exception:
            exp = 0
        if exp > 0 and exp <= now:
            dead.append(ip)
    for ip in dead:
        d["bans"].pop(ip, None)
    return len(dead)


def ban(ip, reason="", seconds=DEFAULT_BAN_SEC):
    """封禁一个 IP。seconds<=0 表示永久。返回 (ok, msg)。"""
    ip = str(ip or "").strip()
    if not ip:
        return False, "IP 不能为空"
    try:
        sec = int(seconds)
    except Exception:
        sec = DEFAULT_BAN_SEC
    with _LOCK:
        d = _load()
        _gc(d)
        now = int(time.time())
        exp = 0 if sec <= 0 else now + sec
        d["bans"][ip] = {
            "ip": ip,
            "reason": str(reason or "管理员手动封禁"),
            "banned_at": now,
            "expires": exp,
            "permanent": exp == 0,
        }
        if not _save(d):
            return False, "写入失败"
    if exp == 0:
        return True, "已永久封禁 %s" % ip
    return True, "已封禁 %s（%d 分钟）" % (ip, max(1, sec // 60))


def unban(ip):
    """解封。返回 (ok, msg)。"""
    ip = str(ip or "").strip()
    if not ip:
        return False, "IP 不能为空"
    with _LOCK:
        d = _load()
        if ip not in (d.get("bans") or {}):
            return False, "该 IP 未被封禁"
        d["bans"].pop(ip, None)
        if not _save(d):
            return False, "写入失败"
    return True, "已解封 %s" % ip


def is_banned(ip):
    """查询是否被封。返回 (banned, reason)。"""
    ip = str(ip or "").strip()
    if not ip:
        return False, ""
    d = _load()
    it = (d.get("bans") or {}).get(ip)
    if not it:
        return False, ""
    try:
        exp = int(it.get("expires") or 0)
    except Exception:
        exp = 0
    now = int(time.time())
    if exp > 0 and exp <= now:
        return False, ""
    return True, str(it.get("reason") or "已被限制访问")


def list_bans():
    """列出所有有效封禁。"""
    with _LOCK:
        d = _load()
        if _gc(d) > 0:
            _save(d)
        items = list((d.get("bans") or {}).values())
    items.sort(key=lambda x: int(x.get("banned_at") or 0), reverse=True)
    now = int(time.time())
    out = []
    for it in items:
        exp = int(it.get("expires") or 0)
        out.append({
            "ip": it.get("ip"),
            "reason": it.get("reason") or "",
            "banned_at": int(it.get("banned_at") or 0),
            "expires": exp,
            "permanent": exp == 0,
            "left_sec": 0 if exp == 0 else max(0, exp - now),
        })
    return out


def stats():
    """统计。"""
    items = list_bans()
    now = int(time.time())
    today0 = now - (now % 86400)
    perm = sum(1 for x in items if x.get("permanent"))
    today = sum(1 for x in items if int(x.get("banned_at") or 0) >= today0)
    return {
        "total": len(items),
        "permanent": perm,
        "temporary": len(items) - perm,
        "today": today,
    }


# ===========================================================================
# 【mk431 修复】自动封禁三件套：hit / login_fail / _whitelisted
#
# 背景（真实事故）：
#   api.py 里一直有这两处调用：
#       api.py:1829   if not IG._whitelisted(ip): IG.hit(ip, path, status)
#       api.py:4505   IG.login_fail(_client_ip())
#   而本文件里**这三个函数从来没定义过**。两处调用都包在
#   `except Exception: pass` 里 → 静默吞掉 → 表现是：
#       · 登录爆破永不计数（只剩 api.py 的内存限流，重启即清零）
#       · 每 IP 请求量/异常量统计永不生效
#   「看起来有防护，实际一行没跑」。这比不加防护更危险，因为没人会再去查。
#
# 设计：
#   · 全部用内存计数（_HITS / _FAILS），不每次落盘（热路径，QPS 高）
#   · 触阈值时才调用现有的 ban() 落盘
#   · 计数窗口滑动，过期自动丢弃
# ===========================================================================

# ---- 可调参数 ----
RATE_WINDOW = 60            # 请求量统计窗口（秒）
RATE_MAX = 600              # 窗口内请求数上限 → 封
RATE_BAN_SEC = 10 * 60      # 超请求量封多久

ERR_WINDOW = 5 * 60         # 异常量统计窗口（秒）
ERR_MAX = 80                # 窗口内 4xx/5xx 次数上限 → 封
ERR_BAN_SEC = 30 * 60

LOGIN_WINDOW = 10 * 60      # 登录失败统计窗口（秒）
LOGIN_MAX = 10              # 窗口内登录失败次数上限 → 封
LOGIN_BAN_SEC = 60 * 60

# 本机 / 内网 / 代理段：永不自动封（避免把自己或整片 CDN 封掉）
_WHITELIST_EXACT = {"127.0.0.1", "::1", "localhost", ""}
_WHITELIST_PREFIX = ("10.", "192.168.", "172.16.", "172.17.", "172.18.",
                     "172.19.", "172.2", "172.30.", "172.31.", "100.64.",
                     "fd", "::ffff:127.")

_HIT_LOCK = threading.RLock()
_HITS = {}        # ip -> [ts, ts, ...]
_FAILS = {}       # ip -> [ts, ts, ...]
_LOGIN_FAILS = {}  # ip -> [ts, ts, ...]
_LAST_GC = [0.0]


def _prune(lst, window, now):
    """丢掉窗口外的记录，返回剩余列表（原地裁剪，省内存）。"""
    if len(lst) > 64:
        cut = now - window
        lst[:] = [t for t in lst if t > cut]
    return lst


def _auto_gc(now):
    """每 5 分钟清一次空桶，防内存无限增长。"""
    if now - _LAST_GC[0] < 300:
        return
    _LAST_GC[0] = now
    for d in (_HITS, _FAILS, _LOGIN_FAILS):
        for ip in [k for k, v in d.items() if not v]:
            d.pop(ip, None)


def _whitelisted(ip):
    """是否豁免自动封禁（本机 / 内网 / 代理段 / Cloudflare 节点段）。

    参数说明：api.py 的 _client_ip() 在取不到真实 IP 时会返回**代理 IP**，
    此时不能把整片代理当攻击者封掉，所以这里统一豁免内网段。
    """
    ip = str(ip or "").strip()
    if ip in _WHITELIST_EXACT:
        return True
    low = ip.lower()
    for pre in _WHITELIST_PREFIX:
        if low.startswith(pre):
            return True
    return False


def hit(ip, path="", status=200):
    """记一次请求，超阈值则自动封禁。返回 (是否刚被封, 原因)。

    由 api.py 的 after_request 调用（每个响应一次）。
    ⚠ 必须极快：这里只做 list.append + 长度判断，不落盘（除非触发封禁）。
    """
    ip = str(ip or "").strip()
    if not ip or _whitelisted(ip):
        return False, ""
    now = time.time()
    reason = ""

    with _HIT_LOCK:
        _auto_gc(now)
        # ---- ① 请求量 ----
        lst = _prune(_HITS.setdefault(ip, []), RATE_WINDOW, now)
        lst.append(now)
        if len(lst) >= RATE_MAX:
            reason = "请求过于频繁（%d 次/%d 秒）" % (len(lst), RATE_WINDOW)
            _HITS.pop(ip, None)
        # ---- ② 异常状态码 ----
        if not reason and int(status or 0) >= 400:
            fl = _prune(_FAILS.setdefault(ip, []), ERR_WINDOW, now)
            fl.append(now)
            if len(fl) >= ERR_MAX:
                reason = "异常请求过多（%d 次/%d 秒）" % (len(fl), ERR_WINDOW)
                _FAILS.pop(ip, None)

    if not reason:
        return False, ""
    sec = RATE_BAN_SEC if "请求过于频繁" in reason else ERR_BAN_SEC
    ok, _msg = ban(ip, reason, sec)
    if ok:
        try:
            print("[ip_guard] 自动封禁 %s：%s（%d 分钟）" % (ip, reason, sec // 60),
                  flush=True)
        except Exception:
            pass
        return True, reason
    return False, ""


def login_fail(ip):
    """记一次登录失败，超阈值则自动封禁。返回 (是否刚被封, 原因)。

    由 api.py 的 login() 和 admin_site.py 的 login() 调用。
    """
    ip = str(ip or "").strip()
    if not ip or _whitelisted(ip):
        return False, ""
    now = time.time()
    with _HIT_LOCK:
        _auto_gc(now)
        lst = _prune(_LOGIN_FAILS.setdefault(ip, []), LOGIN_WINDOW, now)
        lst.append(now)
        n = len(lst)
        if n < LOGIN_MAX:
            return False, ""
        _LOGIN_FAILS.pop(ip, None)
    reason = "登录失败 %d 次/%d 分钟" % (n, LOGIN_WINDOW // 60)
    ok, _msg = ban(ip, reason, LOGIN_BAN_SEC)
    if ok:
        try:
            print("[ip_guard] 自动封禁 %s：%s" % (ip, reason), flush=True)
        except Exception:
            pass
        return True, reason
    return False, ""


def login_ok(ip):
    """登录成功 → 清掉该 IP 的失败计数（避免正常用户被误封）。"""
    ip = str(ip or "").strip()
    if not ip:
        return
    with _HIT_LOCK:
        _LOGIN_FAILS.pop(ip, None)


def counters():
    """调试用：当前各计数桶的大小。"""
    with _HIT_LOCK:
        return {"hits": len(_HITS), "fails": len(_FAILS),
                "loginFails": len(_LOGIN_FAILS),
                "thresholds": {"rate": RATE_MAX, "err": ERR_MAX,
                               "login": LOGIN_MAX}}
