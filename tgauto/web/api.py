# -*- coding: utf-8 -*-
"""
战神飞投 - 复刻后端 (Flask)
对齐 ft-28.com 的接口路径，数据源接 pc28.cn 实际开奖
"""
import os
import sys
import json
import time
import base64
import threading
import settings_model as sm
import play_model as pm
import hashlib
import hmac
import secrets
import re
from datetime import datetime, timedelta

from flask import Flask, request, jsonify, send_from_directory

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pc28_source as pc28
import engine_dispatch as dispatch

# ==========================================================================
# 【mk158 安全修复】原来这里是：
#     app = Flask(__name__, static_folder=".", static_url_path="")
#   static_folder="." 把整个 web/ 当静态根，static_url_path="" 挂到网站根，
#   导致 /api.py、/users.json、/sessions.json、/admins.json、/data/users/**/*.session
#   全部可被匿名 GET 下载（线上实测确认，含 126 个未过期登录 token）。
#   现在改为 static_folder=None（彻底不挂全局静态），需要的静态目录在下方显式登记。
# ==========================================================================
app = Flask(__name__, static_folder=None)

# 【mk431 安全修复】限制请求体大小。
#   原来完全没设上限，一个大 JSON/表单就能把 worker 的内存吃满
#   （本项目的接口都是几百字节~几十 KB 级别，16MB 足够宽松）。
try:
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024
except Exception:
    pass

# ---------------------------------------------------------------------------
# 全局异常兜底：任何路由/后台线程未捕获异常都不能带走整个 Flask 进程。
# 背景：TG 网络异常（Telegram DC 连接超时）曾导致未捕获异常 → 整个
#       api.py 进程崩溃 → “网站打不开”。这里统一转 500 JSON，进程存活。
# ---------------------------------------------------------------------------
import traceback as _tb


@app.errorhandler(Exception)
def _global_error_handler(e):
    # HTTP 状态类异常（404/405/400...）保持原状态码，不要被吞成 500
    from werkzeug.exceptions import HTTPException as _HTTPExc
    if isinstance(e, _HTTPExc):
        return e
    try:
        log("未捕获异常: %s | %s" % (type(e).__name__, e), "error")
    except Exception:
        pass
    try:
        sys.stderr.write("[GLOBAL-EXC] " + repr(e) + "\n")
        _tb.print_exc()
    except Exception:
        pass
    try:
        # 【mk431 安全修复】不再把异常对象原文回给客户端。
        #   原来 `"服务内部异常：%s" % e` 会把文件路径、模块名、
        #   甚至 SQL/JSON 片段泄漏出去，给攻击者省掉大量探测工作。
        #   现在只回一个错误编号，详细信息仅写服务端日志。
        import secrets as _sec_e
        _eid = _sec_e.token_hex(6)
        try:
            log("未捕获异常[%s]: %s | %s" % (_eid, type(e).__name__, e), "error")
        except Exception:
            pass
        print("[GLOBAL-EXC][%s] %r" % (_eid, e), flush=True)
        return jsonify({"code": 500,
                        "msg": "服务内部异常，请稍后重试（错误编号 %s）" % _eid,
                        "data": None}), 500
    except Exception:
        return "server error", 500

GAME_TYPE = "jnd28"

# ---------------------------------------------------------------------------
# CORS：前端静态页跑在 8898，后端在 8899，属跨源请求。
# 移动端 WebView / 浏览器若不返回这些头，fetch 会被直接拦截。
# 允许任意来源（本机局域网工具，无凭据 Cookie，风险可控）。
# ---------------------------------------------------------------------------
from flask import make_response as _mkresp


@app.after_request
def _cors(resp):
    try:
        resp.headers["Access-Control-Allow-Origin"] = "*"
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        resp.headers["Access-Control-Max-Age"] = "86400"
        # 静态前端资源（app.js / style.css / index.html）强制不缓存。
        # Android WebView 有时无视 no-cache，旧 app.js 会一直赖在缓存里，
        # 导致页面渲染的是旧版首页结构（看不到余额卡片）。
        _p = (request.path or "").lower()
        if _p.endswith((".js", ".css", ".html")) or _p in ("/", ""):
            resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
            resp.headers["Pragma"] = "no-cache"
            resp.headers["Expires"] = "0"
        if request.method == "OPTIONS":
            resp.headers["Cache-Control"] = "no-store"
        # 【mk164 渗透修复】安全响应头（之前全部缺失）：
        #   X-Frame-Options / CSP.frame-ancestors → 防点击劫持（管理后台被 iframe 套页）
        #   X-Content-Type-Options → 防 MIME 嗅探
        #   Referrer-Policy / Permissions-Policy → 防 Referer 泄漏与越权设备能力
        #   HSTS → 强制 HTTPS，防降级
        # CSP 需放行 'unsafe-inline'（当前前端大量内联样式/事件）与 data:/blob:
        # （二维码、头像走 data/blob），收紧 object-src 与 base-uri。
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
        # HSTS 仅在 HTTPS 下返回（HTTP 访问时返回无意义且可能误伤本地调试）
        try:
            _proto = (request.headers.get("X-Forwarded-Proto") or request.scheme or "").lower()
        except Exception:
            _proto = ""
        if _proto == "https":
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        return resp
    except Exception:
        return resp


@app.after_request
def _no_cache_static(resp):
    """静态资源（html/js/css）no-cache，避免改完仍是旧版本。"""
    try:
        p = (request.path or "")
        if p.endswith((".html", ".js", ".css")) or p == "/":
            resp.headers["Cache-Control"] = "no-store, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
    except Exception:
        pass
    return resp


@app.after_request
def _gzip_resp(resp):
    """【mk169 性能修复】响应 gzip 压缩。

    背景（实测）：前端 app.js 361KB + style.css 180KB + mock.js 34KB ≈ 580KB 未压缩，
    算法大厅返回的 JSON 也常是几十 KB。手机流量下这就是「加载一辈子」的主因。
    这里只压文本类且体积 > 1KB、客户端声明支持 gzip 的响应，
    顺带把静态资源都覆盖到（不需要改 nginx）。

    注意：不再显著减少体积的响应（图片等）跳过；已在别处压过的也跳过。
    """
    try:
        if request.method == "OPTIONS":
            return resp
        if resp.headers.get("Content-Encoding"):
            return resp          # 已被上游压过
        _acc = (request.headers.get("Accept-Encoding") or "").lower()
        if "gzip" not in _acc:
            return resp
        if resp.direct_passthrough:
            # send_from_directory/send_file 默认直通（不透内存），
            # 这里关掉直通才能读出内容压缩；静态资源只有几百 KB，代价可接受。
            resp.direct_passthrough = False
        _ct = (resp.headers.get("Content-Type") or "").lower()
        _p = (request.path or "").lower()
        _texty = ("json" in _ct or "text" in _ct or "javascript" in _ct
                  or "css" in _ct or "svg" in _ct
                  or _p.endswith((".js", ".css", ".html", ".json", ".svg")))
        if not _texty:
            return resp
        _data = resp.get_data()
        if not _data or len(_data) < 1024:
            return resp
        import gzip as _gz
        _out = _gz.compress(_data, 6)
        if len(_out) >= len(_data):
            return resp
        resp.set_data(_out)
        resp.headers["Content-Encoding"] = "gzip"
        resp.headers["Content-Length"] = str(len(_out))
        resp.headers.add("Vary", "Accept-Encoding")
        return resp
    except Exception:
        return resp


@app.route("/api/ping", methods=["GET", "OPTIONS"])
def api_ping():
    return jsonify({"ok": True, "ts": int(time.time())})
DATA_DIR = os.path.dirname(os.path.abspath(__file__))
# 419FT 前端目录（作为浏览器访问的主界面；后端 API 同源供 419FT 对接）
N28_DIR = os.path.join(os.path.dirname(os.path.dirname(DATA_DIR)), "n28-frontend")
STATE_FILE = os.path.join(DATA_DIR, "engine_state.json")
# 【测试隔离】设 TGAUTO_USERDATA_DIR 可把账号/会话文件重定向到临时目录，
# 防止测试脚本污染真实 users.json / sessions.json（曾发生过一次）。
_UDIR = os.environ.get("TGAUTO_USERDATA_DIR") or DATA_DIR
USERS_FILE = os.path.join(_UDIR, "users.json")
SESSIONS_FILE = os.path.join(_UDIR, "sessions.json")
SESSION_TTL = 7 * 24 * 3600   # 会话 7 天
PBKDF2_ROUNDS = 120000
START_TS = time.time()
MK_VER = 'mk164'          # 【mk164】安全响应头 + 登录爆破限流

# ---------- 引擎状态 ----------
_lock = threading.Lock()

# =====================================================================
# 【多用户】每用户一份独立引擎状态
#   STATE 是一个代理对象：STATE[...] 的读写自动路由到「当前用户」的状态。
#   当前用户来源：Flask 请求上下文（request.username）或引擎线程的线程局部变量。
#   这样 api.py 里原有的 STATE 用法无需改动，天然完成隔离。
# =====================================================================
try:
    import user_ctx as _uc
except Exception:
    _uc = None


class _UserStateStore(object):
    """username -> 引擎状态 dict（线程安全）。"""

    def __init__(self):
        self._d = {}
        self._lk = threading.RLock()

    def of(self, username):
        u = str(username or "admin")
        with self._lk:
            st = self._d.get(u)
            if st is None:
                st = _blank_state()
                self._d[u] = st
            return st

    def users(self):
        with self._lk:
            return list(self._d.keys())


_STATES = _UserStateStore()


# 【mk134】按 TG 账号槽位隔离的键：每个 TG 账号各存一份。
#   slot 0（主账号）仍用顶层键，完全兼容旧数据；
#   slot 1/2 存在 st["_slots"]["1"] / ["2"] 里。
_SLOT_KEYS = ("windows", "tg_bound_at", "tg_last_login")
_SLOT_DEFAULTS = {"windows": [], "tg_bound_at": None, "tg_last_login": None}
_TG_SLOT_MAX_ = 3


def _cur_slot():
    """当前线程的 TG 账号槽位（0 = 主账号）。延迟导入避免循环依赖。"""
    try:
        import sys as _s
        _m = _s.modules.get("tg_api")
        if _m is not None:
            return max(0, min(_TG_SLOT_MAX_ - 1, int(_m.get_slot() or 0)))
    except Exception:
        pass
    return 0


class _StateProxy(dict):
    """把 STATE[...] 路由到当前用户的状态（保留 dict 接口）。

    【mk134】_SLOT_KEYS 里的键再按 TG 账号槽位做二次隔离，
    这样每个 TG 账号有自己独立的投注窗口 / 绑定信息。
    """

    def _cur(self):
        if _uc is not None:
            try:
                return _STATES.of(_uc.get_current())
            except Exception:
                pass
        return _STATES.of("admin")

    # ---------- 槽位读写 ----------
    def _slot_get(self, k):
        st = self._cur()
        sl = _cur_slot()
        if sl > 0:
            b = (st.get("_slots") or {}).get(str(sl)) or {}
            if k in b:
                return b[k]
        elif k in st:
            return st[k]
        d = _SLOT_DEFAULTS.get(k)
        return list(d) if isinstance(d, list) else d

    def _slot_set(self, k, v):
        st = self._cur()
        sl = _cur_slot()
        if sl <= 0:
            st[k] = v
        else:
            st.setdefault("_slots", {}).setdefault(str(sl), {})[k] = v
        return v

    def _slot_has(self, k):
        st = self._cur()
        sl = _cur_slot()
        if sl <= 0:
            return k in st
        b = (st.get("_slots") or {}).get(str(sl))
        return bool(b and k in b)

    # ---------- dict 接口 ----------
    def __getitem__(self, k):
        if k in _SLOT_KEYS:
            return self._slot_get(k)
        return self._cur()[k]

    def __setitem__(self, k, v):
        if k in _SLOT_KEYS:
            return self._slot_set(k, v)
        self._cur()[k] = v

    def __delitem__(self, k):
        if k in _SLOT_KEYS:
            st = self._cur()
            sl = _cur_slot()
            if sl <= 0:
                del st[k]
            else:
                b = (st.get("_slots") or {}).get(str(sl)) or {}
                del b[k]
            return
        del self._cur()[k]

    def __contains__(self, k):
        if k in _SLOT_KEYS:
            return True
        return k in self._cur()

    def __iter__(self):
        return iter(self._cur())

    def __len__(self):
        return len(self._cur())

    def get(self, k, d=None):
        if k in _SLOT_KEYS:
            if self._slot_has(k):
                return self._slot_get(k)
            return d if d is not None else self._slot_get(k)
        return self._cur().get(k, d)

    def setdefault(self, k, d=None):
        if k in _SLOT_KEYS:
            if self._slot_has(k):
                return self._slot_get(k)
            return self._slot_set(k, d)
        return self._cur().setdefault(k, d)

    def pop(self, k, *a):
        if k in _SLOT_KEYS:
            st = self._cur()
            sl = _cur_slot()
            if sl <= 0:
                return st.pop(k, *a)
            b = (st.get("_slots") or {}).get(str(sl)) or {}
            return b.pop(k, *a)
        return self._cur().pop(k, *a)

    def keys(self):
        return self._cur().keys()

    def values(self):
        return self._cur().values()

    def items(self):
        return self._cur().items()

    def update(self, *a, **kw):
        return self._cur().update(*a, **kw)

    def copy(self):
        return dict(self._cur())
def _blank_state():
    return {
    "engine_running": False,
    "engine_started_at": None,
    # 【mk314】引擎定时关闭：运行满 N 分钟后自动停止；0 = 不自动关
    "auto_stop_min": 0,
    "records": [],          # 投注记录
    "log": [],              # 引擎日志
    "strategies": {         # mk66: 5 玩法开关，默认全关（与 play_model.PLAYS 键对齐）
        "regular": False, "chase": False, "algorithm": False,
        "dragon": False, "miss": False,
    },
    "play_cfg": None,       # 5 玩法各自的配置对象（由 _load_play_cfg 填充）
    "core_strategy": None,  # 策略大厅选中的马丁策略实例（enabled / 覆盖码 / 阶梯 / 档位状态）
    # 【mk161 安全加固】原来这里有明文 "password": "admin123"（已随源码泄露）。
    #   该字段不参与任何鉴权（登录走 users.json 的 pwd_hash + salt），
    #   只是历史遗留的展示字段，因此直接去掉密码。
    "user": {
        "username": "admin",
        "vip_expire": "2099-12-31", "balance": 0.0,
    },
    "current_issue": None,
    "windows": [],           # 投注窗口（群）
    "tg_bound_at": None,     # TG 绑定时间
    "tg_last_login": None,   # TG 最近登录
    "settings": None,        # 竞品协议投注配置（启动时由 _load_settings 填充）
    "runtime": {             # 引擎运行时统计（止盈止损/期数/时长判定用）
        "start_ts": None, "rounds": 0, "profit": 0.0, "peak_profit": 0.0,
        "stopped_reason": None,
    },
    }


# 对外暴露的 STATE = 代理对象（按当前用户路由）
STATE = _StateProxy()


def _state_file(username=None):
    """当前用户的引擎状态文件路径。"""
    if _uc is not None:
        try:
            return _uc.path_of("engine_state.json", username)
        except Exception:
            pass
    return os.path.join(DATA_DIR, "engine_state.json")


# 【mk244】启动阶段标志：只有服务启动时才清空引擎运行态，
#   运行期重新加载用户状态必须保留 engine_running。
_BOOT_PHASE = [True]


def _load_state(username=None):
    """加载该用户的引擎状态（默认当前用户）。

    【mk134】写「原始状态字典」而不是 STATE 代理：
      顶层键        = 主账号(slot 0) 的窗口 / 绑定信息
      _slots["N"]   = 第 N 个 TG 账号各自的窗口 / 绑定信息
    """
    if username is not None and _uc is not None:
        try:
            _uc.set_current(username)
        except Exception:
            pass
    f = _state_file(username)
    _u = username
    if not _u and _uc is not None:
        try:
            _u = _uc.get_current()
        except Exception:
            _u = None
    _raw = _STATES.of(_u or "admin")
    try:
        with open(f, "r", encoding="utf-8") as fh:
            d = json.load(fh)
        for k in ("engine_running", "engine_started_at", "auto_stop_min", "strategies", "core_strategy",
                  "user", "records",
                  "windows", "current_issue", "tg_bound_at", "tg_last_login"):
            if k in d:
                _raw[k] = d[k]
        if isinstance(d.get("_slots"), dict):
            _raw["_slots"] = d["_slots"]
    except Exception:
        pass
    # mk66：只认白名单键（与 STATE["strategies"] 对齐），旧状态文件里的废弃玩法键直接丢弃
    try:
        with open(f, "r", encoding="utf-8") as fh:
            _d = json.load(fh)
        _old = _d.get("strategies")
        if isinstance(_old, dict):
            _aligned = {k: False for k in _raw.get("strategies", {})}
            for _k in list(_aligned.keys()):
                if _k in _old:
                    _aligned[_k] = bool(_old[_k])
            _raw["strategies"] = _aligned
    except Exception:
        pass
    # 【mk469 关键修复】重启后自动恢复正在运行的引擎，用户无需重新上号/开引擎
    #
    # 原行为（线上痛点）：
    #   if _BOOT_PHASE[0]:
    #       _raw["engine_running"] = False     # ← 服务一启动，全部清零
    #   → 每次部署/重启，10 个在跑的用户全部被停掉，
    #     必须自己重新登录、重新点开启引擎。
    #   （用户原话：「我不想这些用户重新上号再打开引擎」）
    #
    # 为什么可以安全地保留：
    #   · 用户主动停止时，磁盘上本来就会写 engine_running=False
    #     （见 _save_state / 停止接口）→ 恢复后仍是 False，不会误启动。
    #   · 后台强制停止走的是独立信号 _sync_external_stop()，
    #     它只认「stop_requested_at > engine_started_at」，
    #     与这里读到的初值无关 → 不受影响。
    #   · engine_started_at 也要一起保留，否则 90 秒保护窗口会算错。
    #
    # 唯一需要清理的是 stop_requested_at：这是「上一轮已消费的停止标记」，
    # 必须归零，否则重启后会被误判成一次新的停止请求。
    if _BOOT_PHASE[0]:
        _keep_running = False
        try:
            with open(f, "r", encoding="utf-8") as _fh0:
                _d0 = json.load(_fh0)
            _keep_running = bool(_d0.get("engine_running"))
            if _keep_running:
                # 保留运行态与启动时间（用于 _sync_external_stop 的 90s 保护）
                _raw["engine_running"] = True
                _raw["engine_started_at"] = _d0.get("engine_started_at")
            else:
                _raw["engine_running"] = False
                _raw["engine_started_at"] = None
        except Exception:
            _raw["engine_running"] = False
            _raw["engine_started_at"] = None
        _raw["stop_requested_at"] = 0
    _load_settings(username)
    _load_play_cfg(username)
