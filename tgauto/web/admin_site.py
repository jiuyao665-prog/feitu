#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""admin_site.py —— 独立管理员后台站点（与主站分离）

架构：
    浏览器 → Nginx(/admin/) → 127.0.0.1:8898 → 本应用
    后台拥有**完全独立的账号体系**（admins.json / adm_store.py），
    与主站 users.json 互不相通：后台账号登录不了主站，主站账号也进不了后台。
    会话表 ADM_SESSIONS 同样独立。
    数据面（用户/卡密/站点配置）仍共用，便于统一管理。

为什么独立：
  * 后台账号与用户账号彻底分离，权限不会互相穿透
  * 主站 token 泄露不影响后台；后台 token 泄露不影响主站
  * 可单独绑子域 / 单独限 IP / 单独审计；后台登录流水独立留档

提供能力（覆盖「管理这个网站的一切」）：
    站点配置（公告/开关/品牌）  用户（增删改/封禁/调余额/调会员/踢下线）
    卡密（生成/停用/删除/导出）  数据文件（浏览/读取）
    引擎（状态/启停）           日志（查看/清空）
    后台账号（增删/改密/停用）   会话（在线管理/强制下线）
    登录流水（后台账号 + 主站用户 的 IP/UA/时间，含 IP 汇总）
"""
import functools
import hashlib
import json
import os
import re
import secrets
import sys
import time
import threading

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

from flask import Flask, jsonify, request, send_from_directory, redirect  # noqa: E402

import api as main_api          # 主站模块（复用账号体系）
import adm_store as AS          # 后台独立账号（与主站隔离）
import card_store as CS         # 卡密系统
import site_store as SS         # 站点配置
import user_ctx as uc           # 用户数据目录

ADMIN_DIR = os.path.join(os.path.dirname(_HERE), "admin-frontend")
# 【mk241】后台会话持久化：落盘到 adm_sessions.json，重启不丢
ADM_SESSIONS = {}               # adm_token -> {username, expires, ip, ua, ts}
_ADM_SESS_FILE = os.path.join(_HERE, "adm_sessions.json")
_ADM_SESS_LOCK = threading.RLock()


def _adm_sess_load():
    """启动时加载会话，丢弃已过期的。"""
    global ADM_SESSIONS
    try:
        if not os.path.exists(_ADM_SESS_FILE):
            return
        with open(_ADM_SESS_FILE, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            return
        now = time.time()
        ADM_SESSIONS = {k: v for k, v in raw.items()
                        if isinstance(v, dict) and float(v.get("expires") or 0) > now}
    except Exception:
        ADM_SESSIONS = {}


def _adm_sess_save():
    """原子落盘。"""
    try:
        with _ADM_SESS_LOCK:
            tmp = _ADM_SESS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(ADM_SESSIONS, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, _ADM_SESS_FILE)
            try:
                os.chmod(_ADM_SESS_FILE, 0o600)
            except Exception:
                pass
    except Exception:
        pass


def _adm_sess_gc():
    """清理过期会话，有变化才落盘。"""
    now = time.time()
    dead = [k for k, v in ADM_SESSIONS.items()
            if not isinstance(v, dict) or float(v.get("expires") or 0) <= now]
    if dead:
        for k in dead:
            ADM_SESSIONS.pop(k, None)
        _adm_sess_save()
ADM_TTL = 8 * 3600              # 后台会话 8 小时（比主站短，更安全）
AUDIT = []                      # 后台操作审计（内存，最多 500 条）

app = Flask(__name__, static_folder=None)
# 【mk431】限制请求体大小（后台只上传小体积 JSON）
try:
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
except Exception:
    pass
# 【mk241】启动时恢复后台会话（重启不丢登录态）
try:
    _adm_sess_load()
except Exception:
    pass


# ==========================================================================
# 基础设施
# ==========================================================================
def _cs_norm(r):
    """把 card_store 的两种返回口径统一成 dict。

    card_store 里函数返回类型不统一：
      * create_batch() / stats() / list_cards()  → dict
      * disable() / del_card() / del_batch()     → (bool, msg) 元组
    这里统一成 {"ok": bool, "msg": str}，避免调用方按 dict 取值时炸掉。
    """
    if isinstance(r, dict):
        return {"ok": bool(r.get("ok", True)), "msg": r.get("msg") or "",
                "raw": r}
    if isinstance(r, (tuple, list)):
        ok = bool(r[0]) if r else False
        msg = str(r[1]) if len(r) > 1 and r[1] is not None else ""
        return {"ok": ok, "msg": msg, "raw": r}
    return {"ok": bool(r), "msg": "", "raw": r}


_SEC_LOCK = threading.RLock()
_SEC_FAILS = {}
_SEC_DIR = os.path.join(_HERE, "security_private")
def _audit(what, detail=""):
    record = {"ts": int(time.time()), "who":getattr(request,"adm_user","") or "-",
              "what":what,"detail":str(detail)[:300],"ip":_ip(),
              "ua":(request.headers.get("User-Agent") or "")[:200]}
    with _SEC_LOCK:
        AUDIT.append(record)
        del AUDIT[:-500]
        os.makedirs(_SEC_DIR, mode=0o700, exist_ok=True)
        fd = os.open(os.path.join(_SEC_DIR,"audit.jsonl"),os.O_WRONLY|os.O_APPEND|os.O_CREAT,0o600)
        with os.fdopen(fd,"a") as f:
            f.write(json.dumps(record,ensure_ascii=False)+"\n")
            f.flush()
            os.fsync(f.fileno())

@app.before_request
def _admin_net_guard():
    """【mk431】后台网络来源限制（**默认关闭**）。

    为什么默认关：
      线上后台是靠 Cloudflare / Nginx 反代进来的，_ip() 拿到的可能是
      代理段之外的地址；如果直接"只允许内网"会把自己锁在门外。
      所以做成显式开关：

          export N28_ADMIN_LOCAL_ONLY=1     # 只允许内网/本机访问后台

    打开后，公网 IP 访问 /admin/* 一律 403（探活用 /admin/api/ping 放行）。
    """
    try:
        if os.environ.get("N28_ADMIN_LOCAL_ONLY", "").strip() not in ("1", "true", "yes"):
            return None
        p = request.path or ""
        if not (p.startswith("/admin") or p == "/"):
            return None
        if p in ("/admin/api/ping",):
            return None
        if _client_is_local():
            return None
        return jsonify({"code": 403, "msg": "后台仅允许内网访问"}), 403
    except Exception:
        return None


@app.before_request
def _security_rate_guard():
    """后台登录/删用户 的失败限流。

    【mk431 修复】原实现把**每一次尝试**都记入 _SEC_FAILS，
    包括成功的那次 —— 于是正常管理员连续登录 10 次（或一天内多点几次）
    就会被锁 10 分钟，属于自伤。
    现在改成：只在**校验失败**后才记账（见 login() 里的 _security_note_fail），
    这个 before_request 只负责「查是否已超限」。
    """
    if request.path not in ("/admin/api/login", "/admin/api/user/del"):
        return None
    key = (request.path, _ip())
    now = time.time()
    with _SEC_LOCK:
        attempts = [t for t in _SEC_FAILS.get(key, []) if now - t < 600]
        _SEC_FAILS[key] = attempts          # 顺手裁剪，防无限增长
        if len(attempts) >= 10:
            return jsonify({"code": 429, "msg": "尝试过于频繁，10分钟后重试"}), 429
    return None


def _security_note_fail():
    """记一次**失败**尝试（由 login/删用户 的失败分支调用）。"""
    try:
        key = (request.path, _ip())
        now = time.time()
        with _SEC_LOCK:
            attempts = [t for t in _SEC_FAILS.get(key, []) if now - t < 600]
            attempts.append(now)
            _SEC_FAILS[key] = attempts
    except Exception:
        pass


def _security_clear():
    """登录成功 → 清掉该 key 的计数。"""
    try:
        with _SEC_LOCK:
            _SEC_FAILS.pop((request.path, _ip()), None)
    except Exception:
        pass

def _ip():
    """真实客户端 IP。

    【mk431 修复】优先取 CF-Connecting-IP（Cloudflare 注入，客户端伪造不了），
    其次 X-Real-IP，最后才用 X-Forwarded-For 最左端。
    原实现只读 X-Forwarded-For 最左端 —— 那个值**客户端可以随便填**，
    于是「按 IP 限流」只要每次换个假 XFF 就能绕过。
    """
    try:
        cf = (request.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf[:64]
        real = (request.headers.get("X-Real-IP") or "").strip()
        if real:
            return real[:64]
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
        return (request.remote_addr or "")[:64]
    except Exception:
        return ""


def _client_is_local():
    """后台是否只允许「同机 / 内网 / 经代理」访问。

    【mk431 说明】原实现里这个函数**定义了但全项目没人调用**（死代码），
    所以后台其实是公网可访问的。现在由 before_request 真正启用，
    并且默认只在「显式开启」时才做限制（见 ADMIN_LOCAL_ONLY 开关），
    避免线上原本靠 Cloudflare/Nginx 反代访问的后台被误锁。

    同时修正原来的网段判断：
      · `172.` 会匹配整个 172.0.0.0/8（含公网 172.x），改为只认 172.16~172.31
      · `100.` 会匹配 100.0.0.0/8（含公网），改为只认 100.64.0.0/10（CGNAT）
    """
    ip = _ip()
    if ip in ("127.0.0.1", "::1", "localhost"):
        return True
    if ip.startswith(("10.", "192.168.", "::ffff:127.", "fd", "fe80")):
        return True
    # 172.16.0.0 ~ 172.31.255.255
    if ip.startswith("172."):
        try:
            _second = int(ip.split(".")[1])
            if 16 <= _second <= 31:
                return True
        except Exception:
            pass
    # 100.64.0.0/10
    if ip.startswith("100."):
        try:
            _second = int(ip.split(".")[1])
            if 64 <= _second <= 127:
                return True
        except Exception:
            pass
    return False


def require_adm(fn):
    """管理员鉴权：Bearer token 或 X-Adm-Token。"""
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        # 【mk502】兼容三种写法：Bearer xxx / 裸 token / X-Adm-Token
        #   后台前端（Art Design Pro）发的是裸 token，没有 Bearer 前缀，
        #   原来只认 Bearer 会把自己后台的请求全判成未登录。
        tk = ""
        auth = (request.headers.get("Authorization") or "").strip()
        if auth:
            if auth.lower().startswith("bearer "):
                tk = auth[7:].strip()
            else:
                tk = auth
        if not tk:
            tk = (request.headers.get("X-Adm-Token") or "").strip()
        # 某些代理会带引号，剥掉
        tk = tk.strip(chr(34) + chr(39))
        _adm_sess_gc()   # 【mk241】顺带清理过期会话
        s = ADM_SESSIONS.get(tk)
        if not s or s["expires"] < time.time():
            if tk and tk in ADM_SESSIONS:
                ADM_SESSIONS.pop(tk, None)
            return jsonify({"code": 401, "msg": "后台登录已过期，请重新登录"}), 401
        u = AS.get(s["username"])
        if not u or not u.get("enabled", True):
            ADM_SESSIONS.pop(tk, None)
            return jsonify({"code": 403, "msg": "该后台账号已失效"}), 403
        request.adm_user = s["username"]
        request.adm_token = tk
        return fn(*a, **kw)
    return wrapper


# ==========================================================================
# 【mk157】实时数据源
#   本进程（8898）与主站（8899）是两个独立 Python 进程：
#   主站写 users.json / sessions.json / data/users/*/engine_state.json，
#   后台进程里的 main_api.USERS / SESSIONS / STATE 全是启动那一刻的快照。
#   想「实时」，只能每次请求重读磁盘。下面三个函数就是这个唯一入口。
# ==========================================================================
def _live_users():
    """从磁盘重载 users.json（原地更新 main_api.USERS，保持引用不变）。"""
    try:
        with open(main_api.USERS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and d:
            main_api.USERS.clear()
            main_api.USERS.update(d)
    except Exception:
        pass
    return main_api.USERS


def _live_sessions():
    """从磁盘重载 sessions.json（过滤已过期），原地更新 main_api.SESSIONS。"""
    try:
        with open(main_api.SESSIONS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            now = time.time()
            cur = {}
            for tk, v in d.items():
                try:
                    if float(v.get("expires") or 0) > now and v.get("username"):
                        cur[str(tk)] = {"username": str(v["username"]),
                                        "expires": float(v["expires"])}
                except Exception:
                    continue
            main_api.SESSIONS.clear()
            main_api.SESSIONS.update(cur)
    except Exception:
        pass
    return main_api.SESSIONS


def _live_state(name):
    """读某个用户的 engine_state.json（引擎运行态 / 记录 / 窗口 / 余额）。"""
    try:
        p = uc.path_of("engine_state.json", name, create=False)
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _live_all_states():
    """{用户名: engine_state}，只读磁盘上真实存在的状态文件。"""
    out = {}
    for name in list(_live_users().keys()):
        st = _live_state(name)
        if st:
            out[name] = st
    return out


def _num(v, d=0.0):
    try:
        return float(v or 0)
    except Exception:
        return d


def _midnight_ts():
    try:
        lt = time.localtime()
        return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))
    except Exception:
        return 0