def _load_state_snapshot_strategies():
    """【mk65】只读磁盘 engine_state.json 里的 strategies，返回 {key:bool}。
    用于启动前与内存态比对，防止用陈旧配置下单。"""
    try:
        with open(_state_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        old = d.get("strategies")
        out = {k: False for k in STATE["strategies"]}
        if isinstance(old, dict):
            for k in out:
                if k in old:
                    out[k] = bool(old[k])
        return out
    except Exception:
        return {k: bool(v) for k, v in STATE["strategies"].items()}


def _save_state():
    _trim_records(STATE.get("records"))
    """落盘当前用户的状态。

    【mk134】必须直接读「原始状态字典」而不是走 STATE 代理 ——
    代理会把 slot 1/2 的 windows 重定向到当前槽位，
    用它拼 dict 落盘会把该槽位的窗口写进顶层（串数据）。
    """
    try:
        _u = None
        if _uc is not None:
            try:
                _u = _uc.get_current()
            except Exception:
                _u = None
        raw = _STATES.of(_u or "admin")
        out = {k: raw[k] for k in
               ("engine_running", "engine_started_at", "auto_stop_min", "strategies",
                "core_strategy",
                "user", "records", "windows", "current_issue",
                "tg_bound_at", "tg_last_login",
                "balance", "balance_log", "settings", "baseBalance",
                # 【mk156】余额查询状态（缺失会导致总览「查询中/失败原因」重启即丢）
                "balanceQuery",
                # 【mk431】引擎运行时统计（含 stopped_reason）。
                #   原来不在白名单里 → 定时关闭/止盈止损的「停止原因」重启就丢。
                "runtime",
                "stoppedReason")
               if k in raw}
        if isinstance(raw.get("_slots"), dict) and raw["_slots"]:
            out["_slots"] = raw["_slots"]
        # 【mk431 修复 · 原子写】
        #   原实现是 `open(path, "w")` 直接覆写：写到一半被杀/断电/磁盘满，
        #   文件就变成截断的 JSON，_load_state 的 except 静默吞掉 →
        #   该用户的记录 / 策略 / 余额全部「归零」。
        #   同一个文件有 29 处调用点，且 admin_site / engine_dispatch /
        #   follow_watch / service_notice 是多进程/多线程同时写，
        #   全项目又没有任何文件锁 —— 原地覆写的风险是真实的。
        #   改成 .tmp + fsync + os.replace（与 _save_users 保持同一套做法）。
        _path = _state_file()
        _tmp = _path + ".tmp"
        try:
            _dir = os.path.dirname(_tmp)
            if _dir:
                os.makedirs(_dir, exist_ok=True)
        except Exception:
            pass
        with open(_tmp, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        os.replace(_tmp, _path)
    except Exception:
        # 落盘失败不能影响主流程；顺手清掉残留 tmp
        try:
            _t = _state_file() + ".tmp"
            if os.path.exists(_t):
                os.remove(_t)
        except Exception:
            pass
def _check_auto_stop():
    """【mk314】引擎定时关闭：运行满 auto_stop_min 分钟就自动停。
    由 _poll_loop 每轮调用（约 5 秒一次）。
    返回 True 表示本次真的停了。
    """
    try:
        mins = int(STATE.get("auto_stop_min") or 0)
    except Exception:
        mins = 0
    if mins <= 0:
        return False
    if not STATE.get("engine_running"):
        return False
    try:
        started = float(STATE.get("engine_started_at") or 0)
    except Exception:
        started = 0.0
    if started <= 0:
        return False
    elapsed = time.time() - started
    if elapsed < mins * 60:
        return False
    # 到点了 → 停止引擎
    try:
        STATE["engine_running"] = False
        # 【mk431】原来写的是 STATE["stoppedReason"]，但 _blank_state() 里
        #   根本没有这个键、_save_state() 的白名单里也没有它 →
        #   停止原因是临时值，重启/落盘就丢，前端看不到「为什么停的」。
        #   改用已有的 runtime.stopped_reason（_blank_state 里已定义、会落盘）。
        try:
            _rt = STATE.get("runtime")
            if not isinstance(_rt, dict):
                _rt = {}
                STATE["runtime"] = _rt
            _rt["stopped_reason"] = "定时关闭：已运行 %d 分钟" % mins
        except Exception:
            pass
        STATE["stoppedReason"] = "定时关闭：已运行 %d 分钟" % mins   # 兼容旧前端
        _save_state()
        log("引擎定时关闭：运行满 %d 分钟，已自动停止" % mins, "warn")
        return True
    except Exception as _e:
        log("引擎定时关闭失败: %r" % (_e,), "error")
        return False


def _check_vip_expired(username):
    """【mk448】VIP 到期检查：一旦到期，立刻停掉这个用户的全部功能。

    用户要求（原话）：
      「如果用户正在投注或者是正在使用其他功能，VIP 到期了就直接停止，
        他的功能就全部停止」

    由 _poll_loop 每轮（约 5 秒）对**正在跑引擎的用户**调用一次：
      · 未到期 / 管理员 / 疯狂的一天活动当天 → 什么都不做
      · 已到期 → 调 maintenance.halt_user()，磁盘 + 内存一起停
    返回 True 表示这次真的把他停了。
    """
    u = str(username or "").strip()
    if not u:
        return False
    try:
        rec = (USERS or {}).get(u) or {}
        if rec.get("is_admin"):
            return False                      # 管理员不锁
        # 疯狂的一天：当天免费 VIP，不能因为"到期"就停人家
        try:
            import free_day as _FD
            if _FD.is_today_free():
                return False
        except Exception:
            pass
        _ok, _exp, _left = _vip_state(u)
        if _ok:
            return False                      # 还没到期
        # 到期了：停掉他的引擎 + 所有自动开关
        try:
            import maintenance as _MT
            r = _MT.halt_user(u, reason="VIP 到期自动停止")
        except Exception as _e:
            log("VIP 到期停止失败(%s): %r" % (u, _e), "error")
            return False
        if r.get("what"):
            log("用户 %s 的 VIP 已到期，已停止：%s"
                % (u, "、".join(r["what"])), "warn")
            return True
        return False
    except Exception as _e:
        try:
            log("VIP 到期检查异常(%s): %r" % (u, _e), "error")
        except Exception:
            pass
        return False


def _auto_start_engine(reason=""):
    """【mk311】已废弃：引擎只能手动启动。
    --------------------------------------------------------------------------
    原来这里会在任何模块开关置 True 时自动把 engine_running 设为 True，
    调用点共 6 处：自定义玩法 / 自动追号 / 杀组算法 / 特殊杀组 / 伺机而动 / 自带策略。

    问题：
      · 用户想先「配置」后「运行」，结果一开模块开关引擎就跑起来开始下注
      · 更糟的是切换子任务开关也会误命中（见 mk310 修复前的 bug），
        导致「只是点了个配置项，引擎自己跑起来下真钱」
      · 投注涉及资金，任何隐式启动都不可接受

    现在：保留函数签名（6 处调用点不用改），但直接返回 False 不做任何事。
    引擎只能通过 /api/betting/start 手动启动。
    """
    return False


def _auto_start_engine_disabled(reason=""):
    """原实现（已停用，留作参考，不参与调用）"""
    try:
        if STATE.get("engine_running"):
            return False
        STATE["engine_running"] = True
        STATE["engine_started_at"] = time.time()
        try:
            dispatch.reset_runtime()
        except Exception:
            pass
        _save_state()
        on = [k for k, v in (STATE.get("strategies") or {}).items() if v]
        _cs = STATE.get("core_strategy") or {}
        if isinstance(_cs, dict) and _cs.get("enabled"):
            on.append("core:%s" % (_cs.get("id") or "martingale_7code"))
        try:
            import chase_store as _chk
            if _chk.load().get("enabled"):
                on.append("自动追号")
        except Exception:
            pass
        try:
            import bet_store as _btk
            if _btk.load().get("enabled"):
                on.append("杀组算法")
        except Exception:
            pass
        try:
            import pair_store as _pk
            if _pk.load().get("enabled"):
                on.append("特殊杀组")
        except Exception:
            pass
        try:
            import wait_store as _wk
            if _wk.load().get("enabled"):
                on.append("伺机而动")
        except Exception:
            pass
        log("引擎已自动启动（%s），启用策略: %s" % (reason or "模块开关", ",".join(on) or "无"),
            "success")
        return True
    except Exception as _e:
        log("引擎自动启动失败: %r" % (_e,), "error")
        return False


# ---------- 用户体系 / 会话 ----------
# 【已移除卡密系统】注册直接开放。注册时授予的默认会员天数（3650 天 ≈ 10 年）。
# 注意：require_auth 从不校验 vip_expire，该字段仅用于前端展示。
# 【mk245】新用户不再赠送 VIP。
#   原值 3650（10 年）导致「注册即送 10 年会员」，与免费版策略冲突。
#   改为 0：注册后是免费版，需兑换卡密才升级 VIP。
DEFAULT_VIP_DAYS = 0
USERS = {}        # username -> {username, salt, pwd_hash, vip_expire, balance, invite_code, invite_by, created_at, trial_used}
SESSIONS = {}     # token -> {username, expires}
_SESS_LOCK = threading.RLock()   # 会话落盘用（原地更新，不改绑引用）

def _hash_pwd(pwd, salt):
    return hashlib.pbkdf2_hmac('sha256', pwd.encode('utf-8'),
                               salt.encode('utf-8'), PBKDF2_ROUNDS).hex()

def _new_user(username, password):
    salt = secrets.token_hex(16)
    return {
        "username": username,
        "salt": salt,
        "pwd_hash": _hash_pwd(password, salt),
        "vip_expire": None,
        "plan": "free",          # 【mk233】free=免费版 / vip=完整版
        "balance": 0.0,
        "invite_code": "ZS" + secrets.token_hex(3).upper(),
        "invite_by": None,
        "created_at": int(time.time()),
        "trial_used": False,
    }

def _load_users():
    global USERS
    # 【mk243】关键修复：读失败绝不能覆盖原文件。
    #   原实现 except 里 USERS={}，随后 if not USERS 分支会
    #   _save_users() 把空表写回 → 所有用户被删。
    _read_ok = False
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            _data = json.load(f)
        if isinstance(_data, dict):
            USERS = _data
            _read_ok = True
        else:
            _read_ok = False
    except FileNotFoundError:
        # 文件真的不存在 → 允许重建
        USERS = {}
        _read_ok = True
    except Exception as _e:
        # 读失败（并发写/损坏/权限）→ 保留内存现状，绝不落盘
        try:
            print("[mk243] users.json 读取失败，保留现有内存数据: %r" % (_e,), flush=True)
        except Exception:
            pass
        return
    if not _read_ok:
        return
    if not USERS:
        # 【mk161 安全加固】原实现是：
        #     USERS["admin"] = _new_user("admin", "admin123")
        #   「已知口令的后门」——清空 users.json 后重启就会自动重建这个账号，
        #   而 admin123 已随源码泄露。现在改为随机口令，并写入 600 权限文件。
        #   （该文件同时在 admin-frontend 侧用于后台 bootstrap，见 adm_store.py）
        import secrets as _sec
        _pwd = _sec.token_urlsafe(18)
        USERS["admin"] = _new_user("admin", _pwd)
        USERS["admin"]["vip_expire"] = "2099-12-31"
        USERS["admin"]["is_admin"] = True
        try:
            with open("/opt/n28/_NEW_CREDENTIALS.txt", "a", encoding="utf-8") as _f:
                _f.write("\n[main-site auto-created admin %s] admin / %s\n"
                         % (time.strftime("%Y-%m-%d %H:%M:%S"), _pwd))
            os.chmod("/opt/n28/_NEW_CREDENTIALS.txt", 0o600)
        except Exception:
            pass
        # 【mk243】重建前备份原文件（哪怕是空的），便于事后恢复
        try:
            import shutil as _sh
            if os.path.exists(USERS_FILE):
                _bk = USERS_FILE + ".bak_rebuild_%s" % time.strftime("%Y%m%d_%H%M%S")
                _sh.copy2(USERS_FILE, _bk)
        except Exception:
            pass
        try:
            log("users.json 为空，已创建随机口令 admin"
                "（见 /opt/n28/_NEW_CREDENTIALS.txt）", "warn")
        except Exception:
            print("[warn] users.json 为空，已创建随机口令 admin", flush=True)
        _save_users()

def _scrub_plain_pwd(users=None):
    """【mk431】清掉 users.json 里残留的明文口令字段。

    背景：mk254~mk430 期间，登录/注册会把明文密码写进
        users["pwd_plain"] / users["pwd_plain_at"]
    线上实测 464 个用户里有 75 个带明文口令。

    本函数在「启动加载后」和「每次 _save_users 前」各跑一次，
    保证：
      · 老数据在第一次落盘时被自动清洗（不需要手工改文件）
      · 即使别处（后台/兼容代码）又把字段塞回来，也会立刻被抹掉

    返回被清洗的用户数（便于日志）。
    """
    n = 0
    try:
        for _u, _rec in list((users if users is not None else USERS).items()):
            if not isinstance(_rec, dict):
                continue
            if "pwd_plain" in _rec or "pwd_plain_at" in _rec:
                _rec.pop("pwd_plain", None)
                _rec.pop("pwd_plain_at", None)
                n += 1
    except Exception:
        pass
    return n


def _save_users():
    # 【mk243】原子写：先写临时文件再 rename，避免写一半被读到
    # 【mk431】落盘前统一清洗明文口令，杜绝任何路径把它写回磁盘
    try:
        _scrub_plain_pwd()
    except Exception:
        pass
    try:
        _tmp = USERS_FILE + ".tmp"
        with open(_tmp, "w", encoding="utf-8") as f:
            json.dump(USERS, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(_tmp, USERS_FILE)
    except Exception as e:
        print("save users error:", repr(e), flush=True)


# 【mk242】模块级加载：无论作为 __main__ 运行还是被 import，
#   USERS 都必须有数据。原实现只在 __main__ 分支调用 _load_users()，
#   导致 admin_api 等模块 import api 后拿到的是空 USERS，
#   表现为「兑换卡密提示用户不存在」。
try:
    if not USERS:
        _load_users()
except Exception as _e0:
    print("module-level _load_users failed:", repr(_e0), flush=True)

# 【mk431】加载后立刻清洗旧的明文口令字段（并在内存里抹掉）。
#   不落盘也不影响功能：下一次任何 _save_users() 就会把干净的版本写回去。
try:
    _SCRUBBED_AT_BOOT = _scrub_plain_pwd()
    if _SCRUBBED_AT_BOOT:
        print("[mk431] 已从内存清除 %d 个用户的明文口令字段"
              "（下次落盘生效）" % _SCRUBBED_AT_BOOT, flush=True)
except Exception:
    pass

def _verify(username, password):
    u = USERS.get(username)
    if not u:
        return False
    h = _hash_pwd(password, u["salt"])
    return hmac.compare_digest(h, u["pwd_hash"])

def _load_sessions():
    """启动时从盘恢复会话；过期条目直接丢弃。原地更新，保持 api.SESSIONS 引用不变。"""
    with _SESS_LOCK:
        try:
            with open(SESSIONS_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            raw = None
        now = time.time()
        SESSIONS.clear()
        if isinstance(raw, dict):
            for tk, v in raw.items():
                try:
                    if isinstance(v, dict) and float(v.get("expires") or 0) > now and v.get("username"):
                        SESSIONS[str(tk)] = {"username": str(v["username"]),
                                             "expires": float(v["expires"])}
                except Exception:
                    continue
    print("[auth] sessions restored: %d" % len(SESSIONS), flush=True)


def _save_sessions():
    """会话表落盘（原子写）。仅在签发/退出/踢线/改密时调用，避免每请求写盘。"""
    with _SESS_LOCK:
        tmp = SESSIONS_FILE + ".tmp"
        try:
            now = time.time()
            snap = {k: v for k, v in SESSIONS.items() if float(v.get("expires") or 0) > now}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(snap, f, ensure_ascii=False, indent=1)
            os.replace(tmp, SESSIONS_FILE)
        except Exception as e:
            print("[auth] save sessions failed:", repr(e), flush=True)


def _issue_token(username):
    tk = secrets.token_urlsafe(32)
    with _SESS_LOCK:
        SESSIONS[tk] = {"username": username, "expires": time.time() + SESSION_TTL}
        _save_sessions()
    return tk

def _current_user():
    """从 Authorization: Bearer <token> 或 X-Token 解析当前用户"""
    tk = ""
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Bearer "):
        tk = auth[7:].strip()
    if not tk:
        tk = request.headers.get("X-Token", "").strip()
    if not tk:
        tk = request.args.get("token", "").strip()
    if not tk:
        return None, None
    s = SESSIONS.get(tk)
    if not s:
        return None, None
    if s["expires"] < time.time():
        with _SESS_LOCK:
            SESSIONS.pop(tk, None)
            _save_sessions()
        return None, None
    return s["username"], tk

def require_auth(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*a, **kw):
        username, tk = _current_user()
        if not username:
            return jsonify({"code": 401, "msg": "未登录或登录已过期"}), 401
        request.username = username
        request.token = tk
        return fn(*a, **kw)
    return wrapper

def _is_admin(u):
    """管理员判定（已改造）：只认账号里显式的 is_admin 标记。

    历史行为对用户名 "admin" 有无条件兜底，导致主站内置 admin
    永远拥有管理权限。现已移除该兜底 —— 主站账号一律**不再**是管理员，
    所有管理操作统一走独立管理后台（admin_site.py + admins.json）。
    """
    if not u:
        return False
    return bool(u.get("is_admin"))


# ---------------------------------------------------------------------------
# 【opt-1 全局鉴权门禁】
# 之前只有 /api/user/info、/api/user/change_password 两个路由
# 挂了 @require_auth，其余（betting/start|stop、settings、follow、tg、records、
# strategies、algorithms、play、lottery、hall、admin 等）全部裸奔：
# 同一局域网内任何人绕过前端直接 curl 即可启停引擎、清空数据、注入策略。
# 现在加 before_request 全局闸：除白名单外，所有 /api/* 必须带有效 Bearer token。
# 白名单原则：
#   - /api/ping            —— watchdog / start.sh 探活用，无敏感信息
#   - /api/auth/login      —— 登录入口
#   - /api/auth/register   —— 注册入口（已开放，无需卡密）
# 静态文件（/ 、/app.js 等）不走 /api/ 前缀，天然放行。
# admin 路由已有自己的 require_admin，全局闸只管「登录」，权限分级由各路由自查。
# ---------------------------------------------------------------------------
AUTH_WHITELIST = {
    "/api/ping",
    "/api/auth/login",
    "/api/auth/register",
    # 【mk449】注册人机验证：注册前必须能匿名取图，
    #   否则前端拿不到验证码 → 谁都没法注册（第一版就漏了这条，实测 401）。
    "/api/auth/captcha",
    # 【mk470】kkpay 支付回调：由 kkpay 服务器主动 POST 过来，
    #   不可能带我们的登录 token。安全性靠 HMAC 验签保证（见 pay_flow），
    #   不是靠登录态 —— 所以必须放行，否则回调永远 401、永远不发卡。
    "/api/pay/kkpay",
    "/api/pay/okpay",
}

# 【mk229】VIP 到期后仍允许访问的接口：
#   · 账号信息 / 兑换卡密 / 改密码 / 退出 —— 用户必须能自救续费
#   · 公开只读（开奖等）—— 不涉及消耗
# 其余全部 /api/* 在 VIP 到期后一律 402。
# 【mk450】读免 VIP 的路径：仅 GET 放行，POST 仍要 VIP
VIP_FREE_READ_PATHS = set([
    "/api/hunter",          # 【mk455】策略只读：查看 52 条线状态
    "/api/play/config",
    "/api/rkill/hall",
    "/api/rkill/algos",
    "/api/rkill/catalog",
    "/api/rkill/fav",
    "/api/rkill/group_algos",
    "/api/algo/hall_top",
    "/api/algo/hall_top_all",
    "/api/algorithms",
    "/api/plan/hall",
    "/api/plan/catalog",
    "/api/plan/top",
    "/api/plan/positions",
    "/api/plan/best",
    "/api/n28/algos",
    "/api/n28/verdict",
    "/api/hall/meta",
    "/api/hall/plan",
    "/api/hall/strategy",
    "/api/dragon",
    "/api/dragon/analyze",
    "/api/ev/scan",
    "/api/wait",
    "/api/core/strategies",
    "/api/core/strategy",
    "/api/core/kinds",
    "/api/strategies",
    "/api/tg/accounts",
    "/api/tg/account",
    "/api/tg/status",
    "/api/tg/bet_window/list",
    "/api/tg/dialogs",
])

# 完全放行（读写都不要 VIP）：自救 + 公开只读数据
VIP_FREE_PATHS = set([
    "/api/user/info",
    "/api/user/redeem",
    "/api/user/password",
    "/api/user/logout",
    "/api/auth/logout",
    "/api/auth/me",
    "/api/site-config",
    "/api/lottery/status",
    "/api/lottery/history",
    # 【mk488】自动报数 —— 永久免费，不再是 VIP 专属
    "/api/report",
    "/api/report/rules",
    "/api/report/resolve",
    "/api/report/test",
    # 【mk488】抢红包 —— 永久免费
    "/api/redpacket",
    "/api/redpacket/resolve",
    # 【mk488 补齐】抢红包页打开时要拉目标群列表，这个接口原来漏放行，
    #   导致「页面解锁了但群列表 402 拉不到」。affected 前端 renderRedpacket。
    "/api/redpacket/targets",
])


# 【公开只读】无需登录即可查看的数据接口：开奖类/站点配置。
# 让浏览器打开 419 就能直接看到真实开奖，不用先登录。其余操作（引擎/策略/设置）仍需登录。
#
# 【mk431 安全修复】PUBLIC_READ 现在只对 **GET/HEAD** 生效（见 _global_auth_gate）。
#   原因：这里原来只按路径放行、不看 method，而下面三个接口同时支持 POST：
#       /api/core/martingale   POST 带任意参数跑计算
#       /api/rkill/refresh     POST 触发上游拉取 + 数据集写入 + 全量算法重算
#       /api/n28/refresh       POST 同上
#   实测（改造前）：
#       $ curl -X POST http://127.0.0.1:8899/api/rkill/refresh
#       {"code":0,"data":{...,"fetched":100,"total":11836}}
#   即**匿名**即可触发上游请求和磁盘写入，既能打爆开奖源，也能反复重算拖垮 CPU。
#   现在：写操作一律要求登录（GET 预览仍然匿名可用，前端不受影响）。
PUBLIC_READ = {
    "/api/lottery/status",
    "/api/lottery/history",
    "/api/site-config",
    "/api/algo/hall_top",
    "/api/algo/hall_top_all",
    "/api/algo/hall_top_all2",
    "/api/plan/positions",
    "/api/plan/hall",
    "/api/plan/top",
    "/api/plan/best",
    "/api/plan/catalog",
    "/api/plan/pick",
    "/api/plan/spec",
    "/api/plan/source",
    "/api/core/strategies",
    "/api/core/martingale",
    "/api/hall/strategy",
    "/api/hall/plan",
    "/api/hall/meta",
    "/api/plans",
    # 【mk160 安全修复】这里原来有：
    #     "/api/tg/qr_image",   # 二维码图片用 <img> 加载，无法带 Authorization 头
    #     "/api/tg/qr_status",
    #   但这两个是**用户私有**的 TG 扫码登录接口，且实现里不校验归属，
    #   匿名访问会回落到默认用户 admin → 可窃取 admin 的 TG 登录二维码。
    #   实际前端已经带了 token（<img src="...?token=..."），
    #   且 _current_user() 支持从 ?token= 解析 → 移出白名单即可，功能不受影响。
    # 内置算法（只读）
    "/api/n28/algos",
    "/api/n28/backtest",
    "/api/n28/predict",
    "/api/n28/verdict",
    "/api/n28/refresh",
    "/api/rkill/hall",
    "/api/rkill/catalog",
    "/api/rkill/algos",
    "/api/rkill/refresh",
    # 【mk160】补漏：group_algos 是纯只读算法清单，与 algos 同级，
    #   原设计遗漏导致游客 401、杀组算法下拉取不到数据。
    "/api/rkill/group_algos",
    "/api/dragon/analyze",
}

_USERS_MTIME = [0.0]


def _users_file_path():
    """users.json 的实际路径（与 _load_users 保持一致）。"""
    try:
        return USERS_FILE
    except Exception:
        return ""


def _reload_users_if_changed():
    """【mk230】users.json 变更时热重载 USERS。

    后台 admin_site 是独立进程，它改完 users.json 后主站看不到，
    导致 VIP 到期/余额/封禁全部不生效。这里按 mtime 判断，
    只有文件真的变了才重读，正常请求开销可忽略。
    """
    try:
        p = _users_file_path()
        if not p:
            return
        m = os.path.getmtime(p)
        if m == _USERS_MTIME[0]:
            return
        _USERS_MTIME[0] = m
        _load_users()
    except Exception:
        pass


# 【mk233】免费版可用模块（其余全部拒绝）
FREE_MODULES = {"pair", "chase"}
# 免费版可用接口前缀（模块级）
FREE_API_PREFIX = (
    "/api/pair",          # 特殊杀组
    "/api/chase",         # 自动追号
    "/api/user/",         # 账号自救
    "/api/auth/",
    "/api/site-config",
    "/api/lottery/",
    "/api/rkill/",        # 算法大厅（只读，看杀组结果）
    "/api/algo/",
    "/api/plan/",
    "/api/history",
    "/api/market/",
    "/api/ping",
    # 【mk245】TG 账号管理必须放行：
    #   免费版的「特殊杀组」「自动追号」都要先绑 TG 才能用，
    #   原白名单漏了 /api/tg/，导致免费用户连验证码都发不出去。
    "/api/tg/",
    # 引擎状态/启停（免费版也能启动引擎跑杀组+追号）
    "/api/betting/",
    "/api/engine/",
    "/api/records",
    "/api/settings/",
    "/api/play/",
    "/api/odds",
    "/api/balance",
    "/api/draw",
    "/api/next",
)


def _free_mode_enabled():
    """【mk237】免费模式总开关（管理员后台控制）。

    关闭时所有用户强制 VIP 模式。取不到配置时按「开启」处理，
    避免配置模块异常导致全站被误锁成 VIP。
    """
    try:
        import site_store as _ss
        return bool((_ss.get() or {}).get("free_mode_enabled", True))
    except Exception:
        return True


def _plan_of(username):
    """【mk448】取消免费版：站点永久只有 VIP 版。

    用户要求（原话）：
       「取消免费版这个功能，后台的话永久只有 VIP 版。如果用户没有充值 VIP
         或者是没有时长了，点开任何功能都会显示上一把小锁提示卡密已到期」

    所以这里**不再看 plan 字段**，只按 vip_expire 是否有效判断：
        · VIP 有效 → "vip"（全部功能可用）
        · 没时长   → "free"（会被 HTTP 网关 402 拦住，前端显示锁屏）

    为什么不再读 plan 字段：
      历史数据里 plan='free'/'None' 的用户有 400 多个，而他们很多是
      有过期 VIP 记录的。按 plan 判断会「明明没过期却被锁」。
      plan 字段保留不删（兼容旧数据），但已经不影响权限。
    """
    # 【mk440】疯狂的一天：活动当天，所有用户都按 VIP 处理（限时活动优先）
    try:
        import free_day as _FD
        if _FD.is_today_free():
            return "vip"
    except Exception:
        pass
    ok, _exp, _left = _vip_state(username)
    return "vip" if ok else "free"


def _free_feature_only(username):
    """【mk488】该用户是否有「永久免费」功能在跑（报数 / 抢红包）。

    为什么要单独判断：
      自动报数和抢红包现在不需要 VIP，但调度入口 _activated_ok()
      会把过期用户整个踢出名单 —— 导致「接口能点，但报数不会真的跑」。
      这里给这两个功能开一条免 VIP 通道。

    返回 True 表示「有免费功能开启，应放行调度」。
    """
    u = str(username or "")
    if not u:
        return False
    try:
        if _uc is not None:
            _uc.set_current(u)
    except Exception:
        pass
    # 报数
    try:
        import report_store as _rps
        if _rps.load().get("enabled"):
            return True
    except Exception:
        pass
    # 抢红包
    try:
        import redpacket_grab as _rpg
        if _rpg.load_config(u).get("enabled"):
            return True
    except Exception:
        pass
    return False


def _activated_ok(username):
    """【mk475】会员是否仍然有效（调度准入的唯一判据）。

    为什么单独抽一个函数：
      _vip_state() 只回答「VIP 到期没」，但平台还有两种不该被拦的情况：
        · 管理员账号（后台/测试）—— 永远放行
        · 免费模式开启时 —— 全站免费，不该按会员拦
      把这三者收敛到一处，避免各个调用点各写一套、写漏。

    返回 True 表示「可以继续调度（跑引擎 / 报数）」。
    """
    try:
        name = str(username or "")
        if not name:
            return False
        # 管理员不受会员限制
        try:
            u = (USERS or {}).get(name) or {}
            if _is_admin(u if u else {"username": name}):
                return True
        except Exception:
            pass

        # 【mk488】报数 / 抢红包 是永久免费功能 —— 不受 VIP 限制。
        #   必须在 _had_vip 判定之前放行，否则过期用户会被拦掉。
        try:
            if _free_feature_only(name):
                return True
        except Exception:
            pass
        # 【mk475 关键】先判 VIP，再谈免费模式。
        #   站长诉求：「会员过期了还搁那报」—— 意思是买过卡的人
        #   到期就该停，靠这个逼续费。
        #   所以这里**已经有过 vip_expire 且已过期**的用户一律拦，
        #   哪怕 free_mode 开着也不放行（free_mode 不能变成白嫖通道）。
        _u = (USERS or {}).get(name) or {}
        _exp = str(_u.get("vip_expire") or "").strip()
        _had_vip = bool(_exp) and _exp not in ("—", "-", "None")
        ok, _e, _left = _vip_state(name)
        if _had_vip:
            # 有会员记录 → 只认 VIP 状态，过期就停
            return bool(ok)

        # 从未有过会员记录（新注册 / 试用）→ 免费模式下放行
        try:
            if _free_mode_enabled():
                return True
        except Exception:
            pass
        return False
    except Exception:
        # 判定本身出错时**保守放行**，不要因为异常误停用户
        return True


def _vip_state(username):
    """【mk229】返回 (ok, expire_str, days_left)。

    ok=False 表示未激活或已过期，调用方应拦截。
    days_left 为剩余天数（已过期则为负数）。
    """
    u = (USERS or {}).get(username) or {}
    exp = str(u.get("vip_expire") or "").strip()
    if not exp or exp in ("—", "-", "None"):
        return False, "", 0
    # 【mk231】精确到分钟：兼容旧格式 "YYYY-MM-DD"（视为当天 23:59:59）
    try:
        from datetime import datetime as _dt
        d = None
        for _fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
            try:
                d = _dt.strptime(exp, _fmt)
                if _fmt == "%Y-%m-%d":
                    d = d.replace(hour=23, minute=59, second=59)
                break
            except Exception:
                continue
        if d is None:
            return False, exp, 0
        left_sec = (d - _dt.now()).total_seconds()
        # days_left 向上取整：还剩 0.5 天也算 1 天，避免显示「0 天」却仍可用
        left_days = int(left_sec // 86400) + (1 if left_sec % 86400 > 0 else 0)
        return (left_sec > 0), exp, left_days
    except Exception:
        return False, exp, 0


@app.before_request
def _bind_user_ctx():
    """【mk431 安全修复】每个请求进来先**强制重置**用户上下文。

    事故根因：
      · user_ctx 用 threading.local 存「当前用户」
      · api.py 只在**部分**分支（走完鉴权闸的）调用 set_current(username)
      · 全项目**没有 teardown_request**（已 grep 确认）
      · Flask 开发服务器 app.run(threaded=True) 会复用线程

    于是：线程 A 处理完 alice 的请求后，下一个落到同一线程的请求
    如果走了提前 return 的分支（命中 PUBLIC_READ、维护模式、401 等），
    就根本没执行 set_current —— 而 user_ctx.get_current() 的优先级是
    「线程局部 > Flask 请求上下文」，于是**它读到的还是 alice**。
    所有经由 user_ctx.path_of() 的 store（报数/长龙/追号/杀组/TG 会话）
    都会把 bob 的操作写到 alice 的目录里，或把 alice 的数据返回给 bob。

    修法（双保险）：
      ① 本函数在 before_request 最外层先清空（顺序最早，见下）
      ② _global_auth_gate 里照旧 set_current 真实用户
      ③ 再补一个 teardown_request 收尾（见 _unbind_user_ctx）
    """
    try:
        if _uc is not None:
            _uc.clear_current()
    except Exception:
        pass
    return None


@app.teardown_request
def _unbind_user_ctx(exc=None):
    """【mk431】请求结束后清空线程局部的用户上下文。

    与 _bind_user_ctx 配对：进来清一次、出去清一次，
    这样即使中间某条分支忘了 set_current，也不会把上一个用户的
    身份残留给同线程的下一个请求（Flask threaded 模式会复用线程）。
    """
    try:
        if _uc is not None:
            _uc.clear_current()
    except Exception:
        pass
    return None


@app.before_request
def _global_auth_gate():
    p = request.path
    # 【mk247】维护模式：非管理员全站拦截（静态页也拦，只放行后台与探活）
    try:
        import site_store as _SSM
        _scm = _SSM.get()
        if _scm.get("maintenance_mode"):
            _pth = request.path
            _allow = (_pth.startswith("/admin") or _pth in ("/api/ping",)
                      or _pth.startswith("/admin/assets"))
            if not _allow:
                _unm, _ = _current_user()
                _uob = (USERS or {}).get(_unm) or {}
                if not _uob.get("is_admin"):
                    if _pth.startswith("/api/"):
                        return jsonify({"code": 503,
                                        "msg": _scm.get("maintenance_msg") or "系统维护中"}), 503
                    return ("<html><head><meta charset='utf-8'><title>维护中</title></head>"
                            "<body style='background:#0b0e14;color:#e6e8ee;font-family:sans-serif;"
                            "display:flex;align-items:center;justify-content:center;height:100vh;margin:0'>"
                            "<div style='text-align:center;padding:24px'>"
                            "<div style='font-size:44px;margin-bottom:16px'>🔧</div>"
                            "<div style='font-size:17px'>%s</div></div></body></html>"
                            % (_scm.get("maintenance_msg") or "系统维护中，请稍后再试")), 503
    except Exception:
        pass
    # 【mk228】IP 封禁闸必须最先执行。
    #   原实现把 _ip_ban_gate 注册在 1377 行，晚于本函数（793 行），
    #   Flask 按注册顺序执行 → 鉴权先返回 401，封禁闸永远轮不到，
    #   表现为「被封 IP 访问 /api/* 仍返回 401 而不是 403」。
    try:
        import ip_guard as _IG0
        _ip0 = _client_ip()
        _b0, _r0 = _IG0.is_banned(_ip0)
        if _b0:
            return jsonify({"code": 403, "msg": "访问被限制：%s" % _r0}), 403
    except Exception:
        pass
    # 只管 /api/ 前缀；静态文件与非 API 路径直接放行
    if not p.startswith("/api/"):
        return None
    # 【mk230】users.json 变更热重载（后台改 VIP/余额/封禁后主站立即生效）
    _reload_users_if_changed()
    # 【mk431】PUBLIC_READ 只对读请求生效。
    #   原来 `if p in AUTH_WHITELIST or p in PUBLIC_READ: return None` 不看 method，
    #   导致 /api/rkill/refresh、/api/n28/refresh、/api/core/martingale 的 POST
    #   也被匿名放行（实测匿名 POST refresh 会真实拉上游 + 写盘 + 全量重算）。
    #   白名单只留 /api/ping、login、register（它们本来就是 POST，且必须匿名）。
    if p in AUTH_WHITELIST:
        return None
    # 【mk511 鉴权修复】原实现对 PUBLIC_READ 路径的写请求（POST/PUT/DELETE）
    #   在 _current_user() 之前就 return 401，导致**已登录用户**也调不动
    #   /api/rkill/refresh、/api/n28/refresh 等前端真正在用的接口，属于误伤。
    #   正确顺序：先解析 token 判定登录态，未登录才按白名单限制。
    username, tk = _current_user()
    if p in PUBLIC_READ:
        if request.method in ("GET", "HEAD", "OPTIONS"):
            # 读请求：匿名放行；带 token 则顺带软解析出身份
            if username:
                request.username = username
                request.token = tk
                try:
                    if _uc is not None:
                        _uc.set_current(username)
                        _uc.ensure_all(username)
                except Exception:
                    pass
            return None
        if not username:
            return jsonify({"code": 401, "msg": "该操作需要登录"}), 401
    if not username:
        return jsonify({"code": 401, "msg": "未登录或登录已过期"}), 401
    # 挂到 request 上，供下游路由直接使用（兼容原有 require_auth 语义）
    request.username = username
    request.token = tk
    # 【mk229】VIP 到期闸：没有激活时间或已过期 → 除自救接口外全部拒绝。
    #   原实现 require_auth 从不校验 vip_expire（见 569 行注释），
    #   导致「会员到期仍能无限使用」。
    try:
        _uobj0 = (USERS or {}).get(username) or {}
        _is_adm0 = bool(_uobj0.get("is_admin"))
        # 【mk450】免 VIP 放行规则：
        #   · VIP_FREE_PATHS 里的路径：读写都放行（自救、公开数据、纯查询）
        #   · VIP_FREE_READ_PATHS 里的路径：**只有 GET 放行**，
        #     POST/PUT/DELETE 仍然要 VIP。
        #   这一步很关键：/api/play/config、/api/wait、/api/dragon 都是
        #   GET+POST 双方法，POST 是「改配置 / 改下注参数」＝付费能力，
        #   只按路径放行等于把付费功能白送了（差点踩）。
        _need_vip = True
        if p in VIP_FREE_PATHS:
            _need_vip = False
        elif p in VIP_FREE_READ_PATHS and request.method in ("GET", "HEAD", "OPTIONS"):
            _need_vip = False
        if not _is_adm0 and _need_vip:
            # 【mk448】取消免费版：不再有「免费版放行白名单」。
            #   没有有效时长 → 一律 402，前端据此显示锁屏 + 卡密输入框。
            #   原逻辑（FREE_API_PREFIX 放行特殊杀组/追号）已作废。
            #
            # 【mk483 关键修复】这里必须认「疯狂的一天」！
            #   原来只判 _vip_state()，活动开着用户照样被 402 拦，
            #   表现就是「后台开了疯狂的一天，但网站一点效果都没有」。
            #   注：_plan_of() 和 _halt_if_expired() 早就加了 free_day 判断，
            #      唯独这条最关键的 402 校验闸漏了，属于遗漏。
            _free_day_active = False
            try:
                import free_day as _FDG
                _free_day_active = _FDG.is_today_free()
            except Exception:
                _free_day_active = False
            if not _free_day_active:
                _vok, _vexp, _vleft = _vip_state(username)
                if not _vok:
                    if not _vexp:
                        _vmsg = "卡密已到期，请兑换卡密后使用"
                    else:
                        _vmsg = "卡密已到期（到期时间 %s），请兑换新卡密继续使用" % _vexp
                    return jsonify({"code": 402, "msg": _vmsg,
                                    "vip_expire": _vexp, "need_renew": True}), 402
    except Exception:
        pass
    # 【多用户】把当前用户写进线程局部，让各 store / STATE 代理路由到该用户的数据
    if _uc is not None:
        try:
            _uc.set_current(username)
            _uc.ensure_all(username)
        except Exception:
            pass
    # 【mk131】TG 多账号：把请求里的账号槽位写进线程局部
    #   前端所有 TG 相关请求都会带 ?slot=N（0/1/2），
    #   由此让 tg.WORKER 路由到「该用户的第 N 个 TG 账号」。
    try:
        _sl = request.args.get("slot")
        if _sl is None and request.method == "POST":
            _jb = request.get_json(silent=True) or {}
            if isinstance(_jb, dict):
                _sl = _jb.get("slot")
        tg.set_slot(0 if _sl in (None, "") else _sl)
    except Exception:
        try:
            tg.set_slot(0)
        except Exception:
            pass
    return None


def _client_ip():
    """真实客户端 IP。

    站前是 Cloudflare：CF-Connecting-IP 才是真实客户端；
    X-Forwarded-For 最左端也是客户端，但可能被伪造，仅作次要来源。
    取不到真实 IP 时返回代理 IP —— 调用方（ip_guard）会对代理段跳过计数，
    避免把整片 Cloudflare 节点当成一个 IP 封掉而误伤全部用户。
    """
    try:
        cf = (request.headers.get("CF-Connecting-IP") or "").strip()
        if cf:
            return cf[:64]
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()[:64]
        real = (request.headers.get("X-Real-IP") or "").strip()
        if real:
            return real[:64]
        return (request.remote_addr or "")[:64]
    except Exception:
        return ""


def _record_login(username):
    """记录一次登录：时间/IP/UA，保留最近 50 条。

    【mk441】同时写 last_active_at（清理死亡用户的判定依据）。
      last_login 只反映「登录」，而 last_active_at 还会被引擎/设置等操作更新，
      两者分工不同：
        last_login      给前端展示「最近登录」
        last_active_at  给清理功能判断「是否真的 30 天没动过」
    """
    u = USERS.get(username)
    if not u:
        return
    try:
        ua = (request.headers.get("User-Agent") or "")[:120]
    except Exception:
        ua = ""
    logs = u.get("login_logs")
    if not isinstance(logs, list):
        logs = []
    _now = int(time.time())
    logs.append({"ts": _now, "ip": _client_ip(), "ua": ua})
    u["login_logs"] = logs[-50:]
    u["last_login"] = _now
    u["login_count"] = int(u.get("login_count") or 0) + 1
    # 【mk441】活动追踪
    try:
        import activity as _ACT
        _ACT.touch(username, "login", rec=u, force=True)
    except Exception:
        pass


def _user_public(u):
    if not u:
        return None
    _vok, _vexp, _vleft = _vip_state(u["username"])
    _plan = _plan_of(u["username"])
    return {"username": u["username"], "vip_expire": u.get("vip_expire"),
            "vip_ok": _vok, "vip_days_left": _vleft, "need_renew": (not _vok),
            "plan": _plan, "is_free": (_plan == "free"),
            "free_mode_enabled": _free_mode_enabled(),
            "balance": u.get("balance", 0.0), "invite_code": u.get("invite_code"),
            "created_at": u.get("created_at"), "is_admin": _is_admin(u),
            "last_login": u.get("last_login"), "login_count": u.get("login_count") or 0,
            "login_logs": (u.get("login_logs") or [])[-20:][::-1]}

def log(msg, level="info"):
    with _lock:
        STATE["log"].append({
            "ts": datetime.now().strftime("%m-%d %H:%M:%S"),
            "level": level, "msg": msg,
        })
        STATE["log"] = STATE["log"][-500:]
    print("[%s] %s" % (level, msg), flush=True)


# ---------- 开奖轮询线程：新一期自动记录 ----------

_ACTIVE_CACHE = {"ts": 0.0, "users": []}


def _active_users():
    """只返回真正需要调度的用户：引擎运行中，或报数已启用。

    原来每 5 秒遍历全部 136 个账号（其中大量无引擎、无报数），
    在新增算法回测变重后把单核 CPU 长期打满，页面表现为一直卡住。
    每 15 秒刷新一次名单；任何账号开启引擎/报数后最多 15 秒进入调度。
    """
    now = time.time()
    with _lock:
        if now - float(_ACTIVE_CACHE.get("ts") or 0) < 15:
            return list(_ACTIVE_CACHE.get("users") or [])
    users = []
    try:
        for _u in _known_users():
            # 【mk475】会员过期的账号一律不进调度名单。
            #   原来这里只看引擎/报数开关，导致卡密过期后
            #   自动报数照旧播报、引擎照旧下单。
            try:
                if not _activated_ok(_u):
                    continue
            except Exception:
                pass
            hot = False
            try:
                st = _STATES.of(_u) or {}
                if st.get("engine_running"):
                    hot = True
                for _mod in ("chase_store", "bet_store", "pair_store", "wait_store"):
                    try:
                        _m = __import__(_mod)
                        if _m.load().get("enabled"):
                            hot = True
                            break
                    except Exception:
                        pass
            except Exception:
                pass
            if not hot:
                try:
                    if _uc is not None:
                        _uc.set_current(_u)
                    import report_store as _rp
                    if _rp.load().get("enabled"):
                        hot = True
                except Exception:
                    pass
            if hot:
                users.append(_u)
    finally:
        try:
            if _uc is not None:
                _uc.clear_current()
        except Exception:
            pass
    with _lock:
        _ACTIVE_CACHE["ts"] = now
        _ACTIVE_CACHE["users"] = users
    return users

def _running_users():
    """【mk314】只返回「引擎正在运行」的用户，供定时关闭检查。
    不能遍历全部用户（400+ 个），每轮 5 秒一次太浪费。
    """
    out = []
    try:
        names = list(_known_users())
    except Exception:
        return out
    for u in names:
        try:
            raw = _STATES.of(u)
            if raw and raw.get("engine_running") and (raw.get("auto_stop_min") or 0) > 0:
                out.append(u)
        except Exception:
            pass
    return out


def _engine_on_users():
    """【mk448】返回「引擎正在运行」的用户，用于 VIP 到期检查。

    ⚠ 与 _running_users() 的区别（很重要）：
      _running_users() 是「定时关闭」专用过滤器，只返回
      auto_stop_min > 0 的用户。用它做 VIP 到期检查会漏掉
      大多数没设定时关闭的用户 —— 他们到期后引擎会一直跑。

    这里两路合并，避免漏人：
      ① 内存 _STATES 里 engine_running=True 的
      ② 磁盘 data/users/*/engine_state.json 里 engine_running=True 的
         （重启后内存是空的，只能靠磁盘这份兜底）

    每轮最多扫一次磁盘；用户几百个时开销可接受（只在 poll 循环里调）。
    """
    out = set()
    # ① 内存
    try:
        for u in list(_known_users()):
            try:
                raw = _STATES.of(u)
                if raw and raw.get("engine_running"):
                    out.add(u)
            except Exception:
                pass
    except Exception:
        pass
    # ② 磁盘（兜底：重启后内存还没加载）
    try:
        import user_ctx as _ucx
        root = getattr(_ucx, "USERS_DIR", "")
        if root and os.path.isdir(root):
            for name in os.listdir(root):
                p = os.path.join(root, name, "engine_state.json")
                if not os.path.isfile(p):
                    continue
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        d = json.load(f)
                    if isinstance(d, dict) and d.get("engine_running"):
                        out.add(name)
                except Exception:
                    continue
    except Exception:
        pass
    return list(out)


def _known_users():
    """需要跑引擎的用户列表（当前内存里已有的 + users.json 里的）。"""
    users = set()
    try:
        users.update(_STATES.users())
    except Exception:
        pass
    try:
        users.update(USERS.keys())
    except Exception:
        pass
    if not users:
        users.add("admin")
    return sorted(users)


def _boot_all_users():
    """启动时为每个已有账号加载各自的状态文件（缺失则用默认值）。"""
    _BOOT_PHASE[0] = True   # 【mk244】进入启动阶段
    for _u in _known_users():
        try:
            if _uc is not None:
                _uc.set_current(_u)
                _uc.ensure_all(_u)
            _load_state(_u)
        except Exception as e:
            log("加载用户状态失败[%s]: %r" % (_u, e), "warn")
    if _uc is not None:
        try:
            _uc.clear_current()
        except Exception:
            pass
    _BOOT_PHASE[0] = False   # 【mk244】启动阶段结束，运行期不再清空引擎状态
    return _known_users()


def _pending_delete_loop():
    """【mk86】消息自毁兜底重删线程：每 60s 消费一次失败队列。
    多用户场景下按 owner 切换 user_ctx，确保用对的 TGWorker 删对的消息。"""
    while True:
        try:
            items = tg._pending_deletes_drain(max_n=10)
            for owner, target, msg_id in items:
                try:
                    if owner and _uc is not None:
                        _uc.set_current(owner)
                    w = tg.get_worker(owner)
                    if w is None:
                        continue
                    r = w.delete_message(target, msg_id, timeout=25)
                    ok = bool(r.get("ok")) if isinstance(r, dict) else bool(r)
                    if ok:
                        log("[自毁兜底] 已删除 %s #%s" % (target, msg_id), "info")
                    else:
                        # 还删不掉 → 重新入队（下一轮再试，直到超过 1 小时过期）
                        tg._pending_deletes_enqueue(owner, target, msg_id,
                                                    (r or {}).get("msg"))
                        log("[自毁兜底] 重删失败 %s #%s: %s" % (
                            target, msg_id, str((r or {}).get("msg") or "")[:100]), "warn")
                except Exception as e:
                    log("[自毁兜底] 异常 %r" % (e,), "warn")
                finally:
                    try:
                        if _uc is not None:
                            _uc.clear_current()
                    except Exception:
                        pass
        except Exception as e:
            try:
                log("[自毁兜底] loop 异常 %r" % (e,), "warn")
            except Exception:
                pass
        time.sleep(60)


def _sync_external_stop(username):
    """【mk157/mk244】跨进程停止同步。

    管理后台（8898）是独立进程，只能改磁盘。主站内存里的 engine_running
    不会自动跟着变，所以每期 tick 前对一次账。

    【mk244 修复】原实现「磁盘 False + 内存 True ⇒ 强制停止」有致命缺陷：
      用户刚点启动时，磁盘可能还是上一次停止留下的 False（落盘延迟/上下文错位），
      下一轮 tick 就误判成「后台强制停止」，把刚启动的引擎关掉。
      线上日志反复出现「检测到后台强制停止，引擎已同步关闭[112100a]」即此。

    新规则（三重保护）：
      1. 启动后 90 秒内一律不判定外部停止（覆盖落盘延迟 + tick 间隔）
      2. 只认「后台显式写入的停止标记」：
           stop_requested_at > engine_started_at 才视为真停止请求
         没有标记的磁盘 False 一律视为陈旧状态，忽略
      3. 判定成立时同步清掉标记，避免重复触发
    """
    try:
        p = _uc.path_of("engine_state.json", username, create=False) if _uc else None
        if not p or not os.path.exists(p):
            return False
        with open(p, "r", encoding="utf-8") as f:
            disk = json.load(f)
        if not isinstance(disk, dict):
            return False
        if disk.get("engine_running") is not False:
            return False
        raw = _STATES.of(username)
        if not raw.get("engine_running"):
            return False

        # —— 保护 1：启动后 90 秒内不判外部停止 ——
        try:
            _started = float(raw.get("engine_started_at") or 0)
        except Exception:
            _started = 0.0
        if _started and (time.time() - _started) < 90:
            return False

        # —— 保护 2：必须有后台显式停止标记 ——
        try:
            _stop_req = float(disk.get("stop_requested_at") or 0)
        except Exception:
            _stop_req = 0.0
        if _stop_req <= _started:
            # 磁盘 False 但没有「比启动更新的停止请求」→ 陈旧状态，忽略
            return False

        # —— 判定成立：真·后台强制停止 ——
        raw["engine_running"] = False
        try:
            import engine_dispatch as _d
            _d.reset_runtime()
        except Exception:
            pass
        # 清掉标记，避免下一轮重复触发
        try:
            raw["stop_requested_at"] = 0
        except Exception:
            pass
        _save_state_keep(username)
        log("[admin] 后台强制停止已生效[%s]" % username, "warn")
        return True
    except Exception as e:
        log("跨进程停止同步异常[%s]: %r" % (username, e), "warn")
        return False


def _save_state_keep(username):
    """在「指定用户」上下文里落盘（不改动当前线程用户）。"""
    try:
        if _uc is not None:
            old = None
            try:
                old = _uc.get_current()
            except Exception:
                old = None
            _uc.set_current(username)
            try:
                _save_state()
            finally:
                if old:
                    _uc.set_current(old)
                else:
                    _uc.clear_current()
    except Exception:
        pass


def _poll_loop():
    last_q = None
    # 【mk265】fd 泄漏治理：定时回收空闲 TG worker。
    #   背景：_WORKERS 只增不减，每个残留 worker 持有 socket + eventpoll，
    #   进程 fd 上限 1024 时会被顶满 → 网站 500 Too many open files、
    #   引擎读写配置异常导致自动停止。
    _last_reap = 0.0
    _fd_warned = False
    while True:
        try:
            # 每 60 秒回收一次空闲 worker；fd 超过 800 时强制回收
            _now = time.time()
            if _now - _last_reap >= 60:
                _last_reap = _now
                try:
                    import tg_api as _tgm
                    _fd = _tgm.fd_count()
                    _force = _fd >= 800
                    if _force and not _fd_warned:
                        log("fd 占用 %s 偏高，强制回收空闲 TG worker" % _fd, "warn")
                        _fd_warned = True
                    elif _fd < 600:
                        _fd_warned = False
                    _r = _tgm.reap_idle_workers(force=_force)
                    if _r.get("closed"):
                        log("回收空闲 TG worker %d 个（剩余 %d，fd=%s）"
                            % (len(_r["closed"]), _r.get("kept", 0), _fd), "info")
                except Exception as _e:
                    pass
            # 【mk314】引擎定时关闭：只检查正在运行的用户（STATE 是多用户代理，
            # 必须在正确的用户上下文里判断，否则停的是别人的引擎）
            try:
                for _u in _running_users():
                    try:
                        if _uc is not None:
                            _uc.set_current(_u)
                        _check_auto_stop()
                    except Exception:
                        pass
                # 【mk448】VIP 到期检查：必须独立遍历「所有引擎在跑的人」。
                #   ⚠ 不能挂在 _running_users() 上 —— 那个函数是「定时关闭」专用的，
                #   只返回 auto_stop_min>0 的用户。用它会导致：
                #   没设定时关闭的人 VIP 到期后引擎照样跑（实测踩过）。
                try:
                    for _u2 in _engine_on_users():
                        try:
                            if _uc is not None:
                                _uc.set_current(_u2)
                            _check_vip_expired(_u2)
                        except Exception:
                            pass
                except Exception:
                    pass
            except Exception:
                pass
            it = pc28.get_latest(GAME_TYPE, timeout=10)
            if it:
                q = it.get("qishu")
                # 【多用户】开奖是全局共享的，写进每个用户的状态
                for _u in _known_users():
                    try:
                        if _uc is not None:
                            _uc.set_current(_u)
                        STATE["current_issue"] = it
                    except Exception:
                        pass
                if q and q != last_q:
                    # 【mk315】2.8伺机：每期把开奖喂进状态机
                    try:
                        import romance28_store as _R28
                        _d28 = _R28.load()
                        if _d28.get("enabled"):
                            _fres = _R28.feed_draw(_d28, {
                                "issue": str(it.get("qishu") or ""),
                                "num1": it.get("num1"),
                                "num2": it.get("num2"),
                                "num3": it.get("num3"),
                                "sum": it.get("sum"),
                            })
                            if _fres.get("changed"):
                                _R28.save(_d28)
                            if _fres.get("action") in ("start", "stop"):
                                log("2.8伺机：%s" % _fres.get("why"), "info")
                    except Exception:
                        pass
                    if last_q is not None:
                        log("开奖 第%s期 和值%s" % (q, it.get("sum")))
                    last_q = q
                    _append_dataset_row(it)
            # 引擎调度：只跑「有引擎或启用报数」的账号，避免 136 个空账号空转吃满 CPU
            for _u in _active_users():
                try:
                    if _uc is not None:
                        _uc.set_current(_u)
                        _uc.ensure_all(_u)
                    # 【mk134】把线程局部槽位设成该用户的「当前投注账号」，
                    #   这样 STATE["windows"] 取到的是该账号自己的投注群
                    try:
                        _as = int(STATE.get("tg_active_slot") or 0)
                    except Exception:
                        _as = 0
                    try:
                        tg.set_slot(_as)
                    except Exception:
                        pass
                    # 【mk157】后台「强制停止」走的是磁盘，先对账再 tick
                    try:
                        if _sync_external_stop(_u):
                            continue
                    except Exception:
                        pass
                    # 【mk475】再校验一次会员：_active_users() 有 15 秒缓存，
                    #   刚过期的用户可能还留在名单里 —— 这里兜住，
                    #   到点立刻停报数、停下单，不等缓存刷新。
                    try:
                        # 【mk488】报数/抢红包是免费功能，过期用户也要继续跑
                        _free_only = False
                        try:
                            _free_only = _free_feature_only(_u)
                        except Exception:
                            _free_only = False
                        if (not _free_only) and (not _activated_ok(_u)):
                            try:
                                log("会员已过期，停止调度[%s]" % _u, "warn")
                            except Exception:
                                pass
                            # 顺手把引擎标记停掉，避免下轮又被算进来
                            #   _STATES.of() 返回普通 dict，直接改键即可
                            try:
                                _st = _STATES.of(_u)
                                if _st.get("engine_running"):
                                    _st["engine_running"] = False
                                    _st["stop_requested_at"] = time.time()
                            except Exception:
                                pass
                            # 报数总开关也关掉（下次续费后用户需重新开启）
                            try:
                                import report_store as _rp0
                                _d0 = _rp0.load()
                                if _d0.get("enabled"):
                                    _d0["enabled"] = False
                                    _rp0.save(_d0)
                            except Exception:
                                pass
                            continue
                    except Exception:
                        pass
                    # 【mk162】自动报数：每期把算法大厅杀组结果播报到指定群
                    #   独立于引擎开关（不需要启动引擎），单独有总开关
                    try:
                        import report_store as _rp
                        _rp.tick(pc28, getattr(tg, "WORKER", None), log, GAME_TYPE)
                    except Exception as _e:
                        log("自动报数异常[%s] %r" % (_u, _e), "warn")
                    r = dispatch.tick(STATE, pc28, getattr(tg, "WORKER", None), log, GAME_TYPE)
                    if r:
                        log("[dispatch] %s" % r)
                except Exception as e:
                    log("调度异常[%s] %r" % (_u, e), "error")
            if _uc is not None:
                try:
                    _uc.clear_current()
                except Exception:
                    pass
        except Exception as e:
            log("开奖轮询异常 %r" % (e,), "error")
        # 【mk167】轮询间隔自适应：
        #   上游正常时 5 秒一轮（保证开奖后尽快播报）；
        #   上游熔断时退到 10 秒一轮，避免在宕机期间白白空转。
        #   注意 fetch_issue 内部已有 2 秒短缓存 + 20 秒熔断，不会重复打上游。
        try:
            _cooling = bool(pc28.fail_state().get("cooling"))
        except Exception:
            _cooling = False
        time.sleep(10 if _cooling else 5)


# ---------- 算法数据集：自动更新（让算法大厅「真的会动」） ----------
def _n28_engine():
    """惰性导入 419 引擎模块（注入路径）"""
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    import n28_engine as _E
    return _E


def _append_dataset_row(it):
    """把刚开的一期写进算法数据集。
    算法大厅的预测期号 = 数据集最后一期 + 1，而杀号种子取该期号；
    数据不更新 → 期号恒定 → 每期卡片都是同一批数字。这里逐期落盘解决。
    """
    try:
        row = {"issue": it.get("qishu"), "t": it.get("time") or "",
               "a": it.get("num1"), "b": it.get("num2"), "c": it.get("num3"),
               "s": it.get("sum")}
        if _n28_engine().append_row(row):
            log("[data] 算法数据集已更新至 第%s期" % it.get("qishu"))
    except Exception as e:
        log("算法数据集追加失败 %r" % (e,), "error")


_PREWARM_STATE = {"running": False, "done": threading.Event()}


def _bet_store_warm():
    """【mk456】预热 bet_store 的杀值缓存（投注配置页首访不再卡 5~9 秒）。"""
    try:
        import bet_store as _BT
    except Exception:
        return False
    n = 0
    try:
        d = _BT.load()
        for t in (d.get("tasks") or []):
            if not isinstance(t, dict):
                continue
            if not t.get("enabled") or t.get("mode") != "kill":
                continue
            gkey = str(t.get("key") or "")
            gm = getattr(_BT, "GROUP_MAP", {}).get(gkey)
            if not gm:
                continue
            try:
                _BT.kill_of(t.get("algo") or "rate100", gm[4])
                n += 1
            except Exception:
                continue
        if n:
            log("投注配置预热完成（%d 个任务）" % n, "info")
    except Exception:
        pass
    return True


def _rk_prewarm_bg(tag=""):
    """【mk102】后台预热杀号缓存（不阻塞调用方）。

    并发保护：同一时刻只允许一次预热。若已有预热在跑，本次直接跳过，
    避免多个线程同时做全量回测把 CPU 打满（线上曾因此卡死）。
    """
    st = _PREWARM_STATE
    if st["running"]:
        return False
    st["running"] = True
    st["done"].clear()

    def _run():
        try:
            import sys as _s
            if _N28_ROOT not in _s.path:
                _s.path.insert(0, _N28_ROOT)
            import random_kill as _RK
            r = _RK.prewarm()
            log("杀号预热%s: %s" % (tag, r), "info" if r.get("ok") else "warn")
            # 【mk456】顺带把「投注配置页」要用到的杀值也预热掉。
            #   不加这一步的话，重启后第一次打开投注配置要等 5~9 秒
            #   （每个任务各自算一遍 build_groups/best_algo），前端 12s 超时。
            #   预热后用户首访直接命中缓存（实测 0.08s）。
            try:
                import chase_store as _CSw
                _CSw.warm_omission()
            except Exception:
                pass
            try:
                _bet_store_warm()
            except Exception as _e2:
                try:
                    log("投注配置预热失败: %r" % (_e2,), "warn")
                except Exception:
                    pass
        except Exception as _e:
            log("杀号预热失败%s: %r" % (tag, _e), "warn")
        finally:
            st["running"] = False
            st["done"].set()

    threading.Thread(target=_run, daemon=True).start()
    return True


def _wait_prewarm(timeout=20):
    """大厅请求遇到预热进行中时等待它完成，避免重复计算。"""
    st = _PREWARM_STATE
    if not st["running"]:
        return True
    return st["done"].wait(timeout)


def _dataset_loop():
    """低频全量刷新（补漏 / 纠错），每 5 分钟一次

    【mk102】刷新会改数据集 → 杀号缓存签名失效。原实现下每次刷新后
    第一个访问算法大厅的人都要等 2.3s（全量回测）。现在刷新完立刻
    后台重预热，用户侧始终命中缓存。"""
    time.sleep(15)
    while True:
        try:
            r = _n28_engine().refresh_dataset()
            if r.get("fetched"):
                log("[data] 定时刷新 +%s 期 / 共 %s 期"
                    % (r.get("fetched"), r.get("total")))
                _rk_prewarm_bg("（数据刷新后）")
        except Exception as e:
            log("算法数据集定时刷新异常 %r" % (e,), "error")
        time.sleep(300)


# ==========================================================================
# 【mk158】公开静态目录白名单
#   只有这些目录允许通过 HTTP 访问，其余一律 404/403。
#   每个请求都做「归一化 + 前缀校验」，防 ../ 目录穿越。
# ==========================================================================
import mimetypes as _mime
from flask import send_file as _send_file, abort as _abort

# 目录名 → 绝对路径（唯一允许公开的静态根）
_PUBLIC_DIRS = {
    "assets": os.path.join(N28_DIR, "assets"),
    "img": os.path.join(N28_DIR, "assets", "img"),
    "coin": os.path.join(N28_DIR, "assets", "coin"),
    "avatars": os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatars"),
}


def _safe_static(root, rel):
    """把 rel 解析到 root 下；任何穿越/绝对路径/越界都返回 None。"""
    try:
        rel = str(rel or "").replace("\\", "/").lstrip("/")
        if not rel or "\x00" in rel:
            return None
        parts = [p for p in rel.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            return None
        full = os.path.normpath(os.path.join(root, *parts))
        real_root = os.path.realpath(root)
        real_full = os.path.realpath(full)
        if real_full != real_root and not real_full.startswith(real_root + os.sep):
            return None
        if not os.path.isfile(real_full):
            return None
        return real_full
    except Exception:
        return None


# ==========================================================================
# 【mk158】敏感路径硬闸（最外层兜底）
#   即使将来有人误开 static，或新增路由忘了防护，这一层也会先拦下来。
# ==========================================================================
_BLOCK_EXT = (
    ".py", ".pyc", ".pyo", ".pyd", ".json", ".session", ".session-journal",
    ".db", ".sqlite", ".sqlite3", ".log", ".env", ".ini", ".cfg", ".conf",
    ".yml", ".yaml", ".toml", ".sh", ".bak", ".old", ".orig", ".swp", ".key", ".pem",
)

# ==========================================================================
# 【mk169 安全修复】静态资源「后缀白名单」
#
# 事故背景：线上实测发现
#     GET /assets/app.js.bak_20261010_011049   → 200（169KB，备份文件被匿名下载）
#     GET /assets/mock.js.bak_20261010_011049  → 200（32KB）
#   黑名单只写了 `.bak`，而真实文件名是 `.bak_20261010_011049`，
#   `endswith(".bak")` 判 False → 直接放行。这就是「源码被扒」的入口：
#   前端 assets 目录里只要残留任何备份（.bak_时间戳 / .js.bak / 含中文的 .md…），
#   黑名单永远追不上，攻击者拿到备份就等于拿到源码。
#
# 修法：**改黑名单为白名单**——只放行前端真正用到的静态类型，
#   其余一律 404。这样目录里存在什么垃圾都不影响，属于根治。
# ==========================================================================
_STATIC_ALLOW_EXT = (
    ".js", ".mjs", ".css",
    ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico", ".bmp", ".avif",
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    ".mp3", ".mp4", ".webm", ".ogg", ".wav", ".m4a",
    ".html", ".htm",
    ".txt", ".map",   # 需要时放开；当前前端未引用，默认也不允许当静态取
)

# 发行版本快照文件名（app.js.mk157pre / bk_mk164_app.js / style.css.mk108）
# 这类「版本号残留」必须拒绝：它们是历史源码副本，且后缀往往仍在白名单内。
_RE_MKVER = re.compile(r"(?:^|[._-])mk\d{2,4}")


def ext_of(name):
    """取文件名的最后一段扩展名（小写，带点）。无扩展名返回空串。"""
    try:
        b = str(name or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if "." not in b:
            return ""
        return "." + b.rsplit(".", 1)[-1]
    except Exception:
        return ""

def _static_ext_ok(fn):
    """静态资源后缀白名单校验。

    关键点（针对本次事故）：
      · 用「最后一段扩展名」判断，而不是 endswith 某个短后缀
      · 文件名里**任何位置**出现 .bak/.old/.py/.json 等迹象 → 直接拒绝
        （防 app.js.bak_20261010_011049 这类「后缀夹心」绕过）
      · 【补充】同后缀旧备份（bk_mk164_app.js 本身就是 .js）后缀白名单
        拦不住，所以再加一层「可疑文件名标记」检测。
    """
    try:
        base = str(fn or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        if not base or "." not in base:
            return False
        # 夹心检测：文件名中出现任何备份/源码迹象就拒
        for bad in (".bak", ".old", ".orig", ".save", ".swp", ".tmp", ".copy",
                    ".py", ".json", ".session", ".db", ".sqlite", ".log",
                    ".env", ".sh", ".pem", ".key", ".yml", ".yaml", ".conf", ".ini"):
            if bad in base:
                return False
        # 同后缀旧备份/快照标记（bk_xxx_app.js、app-bak.js、xxx.backup.js…）
        for bad in ("bk_", "_bak", "-bak", ".backup", "backup_", "_old", "-old",
                    "_copy", "-copy", "_orig", "_save", "~"):
            if bad in base:
                return False
        # 开发/测试脚本标记（混入前端目录的 t_*.js、smoke-test.js、*.spec.js…）
        # 这些不是线上资产，历史上确实在目录里出现过，一并拦掉。
        for bad in ("-test.", "_test.", ".test.", "test_", "tests_",
                    "-spec.", "_spec.", ".spec.", "spec_",
                    "smoke", "backend-test", "trend-test", "hub-test",
                    "mini-dom", "perm_audit", "perm_front"):
            if bad in base:
                return False
        if base.startswith("t_") and ext_of(base) in (".js", ".mjs"):
            return False
        # 发行版本快照（app.js.mk157pre / bk_mk164_app.js）：mk + 3 位版本号
        if _RE_MKVER.search(base):
            return False
        ext = "." + base.rsplit(".", 1)[-1]
        if ext not in _STATIC_ALLOW_EXT:
            return False
        # 明确不把 .map/.txt 当静态吐（可能有源码映射/说明）
        if ext in (".map", ".txt"):
            return False
        return True
    except Exception:
        return False

_BLOCK_NAMES = (
    "api.py", "admin_site.py", "admin_api.py", "tg_api.py", "user_ctx.py",
    "users.json", "admins.json", "sessions.json", "cards.json", "sites.json",
    "engine_state.json", "requirements.txt", "run.sh", "start.sh",
)
_BLOCK_PREFIX = (
    "/data", "/web", "/.git", "/.venv", "/venv", "/__pycache__",
)


@app.before_request
def _ip_ban_gate():
    """【mk219】IP 封禁闸：先于一切业务逻辑，被禁 IP 直接 403。"""
    try:
        import ip_guard as IG
        ip = _client_ip()
        banned, reason = IG.is_banned(ip)
        if banned:
            return jsonify({"code": 403, "msg": "访问被限制：%s" % reason}), 403
    except Exception:
        pass
    return None


@app.after_request
def _ip_ban_count(resp):
    """统计每个 IP 的请求量/异常量，超阈值自动封禁。"""
    try:
        import ip_guard as IG
        ip = _client_ip()
        if not IG._whitelisted(ip):
            banned, _reason = IG.hit(ip, request.path or "", resp.status_code)
            if banned:
                resp.status_code = 403
                resp.set_data(json.dumps({"code": 403, "msg": "访问过于频繁，IP 已临时封禁"},
                                         ensure_ascii=False))
                resp.headers["Content-Type"] = "application/json; charset=utf-8"
    except Exception:
        pass
    return resp


@app.before_request
def _mk158_security_gate():
    """敏感请求一律拒绝（在业务路由之前执行）。"""
    p = (request.path or "/")
    low = p.lower()
    # 允许的业务前缀（这些走正常 API 逻辑，不在这里拦）
    if low.startswith("/api/"):
        return None
    # 路径穿越迹象直接拒
    if ".." in low or "%2e%2e" in low or "\x00" in low:
        return jsonify({"code": 403, "msg": "forbidden"}), 403
    # 敏感目录前缀
    for pre in _BLOCK_PREFIX:
        if low == pre or low.startswith(pre + "/"):
            return jsonify({"code": 403, "msg": "forbidden"}), 403
    # 敏感文件名
    base = low.rsplit("/", 1)[-1]
    if base in _BLOCK_NAMES:
        return jsonify({"code": 403, "msg": "forbidden"}), 403
    # 敏感扩展名（.html 除外，那是正常页面）
    for ext in _BLOCK_EXT:
        if base.endswith(ext):
            return jsonify({"code": 403, "msg": "forbidden"}), 403
    # 【mk169】兜底：黑名单 endswith 追不上 `.bak_时间戳` 这类变形，
    #   这里再做一次「标记包含」检测（与静态白名单同源思路），
    #   保证即使将来新增了文件路由，也不会重演本次事故。
    for mark in (".bak", ".old", ".orig", ".save", ".swp", ".tmp", ".copy",
                 ".py", ".json", ".session", ".db", ".sqlite", ".log",
                 ".env", ".sh", ".pem", ".key", ".yml", ".yaml", ".conf", ".ini"):
        if mark in base:
            return jsonify({"code": 403, "msg": "forbidden"}), 403
    if _RE_MKVER.search(base):
        return jsonify({"code": 403, "msg": "forbidden"}), 403
    return None


@app.route("/static/<path:sub>/<path:fn>")
def _mk158_public_static(sub, fn):
    """白名单静态服务：只有 _PUBLIC_DIRS 里的目录可访问。

    【mk169 安全修复】追加后缀白名单：即使目录里混入 .bak_时间戳/.py/.json，
    也不可能被匿名下载（黑名单追不上新后缀，白名单才根治）。
    """
    root = _PUBLIC_DIRS.get(sub)
    if not root:
        _abort(404)
    if not _static_ext_ok(fn):
        _abort(404)
    full = _safe_static(root, fn)
    if not full:
        _abort(404)
    mt = _mime.guess_type(full)[0] or "application/octet-stream"
    resp = _send_file(full, mimetype=mt, conditional=True)
    resp.headers["Cache-Control"] = "public, max-age=86400"
    return resp


# ---------- 前端适配层：统一开奖字段 ----------
def _issue_view(it):
    """把 pc28_source 的原始结构转成前端期望的统一结构"""
    if not it:
        return None
    nums = [str(it.get("num1", "")), str(it.get("num2", "")), str(it.get("num3", ""))]
    try:
        sumv = int(it.get("sum", 0))
    except Exception:
        sumv = 0
    return {
        "qishu": it.get("qishu"),
        "issue": it.get("qishu"),
        "nums": nums,
        "num1": nums[0], "num2": nums[1], "num3": nums[2],
        "sum": sumv,
        "color": it.get("color", 0),
        "time": it.get("time"),
        "time_ts": it.get("time_ts") or it.get("ts") or 0,
        "odd_even": "单" if sumv % 2 else "双",
        "big_small": "大" if sumv >= 14 else "小",
        "dragon_tiger": "龙" if nums[0] > nums[2] else ("虎" if nums[0] < nums[2] else "和"),
    }


def _next_view(ni, left):
    """统一下期结构 -> 前端 renderCountdown 用 next.ts"""
    ts = 0
    if ni:
        # ni 可能是 期号字符串，也可能带时间；用左剩余秒数反推绝对时间
        ts = int(time.time()) + int(left or 0)
    return {"ts": ts, "issue": str(ni) if ni else "", "left": int(left or 0)}


# ---------- 静态页 ----------
def _no_cache(resp):
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp
@app.route("/")
def index():
    """浏览器打开后端地址即进入 419FT 前端（主界面）。"""
    return _no_cache(send_from_directory(N28_DIR, "index.html"))


@app.route("/assets/<path:fn>")
def n28_assets(fn):
    # 【mk169 安全修复】后缀白名单：拦住 assets/ 里残留的
    #   app.js.bak_时间戳、bk_*.js/.py、*.json、*.md 等一切非静态资源。
    if not _static_ext_ok(fn):
        _abort(404)
    if os.path.isdir(N28_DIR):
        return _no_cache(send_from_directory(os.path.join(N28_DIR, "assets"), fn))
    return "", 404

@app.route("/<page>.html")
def n28_pages(page):
    # index 也映射到 419 首页（登录后 jump 到 index.html）
    if page in ("index", "login", "register", "password"):
        if os.path.isdir(N28_DIR):
            return _no_cache(send_from_directory(N28_DIR, page + ".html"))
        return "", 404
    return "", 404


# ---------- TG 头像静态服务（【mk97】） ----------
# tg_api._fetch_avatar 把头像下载到 web/avatars/ 并返回 /avatars/xxx.jpg，
# 但之前 api.py 从未注册该路由 —— 头像下载了却访问不到（404）。
# 这里补上，并对不存在/无头像的情况返回 1x1 透明 GIF，避免前端出现破图。
_AV_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "avatars")
# 标准 1x1 透明 GIF（base64: R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7）
_BLANK_GIF = base64.b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")


@app.route("/avatars/<path:fn>")
def tg_avatars(fn):
    """服务 TG 头像文件；找不到时返回 1x1 透明图而不是 404（防破图）。"""
    try:
        safe = os.path.normpath(fn).replace("\\", "/")
        if safe.startswith("../") or safe.startswith("/") or ".." in safe.split("/"):
            return "", 403
        # 【mk169 安全修复】后缀白名单（头像只允许图片）
        if not _static_ext_ok(safe):
            return "", 403
        full = os.path.join(_AV_DIR, safe)
        if os.path.isfile(full) and os.path.getsize(full) > 0:
            resp = send_from_directory(_AV_DIR, safe)
            # 头像可按 TTL 缓存，不必每次 no-store
            resp.headers["Cache-Control"] = "public, max-age=86400"
            return resp
    except Exception:
        pass
    from flask import Response
    return Response(_BLANK_GIF, mimetype="image/gif",
                    headers={"Cache-Control": "public, max-age=300"})


# ---------- 开奖接口 ----------
# 实时开奖短缓存（2s）：吸收源抖动，避免前端在相邻期之间来回跳
_LIVE_DRAW = {"it": None, "ts": 0}

@app.route("/api/lottery/status")
def lottery_status():
    # 实时拉取 + 短缓存：既避免显示陈旧一期，也避免源抖动时在「新期/旧期」之间来回跳。
    now = time.time()
    it = _LIVE_DRAW.get("it")
    if it and (now - _LIVE_DRAW.get("ts", 0)) < 2.0:
        live = it
    else:
        live = None
        try:
            live = pc28.get_latest(GAME_TYPE)
        except Exception:
            live = None
        if live:
            _LIVE_DRAW["it"] = live
            _LIVE_DRAW["ts"] = now
    if live:
        # 期号单调：只有更新的期号才覆盖，防止源抖动把期号倒退
        try:
            cur_q = str((STATE.get("current_issue") or {}).get("qishu") or "")
            new_q = str(live.get("qishu") or "")
            if (not cur_q) or (new_q and int(new_q) >= int(cur_q)):
                STATE["current_issue"] = live
        except Exception:
            STATE["current_issue"] = live
        it = live
    else:
        it = STATE.get("current_issue")
    # 用已抓到的 it 本地推算下一期，避免二次抓源（原来 n+1 次网络请求，慢且可能与 latest 不一致）
    ni, left = None, None
    try:
        if it:
            ni = str(int(it.get("qishu")) + 1)
            left = int(it.get("next")) - int(time.time())
            if left < 0:
                left = 0
    except Exception:
        ni, left = None, None
    if ni is None:
        ni, left = pc28.get_next_issue_info(GAME_TYPE)
    latest = _issue_view(it)
    return jsonify({
        "code": 0,
        # 新结构（前端 pollStatus 使用）
        "latest": latest,
        "next": _next_view(ni, left),
        "running": STATE["engine_running"],
        # 旧字段保留，兼容已有调用
        "data": it, "next_issue": ni, "countdown": left,
    })


def _local_history(limit=200):
    """mk88: 从 pc28_ai 本地缓存读取并归一化为统一字段。
    返回最新在前的列表 [{qishu,num1,num2,num3,sum,color,time,next}]。
    """
    try:
        import pc28_ai as PA
        rows = PA.get_history(limit) or []
    except Exception:
        return []
    out = []
    for r in rows:
        try:
            a = str(r.get("yi", ""))
            b = str(r.get("er", ""))
            c = str(r.get("san", ""))
            s = int(a) + int(b) + int(c)
            out.append({
                "qishu": str(r.get("id") or r.get("qishu") or ""),
                "num1": a, "num2": b, "num3": c,
                "sum": s, "color": 0,
                "time": str(r.get("shijian") or ""),
                "next": 0,
            })
        except Exception:
            continue
    return out


@app.route("/api/lottery/history")
def lottery_history():
    limit = int(request.args.get("limit", 100))
    data = []
    try:
        data = pc28.get_history(GAME_TYPE, limit) or []
    except Exception:
        data = []
    if not data:
        data = _local_history(limit)
    return jsonify({"code": 0, "data": data})


# ---------- 核心策略目录（主打：马丁策略） ----------
@app.route("/api/core/martingale", methods=["GET", "POST"])
def core_martingale():
    """倍投计划计算器：连输后下一注要下多少（含多下 10% 的加码）"""
    try:
        import martingale_calc as MC
    except Exception as e:
        return jsonify({"code": 1, "msg": "计算模块加载失败: %s" % e})
    body = request.get_json(silent=True) or {}
    args = request.args

    def _num(key, default, cast=int):
        v = body.get(key, args.get(key, default))
        try:
            return cast(v)
        except Exception:
            return default

    cover = max(1, _num("cover", 7))
    base_bet = max(1, _num("baseBet", 2000))
    levels = min(20, max(1, _num("levels", 8)))
    try:
        bonus = float(body.get("bonus", args.get("bonus", 1.1)))
    except Exception:
        bonus = 1.1
    try:
        odds = float(body.get("odds", args.get("odds", 9.98)))
    except Exception:
        odds = 9.98
    res = MC.plan(cover=cover, base_bet=base_bet, levels=levels, odds=odds, bonus=bonus)
    return jsonify({"code": 0 if res.get("ok") else 1, "data": res,
                    "msg": res.get("error") or "ok"})



# ==========================================================================
# 【mk454】伺机而动·全算法整合 策略接口
#
#   GET  /api/hunter            → 配置 + 52 条线状态 + 统计
#   POST /api/hunter            → {enabled?, groupAmount?, abcAmount?}
#   POST /api/hunter/reset      → 清空所有线状态
# ==========================================================================
@app.route("/api/hunter", methods=["GET", "POST", "OPTIONS"])
def api_hunter():
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        import hunter_store as HS
    except Exception as e:
        return jsonify({"code": 1, "msg": "模块加载失败: %r" % (e,)})

    if request.method == "GET":
        try:
            return jsonify({"code": 0, "data": HS.view()})
        except Exception as e:
            return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})

    # 【mk455】POST 是写操作（开关/改金额），必须 VIP 有效；管理员豁免。
    try:
        _un, _ = _current_user()
        _uo = (USERS or {}).get(_un) or {}
        if not _uo.get("is_admin"):
            _vok, _vexp, _ = _vip_state(_un)
            if not _vok:
                return jsonify({"code": 402,
                                "msg": "卡密已到期，请兑换卡密后使用",
                                "need_renew": True}), 402
    except Exception:
        pass

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    try:
        d = HS.set_config(
            enabled=body.get("enabled") if "enabled" in body else None,
            groupAmount=body.get("groupAmount") if "groupAmount" in body else None,
            abcAmount=body.get("abcAmount") if "abcAmount" in body else None,
            triggerLose=body.get("triggerLose") if "triggerLose" in body else None,
        )
        log("伺机而动(全算法)：enabled=%s 杀组=%s abc=%s 连输触发=%s" % (
            d.get("enabled"), d.get("groupAmount"), d.get("abcAmount"),
            d.get("triggerLose")), "info")
        return jsonify({"code": 0, "msg": "已保存", "data": HS.view()})
    except Exception as e:
        return jsonify({"code": 1, "msg": "保存失败: %r" % (e,)})


@app.route("/api/hunter/reset", methods=["POST", "OPTIONS"])
def api_hunter_reset():
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        import hunter_store as HS
        HS.reset_lines()
        return jsonify({"code": 0, "msg": "已清空", "data": HS.view()})
    except Exception as e:
        return jsonify({"code": 1, "msg": "清空失败: %r" % (e,)})

@app.route("/api/pay/kkpay", methods=["POST", "OPTIONS"])
def api_pay_kkpay_callback():
    """【mk470】kkpay 充值到账回调（自动发卡）。

    安全模型：
      · 这条路由在 AUTH_WHITELIST 里（kkpay 不可能带我们的登录 token）
      · 真正的防护是 HMAC-SHA256 验签（pay_flow.handle_callback）
      · 幂等：同一 txid / userOrder 只发一次卡
      · 金额校验：实付 < 应付 → 拒绝发卡

    响应约定（文档 9.1）：处理成功必须返回**纯文本** SUCCESS，
    否则 kkpay 会按递增间隔重试。
    """
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        raw = request.get_data() or b""
        sig = request.headers.get("kkpay-sign") or ""
        import pay_flow as PF
        ok, resp, detail = PF.handle_callback(raw, sig)
        try:
            if ok:
                log("[pay] kkpay 回调成功 %s" % json.dumps(
                    detail, ensure_ascii=False)[:200], "success")
            else:
                log("[pay] kkpay 回调失败 %s" % json.dumps(
                    detail, ensure_ascii=False)[:200], "warn")
        except Exception:
            pass
        return (resp or "SUCCESS"), 200, {"Content-Type": "text/plain; charset=utf-8"}
    except Exception as e:
        try:
            log("[pay] kkpay 回调异常: %r" % (e,), "error")
        except Exception:
            pass
        return ("FAIL", 200, {"Content-Type": "text/plain; charset=utf-8"})


@app.route("/api/pay/okpay", methods=["POST", "OPTIONS"])
def api_pay_okpay_callback():
    """【mk471】OKPay 充值到账回调（自动发卡）

    与 kkpay 不同：body 是 **JSON**（不是 base64），
    验签用 token 对整个 body 重算 HMAC-SHA256(大写十六进制)。
    处理成功返回 HTTP 200（平台非 200 会重试约 5 次）。
    """
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        body = request.get_json(silent=True) or {}
        if not isinstance(body, dict) or not body:
            return jsonify({"status": "error", "msg": "body 为空"}), 400
        import pay_flow_okpay as POK
        code, detail = POK.handle_callback(body)
        try:
            if code == 200:
                log("[pay] okpay 回调成功 %s" % json.dumps(
                    detail, ensure_ascii=False)[:200], "success")
            else:
                log("[pay] okpay 回调失败 %s" % json.dumps(
                    detail, ensure_ascii=False)[:200], "warn")
        except Exception:
            pass
        return jsonify({"status": "success" if code == 200 else "error",
                        "detail": detail}), code
    except Exception as e:
        try:
            log("[pay] okpay 回调异常: %r" % (e,), "error")
        except Exception:
            pass
        return jsonify({"status": "error", "msg": str(e)[:200]}), 500


@app.route("/api/pay/status")
def api_pay_status():
    """【mk470】支付配置与订单概况（只读，给内部排查用）"""
    try:
        import pay_flow as PF
        import pay_order
        import kkpay_pay as KK
        return jsonify({"code": 0, "data": {
            "configured": KK.is_configured(),
            "amount": PF.PLAN_AMOUNT,
            "coin": PF.PLAN_COIN,
            "days": PF.PLAN_DAYS,
            "name": PF.PLAN_NAME,
            "callback": PF.CALLBACK_URL,
            "orders": pay_order.stats(),
        }})
    except Exception as e:
        return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})


@app.route("/api/core/strategies")
def core_strategies():
    # 【mk457】这条路由在 PUBLIC_READ 里，全局闸会提前 return，
    #   request.username 不会被设置 → user_ctx 回落 admin →
    #   策略大厅文案永远是 admin 的连输次数（实测就是这个问题）。
    #   这里做一次**软解析**：带了有效 token 就按该用户出文案，
    #   匿名请求才回落 admin。只影响本路由，不动全局闸。
    try:
        _u, _tk = _current_user()
        if _u:
            request.username = _u
            request.token = _tk
    except Exception:
        pass
    try:
        import strategy_catalog as SC
        return jsonify({"code": 0, "data": SC.catalog()})
    except Exception as e:
        return jsonify({"code": 1, "msg": "策略目录加载失败: %s" % e})


# ---------- 投注 / 记录 ----------
@app.route("/api/betting/stats")
def betting_stats():
    recs = STATE["records"]
    total = len(recs)
    win = sum(1 for r in recs if r.get("status") == "win")
    lose = sum(1 for r in recs if r.get("status") == "lose")
    profit = sum(float(r.get("profit", 0)) for r in recs)
    # 【mk86】今日口径：按本地零点筛 ts
    try:
        _lt = _t.localtime()
        _midnight = _t.mktime((_lt.tm_year, _lt.tm_mon, _lt.tm_mday, 0, 0, 0, 0, 0, -1))
    except Exception:
        _midnight = 0
    today_recs = [r for r in recs if float(r.get("ts", 0) or 0) >= _midnight]
    t_total = len(today_recs)
    t_win = sum(1 for r in today_recs if r.get("status") == "win")
    t_profit = sum(float(r.get("profit", 0) or 0) for r in today_recs)
    return jsonify({"code": 0, "data": {
        "total": total, "win": win, "lose": lose,
        "win_rate": round(win / total * 100, 1) if total else 0,
        "profit": round(profit, 2),
        "today_total": t_total,
        "today_win": t_win,
        "today_win_rate": round(t_win / t_total * 100, 1) if t_total else 0,
        "today_profit": round(t_profit, 2),
        "balance": STATE["user"]["balance"],
    }})


@app.route("/api/stats")
def stats_api():
    """总览统计（当前用户）。

    口径：
      - balance      最近一次真实查到并落盘的余额（不随引擎重置）
      - todayProfit  今日盈亏（records 里今天的 profit 合计）
      - winRate      命中率 = win / (win+lose)
      - todayRuns    今日投注笔数
      - totalTasks   已启用模块数
      - activeTasks  运行中模块数
    数据源：当前用户的 engine_state.json（records），不含其它用户。
    """
    recs = STATE.get("records") or []
    import time as _t
    # 【mk360】「今日」必须按北京时间（UTC+8）切日。
    #   容器时区是 UTC，原来直接 localtime() 取零点 = 北京 08:00，
    #   结果北京时间 0:00~8:00 这段的注单被算进「昨天」，
    #   用户看到的「今日盈亏」每天早上 8 点才归零 —— 这也是盈亏对不上的原因之一。
    try:
        _off = 8 * 3600
        _bnow = _t.time() + _off                  # 北京「墙上时间」对应的 epoch
        _bt = _t.gmtime(_bnow)                    # 用 gmtime 读出来才是北京日期
        _bmid_wall = _t.mktime((_bt.tm_year, _bt.tm_mon, _bt.tm_mday, 0, 0, 0, 0, 0, -1))
        _midnight = _bmid_wall - _off             # 换回真实 epoch
    except Exception:
        _midnight = 0

    def _pf(r):
        try:
            return float(r.get("profit") or 0)
        except Exception:
            return 0.0

    settle = [r for r in recs if r.get("status") in ("win", "lose")]
    win = sum(1 for r in settle if r.get("status") == "win")
    lose = sum(1 for r in settle if r.get("status") == "lose")
    today_recs = [r for r in recs if float(r.get("ts", 0) or 0) >= _midnight]
    today_settle = [r for r in today_recs if r.get("status") in ("win", "lose")]
    today_profit = sum(_pf(r) for r in today_settle)
    today_win = sum(1 for r in today_settle if r.get("status") == "win")

    # 余额：以「最近一次真实查询」为准
    _st = STATE.get("settings") or {}
    bal = STATE.get("balance")
    if bal is None:
        bal = _st.get("lastBalance")
    if bal is None:
        bal = (STATE.get("user") or {}).get("balance") or 0.0
    try:
        bal = float(bal or 0)
    except Exception:
        bal = 0.0
    # 【mk114 优化·C 方案】余额 = 自算（基础余额 + 本轮盈亏）+ 每 N 期自动校准
    #   自算：baseBalance 是「最近一次真实查询」的值，_all_profit 是其后累计盈亏。
    #   校准：引擎每结算 N 期（默认 20）触发一次真实查询，用真实值重置 baseBalance、
    #         并把「基准时点」推进到当前，使自算漂移归零。
    #   漂移监控：drift = 自算值 - 最近真实值，落在 stats 里供前端显示。
    _all_profit = sum(_pf(r) for r in settle)
    _base = STATE.get("baseBalance")
    if _base is None:
        _base = _st.get("baseBalance")
    # 【mk114 优化·C 方案·关键】校准点之后的盈亏才计入自算。
    #   校准那一刻 baseBalance 已 = 真实余额（含此前全部盈亏），
    #   若仍累加全部记录利润会重复计算 → 必须从 lastCalibBets 处截断。
    _calib_from = 0
    try:
        _calib_from = int(_st.get("lastCalibBets") or 0)
        if _calib_from < 0:
            _calib_from = 0
    except Exception:
        _calib_from = 0
    if _calib_from:
        _all_profit = sum(_pf(r) for r in settle[_calib_from:])
    try:
        _base = float(_base) if _base is not None else None
    except Exception:
        _base = None
    _last_real = STATE.get("balance")
    if _last_real is None:
        _last_real = _st.get("lastBalance")
    try:
        _last_real = float(_last_real) if _last_real is not None else None
    except Exception:
        _last_real = None
    if _base is not None:
        bal = round(_base + _all_profit, 2)
    # 漂移 = 自算 - 最近一次实查（>0 说明自算偏高）
    _drift = None
    if _base is not None and _last_real is not None:
        try:
            _drift = round(float(bal) - float(_last_real), 2)
        except Exception:
            _drift = None
    # 需要校准时：距离上次校准已结算的期数 >= 阈值
    _need_calib = False
    _calib_every = 20
    try:
        _calib_every = int(_st.get("calibEvery") or 20)
        if _calib_every < 1:
            _calib_every = 20
        _last_calib_n = int(_st.get("lastCalibBets") or 0)
        _now_bets = int(len(settle))
        STATE["_calibProgress"] = _now_bets - _last_calib_n
        if _base is not None and (_now_bets - _last_calib_n) >= _calib_every:
            _need_calib = True
    except Exception:
        _need_calib = False

    # 模块统计
    try:
        mods = _enabled_modules_on()
    except Exception:
        mods = []
    total_tasks = 0
    active_tasks = 0
    try:
        for _m in ("chase_store", "bet_store", "pair_store"):
            _mod = __import__(_m)
            _d = _mod.load()
            if _d.get("state", {}).get("lastBet"):
                total_tasks += 1
                if _d.get("enabled"):
                    active_tasks += 1
    except Exception:
        pass
    try:
        import custom_play as _cpx
        for _p in (_cpx.load().get("plays") or []):
            total_tasks += 1
            if _p.get("enabled"):
                active_tasks += 1
    except Exception:
        pass
    if total_tasks == 0:
        total_tasks = len(mods)
    if active_tasks == 0:
        active_tasks = len(mods)

    return jsonify({"code": 0, "data": {
        # 【mk156】余额查询状态（供总览显示 查询中/成功/失败原因）
        "balanceQuery": STATE.get("balanceQuery") or None,
        "balance": round(bal, 2),
        "baseBalance": (round(_base, 2) if _base is not None else None),
        # 【mk114 优化·C 方案】余额校准信息
        "lastRealBalance": (round(_last_real, 2) if _last_real is not None else None),
        "balanceDrift": _drift,
        "needCalibration": bool(_need_calib),
        "calibEvery": _calib_every,
        "calibProgress": int(STATE.get("_calibProgress") or 0),
        "todayProfit": round(today_profit, 2),
        "todayRuns": len(today_recs),
        "todayWin": today_win,
        "winRate": round(win / (win + lose) * 100, 1) if (win + lose) else 0,
        "total": len(settle),
        "win": win,
        "lose": lose,
        "profit": round(sum(_pf(r) for r in settle), 2),
        "totalTasks": total_tasks,
        "activeTasks": active_tasks,
        "engineRunning": bool(STATE.get("engine_running")),
        # 【mk78】止盈止损等自动停止后，前端引擎页要能显示原因
        "stoppedReason": (STATE.get("runtime") or {}).get("stopped_reason"),
        "profitThisRun": round(_all_profit, 2),
    }})


RECORDS_MAX = 500          # 【mk155】下注记录最多保留条数（超出丢最旧的）


def _trim_records(recs):
    """【mk155】记录超过上限时丢最旧的，防止 engine_state.json 无限膨胀。"""
    try:
        if isinstance(recs, list) and len(recs) > RECORDS_MAX:
            del recs[:len(recs) - RECORDS_MAX]
    except Exception:
        pass
    return recs


def _reset_records(reason=""):
    """重置当前用户的投注记录与统计（引擎启停时调用）。

    规则（用户确认）：
      - 清空 records（投注记录 / 最近下注 / 盈亏 / 命中率）
      - 保留 balance（当前余额）与设置类字段
    """
    try:
        STATE["records"] = []
    except Exception:
        pass
    # 【mk114 优化·C 方案】记录清空 → 校准索引清零（否则 lastCalibBets 越界，
    #   会按旧下标截断盈亏导致余额算错）。
    try:
        _st_r = STATE.get("settings")
        if isinstance(_st_r, dict):
            _st_r["lastCalibBets"] = 0
            _st_r["lastCalibAt"] = int(time.time())
            _st_r["lastCalibBalance"] = STATE.get("baseBalance")
    except Exception:
        pass
    try:
        import engine_dispatch as _d
        _d.reset_runtime()
    except Exception:
        pass
    try:
        for _m in ("chase_store", "bet_store", "pair_store", "wait_store"):
            _mod = __import__(_m)
            _d = _mod.load()
            _d["state"]["totalBet"] = 0.0
            _d["state"]["profit"] = 0.0
            _d["state"]["histProfit"] = 0.0
            _d["state"]["hits"] = 0
            _d["state"]["bets"] = 0
            _mod.save(_d)
    except Exception:
        pass
    _save_state()
    if reason:
        log("投注记录已重置（%s）：余额保留，统计清零" % reason, "warn")


@app.route("/api/records")
def records():
    limit = int(request.args.get("limit", 50))
    return jsonify({"code": 0, "data": STATE["records"][-limit:][::-1]})


@app.route("/api/records/clear", methods=["POST"])
def records_clear():
    """【mk337】用户显式清空下注记录（这是唯一的清空入口）"""
    STATE["records"] = []
    _save_state()
    log("投注记录已清空（用户手动）", "warn")
    return jsonify({"code": 0, "msg": "已清空"})


def _enabled_modules_on():
    """收集当前所有「已启用」的下注项（引擎启动/日志共用）。

    覆盖：老协议 5 玩法 + 自带策略(马丁) + 自定义玩法 + 追号 + 杀组算法 + 特殊杀组。
    修复：原实现只数 strategies 里的 5 个玩法开关，导致只开追号/杀组算法/特殊杀组
          时点「启动引擎」被误判成「没有策略」而拒绝启动。
    """
    on = [k for k, v in (STATE.get("strategies") or {}).items() if v]
    _cs = STATE.get("core_strategy") or {}
    if isinstance(_cs, dict) and _cs.get("enabled"):
        on.append("core:%s" % (_cs.get("id") or "martingale_7code"))
    try:
        import custom_play as _cp
        if _cp.master_enabled() and (_cp.load().get("plays") or []):
            on.append("custom:%d条策略" % len(_cp.load().get("plays") or []))
    except Exception:
        pass
    for _mod, _label in (("chase_store", "自动追号"),
                          ("bet_store", "杀组算法"),
                          ("pair_store", "特殊杀组"),
                          ("wait_store", "伺机而动")):
        try:
            _m = __import__(_mod)
            if _m.load().get("enabled"):
                on.append(_label)
        except Exception:
            pass
    return on


@app.route("/api/betting/start", methods=["POST"])
def betting_start():
    body = request.get_json(silent=True) or {}

    # 【mk438】维护模式期间禁止启动引擎。
    #   后端在打开维护模式时已经把所有用户的 engine_running 置 False，
    #   但用户如果绕过页面直接 POST /api/betting/start，还能重新点起来。
    #   这里加一道闸：维护期间只允许管理员启动。
    try:
        import site_store as _SSM2
        if _SSM2.get().get("maintenance_mode"):
            _un2, _ = _current_user()
            _uo2 = (USERS or {}).get(_un2) or {}
            if not _uo2.get("is_admin"):
                return jsonify({
                    "code": 503,
                    "msg": "系统维护中，暂不可启动",
                    "maintenance": True,
                }), 503
    except Exception:
        pass
    # 【mk448】VIP 到期不允许启动引擎（前端也拦，这里是后端兜底：
    #   防止用户直接 POST /api/betting/start 绕过界面）
    try:
        _unv, _ = _current_user()
        _uov = (USERS or {}).get(_unv) or {}
        if not _uov.get("is_admin"):
            _vok, _vexp, _ = _vip_state(_unv)
            if not _vok:
                _m = ("卡密已到期（到期时间 %s），请兑换新卡密继续使用" % _vexp
                      if _vexp else "卡密已到期，请兑换卡密后使用")
                return jsonify({"code": 402, "msg": _m,
                                "vip_expire": _vexp, "need_renew": True}), 402
    except Exception:
        pass

    # 【mk247】允许用户启动引擎开关
    try:
        import site_store as SS
        if not SS.get().get("engine_enabled", True):
            return jsonify({"code": 1, "msg": "管理员已关闭引擎启动"}), 403
    except Exception:
        pass
    # 【mk65 安全闸】启动必须显式带 confirm=1，防止误触/前端自动调用导致静默下单
    if not body.get("confirm"):
        return jsonify({"code": 1, "msg": "启动未确认：需显式确认后才可启动引擎"})
    # 【修复】不再强制「必须先开一个策略」：
    #   引擎空转无害（无可下注项时 tick 直接返回 pre-no-prediction 不发注），
    #   用户可以「先启动引擎，再慢慢配置」。
    #   同时把追号 / 杀组算法 / 特殊杀组三张卡一并计入启用项。
    on = _enabled_modules_on()
    # 【mk65 安全闸】启动前再读一次磁盘上的 strategies，
    # 若与内存不一致（被外部改动过）则以磁盘为准，避免用陈旧/残留配置下单
    try:
        _reload = _load_state_snapshot_strategies()
        _mem = {k: bool(v) for k, v in STATE["strategies"].items()}
        if _reload != _mem:
            STATE["strategies"] = _reload
            on = _enabled_modules_on()
    except Exception:
        pass
    STATE["engine_running"] = True
    STATE["engine_started_at"] = time.time()
    # 【mk441】活动追踪：启动引擎 = 明确的操作
    try:
        import activity as _ACT
        _ACT.touch(request.username, "engine", force=True)
        # 引擎操作是低频动作，顺手落盘，避免只改内存导致重启后丢失
        _save_users()
    except Exception:
        pass
    dispatch.reset_runtime()
    # 【mk155】启动引擎不再清空记录（历史跨轮保留，避免「下注记录突然消失」）。
    #   只有用户手动点「清空记录」（/api/records/clear）才清。
    try:
        _recs0 = STATE.get("records")
        if not isinstance(_recs0, list):
            STATE["records"] = []
    except Exception:
        pass
    # 【mk72】启动时强制实时查一次余额 → 作为本轮「基础余额」（盈亏以此为基准）
    #   查不到时保留旧值（不阻断启动），后续首期下注前的静默查询会补写。
    #   ⚠️ 必须放后台线程：查余额最长约 12s，若同步等待会撞前端 12s 超时
    #      （mock.js backendTimeout=12000），表现为「点了启动但界面报失败」。
    #   ⚠️ owner/mainCoin/window 必须在主线程取出后传参：
    #      后台线程里 STATE 代理无用户上下文，现场读会落到默认用户。
    _bb_owner = ""
    try:
        _bb_owner = str((STATE.get("user") or {}).get("username") or "")
    except Exception:
        _bb_owner = ""
    _bb_coin = ""
    try:
        _bb_coin = str((STATE.get("settings") or {}).get("mainCoin") or "")
    except Exception:
        _bb_coin = ""
    _bb_window = None
    try:
        # 【mk114 优化①】启动余额查询一律走「主窗口」（is_main），
        #   旧实现取「第一个 enabled 窗口」，用户多窗口时可能查到非主群的余额。
        _bb_all = STATE.get("windows", []) or []
        _bb_main = None
        for _w in _bb_all:
            if _w.get("is_main"):
                _bb_main = _w
                break
        if _bb_main is None:
            _bb_wl = [w for w in _bb_all if w.get("enabled", True)] or _bb_all
            _bb_main = _bb_wl[0] if _bb_wl else None
        _bb_window = _bb_main
    except Exception:
        _bb_window = None

    def _bg_lock_base_balance(owner=_bb_owner, coin=_bb_coin, window=_bb_window):
        _set_ok = False
        try:
            if owner:
                import user_ctx as _uc2
                _uc2.set_current(owner)
                _set_ok = True
        except Exception:
            pass
        try:
            _bal_target = None
            if window is not None and getattr(tg, "WORKER", None):
                _bal_target = tg.WORKER.norm_target(window) or None
            if not _bal_target or not tg.WORKER:
                log("启动时未找到可用的投注群，跳过基础余额查询", "warn")
                # 【mk156】无窗口也记状态，总览能提示「请先添加投注窗口」
                try:
                    STATE["balanceQuery"] = {
                        "status": "fail", "at": int(time.time()), "target": "",
                        "error": "没有可用的投注群，请先到「TG 账号」页添加投注窗口",
                        "tries": 0}
                    _save_state()
                except Exception:
                    pass
                return
            # 【mk76 修复】单次 8 秒查询在 Telegram 限流/抖动时极易失败，
            #   改为最多 3 次重试（9s / 10s / 10s），并把每次失败原因写进日志，
            #   否则「启动时余额查询未取到」完全无法定位（历史日志只记结果不记原因）。
            _bcur = None
            _last_err = ""
            # 【mk156】记录本次查询状态，供总览显示「查询中 / 成功 / 失败原因」
            _qrec = {"status": "querying", "target": str(_bal_target),
                     "at": int(time.time()), "error": "", "tries": 0}
            try:
                STATE["balanceQuery"] = dict(_qrec)
                _save_state()
            except Exception:
                pass
            for _try in range(1, 4):
                _wt = 9 if _try == 1 else 10
                _det = {}
                try:
                    _bsnap = dispatch._pre_bet_balance(tg.WORKER, _bal_target, _wt,
                                                       main_coin=coin, detail=_det)
                except Exception as _ee:
                    _bsnap = None
                    _last_err = repr(_ee)
                if _det.get("error"):
                    _last_err = str(_det["error"])
                if isinstance(_bsnap, dict) and not _bsnap.get("ok"):
                    _last_err = str(_bsnap.get("error") or _bsnap.get("msg") or "ok=false")
                _bcur = dispatch._balance_num(_bsnap) if _bsnap else None
                if _bcur is not None:
                    if _try > 1:
                        log("启动时余额第 %d 次重试成功：%s" % (_try, dispatch._fmt_b(_bcur)), "success")
                    break
                log("启动时余额查询第 %d 次未取到（target=%s）: %s"
                    % (_try, _bal_target, _last_err or "无返回/未解析到金额"), "warn")
                try:
                    _qrec["tries"] = _try
                    _qrec["error"] = _last_err or "无返回/未解析到金额"
                    STATE["balanceQuery"] = dict(_qrec)
                    _save_state()
                except Exception:
                    pass
                try:
                    time.sleep(1.5)
                except Exception:
                    pass
            if _bcur is not None:
                STATE["baseBalance"] = round(float(_bcur), 2)
                STATE["balance"] = round(float(_bcur), 2)
                try:
                    _stb = STATE.get("settings") or {}
                    if not isinstance(_stb, dict):
                        _stb = {}
                    _stb["baseBalance"] = round(float(_bcur), 2)
                    _stb["baseBalanceAt"] = int(time.time())
                    STATE["settings"] = _stb
                except Exception:
                    pass
                log("启动时余额：%s（已锁定为本轮基础余额）" % dispatch._fmt_b(_bcur), "success")
                # 【mk156】查询成功：记状态供总览显示
                try:
                    STATE["balanceQuery"] = {"status": "ok", "target": str(_bal_target),
                                             "at": int(time.time()),
                                             "amount": round(float(_bcur), 2),
                                             "error": "", "tries": _qrec.get("tries") or 1}
                except Exception:
                    pass
                _save_state()
            else:
                log("启动时余额查询未取到（不影响启动，首期下注前会再查一次）", "warn")
                # 【mk156】查询失败：记原因供总览显示
                try:
                    STATE["balanceQuery"] = {"status": "fail", "target": str(_bal_target),
                                             "at": int(time.time()),
                                             "error": _last_err or "无返回/未解析到金额",
                                             "tries": 3}
                except Exception:
                    pass
                _save_state()
        except Exception as _e:
            log("启动时余额查询异常（不阻断启动）: %r" % (_e,), "warn")
        finally:
            if _set_ok:
                try:
                    import user_ctx as _uc3
                    _uc3.clear_current()
                except Exception:
                    pass
    try:
        threading.Thread(target=_bg_lock_base_balance, daemon=True).start()
        log("正在查询启动余额（后台进行，不影响引擎运行）…", "info")
    except Exception as _e:
        log("启动余额查询线程创建失败: %r" % (_e,), "warn")
    _save_state()
    # 【mk244】启动后立即校验落盘：磁盘必须是 engine_running=True，
    #   否则下一轮 tick 的 _sync_external_stop 会误判成「后台强制停止」。
    try:
        _p0 = _uc.path_of("engine_state.json", None, create=False) if _uc else None
        if _p0 and os.path.exists(_p0):
            with open(_p0, "r", encoding="utf-8") as _f0:
                _d0 = json.load(_f0)
            if not isinstance(_d0, dict) or _d0.get("engine_running") is not True:
                log("启动落盘校验失败，强制重写状态文件", "warn")
                _save_state()
    except Exception as _e0:
        log("启动落盘校验异常: %r" % (_e0,), "warn")
    if on:
        log("引擎已启动，启用策略: %s" % ",".join(on), "success")
    else:
        log("引擎已启动（当前没有任何已启用项，等你在引擎页打开任一开关后自动生效）", "warn")
    return jsonify({"code": 0, "msg": "引擎已启动" + ("" if on else "（暂无已启用项，开开关即生效）"),
                    "enabled": on,
                    "runtime": dispatch.runtime_view()})


@app.route("/api/betting/stop", methods=["POST"])
def betting_stop():
    STATE["engine_running"] = False
    # 【mk244】写停止标记，供 _sync_external_stop 区分「真停止」和「陈旧状态」
    try:
        STATE["stop_requested_at"] = time.time()
    except Exception:
        pass
    _save_state()
    # 【mk155】关闭引擎不再清空记录（历史保留，统计继续累计）。
    #   只重置「运行时」状态（倍投档位等），不动 records。
    try:
        import engine_dispatch as _d_st
        _d_st.reset_runtime()
    except Exception:
        pass
    log("引擎已停止", "warn")
    return jsonify({"code": 0, "msg": "引擎已停止"})


@app.route("/api/engine/log")
def engine_log():
    recs = STATE["records"]
    import time as _t
    today0 = _t.time() - (_t.time() % 86400) - _t.timezone if hasattr(_t, "timezone") else 0
    # 用本地日期做"今日"边界：取当天 00:00 的时间戳（简化：按 86400 对齐到本地日）
    try:
        _lt = _t.localtime()
        _midnight = _t.mktime((_lt.tm_year, _lt.tm_mon, _lt.tm_mday, 0, 0, 0, 0, 0, -1))
    except Exception:
        _midnight = 0
    today_recs = [r for r in recs if float(r.get("ts", 0) or 0) >= _midnight]
    today_profit = sum(float(r.get("profit", 0) or 0) for r in today_recs)
    total = len(recs)
    win = sum(1 for r in recs if r.get("status") == "win")
    profit = sum(float(r.get("profit", 0) or 0) for r in recs)
    return jsonify({"code": 0, "data": STATE["log"][-200:],
                    "running": STATE["engine_running"],
                    "started_at": STATE["engine_started_at"],
                    "today_bets": len(today_recs),
                    "today_profit": round(today_profit, 2),
                    "total": total,
                    "win": win,
                    "win_rate": round(win / total * 100, 1) if total else 0,
                    "profit": round(profit, 2),
                    # 【mk169 修复】settings 键存在但值为 None 时，
                    # .get(k, default) 的默认值不生效 → 直接 AttributeError 500。
                    # 改成 (… or {}) 兜底。
                    "main_coin": (STATE.get("settings") or {}).get("mainCoin", "")})


# ---------- 核心策略实例（策略大厅 → 引擎执行） ----------
CORE_DEFAULT = {
    "id": "martingale_7code",   # 策略目录 id
    "enabled": False,           # 是否启用（=「是否开启」按钮）
    "mode": "digit",            # digit=定位数字（A/B/C 位各押 N 码）
    "cover": 7,                 # 每位置覆盖码数
    "baseBet": 2000,            # 首档每码注额
    "levels": [2000, 7000, 25800, 95000, 360000],   # 有效阶梯（第 5 档为边界）
    "positions": ["A", "B", "C"],                   # 跑状态机的位
    "tokenStyle": "raw",                            # raw -> "A2 2000"（对齐真实注单）
    "exclude": {"A": [0, 1, 9], "B": [0, 8, 9], "C": [0, 6, 9]},
    "maxLossStreak": 5,         # 超过有效档位即停止（防 c<1 必死档）
    "state": {},                # {"A": {"level":0,"lose":0}, ...} 运行态
}


_CORE_PRESETS = {
    # 七码覆盖马丁：A/B/C 三位置各跑独立状态机
    "martingale_7code": {
        "mode": "digit", "cover": 7, "baseBet": 2000,
        "levels": [2000, 7000, 25800, 95000, 360000],
        "positions": ["A", "B", "C"], "tokenStyle": "raw",
    },
    # 【mk113】高概率混合：由 ev_store 执行；不含马丁阶梯（避免 UI 误显示）
    "ev_optimal": {
        "mode": "ev", "cover": 0, "baseBet": 0,
        "levels": [], "positions": [], "tokenStyle": "raw",
        "exclude": {}, "maxLossStreak": 0,
    },
}


def _core_preset(sid):
    return dict(_CORE_PRESETS.get(str(sid)) or _CORE_PRESETS["martingale_7code"])


def _core_cfg():
    d = dict(CORE_DEFAULT)
    cur = STATE.get("core_strategy")
    if isinstance(cur, dict):
        d.update(cur)
    if not isinstance(d.get("state"), dict):
        d["state"] = {}
    return d


def _core_note(msg, level="info"):
    try:
        log(msg, level)
    except Exception:
        pass


def _core_payload(d=None):
    """策略实例 + 引擎运行态（真实档位/C 值来自执行器）。"""
    d = d or _core_cfg()
    out = dict(d)
    try:
        import engine_core_mart as em
        out["status"] = em.status(em.load())
    except Exception as e:
        out["status"] = {"error": repr(e)}
    out["engineRunning"] = bool(STATE.get("engine_running"))
    out["stoppedReason"] = (STATE.get("runtime") or {}).get("stopped_reason")
    # 【mk113】按策略类型驱动前端 UI（每套策略功能不同，不能共用马丁的说明/阶梯）
    try:
        import strategy_catalog as _SC
        _cat = [x for x in _SC.STRATEGIES if x.get("id") == out.get("id")] or [{}]
        out["uiType"] = "highprob" if str(out.get("mode")) == "ev" else "martingale"
        out["catName"] = _cat[0].get("name") or out.get("id")
        out["catType"] = _cat[0].get("type")
        out["catSummary"] = _cat[0].get("summary") or ""
        out["catRiskText"] = _cat[0].get("riskText") or ""
    except Exception:
        out["uiType"] = "martingale"
    # 高概率策略：附带真实出单预览（前端直接渲染，无需二次请求）
    if out.get("uiType") == "highprob":
        try:
            import ev_store as _ev
            _v = _ev.view()
            out["evView"] = {
                "plan": _v.get("plan"), "planLabel": _v.get("planLabel"),
                "mode": _v.get("mode"), "modeName": _v.get("modeName"),
                "modeOptions": _v.get("modeOptions"),
                "planOptions": _v.get("planOptions"),
                "items": _v.get("items") or [],
                "evTotal": _v.get("evTotal"),
                "evRows": _v.get("evRows") or [],
                "winRate": _v.get("winRate"),
                "enabled": _v.get("enabled"),
            }
        except Exception as _e:
            out["evView"] = {"error": repr(_e)}
    return out


# ---------- 自定义玩法（用户自己定玩法 / 投注项 / 倍投） ----------
def _custom_view():
    """自定义玩法总览（前端渲染用）"""
    import custom_play as cp
    d = cp.load()
    out = {"mode": d.get("mode") or "builtin", "enabled": bool(d.get("enabled")),
           "selected": d.get("selected"),
           "kinds": [{"key": k, "label": v.get("label"), "odds": v.get("odds"),
                      "words": v.get("words") or []} for k, v in cp.KINDS.items()],
           "plays": []}
    for p in (d.get("plays") or []):
        st = cp.status(p)
        if st:
            # 多策略同时运行：总开关打开时所有策略都是 active
            st["active"] = (out["mode"] == "custom" and out["enabled"])
            out["plays"].append(st)
    return out


# ---------- 计划大厅（ft-28 计划/预测计划 → 算法大厅） ----------
@app.route("/api/plan/positions")
def plan_positions():
    """位置目录 + 系列（前端筛选用）

    数据源经 hall_source 分发（纯本地快照）。
    """
    try:
        import hall_source as HS
        items, ser, meta = HS.positions()
        return jsonify({"code": 0, "data": {"positions": items, "series": ser,
                                            "source": meta.get("source"),
                                            "error": meta.get("error") or ""}})
    except Exception as e:
        try:
            import plan_hall as ph
            return jsonify({"code": 0, "data": {"positions": ph.positions(),
                "series": [{"key": k, "label": v} for k, v in ph.SERIES_LABEL.items()],
                "source": "local"}})
        except Exception as e2:
            return jsonify({"code": 1, "msg": "计划数据加载失败: %s / %s" % (e, e2)})


@app.route("/api/plan/hall")
def plan_hall_api():
    """计划列表：位置/系列/关键词/最低命中率 + 排序"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    a = request.args
    try:
        limit = max(1, min(int(a.get("limit", 100)), 500))
    except Exception:
        limit = 100
    try:
        offset = max(0, int(a.get("offset", 0)))
    except Exception:
        offset = 0
    mr = a.get("minRate")
    try:
        mr = float(mr) if mr not in (None, "") else None
    except Exception:
        mr = None
    d = ph.query(position=a.get("position") or None,
                 series=a.get("series") or None,
                 kw=a.get("kw") or None, min_rate=mr,
                 sort=a.get("sort") or "rate", limit=limit, offset=offset)
    return jsonify({"code": 0, "data": d})


@app.route("/api/plan/catalog")
def plan_catalog_api():
    """系列 -> 玩法 两级目录（自定义玩法的下拉数据）

    目录由 hall_source 统一给出（本地系列 + 位置）。
    """
    try:
        import hall_source as HS
        return jsonify({"code": 0, "data": HS.catalog()})
    except Exception:
        try:
            import plan_hall as ph
            return jsonify({"code": 0, "data": {"series": ph.catalog(),
                                                "sorts": ph.PICK_SORTS, "source": "local"}})
        except Exception as e:
            return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})


@app.route("/api/plan/pick")
def plan_pick_api():
    """在指定玩法(位置)里按筛选方式取最优计划，并给出投注规格"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    args = request.args
    pos = args.get("position")
    if not pos:
        return jsonify({"code": 1, "msg": "缺少 position"})
    sort = args.get("filter") or args.get("sort") or "rate"
    mr = args.get("minRate")
    try:
        mr = float(mr) if mr not in (None, "") else None
    except Exception:
        mr = None
    row = ph.pick(pos, sort, mr)
    if not row:
        return jsonify({"code": 1, "msg": "该玩法下没有符合条件的计划"})
    spec = ph.to_play_spec(row)
    return jsonify({"code": 0, "data": {"plan": row, "spec": spec}})


@app.route("/api/plan/best")
def plan_best_api():
    """每个位置只留胜率最高的一条（默认 A/B/C 杀 1-5 码，共 15 条）"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    args = request.args
    ser = args.get("series")
    if ser:
        series_list = [x.strip() for x in str(ser).split(",") if x.strip()]
    else:
        series_list = list(ph.KILL_SERIES)
    mr = args.get("minRate")
    try:
        mr = float(mr) if mr not in (None, "") else None
    except Exception:
        mr = None
    lst = ph.best_by_position(series_list, mr)
    return jsonify({"code": 0, "data": {"total": len(lst), "list": lst,
                                        "series": series_list}})


# ---------- 随机杀号引擎（random_kill） ----------
@app.route("/api/rkill/fav", methods=["GET", "POST", "DELETE"])
def rkill_fav_api():
    """算法收藏：GET 列出 / POST 收藏 / DELETE 取消。需登录。"""
    username, _tk = _current_user()
    if not username:
        return jsonify({"code": 401, "msg": "未登录"}), 401
    try:
        import algo_fav as AF
    except Exception as e:
        return jsonify({"code": 1, "msg": "收藏模块加载失败: %s" % e})
    if request.method == "GET":
        return jsonify({"code": 0, "data": {"items": AF.load(username),
                                            "keys": sorted(AF.keys_of(username))}})
    body = request.get_json(silent=True) or {}
    key = str(body.get("key") or "").strip()
    if request.method == "DELETE":
        ok, msg = AF.remove(username, key)
    else:
        ok, msg = AF.add(username, key, body.get("label"), body.get("dim"),
                         body.get("category"), body.get("source"),
                         body.get("positions"))
    return jsonify({"code": 0 if ok else 1, "msg": msg,
                    "data": {"keys": sorted(AF.keys_of(username))}})



@app.route("/api/rkill/hall")
def rkill_hall_api():
    """算法大厅：本地算法卡（random_kill）。

    query: issue（覆盖期号）/ algo（只看某算法）
    """
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import random_kill as RK
    except Exception as e:
        return jsonify({"code": 1, "msg": "随机杀号模块加载失败: %s" % e})
    try:
        data = RK.build(request.args.get("issue"), algo=request.args.get("algo"))
    except Exception as e:
        return jsonify({"code": 1, "msg": "生成失败: %s" % e})
    if not isinstance(data, dict):
        return jsonify({"code": 0, "data": data})

    # 必须用**副本**：RK.build() 返回的是 random_kill 内部缓存的 dict，
    # 原地改会污染缓存（下一次请求拿到的就不是纯本地结果了）。
    data = dict(data)

    # 【mk170 修复】本地卡片必须带 source="local"：
    #   原来 RK.build 出来的卡没有 source 字段，导致前端按 source 过滤时
    #   「本地」这一档全都是 None，过滤形同失效。
    _local = []
    for _x in (data.get("list") or []):
        if isinstance(_x, dict):
            _y = dict(_x)
            _y.setdefault("source", "local")
            _local.append(_y)
    data["list"] = _local
    data["source"] = "local"
    data["localCount"] = len(_local)
    return jsonify({"code": 0, "data": data})


# fix187: keep local computation and the full remote directory hot independently of requests.
def _hall_background_warm():
    import time as _warm_time
    _warm_time.sleep(5)
    while True:
        try:
            import random_kill as _rk_warm
            _rk_warm.build()
        except Exception:
            pass
        _warm_time.sleep(12)
threading.Thread(target=_hall_background_warm, daemon=True).start()

@app.route("/api/rkill/algos")
def rkill_algos_api():
    """随机杀号算法目录（前端算法分组下拉）"""
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import random_kill as RK
    except Exception as e:
        return jsonify({"code": 1, "msg": "随机杀号模块加载失败: %s" % e})
    return jsonify({"code": 0, "data": RK.algorithms()})

@app.route("/api/rkill/group_algos")
def rkill_group_algos_api():
    """杀组算法目录（杀大小/单双/组合/龙虎/边中 专用）"""
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import random_kill as RK
    except Exception as e:
        return jsonify({"code": 1, "msg": "随机杀号模块加载失败: %s" % e})
    return jsonify({"code": 0, "data": RK.group_algorithms()})


# ---------- 长龙预测（【mk99】dragon_predict） ----------
@app.route("/api/dragon/analyze")
def dragon_analyze_api():
    """长龙分析：统计各形态（大小/单双/组合/龙虎/边中）当前连开长度，
    并给出续龙/断龙概率与下一期倾向。

    参数：
      lookback  样本期数，默认 1500（用全量历史）
      minLen    只把连开 >= minLen 期的列为「龙」，默认 3
    """
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import dragon_predict as DP
    except Exception as e:
        return jsonify({"code": 1, "msg": "长龙模块加载失败: %s" % e})
    try:
        lb = int(request.args.get("lookback") or 1500)
    except Exception:
        lb = 1500
    try:
        ml = int(request.args.get("minLen") or 3)
    except Exception:
        ml = 3
    try:
        data = DP.analyze(lb, ml)
    except Exception as e:
        return jsonify({"code": 1, "msg": "分析失败: %s" % e})
    if data.get("error"):
        return jsonify({"code": 1, "msg": data["error"], "data": data})
    return jsonify({"code": 0, "data": data})


@app.route("/api/rkill/refresh", methods=["GET", "POST"])
def rkill_refresh_api():
    """真刷新：去开奖源拉最新一期数据并合并进数据集。
    数据更新后，各算法用最新历史重新算出下一期杀号（每期开奖后点刷新，下一期结果随之更新）。"""
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import n28_engine as E
    except Exception as e:
        return jsonify({"code": 1, "msg": "引擎模块加载失败: %s" % e})
    before = E.dataset_meta()
    try:
        r = E.refresh_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "刷新失败: %s" % e})
    after = E.dataset_meta()
    # 【mk102】数据变了 → 立刻后台重算，用户下次进来直接命中缓存
    try:
        if r.get("fetched"):
            _rk_prewarm_bg("（手动刷新后）")
    except Exception:
        pass
    return jsonify({"code": 0, "data": {
        "before": before, "after": after,
        "fetched": r.get("fetched"), "total": r.get("total"), "err": r.get("err")}})

def _rkill_algo_list(RK=None):
    """【mk90】自定义算法下拉的数据源：数字位算法 + 组盘算法（含 TG）合并去重。
    返回 [{"key","label","kind"}]，kind: digit=数字位 / group=组盘。"""
    out, seen = [], set()
    try:
        if RK is None:
            import sys as _s
            if _N28_ROOT not in _s.path:
                _s.path.insert(0, _N28_ROOT)
            import random_kill as RK
        for a in getattr(RK, "ALGORITHMS", []):
            k = a[0]
            if k in seen:
                continue
            seen.add(k)
            out.append({"key": k, "label": a[2], "kind": "digit"})
        for a in getattr(RK, "GROUP_ALGOS", []):
            k = a[0]
            if k in seen:
                continue
            seen.add(k)
            out.append({"key": k, "label": a[1], "kind": "group"})
    except Exception:
        pass
    return out


@app.route("/api/rkill/catalog")
def rkill_catalog_api():
    """随机杀号的系列 -> 玩法 两级目录（自定义玩法编辑器的下拉数据）"""
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    try:
        import random_kill as RK
    except Exception as e:
        return jsonify({"code": 1, "msg": "随机杀号模块加载失败: %s" % e})
    # 【mk89/mk90】筛选方式只保留两项：
    #   rate = 最高胜率（后端取胜率最高的算法）
    #   custom = 自定义算法（用户从下方「算法」下拉自己挑）
    # algos：算法清单一并下发，供「自定义算法」下拉使用
    return jsonify({"code": 0, "data": {"series": RK.catalog(),
                                       # 【mk122】筛选方式：三档实时口径 + 连胜 + 自定义
                                       "sorts": [{"key": "rate20", "label": "近20期胜率最高", "group": "auto"},
                                                 {"key": "rate50", "label": "近50期胜率最高", "group": "auto"},
                                                 {"key": "rate100", "label": "近100期胜率最高", "group": "auto"},
                                                 {"key": "hitmax", "label": "连胜最高", "group": "auto"},
                                                 {"key": "custom", "label": "自定义算法", "group": "custom"}],
                                       "algos": _rkill_algo_list(RK)}})


@app.route("/api/plan/top")
def plan_top_api():
    """算法大厅首屏卡片（本地算法）。

    rows 内每行带 source（恒为 "local"）。
    """
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
    except Exception:
        limit = 20
    try:
        mr = float(request.args.get("minRate", 60))
    except Exception:
        mr = 60.0
    try:
        import hall_source as HS
        rows, meta = HS.top(limit=limit, min_rate=mr)
        if rows:
            return jsonify({"code": 0, "data": {
                "list": rows,
                "source": meta.get("source"),
                "local": meta.get("local"),
                "total": meta.get("total"),
                "error": meta.get("error") or "",
                "label": meta.get("label"),
            }})
    except Exception:
        pass
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    return jsonify({"code": 0, "data": {"list": ph.top(limit, mr), "source": "local"}})


@app.route("/api/plan/source")
def plan_source_api():
    """算法大厅数据源状态（纯本地）。只读，可放 PUBLIC_READ 白名单。"""
    try:
        import hall_source as HS
        st = HS.status()
        return jsonify({"code": 0, "data": {
            "source": st.get("source"),
            "enabled": bool((st.get("cfg") or {}).get("enabled")),
            "local": st.get("local"),
            "error": ((st.get("local") or {}).get("error") or ""),
        }})
    except Exception as e:
        return jsonify({"code": 0, "data": {"source": "local", "error": "%r" % (e,)}})


# ---------- 内置算法引擎（n28_engine） ----------
_N28_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _n28_engine():
    """把 tgauto 根目录的 n28_engine 挂进来（web/ 是 api.py 所在目录）"""
    import sys
    if _N28_ROOT not in sys.path:
        sys.path.insert(0, _N28_ROOT)
    import n28_engine as E
    return E


@app.route("/api/n28/algos")
def n28_algos_api():
    """内置算法清单 + 数据概况"""
    try:
        E = _n28_engine()
        rows = E.load_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "内置算法模块加载失败: %s" % e})
    out = []
    for k, v in E.ALGOS.items():
        out.append({"key": k, "name": v["name"], "desc": v["desc"]})
    return jsonify({"code": 0, "data": {
        "algos": out,
        "coverOptions": [1, 2, 3, 4, 5, 6, 7, 8, 9],
        "dataset": {
            "count": len(rows),
            "from": rows[0]["issue"] if rows else None,
            "to": rows[-1]["issue"] if rows else None,
        },
    }})


@app.route("/api/n28/backtest")
def n28_backtest_api():
    """回测所有内置算法（严格只用历史，不偷看未来）"""
    try:
        E = _n28_engine()
        rows = E.load_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "内置算法模块加载失败: %s" % e})
    a = request.args
    try:
        cover = max(1, min(int(a.get("cover", 7)), 9))
    except Exception:
        cover = 7
    try:
        sf = float(a.get("startFrac", 0.3))
    except Exception:
        sf = 0.3
    res = E.compare(rows, cover=cover, start_frac=sf)
    # 曲线太长的裁掉，前端不需要那么多点
    for r in res:
        r["curve"] = r["curve"][-120:]
    return jsonify({"code": 0, "data": {"cover": cover, "list": res}})
@app.route("/api/n28/predict")
def n28_predict_api():
    """用内置算法预测下一期（推荐覆盖哪些号）

    参数：
      algo    算法 key，默认 ensemble
      cover   覆盖码数，默认 7
      issue   期号；给了就按该期号出结果（可复现），不给则自动取下一期期号
      window  算法窗口
    """
    try:
        E = _n28_engine()
        rows = E.load_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "内置算法模块加载失败: %s" % e})
    a = request.args
    algo = a.get("algo") or "ensemble"
    try:
        cover = max(1, min(int(a.get("cover", 7)), 9))
    except Exception:
        cover = 7
    cfg = {}
    if a.get("window"):
        try:
            cfg["window"] = int(a["window"])
        except Exception:
            pass

    issue = a.get("issue")
    if not issue:
        # 自动取下一期期号：优先用开奖源，失败则按 3.5 分钟一期估算
        nxt = None
        try:
            import sys as _sys
            _sys.path.insert(0, os.path.dirname(_N28_ROOT))
            import pc28_source as S
            info = S.get_next_issue_info()
            if isinstance(info, dict):
                nxt = info.get("qishu") or info.get("issue")
            elif isinstance(info, (tuple, list)) and info:
                nxt = info[0]
            elif info:
                nxt = str(info)
        except Exception:
            nxt = None
        if not nxt and rows:
            try:
                last = rows[-1]["issue"]
                nxt = str(int(last) + 1) if str(last).isdigit() else last
            except Exception:
                nxt = "next"
        issue = nxt or "next"

    data = E.predict_by_issue(rows, issue, algo, cover, cfg)
    data["dataset"] = E.dataset_meta()
    return jsonify({"code": 0, "data": data})


@app.route("/api/n28/refresh", methods=["GET", "POST"])
def n28_refresh_api():
    """真刷新：去开奖源拉最新数据并合并，返回拉到了哪些新期号"""
    try:
        E = _n28_engine()
    except Exception as e:
        return jsonify({"code": 1, "msg": "内置算法模块加载失败: %s" % e})
    before = E.dataset_meta()
    try:
        r = E.refresh_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "刷新失败: %s" % e})
    after = E.dataset_meta()
    return jsonify({"code": 0, "data": {
        "fetched": r.get("fetched"),
        "err": r.get("err"),
        "before": before,
        "after": after,
        "newIssues": (int(after["to"]) - int(before["to"])) if (
            before.get("to") and after.get("to")
            and str(before["to"]).isdigit() and str(after["to"]).isdigit()) else None,
    }})


@app.route("/api/n28/verdict")
def n28_verdict_api():
    """算法可信度裁决：如实说明这些算法到底有没有用"""
    try:
        E = _n28_engine()
        rows = E.load_dataset()
    except Exception as e:
        return jsonify({"code": 1, "msg": "内置算法模块加载失败: %s" % e})
    try:
        cover = max(1, min(int(request.args.get("cover", 7)), 9))
    except Exception:
        cover = 7
    res = E.compare(rows, cover=cover)
    best = max(res, key=lambda x: x["z"])
    theo = cover / 10.0
    return jsonify({"code": 0, "data": {
        "cover": cover,
        "theoryRate": round(theo, 4),
        "best": {"name": best["name"], "algo": best["algo"], "z": best["z"],
                 "hitRate": best["hitRate"], "profit": best["profit"]},
        "evPerRound": best["evPerRound"],
        "anySignificant": any(r["significant"] for r in res),
        "note": "命中率差异在统计上无法与随机波动区分；期望值为负是抽水决定的",
    }})


@app.route("/api/plan/spec")
def plan_spec_api():
    """把一条计划映射成投注规格（不执行下注，供前端预览/填充自定义玩法）"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    a = request.args
    row = {"series": a.get("series"), "prediction": a.get("prediction"),
           "label": a.get("label"), "position": a.get("position")}
    try:
        amount = float(a.get("amount", 100))
    except Exception:
        amount = 100.0
    spec = ph.to_hit_spec(row)
    for it in (spec.get("items") or []):
        it["amount"] = amount
    return jsonify({"code": 0, "data": spec})


@app.route("/api/core/kinds")
def core_kinds():
    """玩法大类（只读，前端下拉用）"""
    try:
        import custom_play as cp
        return jsonify({"code": 0, "data": {
            "kinds": [{"key": k, "label": v.get("label"), "odds": v.get("odds"),
                       "words": v.get("words") or []} for k, v in cp.KINDS.items()]}})
    except Exception as e:
        return jsonify({"code": 1, "msg": "玩法表加载失败: %s" % e})


@app.route("/api/core/custom", methods=["GET", "POST"])
def core_custom():
    """自定义玩法：选择下注方式 / 增删改策略 / 开关"""
    try:
        import custom_play as cp
    except Exception as e:
        return jsonify({"code": 1, "msg": "自定义模块加载失败: %s" % e})

    if request.method == "GET":
        return jsonify({"code": 0, "data": _custom_view()})

    body = request.get_json(silent=True) or {}
    d = cp.load()

    # 1) 下注方式二选一：custom / builtin
    if "mode" in body:
        m = str(body.get("mode") or "")
        if m not in ("custom", "builtin"):
            return jsonify({"code": 1, "msg": "下注方式只能是 custom 或 builtin"})
        d["mode"] = m
        log("下注方式切换为：%s" % ("自定义策略" if m == "custom" else "自带策略"))

    # 1.5) 自定义玩法总开关（多条策略共享的唯一开关）
    if "master" in body:
        want = bool(body["master"])
        if want:
            # 开启前校验：至少要有一条能出注单的策略
            ok_any = False
            for p in (d.get("plays") or []):
                try:
                    p2, errs = cp.normalize(dict(p))
                except Exception:
                    continue
                if (not errs) and (p2.get("items") or []):
                    ok_any = True
                    break
            if not ok_any:
                return jsonify({"code": 1, "msg": "没有可下注的策略，请先新建并配置至少一条策略"})
            d["mode"] = "custom"
        d["enabled"] = want
        log("自定义玩法总开关：%s" % ("已开启" if want else "已关闭"),
            "success" if want else "warn")
        # 【mk311】引擎只手动启动，这里不再自动拉起（_auto_start_engine 已废弃）

    # 2) 选中某条自定义策略
    if body.get("select"):
        pid = str(body["select"])
        p = cp.find(d, pid)
        if not p:
            return jsonify({"code": 1, "msg": "找不到该自定义策略: %s" % pid})
        d["selected"] = pid
        d["mode"] = "custom"
        p["state"] = {"lose": 0, "level": 0, "cum": 0.0}   # 换策略重置档位
        log("已选中自定义策略：%s" % (p.get("name") or pid))

    # 3) 单条策略标记（多策略同时运行：不再互斥，仅做数据记录）
    if "enabled" in body:
        pid = str(body.get("id") or d.get("selected") or "")
        p = cp.find(d, pid)
        if p:
            p["enabled"] = bool(body["enabled"])

    # 4) 新建 / 保存
    if body.get("save"):
        raw = body["save"] or {}
        pid = str(raw.get("id") or "")
        exist = cp.find(d, pid) if pid else None
        base = dict(exist) if exist else cp.new_play()
        base.update(raw)
        if exist:                     # 编辑：保留运行态与开关
            base["enabled"] = exist.get("enabled", False)
            base["state"] = exist.get("state") or base.get("state")
        base, errs = cp.normalize(base)
        if errs:
            return jsonify({"code": 1, "msg": "；".join(errs[:3])})
        if exist:
            for i, q in enumerate(d.get("plays") or []):
                if str(q.get("id")) == pid:
                    d["plays"][i] = base
                    break
        else:
            d.setdefault("plays", []).append(base)
            if not d.get("selected"):
                d["selected"] = base["id"]
        log("自定义策略「%s」已保存" % base.get("name"), "success")

    # 5) 删除
    if body.get("delete"):
        pid = str(body["delete"])
        d["plays"] = [p for p in (d.get("plays") or []) if str(p.get("id")) != pid]
        if str(d.get("selected")) == pid:
            d["selected"] = (d["plays"][0]["id"] if d.get("plays") else None)
        log("自定义策略已删除：%s" % pid, "warn")

    cp.save(d)
    return jsonify({"code": 0, "data": _custom_view()})


@app.route("/api/report", methods=["GET", "POST"])
def report_api():
    """自动报数（mk162）：把算法大厅杀组结果每期自动播报到指定 TG 群。

    GET  读配置 + 各规则本期杀值预览 + 播报历史
    POST {enabled|issueStyle|rules:[{id,enabled,dim,algo,prefix,target,name,avatar,tg_id}]|reset}
         传 reset=true 清空播报历史与待播队列
    """
    try:
        import report_store as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "报数模块加载失败: %s" % e})
    if request.method == "GET":
        with_preview = (request.args.get("preview") or "1") not in ("0", "false", "no")
        # 【mk169 权限】把当前用户特批集合交给 view()：
        #   未特批 → 双组/重开间隔的选项与字段根本不下发（前端自然没有入口）
        try:
            _u = getattr(request, "username", None) or "admin"
        except Exception:
            _u = "admin"
        _allow = RP.perm_features_of(_u)
        _d = RP.view(with_preview=with_preview, perms=_allow)
        _d["user"] = _u
        return jsonify({"code": 0, "data": _d})
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"code": 1, "msg": "请求体必须是 JSON 对象"})
    # 【mk169】未特批用户禁止提交新功能相关字段（静默降级，不报错）
    try:
        _u2 = getattr(request, "username", None) or "admin"
        _allow2 = RP.perm_features_of(_u2)
        if "report_dual" not in _allow2:
            body.pop("dualMode", None)
            for _r in (body.get("rules") or []):
                if isinstance(_r, dict):
                    _r.pop("dualMode", None)
                    _r.pop("dualMark", None)
                    _r.pop("dualVal", None)
        if "report_restart_delay" not in _allow2:
            for _r in (body.get("rules") or []):
                if isinstance(_r, dict):
                    _r.pop("restartDelayMin", None)
    except Exception:
        pass
    if "clearRule" in body:
        ok, msg = RP.clear_round(body["clearRule"])
        return jsonify({"code": 0 if ok else 1, "msg": msg,
                        "data": RP.view(with_preview=False, perms=_allow2)})
    if body.get("reset"):
        RP.reset()
        try:
            _u3 = getattr(request, "username", None) or "admin"
        except Exception:
            _u3 = "admin"
        return jsonify({"code": 0, "msg": "已清空播报历史",
                        "data": RP.view(perms=RP.perm_features_of(_u3))})
    ok, msg, data = RP.apply_body(body, perms=_allow2)
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": data})
    return jsonify({"code": 0, "msg": msg, "data": data})

@app.route("/api/report/rules", methods=["GET"])
def report_rules_api():
    """报数规则的维度 / 算法 / 期号样式下拉数据（前端用）。"""
    try:
        import report_store as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "报数模块加载失败: %s" % e})
    return jsonify({"code": 0, "data": {
        # 【mk382】杀组维度永久锁定为「杀组合」
        "dims": [{"key": a, "label": b} for a, b in RP.LOCKED_DIMS],
        "dimLocked": True,
        "dimLockedLabel": RP.DIM_LABEL.get(RP.LOCK_DIM, RP.LOCK_DIM),
        "issueStyles": [{"key": a, "label": b} for a, b in RP.ISSUE_STYLES],
        "algos": RP._algo_options(),
        "maxRules": RP.MAX_RULES,
    }})

@app.route("/api/report/test", methods=["POST"])
def report_test_api():
    """把当前预览消息发到该规则的目标群（验证群是否可用）。"""
    try:
        import report_store as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "报数模块加载失败: %s" % e})
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"code": 1, "msg": "请求体必须是 JSON 对象"})
    ok, err = RP.test_send(body)
    if not ok:
        return jsonify({"code": 1, "msg": err or "发送失败"})
    return jsonify({"code": 0, "msg": "测试消息已发送"})

@app.route("/api/report/resolve", methods=["POST"])
def report_resolve_api():
    """解析目标群：链接 / @username / 数字 id → 群名 + 头像。"""
    body = request.get_json(silent=True) or {}
    target = str(body.get("target") or "").strip()
    if not target:
        return jsonify({"code": 1, "msg": "请填写群链接 / 用户名 / id"})
    try:
        info = tg.WORKER.submit(tg.WORKER.resolve_target_info(target), timeout=30) or {}
    except Exception as e:
        return jsonify({"code": 1, "msg": "解析异常: %s" % e})
    if info.get("error"):
        return jsonify({"code": 1, "msg": "解析失败: %s" % info.get("error"), "data": info})
    return jsonify({"code": 0, "msg": "已解析", "data": info})