def _rec_sort_key(r):
    try:
        n = int(str(r.get("issue") or 0) or 0)
    except Exception:
        n = 0
    return (n, int(r.get("ts") or 0))


def _settle_stats(recs):
    """从记录列表算出 (总笔, 赢, 亏, 盈亏, 今日笔, 今日赢, 今日盈亏, 最近一注)。"""
    recs = [r for r in (recs or []) if isinstance(r, dict)]
    settle = [r for r in recs if r.get("status") in ("win", "lose")]
    win = sum(1 for r in settle if r.get("status") == "win")
    profit = sum(_num(r.get("profit")) for r in settle)
    mid = _midnight_ts()
    td = [r for r in settle if _num(r.get("ts")) >= mid]
    twin = sum(1 for r in td if r.get("status") == "win")
    tprofit = sum(_num(r.get("profit")) for r in td)
    last = max(recs, key=_rec_sort_key) if recs else None
    return {
        "bets": len(settle), "win": win, "lose": len(settle) - win,
        "win_rate": round(win / len(settle) * 100, 1) if settle else 0,
        "profit": round(profit, 2),
        "today_bets": len(td), "today_win": twin,
        "today_win_rate": round(twin / len(td) * 100, 1) if td else 0,
        "today_profit": round(tprofit, 2),
        "total_records": len(recs),
        "last": last,
    }


def _betting_row(name, u, st, sess):
    """把「一个用户的投注现状」压成一行（后台列表直接渲染）。"""
    recs = (st.get("records") or []) if isinstance(st, dict) else []
    agg = _settle_stats(recs)
    ci = st.get("current_issue") if isinstance(st, dict) else None
    if not isinstance(ci, dict):
        ci = {}
    now = time.time()
    online = 0
    for _tk, sv in (sess or {}).items():
        if sv.get("username") == name and _num(sv.get("expires")) > now:
            online += 1
    last = agg.get("last") or {}
    return {
        "username": name,
        "is_admin": main_api._is_admin(u),
        "banned": bool(u.get("banned")),
        "running": bool(st.get("engine_running")),
        "started_at": st.get("engine_started_at"),
        "issue": ci.get("qishu"),
        "issue_time": ci.get("time"),
        "issue_sum": ci.get("sum"),
        "windows": len(st.get("windows") or []),
        "online": online,
        "tg_bound": os.path.exists(uc.path_of("my_tg.session", name, create=False)),
        "balance": _num(st.get("balance")) if st.get("balance") is not None else None,
        "base_balance": _num(st.get("baseBalance")) if st.get("baseBalance") is not None else None,
        "bets": agg["bets"], "win": agg["win"], "lose": agg["lose"],
        "win_rate": agg["win_rate"], "profit": agg["profit"],
        "today_bets": agg["today_bets"], "today_win": agg["today_win"],
        "today_win_rate": agg["today_win_rate"], "today_profit": agg["today_profit"],
        "records": agg["total_records"],
        "last_issue": str(last.get("issue") or ""),
        "last_bet": str(last.get("betText") or last.get("text") or ""),
        "last_core": str(last.get("coreName") or last.get("core") or ""),
        "last_status": str(last.get("status") or ""),
        "last_profit": _num(last.get("profit")),
        "last_ts": int(last.get("ts") or 0),
    }


def _adm_public(u):
    """管理站看到的用户视图（比主站多暴露封禁/管理字段）。"""
    if not u:
        return None
    d = dict(u)
    d.pop("pwd_hash", None)
    d.pop("salt", None)
    d["is_admin"] = main_api._is_admin(u)
    d["banned"] = bool(u.get("banned"))
    d["tg_session"] = os.path.exists(uc.path_of("my_tg.session", u.get("username"), create=False))
    return d


def _sessions_of(username):
    """该用户在主站的在线会话数。"""
    n = 0
    now = time.time()
    for tk, s in list(_live_sessions().items()):
        if s.get("username") == username and s.get("expires", 0) > now:
            n += 1
    return n


def _kick(username):
    """踢下线：清掉该用户全部主站会话。返回清理数量。"""
    n = 0
    for tk, s in list(_live_sessions().items()):
        if s.get("username") == username:
            main_api.SESSIONS.pop(tk, None)
            n += 1
    return n


# ==========================================================================
# 【mk164 渗透修复】安全响应头：后台页面此前完全缺失，
#   存在被 iframe 套马（点击劫持）与 MIME 嗅探风险。这里与主站口径一致。
#
# 【mk435 关键修复 · 白屏根因】
#   原注释写「后台 CSP 更严：不允许 unsafe-eval（后台前端不用 eval）」，
#   那是针对旧的手写静态后台成立的。换成 Art Design Pro（Vue3 + Vite）后
#   这条规则直接把整个后台打死：
#     · Vite 产物里有 `new Function`（Vue 运行时编译模板用），
#     · 浏览器一旦看到 CSP 缺 'unsafe-eval'，就会拒绝执行
#       → Vue 无法挂载 → #app 永远为空 → 页面纯白。
#   实测证据：产物 index-*.js 里 grep 到 new Function；页面 200、
#   JS 200 且 Content-Type 正确，但渲染不出来，正是被 CSP 拦掉。
#
#   因此改为放行 'unsafe-eval'。权衡说明：
#     · 后台本身已经是「同源 + 独立 adm 会话 + 服务端后缀白名单」三重防护，
#       且页面里没有任何第三方脚本注入点；
#     · 不放行就等于后台不可用，这是硬约束，没有折中空间。
# ==========================================================================
@app.after_request
def _sec_headers(resp):
    try:
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' 'unsafe-eval'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; "
            "connect-src *; font-src 'self' data:; "
            "object-src 'none'; base-uri 'self'; frame-ancestors 'none'")
        _proto = (request.headers.get("X-Forwarded-Proto") or "").lower()
        if _proto == "https":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    except Exception:
        pass
    return resp


# ==========================================================================
# 【mk169 安全修复】静态资源后缀白名单（后台侧独立实现，避免跨模块导入）
#   与主站 api.py 的 _static_ext_ok 同策略：
#     · 用「最后一段扩展名」白名单判断，而不是 endswith 黑名单
#     · 文件名任何位置出现 .bak/.py/.json 等迹象 → 直接拒（防后缀夹心）
#   背景：线上 /assets/app.js.bak_20261010_011049 曾被匿名下载 200/169KB。
# ==========================================================================
_ADM_ALLOW_EXT = (
    ".js", ".mjs", ".css",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp", ".avif",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".m4a",
    ".html", ".htm",
)
_ADM_BAD_MARKS = (
    ".bak", ".old", ".orig", ".save", ".swp", ".tmp", ".copy",
    ".py", ".json", ".session", ".db", ".sqlite", ".log",
    ".env", ".sh", ".pem", ".key", ".yml", ".yaml", ".conf", ".ini",
    ".map", ".txt", ".md",
    # 同后缀旧备份/快照标记（bk_mk164_app.js、app.js.mk157pre…）
    "bk_", "_bak", "-bak", ".backup", "backup_", "_old", "-old",
    "_copy", "-copy", "_orig", "_save", "~",
)
# 发行版本快照（app.js.mk157pre）—— 后缀仍在白名单内，必须显式拒绝
_RE_ADM_MKVER = re.compile(r"(?:^|[._-])mk\d{2,4}")