@app.route("/api/redpacket", methods=["GET", "POST", "DELETE"])
def redpacket_api():
    """【mk400】自动抢红包：只抢用户指定的那一个群里的「普通按钮红包」。

    GET    → 配置 + 统计 + 记录
    POST   → 保存并启停（{enabled, target, targetId, targetTitle, slot, delay}）
    DELETE → 清空领取记录
    """
    try:
        import redpacket_grab as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "抢红包模块加载失败: %s" % e})
    uname = getattr(request, "username", None) or ""

    if request.method == "GET":
        try:
            return jsonify({"code": 0, "data": RP.view(uname)})
        except Exception as e:
            return jsonify({"code": 1, "msg": "读取失败: %s" % e})

    if request.method == "DELETE":
        try:
            return jsonify({"code": 0, "msg": "已清空", "data": RP.clear_records(uname)})
        except Exception as e:
            return jsonify({"code": 1, "msg": "清空失败: %s" % e})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        return jsonify({"code": 1, "msg": "请求体必须是 JSON 对象"})
    # 槽位：前端没传就用当前 TG 账号槽位
    if "slot" not in body:
        try:
            body["slot"] = int(tg.get_slot() or 0)
        except Exception:
            body["slot"] = 0
    try:
        if _uc is not None:
            _uc.set_current(uname)
        ok, err = RP.apply_body(tg, uname, body)
    except Exception as e:
        return jsonify({"code": 1, "msg": "保存失败: %s" % e})
    finally:
        try:
            if _uc is not None:
                _uc.clear_current()
        except Exception:
            pass
    if not ok:
        return jsonify({"code": 1, "msg": err or "保存失败", "data": RP.view(uname)})
    return jsonify({"code": 0, "msg": "已开启" if body.get("enabled") else "已关闭",
                    "data": RP.view(uname)})


@app.route("/api/redpacket/resolve", methods=["POST"])
def redpacket_resolve_api():
    """把群链接 / @username / 数字 id 解析成群，回填到配置。"""
    try:
        import redpacket_grab as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "抢红包模块加载失败: %s" % e})
    uname = getattr(request, "username", None) or ""
    body = request.get_json(silent=True) or {}
    target = str(body.get("target") or "").strip()
    try:
        slot = int(body.get("slot") if body.get("slot") is not None else (tg.get_slot() or 0))
    except Exception:
        slot = 0
    try:
        if _uc is not None:
            _uc.set_current(uname)
        ok, err, info = RP.resolve_target(tg, uname, target, slot)
    except Exception as e:
        return jsonify({"code": 1, "msg": "解析异常: %s" % e})
    finally:
        try:
            if _uc is not None:
                _uc.clear_current()
        except Exception:
            pass
    if not ok:
        return jsonify({"code": 1, "msg": err or "解析失败"})
    return jsonify({"code": 0, "msg": "已确认群：%s" % (info.get("title") or info.get("id")),
                    "data": info})


@app.route("/api/redpacket/targets", methods=["GET", "POST", "DELETE"])
def redpacket_targets_api():
    """【mk499】多群管理。

    GET    → 列出已配置的群
    POST   → {"target": "链接/@名/数字id"} 解析并添加
             {"chatId": 123, "enabled": true/false} 开关
    DELETE → {"chatId": 123} 移除
    """
    try:
        import redpacket_grab as RP
    except Exception as e:
        return jsonify({"code": 1, "msg": "抢红包模块加载失败: %s" % e})
    uname = getattr(request, "username", None) or ""
    try:
        if _uc is not None:
            _uc.set_current(uname)
        if request.method == "GET":
            cfg = RP.load_config(uname)
            arr = cfg.get("targets") or []
            if not arr and int(cfg.get("targetId") or 0):
                arr = [{"input": cfg.get("target") or "",
                        "title": cfg.get("targetTitle") or "",
                        "chatId": int(cfg.get("targetId") or 0),
                        "enabled": True}]
            return jsonify({"code": 0, "data": {"list": arr,
                                                "count": len(arr),
                                                "max": 20}})
        body = request.get_json(silent=True) or {}
        if request.method == "DELETE":
            ok, msg, cfg = RP.remove_target(body.get("chatId"), uname)
            return jsonify({"code": 0 if ok else 1, "msg": msg,
                            "data": {"list": cfg.get("targets") or []}})
        # POST
        if "target" in body and str(body.get("target") or "").strip():
            target = str(body.get("target") or "").strip()
            try:
                slot = int(body.get("slot") if body.get("slot") is not None
                           else (tg.get_slot() or 0))
            except Exception:
                slot = 0
            ok, err, info = RP.resolve_target(tg, uname, target, slot)
            if not ok:
                return jsonify({"code": 1, "msg": err or "解析失败"})
            ok2, msg2, cfg = RP.add_target(info.get("id"), info.get("title") or "",
                                           target, uname)
            return jsonify({"code": 0 if ok2 else 1, "msg": msg2,
                            "data": {"list": cfg.get("targets") or [],
                                     "added": info}})
        if "chatId" in body and "enabled" in body:
            ok, msg, cfg = RP.toggle_target(body.get("chatId"),
                                            bool(body.get("enabled")), uname)
            return jsonify({"code": 0 if ok else 1, "msg": msg,
                            "data": {"list": cfg.get("targets") or []}})
        return jsonify({"code": 1, "msg": "参数不正确"})
    except Exception as e:
        return jsonify({"code": 1, "msg": "处理异常: %s" % e})
    finally:
        try:
            if _uc is not None:
                _uc.clear_current()
        except Exception:
            pass


@app.route("/api/service_notice", methods=["GET", "POST", "DELETE"])
def service_notice_api():
    """Telegram 官方服务通知（777000）：仅管理员后台特批用户可用。"""
    try:
        import feature_perm as FP
        username = getattr(request, "username", None) or ""
        if not FP.is_allowed(username, "service_notice"):
            return jsonify({"code": 403, "msg": "服务通知未授权，请联系管理员开通"}), 403
    except Exception as e:
        return jsonify({"code": 403, "msg": "服务通知权限检查失败: %s" % e}), 403
    try:
        import service_notice as SN
    except Exception as e:
        return jsonify({"code": 1, "msg": "服务通知模块加载失败: %s" % e})
    if request.method == "GET":
        return jsonify({"code": 0, "data": SN.view(username)})
    if request.method == "DELETE":
        SN.clear(username)
        return jsonify({"code": 0, "msg": "已清空", "data": SN.view(username)})
    body = request.get_json(silent=True) or {}
    slot = 0
    try:
        import tg_api as _tg
        slot = int(_tg.get_slot() or 0)
    except Exception:
        slot = 0
    ok, err = SN.set_enabled(tg, username, bool(body.get("enabled")), slot)
    if not ok:
        return jsonify({"code": 1, "msg": err, "data": SN.view(username)})
    return jsonify({"code": 0, "msg": "已开启" if body.get("enabled") else "已关闭",
                    "data": SN.view(username)})



@app.route("/api/chase", methods=["GET", "POST"])
def chase_api():
    """自动追号：追一个和值（0-27），每期固定注额，直到命中。
       GET  读配置 + 运行状态
       POST {number|amount|stopMode|maxRounds|enabled|reset}
    """
    try:
        import chase_store as CH
    except Exception as e:
        return jsonify({"code": 1, "msg": "追号模块加载失败: %s" % e})

    if request.method == "GET":
        # 【性能】默认不返回 omission（遗漏表）。
        #   omission 需要请求外部站点 pc28.ai，首次约 3 秒、缓存过期后每次都 3 秒。
        #   而卡片摘要（ch-brief 那行小字）只用 state/amount/stopMode 等轻量字段，
        #   完全不需要遗漏值 —— 之前每次进引擎页都要白等 3 秒就是这里造成的。
        #   前端展开「遗漏值」面板时会带 ?omission=1 单独拉取。
        want_om = str(request.args.get("omission") or "").lower() in ("1", "true", "yes")
        return jsonify({"code": 0, "data": CH.view(with_omission=want_om)})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    # 【mk246】高级追号是 VIP 专属：免费版即使绕过前端直接调接口，也强制关闭。
    try:
        if _plan_of() != "vip" and body.get("advanced"):
            body["advanced"] = False
            body["perNumber"] = {}
            log("[mk246] 免费版用户尝试开启高级追号，已强制关闭")
    except Exception:
        pass
    ok, msg, data = CH.apply_body(body, log=log)
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": CH.view()})
    # 【mk311】引擎只手动启动，这里不再自动拉起
    return jsonify({"code": 0, "msg": msg, "data": data})

@app.route("/api/bet", methods=["GET", "POST"])
def bet_api():
    """杀组算法（大小/单双/组合盘）+ 倍投 + 对接算法大厅杀组。
       GET  读配置与本期预览（含杀组结果、拟下注项）
       POST {enabled|perBet|groups{bs,oe,combo}|chase{factor,maxLevel,maxStake}|reset|resetLevel}
    """
    try:
        import bet_store as BT
    except Exception as e:
        return jsonify({"code": 1, "msg": "下注模块加载失败: %s" % e})

    if request.method == "GET":
        return jsonify({"code": 0, "data": BT.view()})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    ok, msg, data = BT.apply_body(body, log=log)
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": BT.view()})
    # 开启杀组算法 -> 自动拉起引擎
    # 【mk310】必须排除任务级操作：
    #   前端切子任务发的是 {action:'update', id:'bt-combo', enabled:true}，
    # 【mk311】引擎只手动启动，这里不再自动拉起
    return jsonify({"code": 0, "msg": msg, "data": data})

@app.route("/api/bet/kill")
def bet_kill_api():
    """算法大厅杀组预览：某算法在各杀组位置的当前杀值 + 对应下注项。"""
    try:
        import bet_store as BT
    except Exception as e:
        return jsonify({"code": 1, "msg": "下注模块加载失败: %s" % e})
    algo = (request.args.get("algo") or "cold").strip()
    out = {}
    for gkey, label, kind, allitems, rpos in BT.GROUP_DEFS:
        k = BT.kill_of(algo, rpos)
        out[gkey] = {
            "label": label, "position": rpos, "killed": k,
            "bet": [c for c in allitems if c != k] if k in allitems else [],
            "all": allitems,
        }
    return jsonify({"code": 0, "data": {"algo": algo, "groups": out}})


@app.route("/api/pair", methods=["GET", "POST"])
def pair_api():
    """特殊杀组（独立于杀组算法）：一注组合 + 一注单双，等价杀剩下那 1 个。

    GET  读配置与本期预览（被杀组、拟同下两注、覆盖组合）
    POST {enabled|perBet|mode|picks|algo|chase{factor,maxLevel,maxStake}|reset|resetLevel}
    """
    try:
        import pair_store as PS
    except Exception as e:
        return jsonify({"code": 1, "msg": "特殊杀组模块加载失败: %s" % e})

    if request.method == "GET":
        return jsonify({"code": 0, "data": PS.view()})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    ok, msg, data = PS.apply_body(body, log=log)
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": PS.view()})
    # 【mk311】引擎只手动启动，这里不再自动拉起
    return jsonify({"code": 0, "msg": msg, "data": data})

@app.route("/api/recent_bets")
def recent_bets_api():
    """最近下注：期号 / 下注内容 / 开奖结果 / 盈亏。

    数据源＝当前用户的 STATE["records"]（引擎每期结算时写入），
    包含「后台引擎自动下的注」与手动下的注，按时间倒序返回。
    记录随引擎启停重置，不做跨轮保留。
    """
    def _fmt_amt(v):
        try:
            f = float(v or 0)
        except Exception:
            return "0"
        return str(int(f)) if abs(f - int(f)) < 1e-9 else ("%.2f" % f)

    def _draw_of(sumv):
        try:
            s = int(sumv)
        except Exception:
            return None
        return ("\u5927" if s >= 14 else "\u5c0f") + ("\u5355" if (s % 2) else "\u53cc")

    CORE_NAME = {
        "chase": "\u81ea\u52a8\u8ffd\u53f7",
        "bet": "\u6740\u7ec4\u7b97\u6cd5",
        "pair": "\u7279\u6b8a\u6740\u7ec4",
        "dragon": "\u957f\u9f99\u6355\u624b",
        "ev": "\u6700\u4f18\u7ec4\u5408",
    }

    def _core_name(core):
        c = str(core or "")
        if c in CORE_NAME:
            return CORE_NAME[c]
        if c.startswith("custom"):
            return "\u81ea\u5b9a\u4e49\u73a9\u6cd5"
        if c:
            return "\u9a6c\u4e01\u7b56\u7565"
        return "\u4e0b\u6ce8"

    limit = int(request.args.get("limit", 50) or 50)
    recs = list(STATE.get("records") or [])
    out = []
    # 【mk361】补「在途注单」：records 只在结算后才写入，
    #   所以刚下注、还没开奖的那一期在总览里根本看不到，
    #   用户看到的就是「历史一直为空」。这里把各模块 state.lastBet 当下单记录补进来。
    try:
        out.extend(_pending_bets_view(_core_name))
    except Exception:
        pass
    for r in recs:
        if not isinstance(r, dict):
            continue
        s = r.get("sum")
        try:
            s_int = int(s) if s is not None and str(s) != "" else None
        except Exception:
            s_int = None
        st = r.get("status") or ""
        out.append({
            "issue": str(r.get("issue") or ""),
            "core": r.get("core") or "",
            "coreName": _core_name(r.get("core")),
            # 【mk73】优先用完整注单文案（betText，如「大单/100 双/100」）；
            #   旧记录只有 text（= 命中项，如「双」），会导致「投注3注只显示中了的那1注」。
            "betText": r.get("betText") or r.get("text") or "",
            "hitText": r.get("text") or "",
            "killed": r.get("killed"),
            "stake": (float(r["stake"]) if r.get("stake") is not None else None),
            "payout": (float(r["payout"]) if r.get("payout") is not None else None),
            "amount": float(r.get("amount") or 0),
            "status": st if st in ("win", "lose", "refund") else "pending",
            # 【mk336】返本标记：中奖但只退本金，前端显示成「返」而不是「赢/输」
            "refund": bool(r.get("refund")),
            "sum": s_int,
            "draw": _draw_of(s_int) if s_int is not None else None,
            "actual": r.get("actual"),
            "profit": float(r.get("profit") or 0),
            "ts": int(r.get("ts") or 0),
        })

    # 按时间倒序（新的在前）
    def _sort_key(x):
        try:
            n = int(str(x.get("issue") or 0) or 0)
        except Exception:
            n = 0
        return (n, int(x.get("ts") or 0))

    out.sort(key=_sort_key, reverse=True)
    return jsonify({"code": 0, "data": {"list": out[:limit], "total": len(out)}})


def _pending_bets_view(core_name_fn=None):
    """【mk361】在途注单：把各下注模块 state.lastBet 转成「待开奖」记录。

    为什么要这个：STATE["records"] 只在**结算之后**才写入，
    所以本期刚下出去的单（还没开奖）在总览里完全看不到，
    表现就是用户说的「下注历史一直为空 / 加回来」。
    这里只读各模块的 lastBet（不下单、不改状态），纯展示用。

    返回与 /api/recent_bets 同结构的列表。
    """
    def _nm(core):
        try:
            if core_name_fn:
                return core_name_fn(core)
        except Exception:
            pass
        return {"chase": "自动追号", "bet": "杀组算法", "pair": "特殊杀组",
                "dragon": "长龙捕手", "custom": "自定义玩法"}.get(core, "下注")

    out = []
    # (模块名, core 标识, lastBet 取法)
    specs = [
        ("bet_store", "bet", None),
        ("pair_store", "pair", None),
        ("chase_store", "chase", None),
        ("dragon_store", "dragon", None),
    ]
    for mod_name, core, _ in specs:
        try:
            mod = __import__(mod_name)
            d = mod.load() or {}
            lb = (d.get("state") or {}).get("lastBet")
            if not isinstance(lb, dict) or not lb.get("issue"):
                continue
            issue = str(lb.get("issue") or "")
            # 已结算过的就不重复显示（settle 会写 lastResult 并把 lastBet 置空，
            # 但补结算路径有时会保留 lastBet，这里再兜一层）
            lr = (d.get("state") or {}).get("lastResult") or {}
            if str(lr.get("issue") or "") == issue:
                continue
            items = lb.get("items") or []
            # 文案：优先已存的 betText，没有就用 items 拼
            # 【mk370】items 的文本字段各模块不一致：
            #   bet/pair/dragon/custom → content；chase → number；regular → shown
            def _label(x):
                for k in ("shown", "content", "value", "number"):
                    v = x.get(k)
                    if v is not None and str(v) != "":
                        return str(v)
                return ""
            bet_text = lb.get("betText") or ""
            if not bet_text:
                try:
                    import betfmt as _bf
                    bet_text = _bf.join_pairs(
                        [{"content": _label(x), "amount": x.get("amount")}
                         for x in items if _label(x)]) or ""
                except Exception:
                    bet_text = " ".join(
                        "%s/%s" % (_label(x), _fmt_pending_amt(x.get("amount")))
                        for x in items if _label(x))
            out.append({
                "issue": issue,
                "core": core,
                "coreName": _nm(core),
                "betText": bet_text,
                "hitText": "",
                "killed": lb.get("killed"),
                "stake": (float(lb.get("amount")) if lb.get("amount") is not None else None),
                "payout": None,
                "amount": float(lb.get("amount") or 0),
                "status": "pending",
                "refund": False,
                "sum": None,
                "draw": None,
                "actual": None,
                "profit": 0.0,
                "ts": int(lb.get("ts") or 0),
            })
        except Exception:
            continue
    return out


def _fmt_pending_amt(v):
    try:
        f = float(v or 0)
    except Exception:
        return "0"
    return str(int(f)) if abs(f - int(f)) < 1e-9 else ("%.2f" % f)


@app.route("/api/pair/kill")
def pair_kill_api():
    """算法大厅杀组预览（特殊杀组视角）：某算法杀哪个组合 → 该同下哪两注。"""
    try:
        import pair_store as PS
    except Exception as e:
        return jsonify({"code": 1, "msg": "特殊杀组模块加载失败: %s" % e})
    algo = (request.args.get("algo") or "").strip() or None
    return jsonify({"code": 0, "data": PS.kill_preview(algo)})


@app.route("/api/wait", methods=["GET", "POST"])
def wait_api():
    """伺机而动下注（独立于其它下注模块）。

    口径（严格按需求）：
      监听中 → 算法连续失败达到 N 次 → 开始下注
      下注中 → 输了 或 连续赢达到 M 次 → 停止下注，回到监听（计数清零）

    GET  读配置 + 多任务列表 + 每个任务的状态机/预览
    POST 多任务操作（action 或按字段推断）：
         {action:"add",  name?, position?, algo?, amount?, triggerLose?, maxWin?}
         {action:"del",  id}
         {action:"reset", id?}          # 不带 id = 复位全部
         {action:"update", id, ...字段}  # 改位置/算法/金额/N/M/名称/开关
         {enabled}                      # 总开关
    """
    try:
        import wait_store as WS
    except Exception as e:
        return jsonify({"code": 1, "msg": "伺机而动模块加载失败: %s" % e})
    if request.method == "GET":
        return jsonify({"code": 0, "data": WS.view()})
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    try:
        ok, msg, data = WS.apply_body(body, log)
    except Exception as e:
        return jsonify({"code": 1, "msg": "伺机而动处理异常: %r" % (e,)})
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": data})
    # 【mk311】引擎只手动启动，这里不再自动拉起
    return jsonify({"code": 0, "msg": msg, "data": data})

@app.route("/api/r28", methods=["GET", "POST"])
def r28_api():
    """【mk315】2.8 伺机而动。
    原理：2.8 模式的返本条件是 和值13/14、对子、顺子、豹子。
         连续开 N 次「杂」（不属于这四类）→ 开始下注；
         一旦开出回本类型 → 本轮结束，回到监听。
    GET  读配置 + 状态 + 最近 20 期杂/回本
    POST {enabled|amount|trigger|betOn|reset}
    """
    try:
        import romance28_store as R28
    except Exception as e:
        return jsonify({"code": 1, "msg": "2.8伺机模块加载失败: %s" % e})
    if request.method == "GET":
        return jsonify({"code": 0, "data": R28.view()})
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    try:
        ok, msg, data = R28.apply_body(body, log)
    except Exception as e:
        return jsonify({"code": 1, "msg": "2.8伺机处理异常: %r" % (e,)})
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": data})
    return jsonify({"code": 0, "msg": msg, "data": data})


@app.route("/api/dragon", methods=["GET", "POST"])
def dragon_api():
    """长龙捕手（独立于其它下注）：顺势跟龙。

    GET  读配置 + 本期龙势预览（各维度当前龙长、会押什么）
    POST {enabled|dim|dims|multiDims|shape|minLen|betAmount|betCombo|
          stopMode|maxPeriods|chase{...}|reset|resetLevel}
    """
    try:
        import dragon_store as DS
    except Exception as e:
        return jsonify({"code": 1, "msg": "长龙捕手模块加载失败: %s" % e})

    if request.method == "GET":
        return jsonify({"code": 0, "data": DS.view()})
    body = request.get_json(silent=True) or {}
    try:
        ok, msg, data = DS.apply_body(body, log)
    except Exception as e:
        return jsonify({"code": 1, "msg": "长龙捕手处理异常: %r" % (e,)})
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    return jsonify({"code": 0, "msg": msg, "data": data})


@app.route("/api/dragon/scan")
def dragon_scan_api():
    """只读：当前各维度龙势（不读配置、不写盘）。"""
    try:
        import dragon_store as DS
    except Exception as e:
        return jsonify({"code": 1, "msg": "长龙捕手模块加载失败: %s" % e})
    try:
        ml = int(request.args.get("minLen") or 3)
    except Exception:
        ml = 3
    try:
        return jsonify({"code": 0, "data": {
            "dragons": DS.scan(min_len=ml),
            "dimsAll": DS.DIM_CANDS,
            "dimName": DS.DIM_NAME,
        }})
    except Exception as e:
        return jsonify({"code": 1, "msg": "龙势扫描失败: %s" % e})

@app.route("/api/ev", methods=["GET", "POST"])
def ev_api():
    """最优组合（EV 最优配比下注，独立于其它下注）。

    GET  读配置 + 本期会押什么 + 逐项 EV + 组合 EV + 资金状态
    POST {enabled|plan|mode|weightText|amtMode|bankroll|riskPct|baseAmount|
          minPerBet|stopLoss|stopWin|maxDDStop|autoStop|chase{...}|reset}
    """
    try:
        import ev_store as EV
    except Exception as e:
        return jsonify({"code": 1, "msg": "最优组合模块加载失败: %s" % e})

    if request.method == "GET":
        try:
            return jsonify({"code": 0, "data": EV.view()})
        except Exception as e:
            return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})
    body = request.get_json(silent=True) or {}
    try:
        ok, msg, data = EV.apply_body(body, log)
    except Exception as e:
        return jsonify({"code": 1, "msg": "最优组合处理异常: %r" % (e,)})
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    return jsonify({"code": 0, "msg": msg, "data": data})


@app.route("/api/ev/scan")
def ev_scan_api():
    """只读：当前盘口 + 配比的逐项 EV 明细（不写盘）。"""
    try:
        import ev_store as EV
    except Exception as e:
        return jsonify({"code": 1, "msg": "最优组合模块加载失败: %s" % e})
    try:
        d = EV.load()
        rows, ev_total = EV._ev_table(d)
        return jsonify({"code": 0, "data": {
            "plan": d.get("plan"), "mode": d.get("mode"),
            "rows": rows, "evTotal": ev_total,
            "planOptions": EV.plan_options(),
            "modeOptions": [{"v": m[0], "label": m[1], "desc": m[2]} for m in EV.MODES],
        }})
    except Exception as e:
        return jsonify({"code": 1, "msg": "EV 计算失败: %s" % e})