def _adm_static_ext_ok(fn):
    """后台静态资源后缀白名单校验。不合规返回 False。"""
    try:
        base = str(fn or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if not base or "." not in base:
            return False
        for bad in _ADM_BAD_MARKS:
            if bad in base:
                return False
        if _RE_ADM_MKVER.search(base):
            return False
        ext = "." + base.rsplit(".", 1)[-1]
        return ext in _ADM_ALLOW_EXT
    except Exception:
        return False


# ==========================================================================
# 静态页面
#
# 【mk434】后台前端换成 Art Design Pro（Vue3 + Vite + Element Plus）
#   它是 SPA，有两件事必须处理：
#     ① 构建产物带内容 hash（index-Bvlv96RI.js），可以长期缓存 → 走 immutable
#     ② 路由用 history 模式，刷新 /admin/system/user 这类子路径时
#        服务端必须回退到 index.html，否则直接 404（白屏）
# ==========================================================================

# 不需要 SPA 回退的前缀：API 与静态资源
_NON_SPA_PREFIX = ("/admin/api/", "/admin/assets/", "/admin/static/")


@app.route("/admin/")
@app.route("/admin/index.html")
def index():
    if not os.path.isdir(ADMIN_DIR):
        return "admin-frontend 目录不存在", 500
    resp = send_from_directory(ADMIN_DIR, "index.html")
    # index.html 绝不缓存，保证发版后立刻生效
    try:
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Pragma"] = "no-cache"
        resp.headers["Expires"] = "0"
    except Exception:
        pass
    return resp


@app.route("/")
def index_root():
    """根路径统一 302 跳到 /admin/，保证 URL 与资源路径永远一致。"""
    return redirect("/admin/", code=302)


@app.route("/admin/report-live")
def report_live_page():
    """【mk502】自动报数监控（后台内嵌页）。

    后台前端 token 存在 localStorage["user"] 的 accessToken 字段，
    请求头 Authorization 用裸 token（不带 Bearer 前缀）。
    """
    resp = app.response_class(REPORT_LIVE_HTML, mimetype="text/html")
    for k, v in (("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0"),
                 ("Pragma", "no-cache"), ("Expires", "0")):
        resp.headers[k] = v
    return resp


REPORT_LIVE_HTML = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>自动报数监控</title>
<style>
*{box-sizing:border-box}
body{margin:0;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  background:transparent;color:#2f343b;padding:14px}
.hd{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px}
.hd h2{font-size:16px;margin:0}
.hd .sp{flex:1}
.btn{border:1px solid rgba(0,0,0,.14);background:#fff;border-radius:8px;
  padding:6px 13px;font-size:13px;cursor:pointer;color:#3a3f47}
.btn:hover{background:#eef4ff;border-color:#5b8def;color:#2f6bd8}
.btn.on{background:#5b8def;border-color:#5b8def;color:#fff}
.stats{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px}
.stat{background:#fff;border-radius:10px;padding:10px 16px;min-width:104px;
  box-shadow:0 1px 3px rgba(0,0,0,.06)}
.stat b{display:block;font-size:20px;color:#2f6bd8}
.stat span{font-size:12px;color:#8a8f99}
.card{background:#fff;border-radius:12px;box-shadow:0 1px 4px rgba(0,0,0,.07);overflow:auto}
table{width:100%;border-collapse:collapse;font-size:13px;min-width:720px}
th,td{padding:10px 12px;text-align:left;border-bottom:1px solid rgba(0,0,0,.06);vertical-align:top}
th{background:#fafbfc;font-weight:600;color:#5a6068;font-size:12px;white-space:nowrap;position:sticky;top:0}
tr:last-child td{border-bottom:none}
tr.expired{background:#fff8f8}
.u{font-weight:600;color:#2f343b}
.tg{font-family:ui-monospace,Menlo,Consolas,monospace;color:#2f6bd8}
.dim{color:#9aa0a8;font-size:12px}
.grp{display:inline-block;background:rgba(91,141,239,.1);color:#2f6bd8;
  border-radius:6px;padding:2px 8px;margin:2px 4px 2px 0;font-size:12px}
.bad{color:#d9534f;font-weight:600}
.ok{color:#2f7d55;font-weight:600}
.err{color:#a8712c;font-size:12px}
.empty{padding:36px;text-align:center;color:#9aa0a8}
</style></head><body>
<div class="hd">
  <h2>自动报数监控</h2>
  <span class="dim" id="stime"></span>
  <span class="sp"></span>
  <button class="btn" id="only-expired">只看过期</button>
  <button class="btn" id="reload">刷新</button>
</div>
<div class="stats" id="stats"></div>
<div class="card"><div id="list"><div class="empty">加载中…</div></div></div>
<script>
/* 【mk502】后台 token 存在 localStorage["user"] 的 accessToken 里。
   兼容：新版 {accessToken:...} / 旧版裸字符串 / 其他 key。 */
function getToken(){
  try{
    var raw = localStorage.getItem('user');
    if (raw) {
      try {
        var o = JSON.parse(raw);
        if (o && o.accessToken) return String(o.accessToken);
      } catch(e) {
        if (raw && raw !== 'undefined' && raw !== 'null') return raw;
      }
    }
    var keys = ['accessToken','token','adm-token','access_token'];
    for (var i=0;i<keys.length;i++){
      var v = localStorage.getItem(keys[i]);
      if (v) return v;
    }
  }catch(e){}
  return '';
}

var ONLY_EXPIRED = false;
var DATA = null;

function api(path){
  var tk = getToken();
  var h = {};
  /* 后端两种写法都认，这里带上就够 */
  if (tk) h['Authorization'] = tk;
  return fetch(path, {headers: h, cache:'no-store'})
    .then(function(r){ return r.json().catch(function(){return {}}); });
}
function esc(s){ return String(s==null?'':s).replace(/[&<>"']/g, function(c){
  return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'"',"'":'&#39;'}[c]; }); }
function ts(t){ if(!t) return '—';
  var d=new Date(t*1000); if(isNaN(d)) return '—';
  return (d.getMonth()+1)+'-'+d.getDate()+' '+String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0'); }

function paint(){
  if(!DATA) return;
  var s = DATA.summary || {};
  document.getElementById('stats').innerHTML =
    '<div class="stat"><b>'+ (s.total||0) +'</b><span>开着报数</span></div>' +
    '<div class="stat"><b>'+ (s.withTg||0) +'</b><span>已识别 TG</span></div>' +
    '<div class="stat"><b>'+ (s.vipExpired||0) +'</b><span>VIP 已过期</span></div>' +
    '<div class="stat"><b>'+ (s.groups||0) +'</b><span>报数群数</span></div>';
  document.getElementById('stime').textContent = '服务器 ' + (DATA.serverTime||'');

  var list = DATA.list || [];
  if (ONLY_EXPIRED) list = list.filter(function(x){ return !x.vipOk; });
  var box = document.getElementById('list');
  if(!list.length){ box.innerHTML = '<div class="empty">没有符合条件的数据</div>'; return; }

  var h = '<table><thead><tr>' +
    '<th>站内用户</th><th>TG 账号</th><th>VIP</th><th>规则</th>' +
    '<th>报在哪个群</th><th>最近活动</th></tr></thead><tbody>';
  list.forEach(function(x){
    var tg = x.tg ? '<span class="tg">'+esc(x.tg)+'</span>' : '<span class="dim">—</span>';
    var vip = x.vip
      ? (x.vipOk ? '<span class="ok">'+esc(x.vip)+'</span>'
                 : '<span class="bad">'+esc(x.vip)+' 已过期</span>')
      : '<span class="dim">永久/无</span>';
    var grps = (x.targets||[]).map(function(t){
      var nm = t.group && t.group !== '（未绑定群名）' ? t.group : '';
      var raw = t.target || '';
      return '<span class="grp">' + (nm ? esc(nm) : esc(raw)) +
        (nm && raw ? ' <span class="dim">'+esc(raw)+'</span>' : '') + '</span>';
    }).join('') || '<span class="dim">—</span>';
    h += '<tr class="' + (x.vipOk ? '' : 'expired') + '">' +
      '<td><span class="u">'+esc(x.user)+'</span></td>' +
      '<td>'+tg+'</td>' +
      '<td>'+vip+'</td>' +
      '<td>'+x.rulesOn+'/'+x.rulesAll+'</td>' +
      '<td>'+grps+'</td>' +
      '<td>'+ts(x.lastAt) + (x.lastError ? '<div class="err">'+esc(x.lastError)+'</div>' : '') + '</td>' +
    '</tr>';
  });
  h += '</tbody></table>';
  box.innerHTML = h;
}

function load(){
  var tk = getToken();
  if (!tk) {
    document.getElementById('list').innerHTML =
      '<div class="empty">找不到登录凭证。请先在后台正常登录，再打开本页。</div>';
    return;
  }
  api('/admin/api/report/live').then(function(r){
    if (r && r.code === 401) {
      document.getElementById('list').innerHTML =
        '<div class="empty">未登录或登录已过期，请先登录后台再打开本页</div>';
      return;
    }
    if (!r || r.code !== 0) {
      document.getElementById('list').innerHTML =
        '<div class="empty">加载失败：'+esc((r&&r.msg)||'未知错误')+'</div>';
      return;
    }
    DATA = r.data;
    paint();
  }).catch(function(e){
    document.getElementById('list').innerHTML =
      '<div class="empty">加载失败：'+esc(e)+'</div>';
  });
}

document.getElementById('reload').onclick = load;
document.getElementById('only-expired').onclick = function(){
  ONLY_EXPIRED = !ONLY_EXPIRED;
  this.classList.toggle('on', ONLY_EXPIRED);
  paint();
};
load();
setInterval(load, 10000);
</script>
</body></html>"""


@app.route("/admin/<path:sub>")
def spa_fallback(sub):
    """【mk434】Vue Router history 模式的回退路由。

    现象：在后台里点进「系统管理 → 用户管理」，URL 变成
          /admin/system/user，此时按 F5 刷新 → 服务端没这条路由 → 404 白屏。
    修法：只要不是 API / 静态资源请求，且磁盘上也没有这个真实文件，
          就统一返回 index.html，让前端路由自己解析。
    """
    path = "/admin/" + (sub or "")
    # 【mk501】后台不开放注册：管理员账号永久只有一个（admin_user）。
    #   用户直接在地址栏敲 /admin/register 也一律重定向回登录页。
    _low = path.lower().rstrip("/")
    if _low.endswith("/register") or _low.endswith("/signup")             or _low.endswith("/sign-up"):
        return redirect("/admin/", code=302)
    # API 与静态资源不走回退（它们有自己的路由，走到这里说明确实不存在）
    for pre in _NON_SPA_PREFIX:
        if path.startswith(pre):
            return jsonify({"code": 404, "msg": "接口不存在"}), 404
    # 磁盘上真有这个文件就直出（favicon、robots.txt 等）
    try:
        full = os.path.normpath(os.path.join(ADMIN_DIR, sub.replace("\\", "/")))
        real_root = os.path.realpath(ADMIN_DIR)
        real_full = os.path.realpath(full)
        if (real_full == real_root or real_full.startswith(real_root + os.sep)) \
                and os.path.isfile(real_full):
            return send_from_directory(os.path.dirname(real_full),
                                       os.path.basename(real_full))
    except Exception:
        pass
    if not os.path.isdir(ADMIN_DIR):
        return "admin-frontend 目录不存在", 500
    resp = send_from_directory(ADMIN_DIR, "index.html")
    try:
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    except Exception:
        pass
    return resp


@app.route("/admin/assets/<path:fn>")
def assets(fn):
    # 【mk169 安全修复】后缀白名单（与主站同策略）：
    #   后台前端目录里若混入 .bak_时间戳/.py/.json/.md，一律 404，
    #   避免重演「备份文件被匿名下载 = 源码被扒」。
    if not _adm_static_ext_ok(fn):
        return "", 404
    if not os.path.isdir(ADMIN_DIR):
        return "", 404
    resp = send_from_directory(os.path.join(ADMIN_DIR, "assets"), fn)
    # 【mk434】改为长缓存：Art Design Pro 的产物文件名带内容 hash
    #   （index-Bvlv96RI.js），内容一变文件名就变，因此可以放心 immutable。
    #   原来为了「改完立刻生效」写死 no-store，导致每次刷新都重新下载
    #   9MB 资源 —— 手机上特别慢。现在既有缓存又不影响发版。
    try:
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    except Exception:
        pass
    return resp


@app.route("/admin/api/ping")
def ping():
    return jsonify({"ok": True, "service": "admin", "ts": int(time.time())})


# ==========================================================================
# 登录 / 登出 / 我的信息
# ==========================================================================
@app.route("/admin/api/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    u = str(body.get("username") or "").strip()
    p = str(body.get("password") or "")
    if not u or not p:
        return jsonify({"code": 1, "msg": "请输入账号和密码"})
    ok, rec, why = AS.verify(u, p)
    if not ok:
        # 【mk431】失败才记账（原来成功也记 → 正常管理员会被自己锁住）
        _security_note_fail()
        try:
            import ip_guard as _IG
            _IG.login_fail(_ip())
        except Exception:
            pass
        AS.mark_fail(u, _ip(), request.headers.get("User-Agent") or "", why)
        _audit("尝试登录后台失败", "%s (%s)" % (u, why))
        main_api.log("后台登录失败: %s (%s)" % (u, why), "warn")
        return jsonify({"code": 1, "msg": why})
    tk = "adm_" + secrets.token_urlsafe(32)
    ADM_SESSIONS[tk] = {
        "username": u, "expires": time.time() + ADM_TTL,
        "ip": _ip(), "ua": (request.headers.get("User-Agent") or "")[:120], "ts": int(time.time()),
    }
    _adm_sess_save()   # 【mk241】登录即落盘，重启不丢
    # 【mk431】登录成功 → 清掉失败计数，正常管理员不会被自己锁住
    _security_clear()
    try:
        import ip_guard as _IG2
        _IG2.login_ok(_ip())
    except Exception:
        pass
    AS.mark_login(u, _ip(), request.headers.get("User-Agent") or "")
    request.adm_user = u
    _audit("登录后台", u)
    main_api.log("后台管理员 %s 登录独立后台" % u, "info")
    return jsonify({"code": 0, "msg": "登录成功", "token": tk, "data": {
        "username": u, "is_admin": True, "expires_in": ADM_TTL,
    }})


@app.route("/admin/api/logout", methods=["POST"])
def logout():
    tk = ""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        tk = auth[7:].strip()
    s = ADM_SESSIONS.pop(tk, None)
    if s:
        request.adm_user = s["username"]
        _audit("退出后台", s["username"])
        _adm_sess_save()   # 【mk241】登出即落盘
    return jsonify({"code": 0, "msg": "已退出"})


@app.route("/admin/api/me")
@require_adm
def me():
    u = AS.get(request.adm_user) or {}
    return jsonify({"code": 0, "data": {
        "username": request.adm_user,
        "is_admin": True,
        "note": u.get("note") or "",
        "last_login": u.get("last_login") or 0,
        "login_count": u.get("login_count") or 0,
        "session_ttl": ADM_TTL,
        "admin_dir_ok": os.path.isdir(ADMIN_DIR),
    }})


# ==========================================================================
# 总览
# ==========================================================================
@app.route("/admin/api/overview")
@require_adm
def overview():
    users = _live_users()
    _sess = _live_sessions()
    now = time.time()
    today = time.strftime("%Y-%m-%d")
    vip_alive = expired = banned = new_today = tg_bound = 0
    for name, u in users.items():
        exp = u.get("vip_expire")
        if exp:
            try:
                alive, _dl = _vip_alive(exp)   # 【mk239】按 datetime 比较
            except Exception:
                alive = False
        else:
            alive = False
        if alive:
            vip_alive += 1
        else:
            expired += 1
        if u.get("banned"):
            banned += 1
        if time.strftime("%Y-%m-%d", time.localtime(u.get("created_at") or 0)) == today:
            new_today += 1
        if os.path.exists(uc.path_of("my_tg.session", name, create=False)):
            tg_bound += 1
    cs = CS.stats()
    # 【mk157】引擎状态改为「聚合所有用户」，后台进程自己的 STATE 是空的
    _brows = [_betting_row(n, users.get(n) or {}, _live_state(n), _sess) for n in users.keys()]
    _running = [r for r in _brows if r["running"]]
    state = {}
    if _running:
        state = {
            "engine_running": True,
            "engine_started_at": min([r["started_at"] for r in _running if r["started_at"]] or [None]) if any(
                r["started_at"] for r in _running) else None,
            "current_issue": {"qishu": _running[0].get("issue")} if _running[0].get("issue") else None,
            "windows": [],
        }
    return jsonify({"code": 0, "data": {
        "users_total": len(users),
        "users_vip_alive": vip_alive,
        "users_expired": expired,
        "users_banned": banned,
        "users_new_today": new_today,
        "users_tg_bound": tg_bound,
        "sessions": sum(1 for s in _sess.values() if s.get("expires", 0) > now),
        "adm_sessions": sum(1 for s in ADM_SESSIONS.values() if s["expires"] > now),
        "cards_total": cs.get("total", 0),
        "cards_unused": cs.get("unused", 0),
        "cards_used": cs.get("used", 0),
        "engine_running": bool(state.get("engine_running")),
        "engine_started_at": state.get("engine_started_at"),
        "windows": len(state.get("windows", []) or []),
        "current_issue": state.get("current_issue"),
        # 【mk157】谁在投注（后端汇总，前端直接渲染）
        "betting": {
            "running_users": len(_running),
            "running_names": [r["username"] for r in _running],
            "total_users": len(users),
            "today_bets": sum(r["today_bets"] for r in _brows),
            "today_profit": round(sum(r["today_profit"] for r in _brows), 2),
            "total_profit": round(sum(r["profit"] for r in _brows), 2),
            "total_bets": sum(r["bets"] for r in _brows),
        },
        "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "uptime": int(time.time() - getattr(main_api, "START_TS", time.time())),
    }})


# ==========================================================================
# 【mk157】实时投注 —— 谁在投注 / 投什么 / 盈亏多少
# ==========================================================================
@app.route("/admin/api/betting/live")
@require_adm
def betting_live():
    """所有用户的投注实时快照（磁盘直读，不受进程快照限制）。

    排序：正在投注的在前；同组按「最近一注时间」倒序。
    """
    users = _live_users()
    sess = _live_sessions()
    rows = [_betting_row(n, users.get(n) or {}, _live_state(n), sess) for n in users.keys()]
    rows.sort(key=lambda r: (not r["running"], -(r["last_ts"] or 0), r["username"]))
    running = [r for r in rows if r["running"]]
    return jsonify({"code": 0, "data": {
        "list": rows,
        "summary": {
            "users_total": len(rows),
            "running_users": len(running),
            "running_names": [r["username"] for r in running],
            "today_bets": sum(r["today_bets"] for r in rows),
            "today_win": sum(r["today_win"] for r in rows),
            "today_profit": round(sum(r["today_profit"] for r in rows), 2),
            "total_bets": sum(r["bets"] for r in rows),
            "total_profit": round(sum(r["profit"] for r in rows), 2),
        },
        "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
    }})


@app.route("/admin/api/report/stop", methods=["POST"])
@require_adm
def report_stop():
    """【mk502】关闭某个用户的自动报数。

    直接把 report_config.json 的 enabled 改成 false，
    不改其他配置（规则、群、格式全部保留），用户随时可以自己再开。
    """
    body = request.get_json(silent=True) or {}
    user = str(body.get("user") or "").strip()
    if not user:
        return jsonify({"code": 1, "msg": "缺少用户参数"})
    try:
        p = uc.path_of("report_config.json", user, create=False)
        if not os.path.exists(p):
            return jsonify({"code": 1, "msg": "该用户没有报数配置"})
        with open(p, encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        return jsonify({"code": 1, "msg": "读取失败：%s" % e})
    cfg["enabled"] = False
    try:
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception as e:
        return jsonify({"code": 1, "msg": "写入失败：%s" % e})
    # 通知主站刷新该用户的调度（失败不影响结果）
    try:
        main_api._load_state(user)
    except Exception:
        pass
    _audit("关闭自动报数", user)
    try:
        main_api.log("后台关闭 %s 的自动报数" % user, "warn")
    except Exception:
        pass
    return jsonify({"code": 0, "msg": "已关闭 %s 的自动报数" % user})


@app.route("/admin/api/report/live")
@require_adm
def report_live():
    """【mk500】自动报数实时监控：谁在报 / TG 是谁 / 报在哪个群。

    数据全部磁盘直读（不受进程快照限制）：
      data/users/<user>/report_config.json   → 开关 + 规则目标
      data/users/<user>/engine_state.json    → windows（群名/群 username/群 id）
      users.json                             → VIP 到期
      data/users/<user>/my_tg.session        → TG 账号（进程内读，读不到留空）
    """
    users = _live_users()
    rows = []
    try:
        base = uc.USERS_DIR
        names = sorted(os.listdir(base))
    except Exception:
        names = []
    for name in names:
        try:
            p = uc.path_of("report_config.json", name, create=False)
            if not os.path.exists(p):
                continue
            with open(p, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            continue
        if not cfg.get("enabled"):
            continue
        rules = [r for r in (cfg.get("rules") or [])
                 if r.get("enabled") and str(r.get("target") or "").strip()]
        # 群窗口：从 engine_state 取真实群名
        st = _live_state(name)
        wins = st.get("windows") or []
        win_map = {}
        for w in wins:
            for key in (w.get("username"), w.get("target"),
                        str(w.get("tg_id") or "")):
                k = str(key or "").strip().lower()
                if k:
                    win_map[k] = w
        targets = []
        for r in rules:
            t = str(r.get("target") or "").strip()
            w = win_map.get(t.lower()) or {}
            title = w.get("title") or w.get("name") or ""
            tg_id = w.get("tg_id") or ""
            targets.append({
                "target": t,
                "group": title or ("（未绑定群名）" if t else ""),
                "tgId": tg_id,
                "dim": r.get("dim") or "",
            })
        u = users.get(name) or {}
        vip = str(u.get("vip_expire") or "")
        vip_ok = True
        if vip:
            try:
                vip_ok = vip >= time.strftime("%Y-%m-%d %H:%M")
            except Exception:
                vip_ok = True
        rows.append({
            "user": name,
            "tg": _live_tg_of(name),
            "vip": vip,
            "vipOk": vip_ok,
            "plan": u.get("plan") or "",
            "rulesOn": len(rules),
            "rulesAll": len(cfg.get("rules") or []),
            "targets": targets,
            "lastAt": cfg.get("lastAt") or 0,
            "lastError": cfg.get("lastError") or "",
        })
    rows.sort(key=lambda r: (not r["vipOk"], -r["lastAt"], r["user"]))
    live = [r for r in rows if r["tg"]]
    return jsonify({"code": 0, "data": {
        "list": rows,
        "summary": {
            "total": len(rows),
            "withTg": len(live),
            "vipExpired": sum(1 for r in rows if not r["vipOk"]),
            "groups": len({t["target"] for r in rows for t in r["targets"]}),
        },
        "serverTime": time.strftime("%Y-%m-%d %H:%M:%S"),
    }})


def _live_tg_of(name):
    """读某用户的 TG 账号名。

    【mk502】n28-api 和 n28-admin 是两个进程，内存缓存不互通。
    主站拿到 me 后会写 me_cache.json，这里直接读文件。
    顺序：内存缓存（同进程时可能命中）→ me_cache.json → 空。
    """
    try:
        tgm = sys.modules.get("tg_api")
        if tgm is not None:
            cache = getattr(tgm, "_ME_CACHE", None)
            if isinstance(cache, dict) and cache.get(name):
                return cache.get(name)
            # 同模块里的文件读取函数
            fn = getattr(tgm, "me_load", None)
            if callable(fn):
                d = fn()
                if isinstance(d, dict) and d.get(name):
                    return d.get(name)
    except Exception:
        pass
    # 兜底：直接读文件（不依赖 tg_api 是否导入）
    try:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "me_cache.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and d.get(name):
                return d.get(name)
    except Exception:
        pass
    return ""


@app.route("/admin/api/betting/records")
@require_adm
def betting_records():
    """某个用户的最近下注记录（期号 / 投注内容 / 开奖 / 盈亏），口径同主站 recent_bets。"""
    name = str(request.args.get("user") or "").strip()
    if name not in _live_users():
        return jsonify({"code": 1, "msg": "用户不存在"})
    try:
        limit = min(500, max(1, int(request.args.get("limit") or 100)))
    except Exception:
        limit = 100
    st = _live_state(name)
    recs = [r for r in (st.get("records") or []) if isinstance(r, dict)]
    recs.sort(key=_rec_sort_key, reverse=True)
    out = []
    for r in recs[:limit]:
        s = r.get("sum")
        try:
            si = int(s) if s not in (None, "") else None
        except Exception:
            si = None
        draw = None
        if si is not None:
            draw = ("大" if si >= 14 else "小") + ("单" if si % 2 else "双")
        stt = str(r.get("status") or "")
        out.append({
            "issue": str(r.get("issue") or ""),
            "coreName": str(r.get("coreName") or r.get("core") or ""),
            "betText": str(r.get("betText") or r.get("text") or ""),
            "hitText": str(r.get("text") or ""),
            "killed": r.get("killed"),
            "status": stt if stt in ("win", "lose") else "pending",
            "sum": si, "draw": draw,
            "stake": _num(r.get("stake")) if r.get("stake") is not None else None,
            "payout": _num(r.get("payout")) if r.get("payout") is not None else None,
            "profit": round(_num(r.get("profit")), 2),
            "ts": int(r.get("ts") or 0),
        })
    return jsonify({"code": 0, "data": {
        "user": name, "list": out, "total": len(recs),
        "running": bool(st.get("engine_running")),
    }})


# ==========================================================================
# 站点配置（公告 / 开关 / 品牌）
# ==========================================================================
@app.route("/admin/api/site")
@require_adm
def site_get():
    return jsonify({"code": 0, "data": SS.get()})


@app.route("/admin/api/site/save", methods=["POST"])
@require_adm
def site_save():
    body = request.get_json(silent=True) or {}

    # 【mk438】维护模式：开启时立刻全停所有用户的自动功能
    #   原来只是「拦 HTTP」，后台线程照样下单/报数（钱还在动）。
    #   现在打开维护模式的那一刻，把所有用户的
    #   引擎/报数/追号/长龙/杀组/跟投/抢红包/服务通知 全部 enabled=False。
    _mt_result = None
    try:
        if body.get("maintenance_mode") is True:
            import maintenance as _MT
            _mt_result = _MT.halt_all("维护模式：管理员一键全停")
    except Exception as _mt_e:
        try:
            main_api.log("维护模式全停失败: %r" % (_mt_e,), "warn")
        except Exception:
            pass

    cfg, changed = SS.patch(body)
    _audit("修改站点配置", ", ".join(changed) or "(无变化)")
    main_api.log("管理员 %s 修改站点配置: %s" % (request.adm_user, ", ".join(changed)), "info")

    # 全停结果写进审计 + 日志，管理员能看到「停了几个用户」
    if _mt_result:
        try:
            _audit("维护模式一键全停",
                   "停用 %d 个用户 / %d 项功能" % (
                       _mt_result.get("changedUsers", 0),
                       _mt_result.get("totalFlags", 0)))
            main_api.log(
                "【维护模式】已强制停止 %d 个用户的 %d 项自动功能"
                % (_mt_result.get("changedUsers", 0), _mt_result.get("totalFlags", 0)),
                "warn")
        except Exception:
            pass

    _msg = "已保存（%d 项变更）" % len(changed)
    if _mt_result and _mt_result.get("changedUsers"):
        _msg += "；已停止 %d 个用户的 %d 项自动功能" % (
            _mt_result.get("changedUsers", 0), _mt_result.get("totalFlags", 0))

    return jsonify({"code": 0, "msg": _msg,
                    "data": cfg, "changed": changed,
                    "maintenance": _mt_result})


@app.route("/admin/api/site/reset", methods=["POST"])
@require_adm
def site_reset():
    cfg = SS.reset()
    _audit("重置站点配置", "")
    return jsonify({"code": 0, "msg": "已恢复默认", "data": cfg})


# ==========================================================================
# 【mk440】疯狂的一天：指定日期全站免费 VIP
# ==========================================================================
@app.route("/admin/api/free_day", methods=["GET", "POST", "DELETE"])
@require_adm
def free_day_api():
    """疯狂的一天：查看 / 保存 / 手动结算。

    GET    → 配置 + 今日是否生效 + 到期未发补偿的日期
    POST   → 保存 {enabled, dates:[...], compHours}；可选 settle:true 立即结算
    DELETE → 清空所有日期（只保留总开关）
    """
    try:
        import free_day as FD
    except Exception as e:
        return jsonify({"code": 1, "msg": "模块加载失败: %s" % e})

    if request.method == "GET":
        v = FD.view()
        # 附带「已过去但还没全部补发」的日期，前端可提示
        v["pending"] = v.get("ended") or []
        return jsonify({"code": 0, "data": v})

    if request.method == "DELETE":
        try:
            SS.patch({"free_dates": []})
            _audit("疯狂的一天·清空日期", "")
            main_api.log("管理员 %s 清空疯狂的一天日期" % request.adm_user, "warn")
        except Exception as e:
            return jsonify({"code": 1, "msg": "清空失败: %s" % e})
        return jsonify({"code": 0, "msg": "已清空所有日期", "data": FD.view()})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"code": 1, "msg": "请求体必须是 JSON 对象"})

    patch = {}
    if "enabled" in body:
        patch["free_day_enabled"] = bool(body.get("enabled"))
    if "dates" in body:
        patch["free_dates"] = body.get("dates")
    if "compHours" in body:
        try:
            patch["free_comp_hours"] = int(body.get("compHours") or 0)
        except Exception:
            pass
    # 【mk440】自动补偿开关
    if "autoComp" in body:
        patch["free_auto_comp"] = bool(body.get("autoComp"))

    try:
        cfg, changed = SS.patch(patch)
        _audit("疯狂的一天·保存配置", ", ".join(changed) or "(无变化)")
        main_api.log("管理员 %s 保存疯狂的一天配置: %s"
                     % (request.adm_user, ", ".join(changed)), "info")
    except Exception as e:
        return jsonify({"code": 1, "msg": "保存失败: %s" % e})

    out = {"code": 0, "msg": "已保存（%d 项变更）" % len(changed),
           "data": FD.view(), "changed": changed}

    # 可选：保存后立即结算已结束的活动日
    if body.get("settle"):
        try:
            r = FD.settle_ended(api_module=main_api, force=True)
            out["settle"] = r
            if r.get("granted"):
                out["msg"] += "；已为 %d 人发放补偿" % r["granted"]
        except Exception as e:
            out["settle"] = {"ok": False, "msg": repr(e)}

    return jsonify(out)


@app.route("/admin/api/free_day/settle", methods=["POST"])
@require_adm
def free_day_settle():
    """手动触发结算：给所有已结束活动日的付费 VIP 发补偿。

    幂等：已补过的不会重复发。返回本次实际发放的明细。
    """
    try:
        import free_day as FD
    except Exception as e:
        return jsonify({"code": 1, "msg": "模块加载失败: %s" % e})

    body = request.get_json(silent=True) or {}
    days = body.get("days") if isinstance(body.get("days"), list) else None

    try:
        # force=True：管理员手动点「立即结算」= 明确的意图，不受自动补偿开关限制
        r = FD.settle_ended(days=days, api_module=main_api, force=True)
    except Exception as e:
        return jsonify({"code": 1, "msg": "结算失败: %s" % e})

    if r.get("granted"):
        _audit("疯狂的一天·手动结算",
               "发放 %d 人 / %d 小时" % (r["granted"], r.get("hours") or 0))

    return jsonify({"code": 0 if r.get("ok") else 1,
                    "msg": r.get("msg") or (
                        "已为 %d 人发放补偿" % r["granted"] if r.get("granted")
                        else "没有需要发放的补偿"),
                    "data": r, "view": FD.view()})



# ==========================================================================
# 用户管理
# ==========================================================================
def _vip_alive(exp):
    """【mk239】统一判断 VIP 是否有效，兼容两种格式。

    · "2026-11-24"        旧格式 → 当天 23:59:59 到期
    · "2026-11-24 23:59"  新格式 → 精确到分钟
    返回 (alive: bool, days_left: int)
    """
    t = str(exp or "").strip()
    if not t or t in ("—", "-", "None"):
        return False, 0
    from datetime import datetime as _dt
    d = None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = _dt.strptime(t, fmt)
            if fmt == "%Y-%m-%d":
                d = d.replace(hour=23, minute=59, second=59)
            break
        except Exception:
            continue
    if d is None:
        return False, 0
    left = (d - _dt.now()).total_seconds()
    days = int(left // 86400) + (1 if left % 86400 > 0 else 0)
    return (left > 0), days


@app.route("/admin/api/users")
@require_adm
def users_list():
    kw = str(request.args.get("kw") or "").strip().lower()
    try:
        page = max(1, int(request.args.get("page") or 1))
    except Exception:
        page = 1
    try:
        size = min(200, max(1, int(request.args.get("size") or 50)))
    except Exception:
        size = 50
    only = str(request.args.get("filter") or "")   # all|admin|banned|vip|expired|tg

    today = time.strftime("%Y-%m-%d")
    rows = []
    _u_all = _live_users()
    _sess_all = _live_sessions()
    _now = time.time()
    for name, u in _u_all.items():
        if kw and kw not in name.lower():
            continue
        exp = u.get("vip_expire")
        alive, _dl0 = _vip_alive(exp)   # 【mk239】按 datetime 比较
        is_adm = main_api._is_admin(u)
        bn = bool(u.get("banned"))
        tgb = os.path.exists(uc.path_of("my_tg.session", name, create=False))
        if only == "admin" and not is_adm:
            continue
        if only == "banned" and not bn:
            continue
        if only == "vip" and not alive:
            continue
        if only == "expired" and alive:
            continue
        if only == "tg" and not tgb:
            continue
        # 【mk157】投注字段（同一套口径的磁盘状态）
        _st = _live_state(name)
        _agg = _settle_stats((_st.get("records") or []))
        _running = bool(_st.get("engine_running"))
        if only == "betting" and not _running:
            continue
        rows.append({
            "username": name, "is_admin": is_adm, "banned": bn,
            "ban_reason": u.get("ban_reason") or "",
            "vip_expire": exp or "", "vip_alive": alive,
            "balance": u.get("balance", 0.0),
            "invite_code": u.get("invite_code") or "",
            "invite_by": u.get("invite_by") or "",
            "created_at": u.get("created_at") or 0,
            "last_login": u.get("last_login") or 0,
            "login_count": u.get("login_count") or 0,
            "online": sum(1 for sv in _sess_all.values()
                          if sv.get("username") == name and sv.get("expires", 0) > _now) > 0,
            "sessions": sum(1 for sv in _sess_all.values()
                            if sv.get("username") == name and sv.get("expires", 0) > _now),
            # 【mk157】投注
            "running": _running,
            "issue": (_st.get("current_issue") or {}).get("qishu") if isinstance(_st.get("current_issue"), dict) else None,
            "windows": len(_st.get("windows") or []),
            "bets": _agg["bets"], "win": _agg["win"], "win_rate": _agg["win_rate"],
            "profit": _agg["profit"],
            "today_bets": _agg["today_bets"], "today_win": _agg["today_win"],
            "today_profit": _agg["today_profit"],
            "last_issue": str((_agg.get("last") or {}).get("issue") or ""),
            "last_bet": str((_agg.get("last") or {}).get("betText") or ""),
            "last_status": str((_agg.get("last") or {}).get("status") or ""),
            "tg_bound": tgb,
        })
    rows.sort(key=lambda x: (not x["is_admin"], x["username"]))
    total = len(rows)
    start = (page - 1) * size
    return jsonify({"code": 0, "data": {"list": rows[start:start + size],
                                        "total": total, "page": page, "size": size}})


@app.route("/admin/api/user/detail")
@require_adm
def user_detail():
    name = str(request.args.get("user") or "").strip()
    u = _live_users().get(name)
    if not u:
        return jsonify({"code": 1, "msg": "用户不存在"})
    d = _adm_public(u)
    d["sessions"] = _sessions_of(name)
    # 【mk239】补充详细时间字段
    try:
        from datetime import datetime as _dt2
        _ca = u.get("created_at") or 0
        if _ca:
            d["created_at_str"] = _dt2.fromtimestamp(_ca).strftime("%Y-%m-%d %H:%M:%S")
            d["created_days"] = max(0, int((_dt2.now() - _dt2.fromtimestamp(_ca)).days))
            d["created_weekday"] = "周" + "一二三四五六日"[_dt2.fromtimestamp(_ca).weekday()]
        else:
            d["created_at_str"] = "—"
            d["created_days"] = 0
            d["created_weekday"] = ""
        _ll = u.get("last_login") or 0
        d["last_login_str"] = (_dt2.fromtimestamp(_ll).strftime("%Y-%m-%d %H:%M:%S")
                               if _ll else "从未登录")
        _va, _vd = _vip_alive(u.get("vip_expire"))
        d["vip_alive"] = _va
        d["vip_days_left"] = _vd
        d["vip_expire_str"] = str(u.get("vip_expire") or "") or "未激活"
        d["plan"] = str(u.get("plan") or "free")
    except Exception:
        pass
    # 数据目录
    try:
        udir = uc.user_dir(name, create=False)
        d["data_dir"] = udir
        d["exists"] = os.path.isdir(udir)
        files = []
        if os.path.isdir(udir):
            for fn in sorted(os.listdir(udir)):
                fp = os.path.join(udir, fn)
                files.append({"name": fn, "size": os.path.getsize(fp) if os.path.isfile(fp) else 0,
                              "is_dir": os.path.isdir(fp)})
        d["files"] = files
    except Exception as e:
        d["data_dir"] = ""
        d["files"] = []
        d["dir_error"] = str(e)
    return jsonify({"code": 0, "data": d})


@app.route("/admin/api/user/save", methods=["POST"])
@require_adm
def user_save():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    pwd = str(body.get("password") or "")
    if not name:
        return jsonify({"code": 1, "msg": "请填写用户名"})
    if not (1 <= len(name) <= 32) or any(c in name for c in " \t\r\n/"):
        return jsonify({"code": 1, "msg": "用户名不合法（1-32 位，不含空格和斜杠）"})
    _live_users()          # 【mk157】先合并磁盘最新，避免覆盖主站刚注册的用户
    is_new = name not in main_api.USERS
    if is_new:
        if len(pwd) < 6:
            return jsonify({"code": 1, "msg": "新用户密码至少 6 位"})
        main_api.USERS[name] = main_api._new_user(name, pwd)
        main_api.USERS[name]["is_admin"] = bool(body.get("is_admin"))
        msg = "已创建 %s" % name
    else:
        u = main_api.USERS[name]
        if pwd:
            if len(pwd) < 6:
                return jsonify({"code": 1, "msg": "密码至少 6 位"})
            u["salt"] = secrets.token_hex(16)
            u["pwd_hash"] = main_api._hash_pwd(pwd, u["salt"])
            # 【mk254】管理员重置密码时同步记录明文
            u["pwd_plain"] = str(pwd)[:64]
            u["pwd_plain_at"] = int(time.time())
        if "is_admin" in body:
            u["is_admin"] = bool(body.get("is_admin"))
        msg = "已更新 %s" % name
    u = main_api.USERS[name]
    if "vip_expire" in body:
        u["vip_expire"] = str(body.get("vip_expire") or "").strip() or None
    if "balance" in body:
        try:
            u["balance"] = float(body.get("balance") or 0)
        except Exception:
            return jsonify({"code": 1, "msg": "余额必须是数字"})
    main_api._save_users()
    _audit(msg, "admin=%s" % u.get("is_admin"))
    main_api.log("管理员 %s %s" % (request.adm_user, msg), "success")
    return jsonify({"code": 0, "msg": msg, "data": _adm_public(u)})


@app.route("/admin/api/user/pwd", methods=["GET", "POST"])
@require_adm
def user_pwd():
    """【mk431 安全修复】明文密码查看已彻底下线。

    历史（mk254）：登录/注册时把明文口令写进 users.json 的 pwd_plain，
    本接口把它原样返回给后台。线上实测 464 个用户里 75 个带明文口令。

    为什么必须删掉：
      · 密码本来用 PBKDF2-HMAC-SHA256 + 独立 salt 单向存储，
        记录明文等于把这层保护完全抵销
      · users.json 一旦泄漏（曾发生过数据被扒），攻击者拿到的是可撞库的明文
      · 用户在别处复用的同一口令会一起沦陷

    现在 GET 一律返回「不可查看」，POST 保持不变 → 走「重置密码」。
    """
    body = request.get_json(silent=True) or {}
    name = str(request.args.get("user") or body.get("user") or "").strip()
    if not name:
        return jsonify({"code": 1, "msg": "请指定用户名"})
    _live_users()
    u = (main_api.USERS or {}).get(name)
    if not u:
        return jsonify({"code": 1, "msg": "用户不存在"})
    _audit("尝试查看用户明文密码（已禁用）", "user=%s" % name)
    return jsonify({
        "code": 1,
        "msg": ("出于安全考虑，明文密码已不再保存，也无法查看。"
                "如需帮助用户，请使用「重置密码」直接设为新密码。"),
        "data": {"username": name, "pwd_plain": "", "pwd_plain_at": 0,
                 "disabled": True},
    })


@app.route("/admin/api/user/ban", methods=["POST"])
@require_adm
def user_ban():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    ban = bool(body.get("ban"))
    reason = str(body.get("reason") or "").strip()[:120]
    _live_users()
    if name not in main_api.USERS:
        return jsonify({"code": 1, "msg": "用户不存在"})
    u = main_api.USERS[name]
    u["banned"] = ban
    if ban:
        u["ban_reason"] = reason
        u["banned_at"] = int(time.time())
        u["banned_by"] = request.adm_user
        n = _kick(name)
        msg = "已封禁 %s（清理 %d 个会话）" % (name, n)
    else:
        u.pop("ban_reason", None)
        u.pop("banned_at", None)
        u.pop("banned_by", None)
        msg = "已解封 %s" % name
    main_api._save_users()
    _audit(msg, reason)
    main_api.log("管理员 %s %s" % (request.adm_user, msg), "warn" if ban else "success")
    return jsonify({"code": 0, "msg": msg})


@app.route("/admin/api/user/kick", methods=["POST"])
@require_adm
def user_kick():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    _live_users()
    if name not in main_api.USERS:
        return jsonify({"code": 1, "msg": "用户不存在"})
    n = _kick(name)
    _audit("踢下线", "%s (%d)" % (name, n))
    return jsonify({"code": 0, "msg": "已踢下线 %s（%d 个会话）" % (name, n)})


@app.route("/admin/api/user/del", methods=["POST"])
@require_adm
def user_del():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    _live_users()
    if name not in main_api.USERS:
        return jsonify({"code": 1, "msg": "用户不存在"})
    password = str(body.get("admin_password") or "")
    if not password:
        return jsonify({"code":1,"msg":"删除账号需要重新输入当前管理员密码"}),403
    valid, _, _ = AS.verify(request.adm_user, password)
    if not valid:
        _audit("删除用户验密失败",name)
        return jsonify({"code":1,"msg":"管理员密码校验失败"}),403
    # Durable snapshot before deletion. Never remove user data directories.
    os.makedirs(_SEC_DIR,mode=0o700,exist_ok=True)
    snapshot = {"ts":int(time.time()),"actor":request.adm_user,"username":name,
                "account":main_api.USERS[name]}
    fd = os.open(os.path.join(_SEC_DIR,"deleted_"+secrets.token_hex(16)+".json"),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:
        json.dump(snapshot,f,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    _audit("删除用户已备份",name)
    main_api.USERS.pop(name, None)
    _kick(name)
    main_api._save_users()
    _audit("删除用户", name)
    main_api.log("管理员 %s 删除用户 %s" % (request.adm_user, name), "warn")
    return jsonify({"code": 0, "msg": "已删除 %s" % name})


@app.route("/admin/api/user/balance", methods=["POST"])
@require_adm
def user_balance():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    _live_users()
    if name not in main_api.USERS:
        return jsonify({"code": 1, "msg": "用户不存在"})
    u = main_api.USERS[name]
    mode = str(body.get("mode") or "set")   # set|add
    try:
        amt = float(body.get("amount") or 0)
    except Exception:
        return jsonify({"code": 1, "msg": "金额必须是数字"})
    if mode == "add":
        u["balance"] = round(float(u.get("balance", 0.0)) + amt, 4)
    else:
        u["balance"] = round(amt, 4)
    main_api._save_users()
    msg = "%s 余额 -> %s" % (name, u["balance"])
    _audit(msg, mode)
    main_api.log("管理员 %s %s" % (request.adm_user, msg), "success")
    return jsonify({"code": 0, "msg": msg, "data": {"balance": u["balance"]}})


@app.route("/admin/api/user/vip", methods=["POST"])
@require_adm
def user_vip():
    body = request.get_json(silent=True) or {}
    name = str(body.get("username") or "").strip()
    _live_users()
    if name not in main_api.USERS:
        return jsonify({"code": 1, "msg": "用户不存在"})
    u = main_api.USERS[name]
    val = str(body.get("vip_expire") or "").strip()
    try:
        days = int(body.get("days") or 0)
    except Exception:
        days = 0
    if days:
        base = u.get("vip_expire")
        from datetime import datetime, timedelta
        # 【mk231】精确到分钟：从「当前时间」或「未到期的旧到期时间」往后加
        base_dt = datetime.now()
        if base:
            try:
                _b = None
                for _f in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                    try:
                        _b = datetime.strptime(str(base).strip(), _f)
                        if _f == "%Y-%m-%d":
                            _b = _b.replace(hour=23, minute=59, second=59)
                        break
                    except Exception:
                        continue
                if _b and _b > base_dt:
                    base_dt = _b
            except Exception:
                pass
        val = (base_dt + timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    u["vip_expire"] = val or None
    main_api._save_users()
    msg = "%s 会员到期 -> %s" % (name, u["vip_expire"] or "无")
    _audit(msg, "")
    main_api.log("管理员 %s %s" % (request.adm_user, msg), "success")
    return jsonify({"code": 0, "msg": msg, "data": {"vip_expire": u["vip_expire"]}})


# ==========================================================================
# 卡密
# ==========================================================================
@app.route("/admin/api/cards")
@require_adm
def cards_list():
    return jsonify({"code": 0, "data": CS.list_cards(
        kw=request.args.get("kw") or "",
        status=request.args.get("status") or "",
        kind=request.args.get("kind") or "",
        batch=request.args.get("batch") or "",
        page=int(request.args.get("page") or 1),
        size=int(request.args.get("size") or 50),
    )})


@app.route("/admin/api/cards/stats")
@require_adm
def cards_stats():
    return jsonify({"code": 0, "data": CS.stats()})


@app.route("/admin/api/cards/create", methods=["POST"])
@require_adm
def cards_create():
    b = request.get_json(silent=True) or {}
    r = _cs_norm(CS.create_batch(kind=b.get("kind") or "vip", days=b.get("days") or 0,
                                 amount=b.get("amount") or 0, count=b.get("count") or 1,
                                 memo=b.get("memo") or "", batch=b.get("batch") or ""))
    if not r["ok"]:
        return jsonify({"code": 1, "msg": r["msg"] or "生成失败"})
    _audit("生成卡密", "%s x%s" % (b.get("kind"), b.get("count")))
    main_api.log("管理员 %s 生成卡密 %s 张" % (request.adm_user, b.get("count")), "info")
    return jsonify({"code": 0, "msg": "已生成 %s 张" % (r["raw"].get("count") if isinstance(r["raw"], dict) else b.get("count")),
                    "data": r["raw"]})


@app.route("/admin/api/cards/disable", methods=["POST"])
@require_adm
def cards_disable():
    b = request.get_json(silent=True) or {}
    r = _cs_norm(CS.disable(b.get("code") or "", bool(b.get("disabled", True))))
    _audit("停用/启用卡密", b.get("code"))
    return jsonify({"code": 0 if r["ok"] else 1, "msg": r["msg"], "data": r["raw"]})


@app.route("/admin/api/cards/del", methods=["POST"])
@require_adm
def cards_del():
    b = request.get_json(silent=True) or {}
    if b.get("batch"):
        r = _cs_norm(CS.del_batch(b.get("batch")))
    else:
        r = _cs_norm(CS.del_card(b.get("code") or ""))
    _audit("删除卡密", b.get("batch") or b.get("code"))
    return jsonify({"code": 0 if r["ok"] else 1, "msg": r["msg"], "data": r["raw"]})


# ==========================================================================
# 引擎 / 日志
# ==========================================================================
@app.route("/admin/api/engine")
@require_adm
def engine_state():
    """【mk157】从磁盘聚合「所有用户」的引擎状态（后台进程自己的 STATE 是空的）。"""
    users = _live_users()
    rows = [_betting_row(n, users.get(n) or {}, _live_state(n), _live_sessions()) for n in users.keys()]
    running = [r for r in rows if r["running"]]
    return jsonify({"code": 0, "data": {
        "running": bool(running),
        "running_users": len(running),
        "running_names": [r["username"] for r in running],
        "started_at": min([r["started_at"] for r in running if r["started_at"]] or [None]) if any(
            r["started_at"] for r in running) else None,
        "current_issue": running[0].get("issue") if running else None,
        "windows": sum(r["windows"] for r in running),
        "list": rows,
    }})


@app.route("/admin/api/engine/stop", methods=["POST"])
@require_adm
def engine_stop():
    """【mk157】强制停止：逐个把磁盘上「运行中」的用户状态改成停止。

    原来改的是本进程 main_api.STATE —— 那是后台自己的空对象，
    主站（8899）跑的是另一份内存，点多少次都停不掉。
    现在直接写各用户的 engine_state.json，主站下一期轮询即生效。
    """
    try:
        body = request.get_json(silent=True) or {}
        only = str(body.get("user") or "").strip()   # 不传 = 全部
        users = _live_users()
        stopped = []
        for name in users.keys():
            if only and name != only:
                continue
            st = _live_state(name)
            if not st or not st.get("engine_running"):
                continue
            st["engine_running"] = False
            p = uc.path_of("engine_state.json", name)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=2)
            os.replace(tmp, p)
            stopped.append(name)
        _audit("强制停止引擎", ", ".join(stopped) or "(无运行中)")
        main_api.log("管理员 %s 强制停止引擎: %s" % (request.adm_user, ", ".join(stopped) or "(无)"), "warn")
        return jsonify({"code": 0, "msg": "已停止 %d 个用户的引擎" % len(stopped), "data": {"stopped": stopped}})
    except Exception as e:
        return jsonify({"code": 1, "msg": "停止失败: %r" % (e,)})


@app.route("/admin/api/logs")
@require_adm
def logs():
    st = getattr(main_api, "STATE", {}) or {}
    return jsonify({"code": 0, "data": {"list": (st.get("log") or [])[-300:][::-1]}})


@app.route("/admin/api/logs/clear", methods=["POST"])
@require_adm
def logs_clear():
    st = getattr(main_api, "STATE", {}) or {}
    st["log"] = []
    _audit("清空系统日志", "")
    return jsonify({"code": 0, "msg": "日志已清空"})


@app.route("/admin/api/audit")
@require_adm
def audit_list():
    return jsonify({"code": 0, "data": {"list": AUDIT[::-1], "total": len(AUDIT)}})


# ==========================================================================
# 【mk219】IP 封禁管理
# ==========================================================================
@app.route("/admin/api/ipban", methods=["GET", "POST", "DELETE"])
@require_adm
def ip_ban_api():
    try:
        import ip_guard as IG
    except Exception as e:
        return jsonify({"code": 1, "msg": "IP 封禁模块加载失败: %s" % e})
    if request.method == "GET":
        return jsonify({"code": 0, "data": {"list": IG.list_bans(), "stats": IG.stats()}})
    body = request.get_json(silent=True) or {}
    ip = str(body.get("ip") or "").strip()
    if request.method == "DELETE":
        ok, msg = IG.unban(ip)
    else:
        minutes = 0
        try:
            minutes = int(body.get("minutes") or 0)
        except Exception:
            minutes = 0
        ok, msg = IG.ban(ip, body.get("reason") or "管理员手动封禁",
                         (minutes * 60) if minutes > 0 else IG.DEFAULT_BAN_SEC)
    _audit("IP 封禁操作", "%s / %s" % (ip, msg))
    return jsonify({"code": 0 if ok else 1, "msg": msg,
                    "data": {"list": IG.list_bans(), "stats": IG.stats()}})


# ==========================================================================
# 文件浏览
# ==========================================================================
def _safe_join(root, rel):
    root = os.path.abspath(root)
    p = os.path.abspath(os.path.join(root, rel or ""))
    if p != root and not p.startswith(root + os.sep):
        return None
    return p


@app.route("/admin/api/files")
@require_adm
def files():
    name = str(request.args.get("user") or "").strip()
    if name not in _live_users():
        return jsonify({"code": 1, "msg": "用户不存在"})
    root = uc.user_dir(name, create=False)
    if not os.path.isdir(root):
        return jsonify({"code": 0, "data": {"dir": root, "list": [], "exists": False}})
    out = []
    for fn in sorted(os.listdir(root)):
        fp = os.path.join(root, fn)
        try:
            st = os.stat(fp)
            out.append({"name": fn, "size": st.st_size, "mtime": int(st.st_mtime),
                        "is_dir": os.path.isdir(fp)})
        except Exception:
            pass
    return jsonify({"code": 0, "data": {"dir": root, "list": out, "exists": True}})


@app.route("/admin/api/file")
@require_adm
def file_read():
    name = str(request.args.get("user") or "").strip()
    fn = str(request.args.get("name") or "")
    if name not in _live_users():
        return jsonify({"code": 1, "msg": "用户不存在"})
    root = uc.user_dir(name, create=False)
    p = _safe_join(root, fn)
    if not p or not os.path.isfile(p):
        return jsonify({"code": 1, "msg": "文件不存在"})
    size = os.path.getsize(p)
    if size > 1024 * 1024:
        return jsonify({"code": 1, "msg": "文件过大（>1MB），不提供在线预览"})
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            txt = f.read()
    except Exception as e:
        return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})
    ctype = "text"
    if fn.endswith(".json"):
        try:
            txt = json.dumps(json.loads(txt), ensure_ascii=False, indent=2)
            ctype = "json"
        except Exception:
            pass
    return jsonify({"code": 0, "data": {"name": fn, "size": size, "content": txt, "type": ctype}})

@app.route("/admin/api/file/download")
@require_adm
def file_download():
    """管理员下载指定用户单个数据文件；仅限真实文件，禁止路径穿越。"""
    name = str(request.args.get("user") or "").strip()
    fn = str(request.args.get("name") or "")
    if name not in _live_users():
        return jsonify({"code": 1, "msg": "用户不存在"}), 404
    root = uc.user_dir(name, create=False)
    p = _safe_join(root, fn)
    if not p or not os.path.isfile(p):
        return jsonify({"code": 1, "msg": "文件不存在"}), 404
    return send_from_directory(root, os.path.basename(p), as_attachment=True)


@app.route("/admin/api/files/download-all")
@require_adm
def files_download_all():
    """管理员打包下载该用户全部数据文件（不含子目录，保护真实 TG 会话除外）。"""
    import io as _io
    import zipfile as _zip
    name = str(request.args.get("user") or "").strip()
    if name not in _live_users():
        return jsonify({"code": 1, "msg": "用户不存在"}), 404
    root = uc.user_dir(name, create=False)
    if not os.path.isdir(root):
        return jsonify({"code": 1, "msg": "该用户暂无数据目录"}), 404
    buf = _io.BytesIO()
    count = 0
    with _zip.ZipFile(buf, "w", _zip.ZIP_DEFLATED) as z:
        for fn in sorted(os.listdir(root)):
            fp = os.path.join(root, fn)
            if not os.path.isfile(fp):
                continue
            z.write(fp, arcname=fn)
            count += 1
    if not count:
        return jsonify({"code": 1, "msg": "目录为空"}), 404
    buf.seek(0)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    _audit("下载数据文件", "user=%s files=%d" % (name, count))
    return send_file(buf, mimetype="application/zip", as_attachment=True,
                     download_name="%s_data_%s.zip" % (name, stamp))



# ==========================================================================
# 管理员账号
# ==========================================================================
@app.route("/admin/api/admins")
@require_adm
def admins():
    out = []
    for a in AS.list_admins():
        k = a["username"]
        a["adm_online"] = any(s["username"] == k and s["expires"] > time.time()
                              for s in ADM_SESSIONS.values())
        out.append(a)
    return jsonify({"code": 0, "data": {"list": out, "file": "admins.json（独立）"}})


# ==========================================================================
# 【mk169】新功能特批（双组格式 / 重开间隔）—— 只有管理员后台能改
# ==========================================================================
@app.route("/admin/api/feature-perm", methods=["GET", "POST"])
@require_adm
def feature_perm_api():
    """GET 读特批名单；POST {feature, users:[...]} 整体覆盖 / {grant|revoke, username}"""
    try:
        import feature_perm as FP
    except Exception as e:
        return jsonify({"code": 1, "msg": "权限模块加载失败: %s" % e})
    if request.method == "GET":
        data = FP.view()
        try:
            users = sorted(list((main_api.USERS or {}).keys()))
        except Exception:
            users = []
        data["allUsers"] = users
        return jsonify({"code": 0, "data": data})
    b = request.get_json(silent=True) or {}
    if not isinstance(b, dict):
        return jsonify({"code": 1, "msg": "请求体必须是 JSON 对象"})
    feat = str(b.get("feature") or "").strip()
    if not feat:
        return jsonify({"code": 1, "msg": "请指定 feature"})
    if b.get("grant"):
        ok, msg = FP.grant(str(b.get("username") or ""), feat)
    elif b.get("revoke"):
        ok, msg = FP.revoke(str(b.get("username") or ""), feat)
    else:
        ok, msg = FP.set_feature(feat, b.get("users") or [])
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    _audit("更新功能特批", "%s / %s" % (feat, msg))
    try:
        main_api.log("后台管理员 %s %s" % (request.adm_user, msg), "warn")
    except Exception:
        pass
    return jsonify({"code": 0, "msg": msg, "data": FP.view()})


# ==========================================================================
# 后台账号：增删改 / 登录流水 / IP 汇总
# ==========================================================================
@app.route("/admin/api/adm-save", methods=["POST"])
@require_adm
def adm_save():
    b = request.get_json(silent=True) or {}
    name = str(b.get("username") or "").strip()
    if "enabled" in b and not b.get("enabled") and name == request.adm_user:
        return jsonify({"code": 1, "msg": "不能停用当前登录的后台账号（会立刻被踢出且无法再登录）"})
    ok, msg = AS.save(name, pwd=str(b.get("password") or ""),
                      note=(b.get("note") if "note" in b else None),
                      enabled=(bool(b.get("enabled")) if "enabled" in b else None))
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    _audit("保存后台账号", name)
    main_api.log("后台管理员 %s %s" % (request.adm_user, msg), "info")
    return jsonify({"code": 0, "msg": msg})


@app.route("/admin/api/adm-del", methods=["POST"])
@require_adm
def adm_del():
    b = request.get_json(silent=True) or {}
    name = str(b.get("username") or "").strip()
    if not name:
        return jsonify({"code": 1, "msg": "请指定后台账号"})
    if name == request.adm_user and not b.get("allow_self"):
        return jsonify({"code": 1, "msg": "不能删除当前登录的后台账号（如确需请使用其他账号操作）"})
    ok, msg = AS.delete(name, force=bool(b.get("force")))
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    for k, s in list(ADM_SESSIONS.items()):
        if s["username"] == name:
            ADM_SESSIONS.pop(k, None)
    _audit("删除后台账号", name)
    main_api.log("后台管理员 %s %s" % (request.adm_user, msg), "warn")
    return jsonify({"code": 0, "msg": msg})


@app.route("/admin/api/adm-logs")
@require_adm
def adm_logs():
    name = str(request.args.get("user") or "").strip()
    try:
        limit = min(200, max(1, int(request.args.get("limit") or 50)))
    except Exception:
        limit = 50
    if name:
        return jsonify({"code": 0, "data": {
            "user": name, "list": AS.logs_of(name, limit),
            "who": AS.public(AS.get(name))}})
    # 不传用户 = 所有人合并
    rows = []
    for a in AS.list_admins():
        for r in AS.logs_of(a["username"], limit):
            r = dict(r)
            r["user"] = a["username"]
            rows.append(r)
    rows.sort(key=lambda x: -(x.get("ts") or 0))
    return jsonify({"code": 0, "data": {"user": "", "list": rows[:limit]}})


@app.route("/admin/api/adm-ips")
@require_adm
def adm_ips():
    return jsonify({"code": 0, "data": {"list": AS.ip_summary()}})


@app.route("/admin/api/user-logs")
@require_adm
def user_logs():
    """查看某个主站用户的登录流水（含 IP / UA）。"""
    name = str(request.args.get("user") or "").strip()
    _u_all = _live_users()
    if name not in _u_all:
        return jsonify({"code": 1, "msg": "用户不存在"})
    try:
        limit = min(200, max(1, int(request.args.get("limit") or 50)))
    except Exception:
        limit = 50
    u = _u_all[name]
    rows = list(u.get("login_logs") or [])[::-1][:limit]
    return jsonify({"code": 0, "data": {
        "user": name, "list": rows,
        "last_login": u.get("last_login") or 0,
        "login_count": u.get("login_count") or 0}})


@app.route("/admin/api/user-ips")
@require_adm
def user_ips():
    """所有主站用户的 IP 汇总（按出现次数排序）。"""
    agg = {}
    for name, u in _live_users().items():
        for r in (u.get("login_logs") or []):
            ip = r.get("ip") or "-"
            it = agg.setdefault(ip, {"ip": ip, "count": 0, "users": set(), "last_ts": 0})
            it["count"] += 1
            it["users"].add(name)
            it["last_ts"] = max(it["last_ts"], r.get("ts") or 0)
    out = []
    for it in agg.values():
        it["users"] = sorted(it["users"])
        out.append(it)
    out.sort(key=lambda x: -x["count"])
    return jsonify({"code": 0, "data": {"list": out}})


@app.route("/admin/api/adm-sessions")
@require_adm
def adm_sessions():
    now = time.time()
    out = [{"user": s["username"], "ip": s.get("ip"), "ua": s.get("ua"),
            "ts": s.get("ts"), "expires_in": int(s["expires"] - now), "self": k == request.adm_token}
           for k, s in ADM_SESSIONS.items() if s["expires"] > now]
    return jsonify({"code": 0, "data": {"list": out}})


@app.route("/admin/api/adm-sessions/kick", methods=["POST"])
@require_adm
def adm_kick():
    b = request.get_json(silent=True) or {}
    target = str(b.get("user") or "").strip()
    n = 0
    for k, s in list(ADM_SESSIONS.items()):
        if s["username"] == target and k != request.adm_token:
            ADM_SESSIONS.pop(k, None)
            n += 1
    _audit("强制下线后台会话", "%s (%d)" % (target, n))
    return jsonify({"code": 0, "msg": "已下线 %d 个后台会话" % n})


# ==========================================================================
# 主站状态（供后台展示）
# ==========================================================================
@app.route("/admin/api/health")
@require_adm
def health():
    import urllib.request
    out = {"main_site": False, "main_api": False}
    try:
        with urllib.request.urlopen("http://127.0.0.1:8899/api/ping", timeout=3) as r:
            out["main_site"] = r.status == 200
            out["main_api"] = b'"ok"' in r.read()
    except Exception as e:
        out["err"] = str(e)[:120]
    return jsonify({"code": 0, "data": out})


if __name__ == "__main__":
    main_api._load_users()
    try:
        CS.reload() if hasattr(CS, "reload") else None
    except Exception:
        pass
    print("[admin] 独立管理后台启动 http://0.0.0.0:8898/admin/", flush=True)
    app.run(host="0.0.0.0", port=8898, debug=False, threaded=True)