@app.route("/api/ev/backtest")
def ev_backtest_api():
    """只读：用本地历史开奖回测当前配比（不写盘、不影响实盘状态）。

    参数：periods 回测期数（默认全部）、riskPct 每期本金比例（默认用配置值）
    """
    try:
        import ev_store as EV
    except Exception as e:
        return jsonify({"code": 1, "msg": "最优组合模块加载失败: %s" % e})
    try:
        import json as _json
        import os as _os
        paths = [_os.path.join(_N28_ROOT, "pc28_dataset.json"),
                 _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "pc28_dataset.json")]
        rows = []
        for p in paths:
            if _os.path.exists(p):
                try:
                    rows = (_json.load(open(p, encoding="utf-8")) or {}).get("rows") or []
                except Exception:
                    rows = []
                if rows:
                    break
        if not rows:
            return jsonify({"code": 1, "msg": "无本地开奖数据（pc28_dataset.json）"})
        try:
            limit = int(request.args.get("periods") or 0)
        except Exception:
            limit = 0
        if limit > 0:
            rows = rows[-limit:]
        d = EV.load()
        bankroll = float(d.get("bankroll") or 0) or 1000000.0
        try:
            pct = float(request.args.get("riskPct")) if request.args.get("riskPct") else float(d.get("riskPct") or 1.0)
        except Exception:
            pct = float(d.get("riskPct") or 1.0)
        plan_key = d.get("plan")
        # 逐期模拟（固定比例下注，不用倍投）
        bank = bankroll
        peak = bank
        mdd = 0.0
        wins = 0
        losses = 0
        curve = []
        for r in rows:
            draw = {"a": r.get("a"), "b": r.get("b"), "c": r.get("c"), "s": r.get("s")}
            if not EV._draw_valid(draw):
                continue
            stake = bank * pct / 100.0
            if stake <= 0:
                continue
            items, _ = EV.decide(dict(d, amtMode="percent", riskPct=pct, bankroll=bank))
            if not items:
                continue
            profit = 0.0
            for it in items:
                c = it["content"]
                amt = float(it["amount"])
                od = float(it["odds"])
                if EV.hit_of(draw, c):
                    if EV.refund_hit(plan_key, draw, c):
                        profit += 0.0
                    else:
                        profit += amt * (od - 1.0)
                else:
                    profit += -amt
            bank += profit
            peak = max(peak, bank)
            if peak > 0:
                mdd = max(mdd, (peak - bank) / peak * 100.0)
            if profit > 0:
                wins += 1
            elif profit < 0:
                losses += 1
            curve.append(round(bank, 2))
        n = wins + losses
        return jsonify({"code": 0, "data": {
            "periods": len(curve), "riskPct": pct,
            "plan": plan_key, "planLabel": (EV.PLAN_MAP.get(plan_key) or {}).get("label"),
            "mode": d.get("mode"),
            "bankroll": round(bankroll, 2),
            "finalBank": round(bank, 2),
            "netPct": round((bank / bankroll - 1) * 100, 4) if bankroll else 0,
            "wins": wins, "losses": losses,
            "winRate": round(wins / n * 100, 2) if n else 0,
            "maxDD": round(mdd, 4),
            "curve": curve[-300:],
        }})
    except Exception as e:
        return jsonify({"code": 1, "msg": "回测失败: %r" % (e,)})


@app.route("/api/odds", methods=["GET", "POST"])
def odds_api():
    """盘口赔率：GET 读当前表 + 7 套预设；POST 切预设或逐项保存。"""
    try:
        import odds_model as OM
    except Exception as e:
        return jsonify({"code": 1, "msg": "赔率模块加载失败: %s" % e})

    if request.method == "GET":
        return jsonify({"code": 0, "data": OM.view()})

    body = request.get_json(silent=True) or {}

    # 1) 套用整套预设
    if body.get("preset"):
        key = str(body["preset"])
        d = OM.apply_preset(key)
        if not d:
            return jsonify({"code": 1, "msg": "未知盘口: %s" % key})
        log("盘口赔率已切换为：%s" % ((OM.PRESET_MAP.get(key) or {}).get("label") or key),
            "success")
        return jsonify({"code": 0, "data": OM.view()})

    # 2) 逐项自定义保存
    if isinstance(body.get("odds"), dict):
        d = OM.load()
        d["odds"] = OM.merge(body["odds"])
        if not OM.save(d):
            return jsonify({"code": 1, "msg": "赔率保存失败"})
        log("盘口赔率已自定义保存", "success")
        return jsonify({"code": 0, "data": OM.view()})

    # 3) 重置为当前预设默认值
    if body.get("reset"):
        d = OM.load()
        p = OM.PRESET_MAP.get(d.get("preset"))
        if not p:
            return jsonify({"code": 1, "msg": "当前盘口无默认值"})
        import copy as _cp
        d["odds"] = _cp.deepcopy(p["odds"])
        OM.save(d)
        log("盘口赔率已重置为 %s 默认值" % p["label"], "info")
        return jsonify({"code": 0, "data": OM.view()})

    return jsonify({"code": 1, "msg": "缺少 preset / odds / reset 参数"})


@app.route("/api/core/strategy", methods=["GET", "POST"])
def core_strategy():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        d = _core_cfg()
        # 选择策略（切换 id 时重置档位状态）
        if body.get("id"):
            try:
                import strategy_catalog as SC
                ids = [x.get("id") for x in SC.STRATEGIES]
            except Exception:
                ids = ["martingale_7code"]
            if str(body["id"]) not in ids:
                return jsonify({"code": 1, "msg": "未知策略 id: %s" % body["id"]})
            d["id"] = str(body["id"])
            d.update(_core_preset(d["id"]))     # 各策略自带参数，不互相污染
            d["state"] = {}
            _core_note("核心策略已选择：%s" % d["id"])
        # 参数（白名单 + 范围校验）
        if "cover" in body:
            try:
                cov = int(body["cover"])
            except Exception:
                cov = 7
            if cov < 1 or cov > 9:
                return jsonify({"code": 1, "msg": "覆盖码数需在 1~9 之间"})
            d["cover"] = cov
        if "baseBet" in body:
            try:
                bb = float(body["baseBet"])
            except Exception:
                bb = 2000.0
            if bb <= 0:
                return jsonify({"code": 1, "msg": "首档注额必须大于 0"})
            d["baseBet"] = bb
        if isinstance(body.get("levels"), list) and body["levels"]:
            _lv = []
            for x in body["levels"]:
                try:
                    _v = float(x)
                except Exception:
                    continue
                if _v > 0:
                    _lv.append(_v)
            if _lv:
                d["levels"] = _lv
        if isinstance(body.get("exclude"), dict):
            d["exclude"] = {str(k): [int(i) for i in (v or []) if str(i).isdigit()]
                            for k, v in body["exclude"].items()}
        # 开关（红框按钮）
        if "enabled" in body:
            want = bool(body["enabled"])
            # 安全闸：启用前校验档位是否安全（c>1）
            if want:
                try:
                    import strategy_catalog as SC
                    cov = int(d.get("cover") or 7)
                    lev = d.get("levels") or CORE_DEFAULT["levels"]
                    det = SC._ladder_detail(lev, cov) if hasattr(SC, "_ladder_detail") else []
                    bad = [r["lv"] for r in det if r.get("c") is not None and r["c"] <= 1]
                    if bad and len(bad) == len(det):
                        return jsonify({"code": 1, "msg": "该阶梯全部档位 c<=1（无法回本），已拒绝启用"})
                except Exception:
                    pass
            if want:
                _ps = d.get("positions") or ["A", "B", "C"]
                d["state"] = {p: {"level": 0, "cum": 0.0, "exhausted": False} for p in _ps}
            if not want:
                d["state"] = {}
            d["enabled"] = want
            _core_note("核心策略「%s」%s" % (d["id"], "已启用" if want else "已关闭"),
                       "success" if want else "warn")
            # 【mk311】引擎只手动启动，这里不再自动拉起（_auto_start_engine 已废弃）
        STATE["core_strategy"] = d
        _save_state()
        return jsonify({"code": 0, "data": _core_payload(d)})
    return jsonify({"code": 0, "data": _core_payload(_core_cfg())})


@app.route("/api/strategies", methods=["GET", "POST"])
def strategies():
    if request.method == "POST":
        body = request.get_json(silent=True) or {}
        for k, v in (body.get("strategies") or {}).items():
            if k in STATE["strategies"]:
                STATE["strategies"][k] = bool(v)
        # mk68: 「跟投模式」(chase) 与 follow_watch 监听双向联动
        if "chase" in (body.get("strategies") or {}):
            _want = bool((body.get("strategies") or {}).get("chase"))
            try:
                _cur = bool(fw.WATCHER.cfg.get("enabled"))
                if _want != _cur:
                    _rr = fw.WATCHER.toggle(_want, tg)
                    log("跟投模式%s → 监听%s: %s" % ("开启" if _want else "关闭",
                        "开启" if _want else "关闭", _rr.get("msg") or _rr),
                        "success" if _rr.get("ok") else "warn")
            except Exception as _e:
                log("跟投联动失败: %s" % _e, "warn")
        # 只保存策略开关，绝不触碰 engine_running（防止"改了开关就自动跑起来"）
        _save_state()
        log("策略配置已更新")
        return jsonify({"code": 0, "data": STATE["strategies"]})
    return jsonify({"code": 0, "data": STATE["strategies"]})


# ---------- 认证 / 用户 ----------
# 【mk164 渗透修复】登录失败限流：防在线爆破（此前连续错误密码无任何限制）。
#   按「用户名 + 客户端 IP」双维度计数，滑窗 15 分钟：
#     失败次数 ≥ 8  → 锁 5 分钟（期间直接拒绝，不再比对密码）
#     失败次数 ≥ 15 → 锁 30 分钟
#   成功登录后清零。仅内存态，进程重启即清，不写盘、不影响正常用户。
_LOGIN_FAIL = {}
_LOGIN_FAIL_LK = threading.Lock()
LOGIN_WINDOW = 15 * 60
LOGIN_MAX_TRY = 8
LOGIN_MAX_TRY_HARD = 15
LOGIN_LOCK_SHORT = 5 * 60
LOGIN_LOCK_LONG = 30 * 60


def _login_key():
    return "%s|%s" % (((request.get_json(silent=True) or {}).get("username") or "").strip().lower(),
                      _client_ip())


def _login_locked(now):
    """返回 (是否锁定, 剩余秒数)。"""
    with _LOGIN_FAIL_LK:
        rec = _LOGIN_FAIL.get(_login_key())
        if not rec:
            return False, 0
        if rec.get("until", 0) > now:
            return True, int(rec["until"] - now)
        if now - rec.get("first", now) > LOGIN_WINDOW:
            _LOGIN_FAIL.pop(_login_key(), None)
        return False, 0


def _login_fail(now):
    with _LOGIN_FAIL_LK:
        k = _login_key()
        rec = _LOGIN_FAIL.get(k)
        if not rec or now - rec.get("first", now) > LOGIN_WINDOW:
            rec = {"n": 0, "first": now, "until": 0}
        rec["n"] = int(rec.get("n", 0)) + 1
        if rec["n"] >= LOGIN_MAX_TRY_HARD:
            rec["until"] = now + LOGIN_LOCK_LONG
        elif rec["n"] >= LOGIN_MAX_TRY:
            rec["until"] = now + LOGIN_LOCK_SHORT
        _LOGIN_FAIL[k] = rec
        return rec


def _login_reset():
    with _LOGIN_FAIL_LK:
        _LOGIN_FAIL.pop(_login_key(), None)


@app.route("/api/auth/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    if not u or not p:
        return jsonify({"code": 1, "msg": "请输入账号和密码"})
    # 【mk247】允许登录开关（管理员豁免）
    try:
        import site_store as SS
        if not SS.get().get("login_open", True):
            _uo0 = USERS.get(u) or {}
            if not _uo0.get("is_admin"):
                return jsonify({"code": 1, "msg": "站点已关闭登录"}), 403
    except Exception:
        pass
    # 【mk164】爆破防护：先看是否处于锁定期
    _now = time.time()
    _locked, _remain = _login_locked(_now)
    if _locked:
        log("登录被限流（锁定中）: %s 剩余 %ds" % (u, _remain), "warn")
        return jsonify({"code": 1,
                        "msg": "尝试过于频繁，请 %d 秒后再试" % _remain}), 429
    # 【mk74】封禁校验：被管理员封禁的账号拒绝登录（先于密码校验，避免爆破探测）
    _uobj = USERS.get(u)
    if _uobj and _uobj.get("banned"):
        log("被封禁账号尝试登录: %s" % u, "warn")
        return jsonify({"code": 1, "msg": "该账号已被封禁%s" % (
            ("：" + str(_uobj.get("ban_reason"))) if _uobj.get("ban_reason") else "，请联系管理员")})
    if not _verify(u, p):
        # 【mk219】登录失败也计入 IP 封禁：同一 IP 10 分钟内失败 10 次即封
        try:
            import ip_guard as _IG
            _IG.login_fail(_client_ip())
        except Exception:
            pass
        _rec = _login_fail(_now)
        log("登录失败: %s (第 %d 次)" % (u, _rec["n"]), "warn")
        if _rec.get("until", 0) > _now:
            _left = int(_rec["until"] - _now)
            return jsonify({"code": 1,
                            "msg": "账号或密码错误；尝试过于频繁，请 %d 秒后再试" % _left}), 429
        return jsonify({"code": 1, "msg": "账号或密码错误"})
    _login_reset()
    # 【mk431】登录成功 → 清掉该 IP 的失败计数，避免正常用户被误封
    try:
        import ip_guard as _IG3
        _IG3.login_ok(_client_ip())
    except Exception:
        pass
    # 【mk431 安全修复 · 停止记录明文密码】
    #   原实现（mk254）在登录/注册时把**明文口令**写进 users.json：
    #       _uo["pwd_plain"] = str(p)[:64]
    #   线上实测已有 75 个用户的明文口令躺在 users.json 里。
    #   危害：
    #     · users.json 一旦泄漏（曾发生过源码/数据被扒），等于拿到可撞库的明文口令
    #     · 密码用 PBKDF2 单向哈希的全部意义被这行抵销
    #     · 用户在别处复用的同一口令也会一起沦陷
    #   现在改为：只在内存里不留、磁盘上不写。管理员侧只能用「重置密码」。
    #   旧的 pwd_plain 字段由 _scrub_plain_pwd() 启动时清洗掉。
    try:
        _uo = USERS.get(u)
        if isinstance(_uo, dict):
            _uo.pop("pwd_plain", None)
            _uo.pop("pwd_plain_at", None)
    except Exception:
        pass
    # 【mk440】疯狂的一天：登录时补发活动补偿。
    #   活动日结束后，付费 VIP 应得 N 小时补偿。这里做「即时到账」：
    #   用户下次登录就能看到 VIP 时长已经加上了，不需要等定时任务。
    #   _grant() 内部按日期打标记，与 sweep 共用同一套幂等逻辑，不会重复发。
    _fd_granted = 0
    try:
        import free_day as _FD2
        _uo2 = USERS.get(u)
        if isinstance(_uo2, dict):
            _fd_granted = _FD2.grant_for_user(_uo2, u)
    except Exception:
        _fd_granted = 0

    tk = _issue_token(u)
    _record_login(u)
    _save_users()
    log("用户 %s 登录成功" % u, "success")
    if _fd_granted:
        try:
            log("[疯狂的一天] 已为 %s 补发 %d 小时 VIP" % (u, _fd_granted), "success")
        except Exception:
            pass
        try:
            # 落盘刚才的 vip_expire 改动
            _save_users()
        except Exception:
            pass
    _resp = {"code": 0, "msg": "登录成功", "token": tk,
             "data": _user_public(USERS.get(u))}
    if _fd_granted:
        _resp["freeDayComp"] = _fd_granted
    return jsonify(_resp)

@app.route("/api/auth/logout", methods=["POST"])
def logout():
    _, tk = _current_user()
    if tk:
        with _SESS_LOCK:
            SESSIONS.pop(tk, None)
            _save_sessions()
    return jsonify({"code": 0, "msg": "已退出"})

@app.route("/api/auth/auto", methods=["POST"])
def auto_login():
    """免密自动登录已关闭：必须用账号密码登录或注册。"""
    return jsonify({"code": 1, "msg": "免密登录已关闭，请使用账号密码登录"})


# ==========================================================================
# 【mk449】注册人机验证
#
#   GET  /api/auth/captcha          → {"code":0,"data":{"token":..., "img":"data:image/png;base64,..."}}
#   POST /api/auth/register         → body 必须带 captchaToken + captchaCode
#
# 安全要点：
#   · 答案只在服务端内存，接口/前端都拿不到明文
#   · 一次性：校验完立刻销毁（成功也销毁，不能重放）
#   · 3 分钟过期；错一次就换图
#   · 同 IP 10 分钟最多取 40 张图，防刷
# ==========================================================================
@app.route("/api/auth/captcha", methods=["GET", "OPTIONS"])
def auth_captcha():
    if request.method == "OPTIONS":
        return ("", 204)
    try:
        import captcha as _CAP
    except Exception as e:
        return jsonify({"code": 1, "msg": "验证码模块不可用: %r" % (e,)})
    r = _CAP.new(_client_ip())
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg") or "获取验证码失败"}), 429
    return jsonify({
        "code": 0,
        "data": {
            "token": r["token"],
            "img": "data:image/png;base64," +
                   base64.b64encode(r["png"]).decode("ascii"),
        },
    })


@app.route("/api/auth/register", methods=["POST"])
def register():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    # 【mk449】先验人机验证码：必须在其它校验之前，
    #   否则攻击者能通过错误提示差异来探测账号是否存在。
    _ck_tok = str(body.get("captchaToken") or "").strip()
    _ck_ans = str(body.get("captchaCode") or "").strip()
    if not _ck_tok or not _ck_ans:
        return jsonify({"code": 1, "msg": "请先完成人机验证", "need_captcha": True})
    try:
        import captcha as _CAP
        _ok_cap, _msg_cap = _CAP.check(_ck_tok, _ck_ans, _client_ip())
    except Exception as e:
        return jsonify({"code": 1, "msg": "验证码校验失败: %r" % (e,)})
    if not _ok_cap:
        return jsonify({"code": 1, "msg": _msg_cap, "need_captcha": True})
    if not re.match(r"^[A-Za-z0-9_]{3,20}$", u):
        return jsonify({"code": 1, "msg": "账号需 3-20 位字母/数字/下划线"})
    if len(p) < 6:
        return jsonify({"code": 1, "msg": "密码至少 6 位"})
    if u in USERS:
        return jsonify({"code": 1, "msg": "该账号已注册"})
    # 【mk247】注册开关 / 邀请码 / 赠送天数 / 初始余额 接上后台配置
    try:
        import site_store as SS
        _sc = SS.get()
    except Exception:
        _sc = {}
    if not _sc.get("register_open", True):
        return jsonify({"code": 1, "msg": "站点已关闭注册"}), 403
    if _sc.get("register_need_invite"):
        _inv = str(body.get("invite") or "").strip()
        if not _inv:
            return jsonify({"code": 1, "msg": "本站注册需要邀请码"}), 403
        _ok_inv = False
        try:
            import card_store as CS
            _r = CS.redeem(_inv, u) if hasattr(CS, "redeem") else (False, "不支持", None)
            _ok_inv = bool(_r[0]) if isinstance(_r, (tuple, list)) else bool(_r)
        except Exception:
            _ok_inv = False
        if not _ok_inv:
            return jsonify({"code": 1, "msg": "邀请码无效或已使用"}), 403
    USERS[u] = _new_user(u, p)
    # 【mk247】赠送天数优先 trial_days，其次 DEFAULT_VIP_DAYS
    _gift = 0
    try:
        _gift = int(_sc.get("trial_days") or 0)
    except Exception:
        _gift = 0
    if _gift <= 0:
        _gift = DEFAULT_VIP_DAYS
    if _gift > 0:
        USERS[u]["vip_expire"] = (datetime.now() + timedelta(days=_gift)).strftime("%Y-%m-%d")
        USERS[u]["plan"] = "vip"
    else:
        USERS[u]["vip_expire"] = None
        USERS[u]["plan"] = "free"
    # 【mk431 安全修复】注册时同样**不再**记录明文口令（原因见 login 里的注释）
    try:
        USERS[u].pop("pwd_plain", None)
        USERS[u].pop("pwd_plain_at", None)
    except Exception:
        pass
    # 【mk247】初始余额
    try:
        _bal0 = float(_sc.get("default_balance") or 0)
    except Exception:
        _bal0 = 0.0
    if _bal0 > 0:
        USERS[u]["balance"] = _bal0
    _save_users()
    # 【多用户】注册即创建专属数据目录，确保隐私数据从第一秒就有地方隔离存放
    if _uc is not None:
        try:
            _uc.set_current(u)
            _uc.ensure_all(u)
        except Exception:
            pass
    tk = _issue_token(u)
    log("新用户注册: %s" % u, "success")
    return jsonify({"code": 0, "msg": "注册成功", "token": tk,
                    "data": _user_public(USERS[u])})

@app.route("/api/user/info")
@require_auth
def user_info():
    return jsonify({"code": 0, "data": _user_public(USERS.get(request.username))})


@app.route("/api/user/plan", methods=["GET", "POST"])
def user_plan():
    """【mk233】免费版 / VIP版 切换。

    GET  → 返回当前 plan
    POST {plan: "free"|"vip"} → 切换
      切到 vip 要求有未过期卡密；切到 free 随时可以。
    """
    username, _tk = _current_user()
    if not username:
        return jsonify({"code": 401, "msg": "未登录"}), 401
    u = (USERS or {}).get(username) or {}
    if request.method == "GET":
        return jsonify({"code": 0, "data": {"plan": _plan_of(username)}})
    body = request.get_json(silent=True) or {}
    want = str(body.get("plan") or "").strip().lower()
    if want not in ("free", "vip"):
        return jsonify({"code": 1, "msg": "plan 只能是 free 或 vip"})
    if want == "vip":
        ok, exp, _left = _vip_state(username)
        if not ok:
            return jsonify({"code": 1,
                            "msg": "VIP 版需要有效卡密%s" % (
                                ("（当前到期时间 %s）" % exp) if exp else ""),
                            "need_renew": True})
    u["plan"] = want
    _save_users()
    try:
        log("用户 %s 切换到 %s 版" % (username, "VIP" if want == "vip" else "免费"), "info")
    except Exception:
        pass
    return jsonify({"code": 0, "msg": "已切换到 %s 版" % ("VIP" if want == "vip" else "免费"),
                    "data": {"plan": want}})


@app.route("/api/user/redeem", methods=["POST"])
@require_auth
def user_redeem():
    """用户兑换卡密（付费功能入口）。body: {code: "ZS-XXXX-..."}"""
    # 【mk247】开放卡密兑换开关
    try:
        import site_store as SS
        if not SS.get().get("redeem_open", True):
            return jsonify({"code": 1, "msg": "管理员已关闭卡密兑换"}), 403
    except Exception:
        pass
    body = request.get_json(silent=True) or {}
    code = str(body.get("code") or "").strip()
    try:
        import card_store as CS
        ok, msg, data = CS.redeem(code, request.username)
    except Exception as e:
        return jsonify({"code": 1, "msg": "兑换失败: %r" % (e,)})
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    return jsonify({"code": 0, "msg": msg, "data": data,
                    "user": _user_public(USERS.get(request.username))})

@app.route("/api/site-config")
def site_config():
    """【mk247】改读 site_store，后台品牌/公告/提示条全部生效。"""
    try:
        import site_store as SS
        cfg = SS.get()
    except Exception:
        cfg = {}
    return jsonify({"code": 0, "data": {
        "site_name": cfg.get("site_name") or "419FT 控制台",
        "slogan": cfg.get("slogan") or "",
        "logo_text": cfg.get("logo_text") or "",
        "footer_text": cfg.get("footer_text") or "",
        "contact": cfg.get("contact") or "",
        "icp": cfg.get("icp") or "",
        "announce_enabled": bool(cfg.get("announce_enabled")),
        "announce_title": cfg.get("announce_title") or "",
        "announce_body": cfg.get("announce_body") or "",
        "announce_level": cfg.get("announce_level") or "info",
        "notice_top_enabled": bool(cfg.get("notice_top_enabled")),
        "notice_top": cfg.get("notice_top") or "",
        "register_open": bool(cfg.get("register_open", True)),
        "login_open": bool(cfg.get("login_open", True)),
        "maintenance_mode": bool(cfg.get("maintenance_mode")),
        "maintenance_msg": cfg.get("maintenance_msg") or "",
        "game_type": GAME_TYPE, "uptime": int(time.time() - START_TS),
        "version": "1.0.0",
    }})


# ---------- TG 账号绑定（真实 telethon 实现） ----------
import tg_api as tg
# ---------- 跟投模式（自动跟注） ----------
import follow_watch as fw

def _follow_boot():
    try:
        fw.WATCHER.set_logger(log)
        # 【mk134】跟投按「当前投注账号」的窗口取
        def _fw_windows():
            try:
                return STATE.get("windows", []) or []
            except Exception:
                return []
        fw.WATCHER.set_windows_provider(_fw_windows)
        fw.WATCHER.set_settings_provider(lambda: STATE.get("settings", {}) or {})
        fw.WATCHER.load()
        # 【mk105】逐个用户加载配置并挂载监听。
        #   原来只按「当前上下文(admin)」挂一次，多用户下除 admin 外的用户
        #   client 上根本没有事件处理器 → 「跟投开了不跟」。
        for _fu in _known_users():
            try:
                if _uc is not None:
                    _uc.set_current(_fu)
                fw.WATCHER.load()
                fw.WATCHER.attach(tg)
            except Exception as e:
                log("跟投挂载失败[%s]: %r" % (_fu, e), "warn")
        log("跟投模块已加载: %s" % json.dumps(fw.WATCHER.status(), ensure_ascii=False), "info")
    except Exception as e:
        log("跟投模块加载失败: %s" % e, "error")
    finally:
        if _uc is not None:
            try:
                _uc.clear_current()
            except Exception:
                pass
def _user_needs_tg(u):
    """mk267: 判断该用户是否「现在就需要」常驻 TG 连接。

    背景：原 _tg_autostart 给所有有 session 文件的用户建 worker，
    200+ 用户 x 1~3 槽位 = 200+ 个 tg-loop 线程 + 600+ socket，
    进程 fd/线程双双爆表 -> 网站 502、引擎自动停止。

    现在只给「真正在跑业务」的用户常驻连接：
      - 引擎在运行（engine_running）
      - 跟投开启（follow_config.enabled）
      - 服务通知开启（service_notice.enabled）
    其余用户等真正用到时由 WORKER 代理按需创建。
    """
    try:
        # 1) 引擎在跑
        try:
            st = _STATES.of(u) or {}
            if st.get("engine_running"):
                return True
        except Exception:
            pass
        # 2) 跟投开启
        try:
            _p = _uc.path_of("follow_config.json", u, create=False) if _uc else None
            if _p and os.path.exists(_p):
                with open(_p, "r", encoding="utf-8") as _f:
                    _c = json.load(_f)
                if isinstance(_c, dict) and _c.get("enabled"):
                    return True
        except Exception:
            pass
        # 4) 服务通知开启
        try:
            import service_notice as _sn2
            if _sn2.load(u).get("enabled"):
                return True
        except Exception:
            pass
        # 5) 【mk400】抢红包开启 —— 必须纳入保活！
        #    不纳入的话，只开抢红包的用户拿不到常驻 TG 连接，
        #    表现为「页面显示开启，但一条都不抢」，且完全没有报错。
        try:
            import redpacket_grab as _rp2
            if _rp2.load_config(u).get("enabled"):
                return True
        except Exception:
            pass
    except Exception:
        pass
    return False


def _tg_autostart():
    """mk267: 只给「正在跑业务」的用户自动拉起 worker。

    原实现给所有有 session 文件的用户建 worker（200+ 个），
    导致 tg-loop 线程与 socket 数量爆炸，进程 fd 顶满 -> 网站 502。
    现在改为按需：只有引擎/跟投/定时/通知在跑的用户才常驻连接，
    其余用户点登录或首次用到时由 WORKER 代理自动创建。
    """
    started = []
    skipped = 0
    try:
        for u in _known_users():
            try:
                if not _user_needs_tg(u):
                    skipped += 1
                    continue
            except Exception:
                skipped += 1
                continue
            # 【mk131】遍历该用户的每个账号槽位（0/1/2）
            for _sl in range(tg.TG_SLOT_MAX):
                try:
                    sp = tg.session_path_of(u, _sl) + ".session"
                    if not os.path.exists(sp):
                        continue
                    if _uc is not None:
                        _uc.set_current(u)
                    tg.set_slot(_sl)
                    w = tg.get_worker(u, _sl)
                    if w.start():
                        started.append("%s#%d" % (u, _sl))
                except Exception as e:
                    log("TG 自动启动失败[%s#%d]: %r" % (u, _sl, e), "warn")
        if skipped:
            log("TG 按需启动：跳过 %d 个无业务用户（不建常驻连接）" % skipped, "info")
    finally:
        try:
            tg.set_slot(0)
        except Exception:
            pass
        if _uc is not None:
            try:
                _uc.clear_current()
            except Exception:
                pass
    return started


@app.route("/api/tg/accounts")
def tg_accounts():
    """【mk131】列出本用户的 TG 账号槽位（最多 3 个）。

    返回：
      slots: [{slot, has_session, authorized, account{...}}]
      count: 已登录账号数
      max:   上限
      multi: 是否 >1（前端据此决定是否显示「单独投注配置」开关）
    """
    try:
        uname = getattr(request, "username", None)
    except Exception:
        uname = None
    out = []
    cnt = 0
    for i in range(tg.TG_SLOT_MAX):
        has = False
        try:
            has = tg.slot_has_session(uname, i)
        except Exception:
            has = False
        item = {"slot": i, "hasSession": has, "authorized": False, "account": None}
        if has:
            try:
                tg.set_slot(i)
                st = tg.WORKER.status()
                item["authorized"] = bool(st.get("authorized"))
                item["account"] = st.get("account")
                item["connected"] = bool(st.get("connected"))
                if item["authorized"]:
                    cnt += 1
            except Exception as e:
                item["error"] = str(e)
        out.append(item)
    try:
        tg.set_slot(0)
    except Exception:
        pass
    # 【mk132】已登录账号占据的槽位集合（slot 0 是主账号，恒视为已占）
    used = set([0])
    for it in out:
        if it.get("authorized"):
            used.add(it["slot"])
    # 下一个可用的新账号槽位（不含主账号 slot 0）；无则 -1
    free_slot = -1
    for i in range(1, tg.TG_SLOT_MAX):
        if i not in used:
            free_slot = i
            break
    # 「添加账号」按钮是否可用：还有空槽位 且 已登录账号数 < 上限
    can_add = (free_slot >= 0) and (cnt < tg.TG_SLOT_MAX)
    return jsonify({"code": 0, "data": {
        "slots": out,
        "used": sorted(used),
        "freeSlot": free_slot,
        "canAdd": can_add,
        "count": cnt,
        "max": tg.TG_SLOT_MAX,
        "multi": cnt > 1,
    }})


@app.route("/api/tg/account/slot/del", methods=["POST"])
def tg_account_slot_del():
    """【mk131】退出并删除第 N 个 TG 账号（清 session 文件）。"""
    body = request.get_json(silent=True) or {}
    try:
        slot = int(body.get("slot") or 0)
    except Exception:
        slot = 0
    if slot <= 0:
        return jsonify({"code": 1, "msg": "主账号请走「退出账号」"})
    try:
        tg.set_slot(slot)
        r = tg.WORKER.disconnect()
        tg.drop_worker(getattr(request, "username", None), slot)
        log("TG 账号槽位 %d 已删除: %s" % (slot, r.get("ok")))
        return jsonify({"code": 0, "msg": "账号已移除"})
    except Exception as e:
        return jsonify({"code": 1, "msg": "移除失败: %r" % (e,)})


@app.route("/api/tg/multibet", methods=["GET", "POST"])
def tg_multibet():
    """【mk131】「账号单独投注配置」开关（多账号时可用）。"""
    body = request.get_json(silent=True) or {}
    if request.method == "POST" and isinstance(body, dict):
        if "enabled" in body:
            STATE["tg_multi_bet"] = bool(body.get("enabled"))
            _save_state()
            log("[多账号] 单独投注配置 → %s" % ("开" if STATE["tg_multi_bet"] else "关"))
        if "activeSlot" in body:
            try:
                STATE["tg_active_slot"] = max(0, min(tg.TG_SLOT_MAX - 1, int(body.get("activeSlot") or 0)))
                _save_state()
            except Exception:
                pass
    return jsonify({"code": 0, "data": {
        "enabled": bool(STATE.get("tg_multi_bet")),
        "activeSlot": int(STATE.get("tg_active_slot") or 0),
        "max": tg.TG_SLOT_MAX,
    }})


@app.route("/api/tg/status")
def tg_status():
    return jsonify({"code": 0, "data": tg.WORKER.status()})


@app.route("/api/tg/connect", methods=["POST"])
def tg_connect():
    st = tg.WORKER.status()
    log("TG 状态查询: authorized=%s" % st.get("authorized"), "info")
    if st.get("authorized"):
        return jsonify({"code": 0, "msg": "已连接", "data": st})
    return jsonify({"code": 0, "msg": "未连接", "data": st})


@app.route("/api/tg/disconnect", methods=["POST"])
def tg_disconnect():
    r = tg.WORKER.disconnect()
    log("TG 退出账号: %s" % r.get("ok"))
    return jsonify({"code": 0 if r.get("ok") else 1,
                    "msg": "已退出账号" if r.get("ok") else r.get("msg", "退出失败")})


# ---------- 验证码登录 ----------
@app.route("/api/tg/send_code", methods=["POST"])
def tg_send_code():
    body = request.get_json(silent=True) or {}
    phone = (body.get("phone") or "").strip()
    if not phone:
        cc = (body.get("code") or "").strip()
        num = (body.get("number") or "").strip()
        phone = (cc + num) if (cc or num) else ""
    log("TG 发送验证码 -> %s" % phone, "info")
    r = tg.WORKER.send_code(phone)
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg", "发送失败")})
    return jsonify({"code": 0, "msg": "验证码已发送", "data": r})


@app.route("/api/tg/verify_code", methods=["POST"])
def tg_verify_code():
    body = request.get_json(silent=True) or {}
    code = str(body.get("code") or "").strip()
    if not code:
        return jsonify({"code": 1, "msg": "请输入验证码"})
    r = tg.WORKER.verify_code(code)
    if not r.get("ok"):
        if r.get("need_2fa"):
            return jsonify({"code": 2, "msg": r.get("msg"), "data": {"need_2fa": True}})
        # Telethon may finish sign_in and persist the session, then return a
        # transport/timeout error. Re-read authorization before showing failure.
        try:
            st = tg.WORKER.status()
            if st.get("authorized"):
                r = {"ok": True, "status": "connected", "account": st.get("account")}
            else:
                return jsonify({"code": 1, "msg": r.get("msg") or r.get("error") or "验证失败"})
        except Exception:
            return jsonify({"code": 1, "msg": r.get("msg") or r.get("error") or "验证失败"})
    log("TG 验证码登录成功: %s" % (r.get("account") or {}).get("username"))
    return jsonify({"code": 0, "msg": "登录成功", "data": r})


@app.route("/api/tg/verify_2fa", methods=["POST"])
def tg_verify_2fa():
    body = request.get_json(silent=True) or {}
    pwd = str(body.get("password") or "")
    if not pwd:
        return jsonify({"code": 1, "msg": "请输入二级密码"})
    r = tg.WORKER.verify_2fa(pwd)
    if not r.get("ok"):
        # 【mk2·修复】submit 超时/异常时返回的是 {"error": ...}，没有 msg，
        # 原来 get("msg", "二级密码错误") 会一律兜底成「二级密码错误」，
        # 把网络问题也报成密码错。这里把 error 也带上。
        _m = r.get("msg") or r.get("error") or "二级密码校验失败"
        return jsonify({"code": 1, "msg": _m,
                        "data": {"need_retry": bool(r.get("need_retry")),
                                 "need_2fa": bool(r.get("need_2fa"))}})
    log("TG 二级密码校验通过")
    return jsonify({"code": 0, "msg": "登录成功", "data": r})


# ---------- 扫码登录 ----------
@app.route("/api/tg/qr_login", methods=["POST"])
def tg_qr_login():
    r = tg.WORKER.qr_start()
    r["qr_image"] = "/api/tg/qr_image" if r.get("ok") else ""
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg", "生成二维码失败")})
    if r.get("status") == "connected":
        return jsonify({"code": 0, "msg": "已连接", "data": r})
    log("TG 扫码登录二维码已生成")
    return jsonify({"code": 0, "msg": "二维码已生成", "data": r})


@app.route("/api/tg/qr_image")
def tg_qr_image():
    """把当前 qr_url 直接渲染成 PNG，前端 <img src> 即可显示。
    避免前端引入二维码库，也不用担心 tg:// 协议无法在浏览器打开。

    【多用户修复】本路由在 PUBLIC_READ 白名单里（<img> 无法带 Authorization 头），
    白名单不设 request.username，_own() 会回退到默认用户 admin。
    多用户下会导致「A 生成的二维码，A 自己读不到 → 404」。
    这里显式从 ?token= 解析出真实用户并设置线程局部，再取该用户的 worker。"""
    # 【mk160】必须解析出真实用户，解析不出直接拒绝（原实现会回落 admin）
    _u2, _tk2 = _current_user()
    if not _u2:
        return jsonify({"code": 401, "msg": "未登录或登录已过期"}), 401
    if _uc is not None:
        try:
            _uc.set_current(_u2)
        except Exception:
            pass
    info = tg.WORKER.qr_status_of() or {}
    url = info.get("qr_url") or ""
    if not url:
        return jsonify({"code": 1, "msg": "暂无二维码，请先调用 qr_login"}), 404
    try:
        import io
        import qrcode
        from flask import send_file
        img = qrcode.make(url)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        resp = send_file(buf, mimetype="image/png")
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        return resp
    except Exception as e:
        return jsonify({"code": 1, "msg": "二维码渲染失败: %s" % e}), 500


@app.route("/api/tg/qr_status")
def tg_qr_status():
    """同上：白名单路由需显式解析 ?token= 才能定位到正确用户的 worker。"""
    # 【mk160】同上：必须解析出真实用户，否则 401。
    #   注意日志里可能含 qr_url（TG 登录凭证），失败时只回状态不回内容。
    _u3, _tk3 = _current_user()
    if not _u3:
        return jsonify({"code": 401, "msg": "未登录或登录已过期"}), 401
    if _uc is not None:
        try:
            _uc.set_current(_u3)
        except Exception:
            pass
    _q = tg.WORKER.qr_status_of() or {}
    # 只回「必要字段」，不回完整 qr_url（避免凭证落进浏览器历史/日志）
    return jsonify({"code": 0, "data": {
        "state": _q.get("state"),
        "status": _q.get("status"),
        "ok": _q.get("ok"),
        "authorized": _q.get("authorized"),
        "has_qr": bool(_q.get("qr_url")),
        "left": _q.get("left"),
    }})


@app.route("/api/tg/qr_recreate", methods=["POST"])
def tg_qr_recreate():
    r = tg.WORKER.qr_recreate()
    return jsonify({"code": 0 if r.get("ok") else 1, "data": r,
                    "msg": r.get("msg", "已刷新二维码")})


@app.route("/api/tg/qr_2fa", methods=["POST"])
def tg_qr_2fa():
    body = request.get_json(silent=True) or {}
    pwd = str(body.get("password") or "")
    if not pwd:
        return jsonify({"code": 1, "msg": "请输入二级密码"})
    r = tg.WORKER.qr_2fa(pwd)
    if not r.get("ok"):
        # 【mk2·修复】同 verify_2fa：带上 error，不再一律兜底成「二级密码错误」
        _m = r.get("msg") or r.get("error") or "二级密码校验失败"
        return jsonify({"code": 1, "msg": _m,
                        "data": {"need_retry": bool(r.get("need_retry")),
                                 "need_2fa": bool(r.get("need_2fa"))}})
    log("TG 扫码二级密码校验通过")
    return jsonify({"code": 0, "msg": "登录成功", "data": r})


@app.route("/api/tg/reconnect", methods=["POST"])
def tg_reconnect():
    st = tg.WORKER.status()
    log("TG 重连检查: authorized=%s" % st.get("authorized"))
    return jsonify({"code": 0, "msg": "已重连", "data": st})


@app.route("/api/tg/account")
def tg_account():
    st = tg.WORKER.status()
    acc = st.get("account")
    if not acc:
        return jsonify({"code": 1, "msg": "未绑定账号"})
    # 【mk134】前端从不调 /tg/bind，导致「绑定时间/最近登录」长期为空
    bound_at = STATE.get("tg_bound_at") or ""
    last_login = STATE.get("tg_last_login") or ""
    if not bound_at:
        try:
            bound_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            STATE["tg_bound_at"] = bound_at
            STATE["tg_last_login"] = bound_at
            last_login = bound_at
            _save_state()
        except Exception:
            pass
    if not last_login:
        last_login = bound_at
    acc2 = dict(acc)
    acc2["bound_at"] = bound_at
    acc2["last_login"] = last_login
    acc2["online"] = True
    return jsonify({"code": 0, "data": acc2})


@app.route("/api/tg/bind", methods=["POST"])
def tg_bind():
    st = tg.WORKER.status()
    acc = st.get("account")
    if not acc:
        return jsonify({"code": 1, "msg": "未检测到已登录的 TG 账号"})
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    STATE["tg_account"] = acc
    if not STATE.get("tg_bound_at"):
        STATE["tg_bound_at"] = now
    STATE["tg_last_login"] = now
    _save_state()
    log("TG 账号已绑定: @%s" % acc.get("username"))
    out = dict(acc)
    out["bound_at"] = STATE["tg_bound_at"]
    out["last_login"] = STATE["tg_last_login"]
    out["online"] = True
    return jsonify({"code": 0, "msg": "绑定成功", "data": out})


@app.route("/api/tg/query_balance", methods=["POST"])
def tg_query_balance():
    """真实余额查询：向指定群（或第一个启用窗口）发「余额」，读机器人回复并解析。"""
    body = request.get_json(silent=True) or {}
    target = body.get("target") or body.get("group")
    wait = int(body.get("wait", 15) or 15)
    # 主币种：请求优先，其次读后端设置
    main_coin = (body.get("main_coin") or "").strip().upper()
    if not main_coin:
        main_coin = (STATE.get("settings") or {}).get("mainCoin") or ""

    if not target:
        wlist = [w for w in STATE.get("windows", []) if w.get("enabled", True)]
        if not wlist:
            wlist = STATE.get("windows", [])
        if not wlist:
            return jsonify({"code": 1, "msg": "没有可用的投注群，请先添加投注窗口"})
        target = tg.WORKER.norm_target(wlist[0]) if tg.WORKER else ""
        if not target:
            return jsonify({"code": 1, "msg": "该投注窗口缺少可用目标（请填写群 @username 或 t.me 链接）",
                            "data": {"window": wlist[0]}})

    if tg.WORKER is None:
        return jsonify({"code": 1, "msg": "TG 引擎未初始化"})
    if not tg.WORKER.start():
        return jsonify({"code": 1, "msg": "TG 引擎未就绪，请先登录"})

    r = tg.WORKER.ask_balance(target, wait=wait, main_coin=main_coin)
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("error") or "余额查询失败",
                        "data": r})
    # 【余额口径】手动查询也落盘：更新当前余额 + 追加余额历史（差值=盈亏）
    try:
        dispatch._record_balance_snapshot(
            STATE, {"main_amount": r.get("main_amount")}, None, log)
    except Exception as _e:
        log("余额落盘失败: %r" % (_e,), "warn")
    return jsonify({"code": 0, "msg": "查询成功", "data": {
        "target": str(target),
        "main": r.get("main"),
        "main_amount": r.get("main_amount"),
        "main_coin": main_coin,
        "main_selected": bool(main_coin),
        "balances": r.get("balances"),
        "nick": r.get("nick"),
        "tg_id": r.get("tg_id"),
        "raw": r.get("raw"),
    }})


@app.route("/api/tg/_probe_user", methods=["POST"])
def _probe_user():
    """临时探针：解析 username -> id/entity（跑完即删）"""
    body = request.get_json(silent=True) or {}
    u = (body.get("user") or "").strip()
    if tg.WORKER is None or not tg.WORKER.start():
        return jsonify({"code": 1, "msg": "TG 未就绪"})
    def _work():
        return tg.WORKER.submit(tg.WORKER._probe_user_async(u), timeout=30)
    try:
        r = _work()
    except Exception as e:
        return jsonify({"code": 1, "msg": repr(e)})
    return jsonify({"code": 0 if r.get("ok") else 1, "data": r})


@app.route("/api/tg/diag_messages", methods=["POST"])
def tg_diag_messages():
    """诊断：读指定群最近 N 条消息（在 api 进程内用现有 client，绕开 session 锁）。"""
    body = request.get_json(silent=True) or {}
    target = body.get("target") or body.get("group")
    limit = int(body.get("limit", 10) or 10)
    if not target:
        return jsonify({"code": 1, "msg": "缺少 target"})
    if tg.WORKER is None:
        return jsonify({"code": 1, "msg": "TG 引擎未初始化"})
    if not tg.WORKER.start():
        return jsonify({"code": 1, "msg": "TG 引擎未就绪"})
    r = tg.WORKER.diag_messages(target, limit=limit)
    return jsonify({"code": 0 if r.get("ok") else 1, "data": r})


@app.route("/api/tg/query_balance_group", methods=["POST"])
def tg_query_balance_group():
    """按群逐个查询余额，返回每个投注群的余额明细。"""
    body = request.get_json(silent=True) or {}
    wait = int(body.get("wait", 15) or 15)
    only_enabled = bool(body.get("enabled_only", True))

    if tg.WORKER is None:
        return jsonify({"code": 1, "msg": "TG 引擎未初始化"})
    if not tg.WORKER.start():
        return jsonify({"code": 1, "msg": "TG 引擎未就绪，请先登录"})

    wlist = STATE.get("windows", [])
    if only_enabled:
        wlist = [w for w in wlist if w.get("enabled", True)]
    if not wlist:
        return jsonify({"code": 1, "msg": "没有可用的投注群"})

    groups = []
    for w in wlist:
        tg_target = tg.WORKER.norm_target(w) if tg.WORKER else ""
        if not tg_target:
            groups.append({"id": w.get("id"), "name": w.get("name") or w.get("title") or "?",
                           "target": "", "ok": False,
                           "error": "该窗口缺少可用目标（请填写群 @username 或 t.me 链接）"})
            continue
        r = tg.WORKER.ask_balance(tg_target, wait=wait)
        groups.append({
            "id": w.get("id"),
            "name": w.get("name") or w.get("title") or str(tg_target),
            "target": str(tg_target),
            "ok": bool(r.get("ok")),
            "main": r.get("main"),
            "main_amount": r.get("main_amount"),
            "balances": r.get("balances"),
            "nick": r.get("nick"),
            "error": r.get("error"),
        })
    return jsonify({"code": 0, "msg": "查询完成", "data": {"groups": groups}})


def _reassign_main_window(wlist):
    """【mkfix】保证 wlist 里恰好有一个 is_main=true 的窗口（优先第一个启用的）。

    规则：
      - 已有主窗口且仍然存在 → 保持不动（不打断用户的选择）。
      - 否则取第一个 enabled 的窗口设为主窗口；全都没启用时取第一个。
      - 列表为空 → 什么也不做。
    """
    try:
        wl = list(wlist or [])
    except Exception:
        return
    if not wl:
        return
    # 已有「启用中的」主窗口 → 保持不动（不打断用户的选择）
    for w in wl:
        if w.get("is_main") and w.get("enabled", True):
            for x in wl:
                x["is_main"] = (x is w)
            return
    # 没有可用的主窗口（被删/被禁用/从未设置）→ 重指派给第一个启用的
    target = None
    for w in wl:
        if w.get("enabled", True):
            target = w
            break
    if target is None:
        target = wl[0]
    for x in wl:
        x["is_main"] = (x is target)


@app.route("/api/tg/bet_window/toggle", methods=["POST"])
def tg_window_toggle():
    body = request.get_json(silent=True) or {}
    for w in STATE.get("windows", []):
        if str(w.get("id")) == str(body.get("id")):
            w["enabled"] = bool(body.get("enabled", not w.get("enabled", True)))
            # 【mkfix】关掉主窗口后要让位给其它窗口，避免「有窗口但没主窗口」
            _reassign_main_window(STATE.get("windows", []))
            _save_state()
            return jsonify({"code": 0, "data": w})
    return jsonify({"code": 1, "msg": "窗口不存在"})


@app.route("/api/tg/bet_window/add", methods=["POST"])
def tg_window_add():
    body = request.get_json(silent=True) or {}
    wlist = STATE.setdefault("windows", [])
    if len(wlist) >= 5:
        return jsonify({"code": 1, "msg": "最多添加 5 个投注窗口"})
    wid = body.get("id")
    for w in wlist:
        if wid and str(w.get("id")) == str(wid):
            return jsonify({"code": 1, "msg": "该窗口已在列表中"})
    log("新增投注窗口 %s" % (body.get("name") or wid or "?"))
    # 【mk97】自动解析群名称 + 群头像：用户只填链接/@username 也能显示群名和头像
    _info = {}
    try:
        _tgt = body.get("target") or body.get("username") or ""
        if _tgt and not body.get("name"):
            _info = tg.WORKER.submit(tg.WORKER.resolve_target_info(_tgt), timeout=30) or {}
            if _info.get("error"):
                log("窗口目标解析失败: %s" % _info.get("error"))
                _info = {}
    except Exception as _e:
        log("窗口目标解析异常: %s" % _e)
        _info = {}
    # 【mkfix】id 唯一化：原实现 wid 为空时用 len(wlist)+1，删过窗口后
    # 会与已有 id 撞车（实测出现过两个 id 都为 3 的窗口），导致
    # 「删除/开关」只命中第一个，操作看起来「没反应」。
    if not wid:
        _used = set()
        for w in wlist:
            try:
                _used.add(int(w.get("id")))
            except Exception:
                pass
        _nid = 1
        while _nid in _used:
            _nid += 1
        wid = _nid
    w = {"id": wid,
         "title": body.get("name") or _info.get("name") or ("窗口%d" % (len(wlist) + 1)),
         "name": body.get("name") or _info.get("name") or ("窗口%d" % (len(wlist) + 1)),
         "username": body.get("username") or _info.get("username") or "",
         "target": body.get("target") or body.get("username") or "",
         "kind": body.get("kind") or _info.get("kind") or "",
         "avatar": _info.get("avatar") or "",
         "tg_id": _info.get("id"),
         "members": _info.get("members"),
         "enabled": True, "is_main": len(wlist) == 0}
    wlist.append(w)
    # 【mkfix】保证始终有且只有一个主窗口
    _reassign_main_window(wlist)
    _save_state()
    return jsonify({"code": 0, "msg": "已添加", "data": w})


@app.route("/api/tg/bet_window/list")
def tg_window_list():
    """【mk97】返回投注窗口列表，并顺带补齐缺失的群名/头像。

    老数据（mk97 之前添加的窗口）库里没有 name/avatar，
    这里惰性解析一次并回写 STATE，避免用户必须删掉重加。
    """
    wlist = STATE.get("windows", [])
    try:
        _need = [w for w in wlist if (not w.get("avatar")) or (not w.get("name")) or str(w.get("name", "")).startswith("窗口")]
        if _need:
            for w in _need[:5]:
                _tgt = w.get("target") or w.get("username") or ""
                if not _tgt:
                    continue
                try:
                    info = tg.WORKER.submit(tg.WORKER.resolve_target_info(_tgt), timeout=25) or {}
                    if info.get("error"):
                        continue
                    if not w.get("avatar") and info.get("avatar"):
                        w["avatar"] = info["avatar"]
                    if info.get("name"):
                        _old = str(w.get("name") or "")
                        if (not _old) or _old.startswith("窗口") or _old == str(w.get("title") or ""):
                            w["name"] = info["name"]
                            w["title"] = info["name"]
                    if info.get("username"):
                        w["username"] = info["username"]
                    if info.get("kind"):
                        w["kind"] = info["kind"]
                    if info.get("id") is not None:
                        w["tg_id"] = info["id"]
                    if info.get("members") is not None:
                        w["members"] = info["members"]
                except Exception as _e:
                    log("窗口信息补齐失败(%s): %s" % (_tgt, _e))
            _save_state()
    except Exception as _e:
        log("窗口列表补全异常: %s" % _e)
    return jsonify({"code": 0, "data": STATE.get("windows", [])})


@app.route("/api/tg/resolve", methods=["POST"])
def tg_resolve():
    """【mk97】解析群链接 / @username / 数字 id → 群名称 + 群头像。

    body: {"target": "https://t.me/xxx"}，返回 {code:0, data:{name,username,kind,avatar,id,members}}
    """
    body = request.get_json(silent=True) or {}
    target = (body.get("target") or body.get("username") or "").strip()
    if not target:
        return jsonify({"code": 1, "msg": "请填写群链接 / 用户名 / id"})
    try:
        info = tg.WORKER.submit(tg.WORKER.resolve_target_info(target), timeout=30) or {}
    except Exception as e:
        return jsonify({"code": 1, "msg": "解析异常: %s" % e})
    if info.get("error"):
        return jsonify({"code": 1, "msg": "解析失败: %s" % info.get("error"), "data": info})
    return jsonify({"code": 0, "data": info, "msg": "已解析"})


@app.route("/api/tg/bet_window/del", methods=["POST"])
def tg_window_del():
    body = request.get_json(silent=True) or {}
    wlist = STATE.get("windows", [])
    for i, w in enumerate(wlist):
        if str(w.get("id")) == str(body.get("id")):
            wlist.pop(i)
            # 【mkfix】删掉窗口后必须重指派主窗口：
            # 原实现只在「添加窗口」时用 len(wlist)==0 设 is_main，
            # 删掉主窗口后其余窗口 is_main 全是 false，界面显示「无主窗口」，
            # 用户必须手动删光重加才能恢复。
            _reassign_main_window(wlist)
            _save_state()
            return jsonify({"code": 0, "msg": "已删除"})
    return jsonify({"code": 1, "msg": "窗口不存在"})


# ---------- 跟投模式（自动跟注） 接口 ----------
@app.route("/api/follow/config", methods=["GET"])
def follow_config_get():
    return jsonify({"code": 0, "data": fw.WATCHER.public()})

@app.route("/api/follow/save", methods=["POST"])
def follow_save():
    body = request.get_json(silent=True) or {}
    try:
        r = fw.WATCHER.save(body)
    except Exception as e:
        return jsonify({"code": 1, "msg": "保存失败: %s" % e})
    # 【mk80】save 内部有校验（群/用户为空等），失败时必须回传错误，
    #   否则前端会显示「已保存」，但配置其实没落盘。
    if isinstance(r, dict) and r.get("ok") is False:
        return jsonify({"code": 1, "msg": r.get("msg") or "保存失败"})
    log("跟投配置已保存: %s 个任务, 启用 %s 个" % (
        len((r.get("data") or {}).get("tasks") or []),
        sum(1 for t in ((r.get("data") or {}).get("tasks") or []) if t.get("enabled"))))
    return jsonify({"code": 0, "msg": "已保存", "data": r})

@app.route("/api/follow/extract", methods=["POST"])
def follow_extract():
    body = request.get_json(silent=True) or {}
    group = (body.get("group") or "").strip()
    user = (body.get("user") or "").strip()
    limit = int(body.get("limit") or 200)
    if not group:
        return jsonify({"code": 1, "msg": "请填写监控群（群链接或 @用户名）"})
    if not user:
        return jsonify({"code": 1, "msg": "请填写监控用户（@用户名 或数字 ID）"})
    try:
        r = fw.WATCHER.test_extract(group, user, limit=limit)
    except Exception as e:
        return jsonify({"code": 1, "msg": "测试提取失败: %s" % e})
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg") or "未提取到有效投注", "data": r})
    log("跟投测试提取成功: 群=%s 用户=%s 期号=%s" % (r.get("group_title"), r.get("user_id"), r.get("issue")), "info")
    return jsonify({"code": 0, "msg": "提取成功", "data": r})

@app.route("/api/follow/toggle", methods=["POST"])
def follow_toggle():
    body = request.get_json(silent=True) or {}
    # 兼容前端两种字段名: on / enabled
    if "on" in body:
        on = bool(body.get("on"))
    else:
        on = bool(body.get("enabled"))
    try:
        r = fw.WATCHER.toggle(on, tg)
    except Exception as e:
        return jsonify({"code": 1, "msg": "切换失败: %s" % e})
    if not r.get("ok"):
        log("跟投监听切换失败: %s" % (r.get("msg"),), "warn")
        return jsonify({"code": 1, "msg": r.get("msg") or "切换失败", "data": r})
    # mk68: 监听开关反向同步引擎 chase 策略位，保持一致
    try:
        if STATE.get("strategies", {}).get("chase") != bool(on):
            STATE["strategies"]["chase"] = bool(on)
            _save_state()
            log("chase 策略位已同步为 %s" % bool(on))
    except Exception as _e:
        log("chase 策略位同步失败: %s" % _e, "warn")
    log("跟投监听已%s" % ("开启" if on else "关闭"), "info")
    return jsonify({"code": 0, "msg": "已%s" % ("开启" if on else "关闭"), "data": r})

@app.route("/api/follow/stats", methods=["GET"])
def follow_stats():
    return jsonify({"code": 0, "data": fw.WATCHER.stats()})

# ---------- 群组/频道/机器人 搜索 ----------
@app.route("/api/tg/dialogs", methods=["POST"])
def tg_dialogs():
    try:
        r = tg.WORKER.submit(tg.WORKER._dialogs_async(), timeout=60)
    except Exception as e:
        return jsonify({"code": 1, "msg": "获取群组失败: %s" % e})
    return jsonify({"code": 0, "data": r})


@app.route("/api/tg/search", methods=["POST"])
def tg_search():
    body = request.get_json(silent=True) or {}
    kw = (body.get("keyword") or "").strip()
    if not kw:
        return jsonify({"code": 1, "msg": "请输入关键词"})
    try:
        r = tg.WORKER.submit(tg.WORKER._search_async(kw), timeout=60)
    except Exception as e:
        return jsonify({"code": 1, "msg": "搜索失败: %s" % e})
    return jsonify({"code": 0, "data": r})


# ---------- 算法大厅 ----------
ALGOS = [
    {"id": 1, "name": "智能均衡算法", "tag": "热门", "winRate": 78.6,
     "desc": "多维度权重加权，稳健型", "formula": "w=(sum*0.4+trend*0.35+cycle*0.25)"},
    {"id": 2, "name": "趋势跟随算法", "tag": "热门", "winRate": 74.2,
     "desc": "跟踪近 20 期走势惯性", "formula": "follow(trend20)"},
    {"id": 3, "name": "冷热互补算法", "tag": "热门", "winRate": 81.3,
     "desc": "冷号回补 + 热号延续", "formula": "cold(n)+hot(n)"},
    {"id": 4, "name": "马尔可夫链预测", "tag": "高级", "winRate": 76.9,
     "desc": "状态转移矩阵推算下一态", "formula": "P(x_t|x_{t-1})"},
]


# 算法广场：用户自由上传 + 真实回测统计（胜率/连中/连挂）
try:
    import algo_store as AS
    try:
        AS.seed_builtin()          # 首次启动把内置公式导入广场
    except Exception as _e:
        print("[algo_store] seed 失败: %s" % _e)
except Exception as _e:
    AS = None
    print("[algo_store] 加载失败: %s" % _e)


@app.route("/api/algorithms")
def algorithms():
    """算法广场列表（分类/搜索/排序/收藏），附带每条算法的真实回测统计"""
    if AS is None:
        return jsonify({"code": 0, "data": {"hot": ALGOS, "mine": STATE.get("my_algos", []),
                                            "list": [], "total": 0, "cats": []}})
    cat = (request.args.get("cat") or "").lower()
    kw = request.args.get("q") or ""
    author = request.args.get("author") or ""
    sort = request.args.get("sort") or "rate20"
    order = (request.args.get("order") or "desc").lower()
    only_fav = (request.args.get("fav") or "") in ("1", "true", "yes")
    try:
        limit = int(request.args.get("limit") or 100)
    except Exception:
        limit = 100
    _viewer = ""
    try:
        _viewer = (STATE.get("user") or {}).get("username") or ""
    except Exception:
        _viewer = ""
    items = AS.list_algos(cat=cat, keyword=kw, author=author,
                          only_fav=only_fav, sort=sort, order=order, limit=limit,
                          viewer=_viewer)
    return jsonify({"code": 0, "data": {
        "list": items, "total": len(items),
        "cats": [{"key": k, "name": v} for k, v in AS.CAT_NAME.items()],
        "hot": ALGOS, "mine": STATE.get("my_algos", []),
    }})


@app.route("/api/algorithms/<int:aid>")
def algo_detail(aid):
    """单条算法详情（含完整统计与近期命中序列）"""
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    it = AS.get_algo(aid)
    if not it:
        return jsonify({"code": 1, "msg": "算法不存在"})
    return jsonify({"code": 0, "data": it})


@app.route("/api/algo2/meta")
def algo2_meta():
    """【mk498】自定义算法元数据：分类 / 反向 / 变量表 / 函数表 / 示例"""
    try:
        import algo_engine as E
        import algo_v2 as V
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    cats = [{"key": k, "name": E.CAT_NAME[k]} for k in E.CATS]
    revs = [{"key": k, "name": v} for k, v in E.REVERSE_MODES.items()]
    var_groups = []
    for p, (label, _off, _field, hi) in E.VAR_DESC.items():
        var_groups.append({"prefix": p, "label": label, "max": hi,
                           "vars": ["%s%d" % (p, i) for i in range(1, 11)]})
    funcs = [
        {"key": "取头", "label": "取头", "args": 1, "desc": "取数值第一个数字",
         "example": "取头(15)=1  取头(208)=2"},
        {"key": "取尾", "label": "取尾", "args": 1, "desc": "取数值最后一个数字",
         "example": "取尾(15)=5  取尾(208)=8"},
        {"key": "根号", "label": "√", "args": 1, "desc": "开平方根",
         "example": "√(9)=3   √(16)=4"},
        {"key": "取余", "label": "取余", "args": 2, "desc": "除法取余数",
         "example": "取余(27, 10) = 7"},
        {"key": "取整", "label": "取整", "args": 1, "desc": "取整数部分",
         "example": "取整(7.9)=7"},
    ]
    data = V.get_history(500)
    return jsonify({"code": 0, "data": {
        "cats": cats, "reverses": revs, "varGroups": var_groups,
        "vars": list(E.VAR_NAMES), "funcs": funcs,
        "limits": {"maxSteps": E.MAX_STEPS, "maxLen": E.MAX_LEN},
        "dataCount": len(data),
    }})


@app.route("/api/algo2/preview", methods=["POST"])
def algo2_preview():
    """【mk498】实时试算（不落盘）"""
    try:
        import algo_v2 as V
        import algo_engine as E
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    body = request.get_json(silent=True) or {}
    steps = body.get("steps")
    if isinstance(steps, str):
        steps = [steps]
    steps = steps or []
    steps_b = body.get("stepsB") or []
    cat = body.get("cat") or "dx"
    rev = body.get("reverse") or "none"
    data = V.get_history(500)
    if not data:
        return jsonify({"code": 1, "msg": "暂无开奖数据"})
    ok, msg = V.check_formula(steps, cat, steps_b, data, reverse=rev)
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    probe = {"steps": steps, "stepsB": steps_b, "cat": cat, "reverse": rev}
    pred = V.predict_one(probe, data, 0)
    st = V.stats_of(probe, data, rounds=100)
    detail = []
    try:
        asts = E.compile_steps(steps)
        asts_b = E.compile_steps(steps_b) if (str(cat).lower() == "dz" and steps_b) else None
        for i in range(1, min(21, len(data))):
            raw = E.eval_steps(asts, data, i)
            val = E.apply_reverse(E.raw_to_value(raw), rev)
            extra = None
            if asts_b:
                extra = E.apply_reverse(E.raw_to_value(E.eval_steps(asts_b, data, i)), rev)
            act = E._field_vals(data, i - 1)
            if act is None:
                break
            av = act[3]
            detail.append({"issue": (data[i - 1].get("id") or ""),
                          "predict": E.describe(cat, val),
                          "actual": E.describe("combo", av),
                          "hit": E.judge(cat, val, av, extra)})
    except Exception:
        pass
    return jsonify({"code": 0, "data": {"predict": pred, "stats": st,
                                       "recent": detail, "dataCount": len(data)}})


@app.route("/api/algo2/create", methods=["POST"])
def algo2_create():
    """【mk498】新建算法"""
    try:
        import algo_v2 as V
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    body = request.get_json(silent=True) or {}
    try:
        a = V.create(
            name=body.get("name") or "",
            steps=body.get("steps") or [],
            cat=body.get("cat") or "dx",
            steps_b=body.get("stepsB") or [],
            reverse=body.get("reverse") or "none",
            author=(body.get("author") or STATE.get("user", {}).get("username") or "匿名"),
            author_uid=STATE.get("user", {}).get("username") or "",
            desc=body.get("desc") or "",
            is_public=bool(body.get("is_public")),
        )
    except ValueError as e:
        return jsonify({"code": 1, "msg": str(e)})
    except Exception as e:
        return jsonify({"code": 1, "msg": "创建失败：%s" % e})
    mine = STATE.setdefault("my_algos", [])
    mine.append({"id": a["id"], "name": a["name"],
                 "formula": a.get("formula_show") or a.get("formula"),
                 "cat": a["cat"], "winRate": (a.get("stats") or {}).get("rate20", 0)})
    _save_state()
    try:
        AS.toggle_fav(a["id"], True)
    except Exception as e:
        log("新算法自动收藏失败: %r" % (e,), "warn")
    log("新建算法 %s（%s）" % (a["name"], a.get("cat_name")), "success")
    return jsonify({"code": 0, "msg": "创建成功", "data": a})


@app.route("/api/algo2/update/<int:aid>", methods=["POST"])
def algo2_update(aid):
    """【mk498】修改算法（仅作者本人）"""
    try:
        import algo_v2 as V
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    body = request.get_json(silent=True) or {}
    fields = {}
    for k in ("name", "steps", "stepsB", "cat", "reverse", "desc", "is_public"):
        if k in body:
            fields[k] = body[k]
    try:
        a = V.update(aid, author_uid=STATE.get("user", {}).get("username") or "", **fields)
    except ValueError as e:
        return jsonify({"code": 1, "msg": str(e)})
    except Exception as e:
        return jsonify({"code": 1, "msg": "修改失败：%s" % e})
    return jsonify({"code": 0, "msg": "已保存", "data": a})


@app.route("/api/algo2/mine")
def algo2_mine():
    """【mk498】我上传的算法（含私有）"""
    try:
        import algo_v2 as V
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    me = (STATE.get("user") or {}).get("username") or ""
    if not me:
        return jsonify({"code": 1, "msg": "未登录"})
    d = V._load()
    out = []
    for it in (d.get("items") or []):
        if (it.get("author_uid") == me) or (it.get("author") == me):
            v = V.item_view(it)
            v["is_public"] = bool(it.get("is_public"))
            v["fav"] = bool(it.get("fav"))
            out.append(v)
    return jsonify({"code": 0, "data": {"list": out, "total": len(out)}})


@app.route("/api/algo2/delete/<int:aid>", methods=["POST", "DELETE"])
def algo2_delete(aid):
    """【mk498】删除自己上传的算法"""
    try:
        import algo_v2 as V
    except Exception as e:
        return jsonify({"code": 1, "msg": "算法引擎未加载: %s" % e})
    me = (STATE.get("user") or {}).get("username") or ""
    ok, msg = V.delete(aid, author_uid=me)
    if not ok:
        return jsonify({"code": 1, "msg": msg})
    log("删除算法 id=%s" % aid, "success")
    return jsonify({"code": 0, "msg": msg})


@app.route("/api/algorithms/create", methods=["POST"])
def algo_create():
    """上传算法：公式白名单校验 + 试算 + 真实回测后落盘"""
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载，无法上传"})
    body = request.get_json(silent=True) or {}
    try:
        a = AS.add_algo(
            name=body.get("name") or "",
            formula=body.get("formula") or "",
            cat=body.get("cat") or "dx",
            author=(body.get("author") or STATE.get("user", {}).get("username") or "匿名"),
            desc=body.get("desc") or "",
        )
    except ValueError as e:
        return jsonify({"code": 1, "msg": str(e)})
    except Exception as e:
        return jsonify({"code": 1, "msg": "上传失败：%s" % e})
    mine = STATE.setdefault("my_algos", [])
    mine.append({"id": a["id"], "name": a["name"], "formula": a["formula"],
                 "cat": a["cat"], "winRate": a["stats"].get("rate20", 0)})
    _save_state()
    log("上传算法 %s（%s）" % (a["name"], a["cat_name"]), "success")
    return jsonify({"code": 0, "msg": "上传成功", "data": a})


@app.route("/api/algorithms/<int:aid>/delete", methods=["POST", "DELETE"])
def algo_delete(aid):
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    body = request.get_json(silent=True) or {}
    author = (body.get("author") or request.args.get("author") or "").strip()
    ok, reason = AS.delete_algo(aid, author=author)
    return jsonify({"code": 0 if ok else 1, "msg": reason})


@app.route("/api/algorithms/<int:aid>/fav", methods=["GET", "POST"])
def algo_fav(aid):
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    body = request.get_json(silent=True) or {}
    want = request.args.get("on")
    if want is None:
        want = body.get("on")
    if want is None:
        # 未显式指定 on 时，按当前状态翻转
        cur = AS.get_algo(aid)
        if not cur:
            return jsonify({"code": 1, "msg": "算法不存在"})
        on = not bool(cur.get("fav"))
    else:
        on = str(want).lower() in ("1", "true", "yes", "on")
    r = AS.toggle_fav(aid, on)
    if not r:
        return jsonify({"code": 1, "msg": "算法不存在"})
    return jsonify({"code": 0, "data": r})


# ---------- 开奖数据自持（100% 本地，无外部数据源） ----------
@app.route("/api/history/status", methods=["GET", "POST"])
def history_status():
    """查看本地开奖数据状态"""
    try:
        import pc28_ai as PA
    except Exception as e:
        return jsonify({"code": 1, "msg": "数据模块加载失败: %s" % e})
    cached, ts = PA._load_cache()
    latest = cached[0] if cached else {}
    return jsonify({"code": 0, "data": {
        "count": len(cached),
        "ts": ts,
        "latest": latest,
        "local_only": True,
        "upstream_enabled": False,
    }})


@app.route("/api/history/import", methods=["POST"])
def history_import():
    """
    导入开奖数据。body:
      {"rows": [{"id":"3488412","shijian":"...","yi":6,"er":6,"san":4}, ...],
       "merge": true, "clear": false,
       "refresh_algo": true, "text": "6,6,4\n1,2,3"}
    text 支持每行 "yi,er,san"。
    """
    try:
        import pc28_ai as PA
    except Exception as e:
        return jsonify({"code": 1, "msg": "数据模块加载失败: %s" % e})
    body = request.get_json(silent=True) or {}
    if body.get("clear"):
        PA.clear_history_cache()
    rows = body.get("rows") or []
    if not rows and body.get("text"):
        rows = [ln for ln in str(body["text"]).splitlines() if ln.strip()]
    if not rows:
        n = len(PA._load_cache()[0])
        return jsonify({"code": 0, "msg": "无新增数据" if not body.get("clear") else "已清空",
                        "data": {"count": n, "added": 0}})
    try:
        total, added = PA.import_history(
            rows, merge=bool(body.get("merge", True)),
            limit=int(body.get("limit") or 500))
    except Exception as e:
        return jsonify({"code": 1, "msg": str(e)})

    refreshed = 0
    if body.get("refresh_algo", True) and AS is not None:
        try:
            refreshed = AS.refresh_all()
        except Exception as e:
            log("导入后重算算法失败: %s" % e, "error")
    log("导入开奖数据：新增 %d，共 %d 期" % (added, total), "success")
    return jsonify({"code": 0, "msg": "导入成功：新增 %d 期，共 %d 期" % (added, total),
                    "data": {"count": total, "added": added, "refreshed": refreshed}})


@app.route("/api/algorithms/refresh", methods=["GET", "POST"])
def algo_refresh():
    """开奖更新后重算全库统计"""
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    try:
        n = AS.refresh_all()
        return jsonify({"code": 0, "msg": "已重算 %d 条算法" % n, "data": {"count": n}})
    except Exception as e:
        return jsonify({"code": 1, "msg": str(e)})


@app.route("/api/algorithms/smart-prediction", methods=["GET", "POST"])
def smart_prediction():
    """pc28.ai 智能预测对接（真实公式算法 + 100期回测）"""
    try:
        import pc28_ai
    except Exception as e:
        return jsonify({"code": 1, "msg": "预测模块加载失败: %s" % e})
    body = request.get_json(silent=True) or {}
    sftype = (request.args.get("type") or body.get("type") or "dx").lower()
    if sftype not in ("dx", "ds", "sz"):
        sftype = "dx"
    try:
        top = int(request.args.get("top") or body.get("top") or 3)
    except Exception:
        top = 3
    try:
        data = pc28_ai.smart_prediction(sftype, top=top)
        data["prediction"] = data["best"]["predict_text"]
        data["confidence"] = data["best"]["backtest"]["rate"]
        return jsonify({"code": 0, "data": data})
    except Exception as e:
        return jsonify({"code": 1, "msg": str(e)})


@app.route("/api/algorithms/quick-predict", methods=["GET", "POST"])
def quick_predict():
    """下一期结论速取（供引擎下注链路调用）"""
    try:
        import pc28_ai
    except Exception as e:
        return jsonify({"code": 1, "msg": "预测模块加载失败: %s" % e})
    body = request.get_json(silent=True) or {}
    sftype = (request.args.get("type") or body.get("type") or "dx").lower()
    if sftype not in ("dx", "ds", "sz"):
        sftype = "dx"
    try:
        return jsonify({"code": 0, "data": pc28_ai.quick_predict(sftype)})
    except Exception as e:
        return jsonify({"code": 1, "msg": str(e)})


HALL_MODULES = [
    {"id": "regular", "name": "常规投注"},
    {"id": "ball_bet", "name": "球类策略"},
    {"id": "rule_engine", "name": "规则策略"},
    {"id": "rule_pool", "name": "多规则模式"},
    {"id": "mean_strategy", "name": "均值策略"},
    {"id": "missing_chase", "name": "遗漏追号"},
    {"id": "chase_number", "name": "追号计划"},
    {"id": "follow_draw", "name": "跟开模式"},
    {"id": "plan_hall", "name": "计划任务"},
    {"id": "algorithm_hall", "name": "算法大厅"},
    {"id": "corr_chase", "name": "关联追号"},
    {"id": "dragon_catcher", "name": "长龙捕手"},
]
HALL_ODDS = [
    {"id": "wangpan", "name": "网盘 1.98"},
    {"id": "x217", "name": "2.17 盘"},
    {"id": "x284", "name": "2.84 盘"},
    {"id": "x32", "name": "3.2 盘"},
]

# ---------- 大厅数据（mk89 ft28 复刻） ----------
HALL_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hall_store.json")
_hall_cache = {"mtime": 0, "data": None}


def _hall_load():
    """读 hall_store.json，带 mtime 缓存。"""
    try:
        mt = os.path.getmtime(HALL_FILE)
    except Exception:
        return {"source": "", "strategies": [], "plans": {"issue": "", "total": 0, "groups": []}}
    if _hall_cache["data"] is not None and _hall_cache["mtime"] == mt:
        return _hall_cache["data"]
    try:
        with open(HALL_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        _hall_cache["data"] = d
        _hall_cache["mtime"] = mt
        return d
    except Exception as e:
        log("大厅数据读取失败: %s" % e, "error")
        return {"source": "", "strategies": [], "plans": {"issue": "", "total": 0, "groups": []}}


@app.route("/api/hall/strategy")
def hall_strategy():
    """策略大厅：支持 module 筛选 / 排序 / 关键词。返回与服务端一致的结构。"""
    d = _hall_load()
    rows = list(d.get("strategies") or [])
    module = (request.args.get("module") or "").strip()
    keyword = (request.args.get("keyword") or "").strip().lower()
    sort = (request.args.get("sort") or "winRate").strip()
    if module and module != "all":
        rows = [r for r in rows if r.get("moduleId") == module]
    if keyword:
        rows = [r for r in rows if keyword in (r.get("name") or "").lower()
                or keyword in (r.get("author") or "").lower()]
    if sort == "profit":
        rows.sort(key=lambda x: -(x.get("cumProfit") or 0))
    elif sort == "periods":
        rows.sort(key=lambda x: -(x.get("periods") or 0))
    elif sort == "streak":
        rows.sort(key=lambda x: -(x.get("curStreak") or 0))
    else:
        rows.sort(key=lambda x: (-(x.get("winRate") or 0), -(x.get("periods") or 0)))
    # 模块清单（供前端筛选条）
    mods = []
    for r in d.get("strategies") or []:
        mid = r.get("moduleId")
        if mid and mid not in [m["id"] for m in mods]:
            mods.append({"id": mid, "name": r.get("moduleName") or mid})
    return jsonify({"code": 0, "data": {
        "list": rows, "total": len(rows), "modules": mods,
        "modulesMeta": HALL_MODULES, "source": d.get("source") or "",
        "oddsPresets": HALL_ODDS,
    }})


@app.route("/api/hall/strategy/<int:sid>")
def hall_strategy_detail(sid):
    """策略详情：含配置项（对应竞品「查看配置」弹层）。"""
    d = _hall_load()
    for r in d.get("strategies") or []:
        if int(r.get("id") or 0) == int(sid):
            return jsonify({"code": 0, "data": r})
    return jsonify({"code": 1, "msg": "策略不存在"})


@app.route("/api/hall/plan")
def hall_plan():
    """计划大厅：分组列表（label/position/series/count/top）+ 组内计划。"""
    d = _hall_load()
    pl = d.get("plans") or {}
    groups = list(pl.get("groups") or [])
    keyword = (request.args.get("keyword") or "").strip().lower()
    sort = (request.args.get("sort") or "rate").strip()
    gid = (request.args.get("group") or "").strip()
    if keyword:
        groups = [g for g in groups
                  if keyword in (g.get("label") or "").lower()
                  or keyword in (g.get("position") or "").lower()
                  or keyword in (g.get("series") or "").lower()]
    if gid:
        groups = [g for g in groups if str(g.get("position")) == gid]
    if sort == "count":
        groups.sort(key=lambda x: -(x.get("count") or 0))
    elif sort == "period":
        groups.sort(key=lambda x: (x.get("period") or 0))
    else:
        groups.sort(key=lambda x: (-(x.get("top") or 0), x.get("period") or 0))
    light = []
    for g in groups:
        light.append({k: g.get(k) for k in
                      ("period", "label", "position", "series", "count", "top")})
    return jsonify({"code": 0, "data": {
        "list": light, "total": len(light), "issue": pl.get("issue") or "",
        "plansTotal": pl.get("total") or 0, "source": d.get("source") or "",
    }})


@app.route("/api/hall/plan/detail")
def hall_plan_detail():
    """计划大厅：取某一组的全部计划。"""
    d = _hall_load()
    label = (request.args.get("label") or "").strip()
    position = (request.args.get("position") or "").strip()
    for g in (d.get("plans") or {}).get("groups") or []:
        if label and g.get("label") != label:
            continue
        if position and str(g.get("position")) != position:
            continue
        return jsonify({"code": 0, "data": g})
    return jsonify({"code": 1, "msg": "计划组不存在"})


@app.route("/api/hall/meta")
def hall_meta():
    d = _hall_load()
    return jsonify({"code": 0, "data": {
        "source": d.get("source") or "", "grabbedAt": d.get("grabbedAt") or "",
        "strategyCount": len(d.get("strategies") or []),
        "planGroups": len((d.get("plans") or {}).get("groups") or []),
        "planCount": (d.get("plans") or {}).get("total") or 0,
        "modules": HALL_MODULES, "oddsPresets": HALL_ODDS,
    }})

# ---------- 大厅静态元数据（对齐竞品 12 模块 / 4 档赔率盘） ----------

# ---------- 计划大厅 ----------
PLANS = [
    {"id": 1, "name": "稳健倍投计划", "rounds": 6, "base": 10, "rate": 2.0, "winRate": 82.5},
    {"id": 2, "name": "均注计划", "rounds": 10, "base": 20, "rate": 1.0, "winRate": 76.1},
    {"id": 3, "name": "激进追号计划", "rounds": 4, "base": 50, "rate": 3.0, "winRate": 68.4},
    {"id": 4, "name": "斐波那契计划", "rounds": 8, "base": 10, "rate": 1.618, "winRate": 79.8},
]


@app.route("/api/plans")
def plans():
    return jsonify({"code": 0, "data": PLANS})


@app.route("/api/plans/create", methods=["POST"])
def plan_create():
    body = request.get_json(silent=True) or {}
    try:
        base = float(body.get("base") or 10)
    except Exception:
        base = 10.0
    try:
        rounds = int(body.get("rounds") or 6)
    except Exception:
        rounds = 6
    p = {"id": len(PLANS) + 1, "name": body.get("name") or "自定义计划",
         "rounds": rounds, "base": base, "rate": 2.0, "winRate": 0.0}
    PLANS.append(p)
    log("创建计划 %s" % p["name"], "success")
    return jsonify({"code": 0, "msg": "计划已创建", "data": p})


@app.route("/api/plans/join", methods=["POST"])
def plan_join():
    body = request.get_json(silent=True) or {}
    log("加入计划 #%s" % body.get("id"), "success")
    return jsonify({"code": 0, "msg": "已加入该计划"})

# ---------- 设置保存（竞品 ft-28 协议：{bet_settings: JSON字符串}） ----------
SETTINGS_FILE = os.path.join(DATA_DIR, "engine_settings.json")


def _settings_file(username=None):
    """当前用户的引擎设置文件路径。"""
    if _uc is not None:
        try:
            return _uc.path_of("engine_settings.json", username)
        except Exception:
            pass
    return SETTINGS_FILE


# 主币种 -> 图标文件名（web/icons/ 下）
COIN_ICON_NAME = {
    "USDT": "USDT.svg",
    "CNY": "CNY.svg",
    "KKCOIN": "KKCOIN.png",
    "TRX": "TRX.png",
}


def _migrate_settings(obj):
    """【mk3·迁移】把旧的「封盘前 N 秒」语义升级为「距开奖 N 秒触发」。

    背景：旧版本 preBetSec 默认 30，含义是「封盘前 30 秒才下注」，
    而封盘线本身已在开奖前约 30 秒 —— 等于踩线发单，经常被判无效。
    新语义把同一字段解释为「距开奖剩余多少秒触发」，越大下得越早。

    幂等性：settings_model.parse 是白名单合并，额外的版本标记字段会被
    丢弃，所以不能靠 `_sem` 记忆。这里改用「值域判断」实现幂等：
      旧语义值域 5~60  → 迁移为 150
      新语义值域 ≥90   → 视为用户已按新语义设置，保持不动
    迁移后值恒为 150（≥90），因此重复调用不会二次改写。

    返回 (obj, changed)。
    """
    try:
        if not isinstance(obj, dict):
            return obj, False
        try:
            v = int(float(obj.get("preBetSec")))
        except Exception:
            v = 30
        if v < 90:
            obj["preBetSec"] = "150"
            return obj, True
        return obj, False
    except Exception:
        return obj, False


def _load_settings(username=None):
    """启动时回读，缺失则落一份 DEFAULT。"""
    try:
        with open(_settings_file(username), "r", encoding="utf-8") as f:
            raw = f.read()
        obj = sm.parse(raw) or sm.parse(json.loads(raw) if raw.strip().startswith("{") else None)
        if obj:
            obj, _changed = _migrate_settings(obj)
            STATE["settings"] = obj
            if _changed:
                # 迁移结果落盘，保证下次启动不用再算
                try:
                    with open(_settings_file(username), "w", encoding="utf-8") as f:
                        f.write(sm.dump(obj))
                    log("投注时机已升级为「距开奖提前下发」（preBetSec=%s）"
                        % obj.get("preBetSec"), "info")
                except Exception:
                    pass
            return
    except Exception:
        pass
    STATE["settings"] = sm.parse(sm.dump(sm.DEFAULT))


def _save_settings():
    try:
        with open(_settings_file(), "w", encoding="utf-8") as f:
            f.write(sm.dump(STATE["settings"]))
    except Exception as e:
        log("配置落盘失败 %r" % (e,), "error")


@app.route("/api/settings/save", methods=["POST"])
def settings_save():
    body = request.get_json(silent=True) or {}
    # 1) 竞品原生协议优先：{"bet_settings": "<json字符串>"}
    raw = body.get("bet_settings")
    obj = sm.parse(raw)
    # 2) 兼容旧前端：直接把字段平铺在顶层
    if obj is None and isinstance(body, dict) and "betMethod" in body:
        obj = sm.parse(body)
    if obj is None:
        return jsonify({"code": 1, "msg": "配置格式错误：缺少 betMethod 锚点"}), 400

    STATE["settings"] = obj
    _save_settings()

    # 策略开关同步（兼容旧的 strategies 面板）
    for k, v in (body.get("strategies") or {}).items():
        if k in STATE["strategies"]:
            STATE["strategies"][k] = bool(v)
    _save_state()
    log("投注配置已保存（%d 字段）" % len(obj), "success")
    return jsonify({"code": 200, "message": "success", "data": {
        "saved": True, "fields": len(obj),
    }})


@app.route("/api/settings/timing", methods=["GET"])
def settings_timing_get():
    """【mk3】读取投注时机（距开奖多少秒触发下发）。"""
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or {}
    try:
        cur = int(float(cfg.get("preBetSec")))
    except Exception:
        cur = 150
    try:
        ca = int(float(cfg.get("closeAheadSec")))
    except Exception:
        ca = 30
    return jsonify({"code": 0, "data": {
        "preBetSec": cur,        # 距开奖剩余多少秒触发（越大下得越早）
        "closeAheadSec": ca,     # 开奖前多少秒封盘（仅用于时间预算）
        "min": 5, "max": 195,
        "desc": "距下期开奖剩余 N 秒时下发。调大=更早下注（推荐 150）；"
                "每期共 210 秒，150 约等于上期开奖后 60 秒即下。"
    }})


@app.route("/api/settings/timing", methods=["POST"])
def settings_timing_post():
    """【mk3】只改投注时机，其余配置字段原样保留。"""
    body = request.get_json(silent=True) or {}
    try:
        v = int(float(body.get("preBetSec")))
    except Exception:
        return jsonify({"code": 1, "msg": "请输入 5~195 之间的秒数"})
    if v < 5 or v > 195:
        return jsonify({"code": 1, "msg": "秒数需在 5~195 之间"})
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or sm.parse(sm.dump(sm.DEFAULT))
    cfg["preBetSec"] = str(v)
    # 若同时传了封盘提前量，一并更新
    if body.get("closeAheadSec") is not None:
        try:
            ca = int(float(body.get("closeAheadSec")))
            cfg["closeAheadSec"] = str(max(0, min(ca, 180)))
        except Exception:
            pass
    STATE["settings"] = cfg
    _save_settings()
    log("投注时机已更新：距开奖 %ds 触发下发" % v, "success")
    return jsonify({"code": 0, "msg": "已保存", "data": {"preBetSec": v}})
@app.route("/api/settings/autodel", methods=["GET"])
def settings_autodel_get():
    """【mk77】消息自毁（发单后 N 秒自动删除，降低新号群内留痕/风控）。
    读 autoDelMin / autoDelMax；两者皆为 0 表示关闭。"""
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or {}

    def _num(k, dv):
        try:
            return int(float(cfg.get(k)))
        except Exception:
            return dv
    lo = _num("autoDelMin", 0)
    hi = _num("autoDelMax", 0)
    return jsonify({"code": 0, "data": {
        "autoDelMin": max(0, lo),
        "autoDelMax": max(0, hi),
        "enabled": (lo > 0 or hi > 0),
        "min": 0, "max": 20,
        "desc": "发单成功后，按 N 秒延时自动撤回该条投注消息（0 或关闭=不删除）。"
                "范围 3~20 秒，建议 3 秒；有效降低新账号群内留痕，缓解权重低被风控。"
    }})
@app.route("/api/settings/autodel", methods=["POST"])
def settings_autodel_post():
    """【mk77】写 autoDelMin/autoDelMax，其余配置字段原样保留。
    body: {enabled: true/false, sec: 3} 或 {autoDelMin: 3, autoDelMax: 3}
    """
    body = request.get_json(silent=True) or {}
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or sm.parse(sm.dump(sm.DEFAULT))
    enabled = body.get("enabled")
    if enabled is None:
        enabled = (body.get("autoDelMin") is not None
                   or body.get("autoDelMax") is not None)
    if not enabled or enabled is False:
        cfg["autoDelMin"] = "0"
        cfg["autoDelMax"] = "0"
        STATE["settings"] = cfg
        _save_settings()
        log("消息自毁已关闭", "success")
        return jsonify({"code": 0, "msg": "已关闭", "data": {"autoDelMin": 0, "autoDelMax": 0}})
    # 秒数：优先 sec，其次 min/max
    try:
        if body.get("sec") is not None:
            v = int(float(body.get("sec")))
            lo = hi = v
        else:
            lo = int(float(body.get("autoDelMin")))
            hi = int(float(body.get("autoDelMax")))
    except Exception:
        return jsonify({"code": 1, "msg": "请输入 3~20 之间的秒数"})
    lo = max(3, min(lo, 20))
    hi = max(3, min(hi, 20))
    if lo > hi:
        lo, hi = hi, lo
    cfg["autoDelMin"] = str(lo)
    cfg["autoDelMax"] = str(hi)
    STATE["settings"] = cfg
    _save_settings()
    log("消息自毁已开启：发单后 %s~%s 秒自动删除" % (lo, hi), "success")
    return jsonify({"code": 0, "msg": "已保存", "data": {"autoDelMin": lo, "autoDelMax": hi}})


@app.route("/api/settings/stopwinloss", methods=["GET"])
def settings_swl_get():
    """【mk78】止盈止损（累计净盈亏达到阈值 → 引擎自动停止投注）。
    读 spEnabled/spValue（止盈）、slEnabled/slValue（止损）。
    注意：后端 engine_core.check_stop_conditions 早已实现该判定，
    这里只是补前端入口与专用读写接口。"""
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or {}

    def _num(k, dv):
        try:
            return float(cfg.get(k))
        except Exception:
            return dv

    def _on(k):
        v = cfg.get(k)
        return bool(v) and str(v).lower() not in ("false", "0", "")
    return jsonify({"code": 0, "data": {
        "spEnabled": _on("spEnabled"),
        "spValue": _num("spValue", 0),
        "slEnabled": _on("slEnabled"),
        "slValue": _num("slValue", 0),
        "min": 1, "max": 100000000,
        "desc": "累计净盈亏达到设定金额后，引擎自动停止本期之后的投注。"
                "止盈=赚够即停；止损=亏够即停。停止原因会显示在引擎页。"
    }})
@app.route("/api/settings/stopwinloss", methods=["POST"])
def settings_swl_post():
    """【mk78】写止盈止损。body: {spEnabled,bool, spValue,num, slEnabled,bool, slValue,num}
    只改这 4 个字段，其余配置原样保留。数值范围 1~100000000。
    """
    body = request.get_json(silent=True) or {}
    if not STATE.get("settings"):
        _load_settings()
    cfg = STATE.get("settings") or sm.parse(sm.dump(sm.DEFAULT))

    def _clamp(v, dv):
        try:
            f = float(v)
        except Exception:
            return dv
        if f <= 0:
            return 0
        return min(f, 100000000.0)

    sp_on = bool(body.get("spEnabled"))
    sl_on = bool(body.get("slEnabled"))
    if sp_on:
        sp_v = _clamp(body.get("spValue"), 0)
        if sp_v <= 0:
            return jsonify({"code": 1, "msg": "请填写有效的止盈金额（大于 0）"})
        cfg["spEnabled"] = True
        cfg["spValue"] = str(int(sp_v) if sp_v == int(sp_v) else sp_v)
    else:
        cfg["spEnabled"] = False
        cfg["spValue"] = "0"
    if sl_on:
        sl_v = _clamp(body.get("slValue"), 0)
        if sl_v <= 0:
            return jsonify({"code": 1, "msg": "请填写有效的止损金额（大于 0）"})
        cfg["slEnabled"] = True
        cfg["slValue"] = str(int(sl_v) if sl_v == int(sl_v) else sl_v)
    else:
        cfg["slEnabled"] = False
        cfg["slValue"] = "0"
    STATE["settings"] = cfg
    _save_settings()
    log("止盈止损已更新：止盈 %s / 止损 %s"
        % (("开 " + cfg["spValue"]) if cfg["spEnabled"] else "关",
           ("开 " + cfg["slValue"]) if cfg["slEnabled"] else "关"), "success")
    return jsonify({"code": 0, "msg": "已保存", "data": {
        "spEnabled": cfg["spEnabled"], "spValue": cfg["spValue"],
        "slEnabled": cfg["slEnabled"], "slValue": cfg["slValue"],
    }})
@app.route("/api/settings/autostop", methods=["GET", "POST"])
def settings_autostop():
    """【mk314】引擎定时关闭设置。
    GET  -> {autoStopMin, running, startedAt, elapsedMin, remainMin}
    POST -> {autoStopMin: N}   N<=0 表示不自动关闭
    口径：从引擎本次启动时刻算起，运行满 N 分钟自动停止。
    """
    if request.method == "GET":
        try:
            mins = int(STATE.get("auto_stop_min") or 0)
        except Exception:
            mins = 0
        started = STATE.get("engine_started_at") or 0
        try:
            started = float(started)
        except Exception:
            started = 0.0
        elapsed = 0.0
        if started > 0 and STATE.get("engine_running"):
            elapsed = max(0.0, time.time() - started)
        return jsonify({"code": 0, "data": {
            "autoStopMin": mins,
            "running": bool(STATE.get("engine_running")),
            "startedAt": started or None,
            "elapsedMin": round(elapsed / 60.0, 1),
            "remainMin": (round(max(0.0, mins * 60 - elapsed) / 60.0, 1) if mins > 0 else None),
        }})
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    raw = body.get("autoStopMin", body.get("auto_stop_min", 0))
    try:
        mins = int(raw)
    except Exception:
        return jsonify({"code": 1, "msg": "时长格式无效"})
    if mins < 0:
        return jsonify({"code": 1, "msg": "时长不能为负"})
    mins = min(mins, 24 * 60)          # 上限 24 小时
    STATE["auto_stop_min"] = mins
    _save_state()
    log("引擎定时关闭：%s" % (("运行满 %d 分钟自动停止" % mins) if mins > 0 else "已关闭"), "info")
    return jsonify({"code": 0, "msg": ("已设为 %d 分钟" % mins) if mins > 0 else "已关闭定时停止",
                    "data": {"autoStopMin": mins}})


@app.route("/api/settings/load")
def settings_load():
    if not STATE.get("settings"):
        _load_settings()
    return jsonify({"code": 200, "message": "success",
                    "data": {"bet_settings": STATE["settings"],
                             "tabs": sm.TABS, "enums": sm.ENUMS,
                             "ranges": {k: list(v) for k, v in sm.RANGES.items()}}})


@app.route("/api/settings/main_coin", methods=["GET", "POST"])
def settings_main_coin():
    """主币种读写：GET 返回当前值；POST {coin:"USDT"} 保存，coin 为空则清除。"""
    if not STATE.get("settings"):
        _load_settings()
    st = STATE.setdefault("settings", {})
    coins = [{"code": c, "icon": "/icons/%s" % COIN_ICON_NAME[c]}
             for c in sm.MAIN_COINS]
    if request.method == "GET":
        return jsonify({"code": 200, "message": "success", "data": {
            "mainCoin": st.get("mainCoin") or "", "coins": coins}})

    body = request.get_json(silent=True) or {}
    coin = (body.get("coin") or body.get("mainCoin") or "").strip().upper()
    if coin and coin not in sm.MAIN_COINS:
        return jsonify({"code": 1, "msg": "不支持的币种: %s" % coin})
    st["mainCoin"] = coin
    _save_settings()
    log("主币种已设置: %s" % (coin or "(清空)"), "success")
    return jsonify({"code": 200, "message": "success",
                    "data": {"mainCoin": coin, "coins": coins}})


@app.route("/api/settings/reset", methods=["POST"])
def settings_reset():
    STATE["settings"] = sm.parse(sm.dump(sm.DEFAULT))
    _save_settings()
    log("投注配置已恢复默认", "warn")
    return jsonify({"code": 200, "message": "success", "data": STATE["settings"]})


# ==================== 12 玩法配置（play_cfg）====================

PLAY_CFG_FILE = os.path.join(DATA_DIR, "engine_plays.json")


def _play_cfg_file(username=None):
    """当前用户的玩法配置文件路径。"""
    if _uc is not None:
        try:
            return _uc.path_of("engine_plays.json", username)
        except Exception:
            pass
    return PLAY_CFG_FILE


def _load_play_cfg(username=None):
    """从磁盘读取 12 玩法配置；文件缺失/损坏则回退默认值。"""
    raw = None
    f = _play_cfg_file(username)
    try:
        if os.path.exists(f):
            with open(f, "r", encoding="utf-8") as fh:
                raw = json.load(fh)
    except Exception as e:
        log("玩法配置读取失败，回退默认: %s" % e, "warn")
        raw = None
    STATE["play_cfg"] = pm.parse_module_all(raw or {})
    return STATE["play_cfg"]


def _save_play_cfg():
    """把 STATE['play_cfg'] 落盘。"""
    cfg = STATE.get("play_cfg") or pm.default_all()
    STATE["play_cfg"] = pm.parse_module_all(cfg)
    try:
        with open(_play_cfg_file(), "w", encoding="utf-8") as f:
            json.dump(STATE["play_cfg"], f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("玩法配置保存失败: %s" % e, "error")
        return False
    return True


def _fill_fav_algos(key, fields):
    """【mk262】把 algorithm 模块的 customAlgos 字段 options 填成「该用户收藏的算法」。

    收藏数据来自 algo_fav（每用户一份），只返回 key/label/dim 三个字段，
    前端渲染成多选列表。没收藏时 options 为空，前端显示引导文案。
    """
    if key != "algorithm" or not fields:
        return fields
    try:
        import algo_fav as AF
        u = getattr(request, "username", None)
        items = AF.load(u) if u else []
    except Exception:
        items = []
    opts = []
    for x in items:
        if not isinstance(x, dict):
            continue
        k = str(x.get("key") or "").strip()
        if not k:
            continue
        opts.append({
            "v": k,
            "label": str(x.get("label") or k),
            "dim": str(x.get("dim") or ""),
            "source": str(x.get("source") or ""),
        })
    out = []
    for f in fields:
        if isinstance(f, dict) and f.get("key") == "customAlgos":
            g = dict(f)
            g["options"] = opts
            out.append(g)
        else:
            out.append(f)
    return out


@app.route("/api/play/config", methods=["GET"])
def play_config_get():
    """返回 12 玩法元数据 + 当前配置 + 枚举/边界，供前端渲染卡片与浮层。"""
    cfg = STATE.get("play_cfg") or _load_play_cfg()
    # 多任务视图：把扁平配置升级为 {pickMode, tasks:[...]}，兼容旧数据
    mods = pm.parse_module_all(cfg)
    plays = []
    for p in pm.PLAYS:
        k = p["key"]
        mod = mods.get(k, {})
        plays.append({
            "key": k,
            "no": p.get("no"),
            "icon": p.get("icon"),
            "title": p.get("title"),
            "desc": p.get("desc", ""),
            "enabled": bool(STATE["strategies"].get(k, False)),
            "config": mod,
            # 兼容旧前端：扁平视图
            "flat": pm._flatten_module(k, mod),
            "fields": pm.PLAY_FIELDS.get(k, []),
            "extra_fields": _fill_fav_algos(k, pm.module_extra_fields(k)),
            "task_fields": pm.TASK_FIELDS,
            "task_enums": pm.TASK_ENUMS,
            "task_labels": pm.TASK_LABELS,
            "task_ranges": pm.TASK_RANGES,
            "task_default": pm.TASK_DEFAULT,
            "module_summary": pm.module_summary(k, mod),
            "summary": pm.summary_of(k, pm._flatten_module(k, mod)),
        })
    return jsonify({"code": 200, "message": "success", "data": {
        "plays": plays,
        "taskLimit": pm.TASK_LIMIT,
        "enums": pm.PLAY_ENUMS,
        "ranges": pm.PLAY_RANGES,
        "bools": pm.PLAY_BOOLS,
        "betRules": pm.BET_CONTENT_RULES,
        "strategies_order": pm.STRATEGY_PRIORITY,
    }})


@app.route("/api/play/config", methods=["POST"])
def play_config_post():
    """保存单个或全部玩法配置。body: {key: {...}} 或 {all: {...}, enabled: {key:bool}}"""
    body = request.get_json(silent=True) or {}
    cur = STATE.get("play_cfg") or _load_play_cfg()

    if "enabled" in body and isinstance(body["enabled"], dict):
        for k, v in body["enabled"].items():
            if k in STATE["strategies"]:
                STATE["strategies"][k] = bool(v)

    payload = body.get("all") if isinstance(body.get("all"), dict) else body
    touched = []
    for k in pm.PLAYS_BY_KEY:
        if k in payload and isinstance(payload[k], dict):
            cur[k] = pm.parse_module(k, payload[k])
            touched.append(k)

    STATE["play_cfg"] = pm.parse_module_all(cur)
    _save_play_cfg()
    _save_state()
    if touched:
        log("玩法配置已更新: %s" % ", ".join(touched), "success")
    return jsonify({"code": 200, "message": "success", "data": {
        "play_cfg": STATE["play_cfg"],
        "modules": pm.parse_module_all(STATE["play_cfg"]),
        "strategies": STATE["strategies"],
    }})


# ============ 引擎调用算法广场：按类型/口径取 Top-N（1:1 对齐 ft-28 算法大厅）============
_SORT_ALIAS = {
    "rate20": "rate20", "rate100": "rate100",
    "streak": "cur_hit", "cur_hit": "cur_hit",
    "cur_miss": "cur_miss", "max_hit": "max_hit",
    "max_miss": "max_miss", "new": "new",
}


@app.route("/api/algo/hall_top")
def algo_hall_top():
    """引擎算法大厅数据源：返回各投注类型下排序后的 Top-N 算法。
    query: type=dx|ds|sz|dz|q4  sort=rate20|rate100|streak|cur_miss|max_hit|new
           window=20|100  limit=1  only_builtin=0|1"""
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    cat = (request.args.get("type") or "dx").lower()
    if cat not in AS.CATS:
        cat = "dx"
    sort_in = (request.args.get("sort") or "rate20").lower()
    sort = _SORT_ALIAS.get(sort_in, "rate20")
    try:
        win = int(request.args.get("window") or 20)
    except Exception:
        win = 20
    if win not in (20, 100):
        win = 20
    try:
        limit = int(request.args.get("limit") or 1)
    except Exception:
        limit = 1
    limit = max(1, min(limit, 100))
    only_builtin = (request.args.get("only_builtin") or "") in ("1", "true", "yes")

    _v1 = ""
    try:
        _v1 = (STATE.get("user") or {}).get("username") or ""
    except Exception:
        _v1 = ""
    items = AS.list_algos(cat=cat, sort=sort, order="desc",
                          limit=max(limit * 4, 40), viewer=_v1)
    out = []
    for it in items:
        if only_builtin and not it.get("builtin"):
            continue
        st = it.get("stats") or {}
        rec = {
            "id": it.get("id"),
            "name": it.get("name"),
            "cat": it.get("cat"),
            "catName": AS.CAT_NAME.get(it.get("cat"), it.get("cat")),
            "author": it.get("author"),
            "builtin": bool(it.get("builtin")),
            "kind": it.get("kind"),
            "predict": it.get("predict"),
            "predictText": it.get("predict_text"),
            "rate20": st.get("rate20"),
            "rate100": st.get("rate100"),
            "rateAll": st.get("rate_all"),
            "samples": st.get("samples"),
            "curHit": st.get("cur_hit"),
            "curMiss": st.get("cur_miss"),
            "maxHit": st.get("max_hit"),
            "maxMiss": st.get("max_miss"),
            "hit100": st.get("hit100"),
            "miss100": st.get("miss100"),
        }
        rec["sortValue"] = rec.get({"rate20": "rate20", "rate100": "rate100",
                                    "cur_hit": "curHit", "cur_miss": "curMiss",
                                    "max_hit": "maxHit", "max_miss": "maxMiss"}.get(sort, "rate20"))
        out.append(rec)
        if len(out) >= limit:
            break

    return jsonify({"code": 200, "message": "success", "data": {
        "type": cat,
        "typeName": AS.CAT_NAME.get(cat, cat),
        "sort": sort,
        "sortInput": sort_in,
        "window": win,
        "limit": limit,
        "total": len(out),
        "items": out,
        "top": out[0] if out else None,
        "cats": [{"key": k, "name": v} for k, v in AS.CAT_NAME.items()],
    }})


@app.route("/api/algo/hall_top_all")
def algo_hall_top_all():
    """一次性返回全部类型的 Top1，供「同步算法广场」自动填充各任务。"""
    if AS is None:
        return jsonify({"code": 1, "msg": "算法模块未加载"})
    try:
        limit = int(request.args.get("limit") or 1)
    except Exception:
        limit = 1
    sort = _SORT_ALIAS.get((request.args.get("sort") or "rate20").lower(), "rate20")
    res = {}
    for c in AS.CATS:
        _v2 = ""
        try:
            _v2 = (STATE.get("user") or {}).get("username") or ""
        except Exception:
            _v2 = ""
        items = AS.list_algos(cat=c, sort=sort, order="desc",
                              limit=max(limit, 1), viewer=_v2)
        res[c] = [{
            "id": it.get("id"), "name": it.get("name"),
            "catName": AS.CAT_NAME.get(c, c),
            "predictText": it.get("predict_text"),
            "rate20": (it.get("stats") or {}).get("rate20"),
            "rate100": (it.get("stats") or {}).get("rate100"),
            "curHit": (it.get("stats") or {}).get("cur_hit"),
            "curMiss": (it.get("stats") or {}).get("cur_miss"),
            "builtin": bool(it.get("builtin")),
        } for it in items]
    return jsonify({"code": 200, "message": "success", "data": {
        "sort": sort, "byCat": res,
        "cats": [{"key": k, "name": v} for k, v in AS.CAT_NAME.items()],
    }})


@app.route("/api/user/change_password", methods=["POST"])
@require_auth
def change_password():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    old, new = body.get("old") or "", body.get("new") or ""
    u = USERS.get(request.username)
    if not u:
        return jsonify({"code": 401, "msg": "用户不存在"}), 401
    if not _verify(request.username, old):
        return jsonify({"code": 1, "msg": "原密码错误"})
    if len(new) < 6:
        return jsonify({"code": 1, "msg": "新密码至少 6 位"})
    u["salt"] = secrets.token_hex(16)
    u["pwd_hash"] = _hash_pwd(new, u["salt"])
    _save_users()
    # 改密后踢掉其它会话，只保留当前
    with _SESS_LOCK:
        for tk in [k for k, v in SESSIONS.items() if v["username"] == request.username and k != request.token]:
            SESSIONS.pop(tk, None)
        _save_sessions()
    log("%s 密码已修改" % request.username, "warn")
    return jsonify({"code": 0, "msg": "密码已修改，请重新登录其它设备"})


import admin_api
admin_api.register(app)


if __name__ == "__main__":
    _load_users()
    _load_sessions()
    # 【多用户】为所有已知用户加载各自的状态
    try:
        if _uc is not None:
            moved = _uc.migrate_global_to_user("admin")
            if moved:
                log("已把全局状态迁移到 admin 目录: %s" % ",".join(moved))
    except Exception as e:
        log("状态迁移异常: %r" % (e,), "warn")
    _boot_all_users()
    threading.Thread(target=_poll_loop, daemon=True).start()
    threading.Thread(target=_dataset_loop, daemon=True).start()
    threading.Thread(target=_pending_delete_loop, daemon=True).start()   # 【mk86】自毁兜底重删

    # 【mk440】疯狂的一天：定时结算
    #   活动日结束后需要给付费 VIP 补时长。虽然用户登录时也会补（即时到账），
    #   但有人可能长期不登录，所以这里加一个后台定时任务兜底：
    #   每 10 分钟扫一次，把「已结束但还没补」的活动日补上。
    #   settle_ended() 内部按 (用户,日期) 打标记，重复跑不会多送。
    def _free_day_loop():
        import time as _t
        _last = 0.0
        while True:
            try:
                _now = _t.time()
                # 每 10 分钟一次就够（活动粒度是天）
                if _now - _last >= 600:
                    _last = _now
                    import free_day as _FD3
                    _cfg3 = _FD3.get_cfg()
                    if _cfg3.get("enabled") and _cfg3.get("dates"):
                        # 注意：这里必须用 sys.modules["api"] 而不是 __main__。
                        #   api.py 以 `python api.py` 启动时，本模块在 sys.modules
                        #   里同时登记为 "__main__" 和 "api"；但 admin_site 等其他
                        #   模块 import 到的是 "api" 这个名字，两者是不同的模块对象。
                        #   USERS 只在真正跑着的那个实例里有数据，所以优先 "api"。
                        _mod3 = sys.modules.get("api") or sys.modules.get("__main__")
                        # 【mk484】活动日当天先冻结（幂等，只对还没冻的人生效）
                        try:
                            _rf = _FD3.auto_freeze_today(api_module=_mod3)
                            if _rf.get("frozen"):
                                log("[疯狂的一天] 冻结 VIP 时长：%d 人（活动日 %s）"
                                    % (_rf["frozen"], _rf.get("date")), "info")
                        except Exception as _ef:
                            log("[疯狂的一天] 冻结异常: %r" % (_ef,), "warn")
                        # 已结束的活动日 → 解冻 + 补送
                        _r3 = _FD3.settle_ended(api_module=_mod3)
                        if _r3.get("granted"):
                            log("[疯狂的一天] 定时结算：补发 %d 人 %d 小时"
                                % (_r3["granted"], _r3.get("hours") or 0), "success")
            except Exception as _e3:
                try:
                    print("[free_day] 定时结算异常: %r" % (_e3,), flush=True)
                except Exception:
                    pass
            _t.sleep(60)

    threading.Thread(target=_free_day_loop, daemon=True).start()
    def _restore_tg_background():
        try:
            _started = _tg_autostart()
            try:
                import service_notice as _sn, feature_perm as _fp
                for _u in _known_users():
                    if _fp.is_allowed(_u, "service_notice") and _sn.load(_u).get("enabled"):
                        try:
                            if _uc is not None:
                                _uc.set_current(_u)
                            _sn.attach(tg, _u, 0)
                        except Exception:
                            pass
                if _uc is not None:
                    _uc.clear_current()
            except Exception as _sne:
                log("服务通知监听恢复失败: %r" % (_sne,), "warn")
            if _started:
                log("TG worker 已启动: %s" % ", ".join(_started))
            # 【mk400】抢红包监听恢复：必须在 TG worker 起来之后再做
            try:
                import redpacket_grab as _rp3
                _rp3.restore_all(tg, _known_users())
                log("抢红包监听恢复完成")
            except Exception as _rpe:
                log("抢红包监听恢复失败: %r" % (_rpe,), "warn")
            _follow_boot()
        except Exception as e:
            log("TG background start failed: %s" % e, "error")
    threading.Thread(target=_restore_tg_background, daemon=True).start()
    # 【mk102】算法大厅预热：后台先算好当期杀号（冷启要 2.3s）
    _rk_prewarm_bg()
    log("fuwu qidong http://127.0.0.1:8899")
    app.run(host="0.0.0.0", port=8899, debug=False, threaded=True)