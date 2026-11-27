# -*- coding: utf-8 -*-
"""
战神飞投 - 复刻后端 (Flask)
对齐 ft-28.com 的接口路径，数据源接 pc28.cn 实际开奖
"""
import os
import sys
import json
import time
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

app = Flask(__name__, static_folder=".", static_url_path="")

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
        return jsonify({"code": 500, "msg": "服务内部异常：%s" % e, "data": None}), 500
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


@app.route("/api/ping", methods=["GET", "OPTIONS"])
def api_ping():
    return jsonify({"ok": True, "ts": int(time.time())})
DATA_DIR = os.path.dirname(os.path.abspath(__file__))
# 419FT 前端目录（作为浏览器访问的主界面；后端 API 同源供 419FT 对接）
N28_DIR = os.path.join(os.path.dirname(os.path.dirname(DATA_DIR)), "n28-frontend")
STATE_FILE = os.path.join(DATA_DIR, "engine_state.json")
USERS_FILE = os.path.join(DATA_DIR, "users.json")
SESSIONS_FILE = os.path.join(DATA_DIR, "sessions.json")
SESSION_TTL = 7 * 24 * 3600   # 会话 7 天
PBKDF2_ROUNDS = 120000
START_TS = time.time()

# ---------- 引擎状态 ----------
_lock = threading.Lock()
STATE = {
    "engine_running": False,
    "engine_started_at": None,
    "records": [],          # 投注记录
    "log": [],              # 引擎日志
    "strategies": {         # mk66: 5 玩法开关，默认全关（与 play_model.PLAYS 键对齐）
        "regular": False, "chase": False, "algorithm": False,
        "dragon": False, "miss": False,
    },
    "play_cfg": None,       # 5 玩法各自的配置对象（由 _load_play_cfg 填充）
    "core_strategy": None,  # 策略大厅选中的马丁策略实例（enabled / 覆盖码 / 阶梯 / 档位状态）
    "user": {
        "username": "admin", "password": "admin123",
        "vip_expire": "2026-12-31", "balance": 0.0,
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


def _load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        for k in ("engine_running", "engine_started_at", "strategies", "core_strategy",
                  "user", "records",
                  "windows", "current_issue", "tg_bound_at", "tg_last_login"):
            if k in d:
                STATE[k] = d[k]
    except Exception:
        pass
    # mk66：只认白名单键（与 STATE["strategies"] 对齐），旧状态文件里的废弃玩法键直接丢弃
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            _d = json.load(f)
        _old = _d.get("strategies")
        if isinstance(_old, dict):
            _aligned = {k: False for k in STATE["strategies"]}
            for _k in list(_aligned.keys()):
                if _k in _old:
                    _aligned[_k] = bool(_old[_k])
            STATE["strategies"] = _aligned
    except Exception:
        pass
    # [安全策略·加固] 引擎绝不随服务启动自动恢复运行：
    # 进程重启（守护脚本/手动/崩溃回收）后必须由用户在 UI 显式「确认启动」才会开始自动投注。
    # 这里同时清空运行态与心跳，避免任何残留让引擎"自己就跑起来"。
    STATE["engine_running"] = False
    STATE["engine_started_at"] = None

    _load_settings()
    _load_play_cfg()


def _load_state_snapshot_strategies():
    """【mk65】只读磁盘 engine_state.json 里的 strategies，返回 {key:bool}。
    用于启动前与内存态比对，防止用陈旧配置下单。"""
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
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
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({k: STATE[k] for k in
                       ("engine_running", "engine_started_at", "strategies",
                        "core_strategy",
                        "user", "records", "windows", "current_issue",
                        "tg_bound_at", "tg_last_login")
                       if k in STATE}, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

def _auto_start_engine(reason=""):
    """模块开关打开时自动拉起引擎。

    背景：自动追号/普通下注/特殊杀组三个模块的开关只写各自配置，
          不碰 engine_running。用户按真实用法「只开模块开关」时引擎从不运行，
          导致「开了自动投注但不下注」。
    这里统一兜底：任何模块开关置 True -> 引擎必须处于运行态。
    返回 True 表示本次调用真的启动了引擎（调用方可写日志）。
    """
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
                on.append("普通下注")
        except Exception:
            pass
        try:
            import pair_store as _pk
            if _pk.load().get("enabled"):
                on.append("特殊杀组")
        except Exception:
            pass
        log("引擎已自动启动（%s），启用策略: %s" % (reason or "模块开关", ",".join(on) or "无"),
            "success")
        return True
    except Exception as _e:
        log("引擎自动启动失败: %r" % (_e,), "error")
        return False


# ---------- 用户体系 / 会话 ----------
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
        "balance": 0.0,
        "invite_code": "ZS" + secrets.token_hex(3).upper(),
        "invite_by": None,
        "created_at": int(time.time()),
        "trial_used": False,
    }

def _load_users():
    global USERS
    try:
        with open(USERS_FILE, "r", encoding="utf-8") as f:
            USERS = json.load(f)
    except Exception:
        USERS = {}
    if not USERS:
        USERS["admin"] = _new_user("admin", "admin123")
        USERS["admin"]["vip_expire"] = "2026-12-31"
        _save_users()

def _save_users():
    try:
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(USERS, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("save users error:", repr(e), flush=True)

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
    """管理员判定：显式 is_admin 标记为真，或账号名就是内置 admin。
    用于 /api/admin/* 全系列的权限闸门，普通用户一律 403。"""
    if not u:
        return False
    if u.get("is_admin"):
        return True
    return u.get("username") == "admin"


# ---------------------------------------------------------------------------
# 【opt-1 全局鉴权门禁】
# 之前只有 /api/user/info、/api/card/use、/api/user/change_password 三个路由
# 挂了 @require_auth，其余（betting/start|stop、settings、follow、tg、records、
# strategies、algorithms、play、lottery、hall、admin 等）全部裸奔：
# 同一局域网内任何人绕过前端直接 curl 即可启停引擎、清空数据、注入策略。
# 现在加 before_request 全局闸：除白名单外，所有 /api/* 必须带有效 Bearer token。
# 白名单原则：
#   - /api/ping            —— watchdog / start.sh 探活用，无敏感信息
#   - /api/auth/login      —— 登录入口
#   - /api/auth/register   —— 注册入口（本身有卡密校验）
# 静态文件（/ 、/app.js 等）不走 /api/ 前缀，天然放行。
# admin 路由已有自己的 require_admin，全局闸只管「登录」，权限分级由各路由自查。
# ---------------------------------------------------------------------------
AUTH_WHITELIST = {
    "/api/ping",
    "/api/auth/login",
    "/api/auth/register",
}

# 【公开只读】无需登录即可查看的数据接口：开奖类/站点配置。
# 让浏览器打开 419 就能直接看到真实开奖，不用先登录。其余操作（引擎/策略/设置）仍需登录。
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
    "/api/core/strategies",
    "/api/core/martingale",
    "/api/hall/strategy",
    "/api/hall/plan",
    "/api/hall/meta",
    "/api/plans",
    # 二维码图片用 <img> 加载，无法带 Authorization 头，故公开只读
    "/api/tg/qr_image",
    "/api/tg/qr_status",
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
}

@app.before_request
def _global_auth_gate():
    p = request.path
    # 只管 /api/ 前缀；静态文件与非 API 路径直接放行
    if not p.startswith("/api/"):
        return None
    if p in AUTH_WHITELIST or p in PUBLIC_READ:
        return None
    username, tk = _current_user()
    if not username:
        return jsonify({"code": 401, "msg": "未登录或登录已过期"}), 401
    # 挂到 request 上，供下游路由直接使用（兼容原有 require_auth 语义）
    request.username = username
    request.token = tk
    return None


def _client_ip():
    try:
        xff = request.headers.get("X-Forwarded-For", "")
        if xff:
            return xff.split(",")[0].strip()
        return (request.remote_addr or "")[:64]
    except Exception:
        return ""


def _record_login(username):
    """记录一次登录：时间/IP/UA，保留最近 50 条。"""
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
    logs.append({"ts": int(time.time()), "ip": _client_ip(), "ua": ua})
    u["login_logs"] = logs[-50:]
    u["last_login"] = int(time.time())
    u["login_count"] = int(u.get("login_count") or 0) + 1


def _user_public(u):
    if not u:
        return None
    return {"username": u["username"], "vip_expire": u.get("vip_expire"),
            "balance": u.get("balance", 0.0), "invite_code": u.get("invite_code"),
            "created_at": u.get("created_at"), "is_admin": _is_admin(u),
            "last_login": u.get("last_login"), "login_count": u.get("login_count") or 0,
            "login_logs": (u.get("login_logs") or [])[-20:][::-1]}

CARDS_FILE = os.path.join(DATA_DIR, "cards.json")
CARDS = {}
def _load_cards():
    global CARDS
    try:
        with open(CARDS_FILE, "r", encoding="utf-8") as f:
            CARDS = json.load(f)
    except Exception:
        CARDS = {}
    if not CARDS:
        CARDS = {
            "ZS-TRIAL-30D": {"days": 30, "used_by": None, "used_at": None},
            "ZS-VIP-90D": {"days": 90, "used_by": None, "used_at": None},
            "ZS-SVIP-365D": {"days": 365, "used_by": None, "used_at": None},
        }
        _save_cards()
    return CARDS
def _save_cards(cards=None):
    try:
        with open(CARDS_FILE, "w", encoding="utf-8") as f:
            json.dump(cards if cards is not None else CARDS, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print("save cards error:", repr(e), flush=True)




def log(msg, level="info"):
    with _lock:
        STATE["log"].append({
            "ts": datetime.now().strftime("%m-%d %H:%M:%S"),
            "level": level, "msg": msg,
        })
        STATE["log"] = STATE["log"][-500:]
    print("[%s] %s" % (level, msg), flush=True)


# ---------- 开奖轮询线程：新一期自动记录 ----------
def _poll_loop():
    last_q = None
    while True:
        try:
            it = pc28.get_latest(GAME_TYPE, timeout=10)
            if it:
                STATE["current_issue"] = it
                q = it.get("qishu")
                if q and q != last_q:
                    if last_q is not None:
                        log("开奖 第%s期 和值%s" % (q, it.get("sum")))
                    last_q = q
                    _append_dataset_row(it)
            # 引擎调度：每轮都跑一次（内部做期号去重与运行态判断）
            try:
                r = dispatch.tick(STATE, pc28, getattr(tg, "WORKER", None), log, GAME_TYPE)
                if r:
                    log("[dispatch] %s" % r)
            except Exception as e:
                log("调度异常 %r" % (e,), "error")
        except Exception as e:
            log("开奖轮询异常 %r" % (e,), "error")
        time.sleep(5)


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


def _dataset_loop():
    """低频全量刷新（补漏 / 纠错），每 5 分钟一次"""
    time.sleep(15)
    while True:
        try:
            r = _n28_engine().refresh_dataset()
            if r.get("fetched"):
                log("[data] 定时刷新 +%s 期 / 共 %s 期"
                    % (r.get("fetched"), r.get("total")))
        except Exception as e:
            log("算法数据集定时刷新异常 %r" % (e,), "error")
        time.sleep(300)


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


@app.route("/api/core/strategies")
def core_strategies():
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


@app.route("/api/records")
def records():
    limit = int(request.args.get("limit", 50))
    return jsonify({"code": 0, "data": STATE["records"][-limit:][::-1]})


@app.route("/api/records/clear", methods=["POST"])
def records_clear():
    STATE["records"] = []
    _save_state()
    log("投注记录已清空", "warn")
    return jsonify({"code": 0, "msg": "已清空"})


def _enabled_modules_on():
    """收集当前所有「已启用」的下注项（引擎启动/日志共用）。

    覆盖：老协议 5 玩法 + 自带策略(马丁) + 自定义玩法 + 追号 + 普通下注 + 特殊杀组。
    修复：原实现只数 strategies 里的 5 个玩法开关，导致只开追号/普通下注/特殊杀组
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
                         ("bet_store", "普通下注"),
                         ("pair_store", "特殊杀组")):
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
    # 【mk65 安全闸】启动必须显式带 confirm=1，防止误触/前端自动调用导致静默下单
    if not body.get("confirm"):
        return jsonify({"code": 1, "msg": "启动未确认：需显式确认后才可启动引擎"})
    # 【修复】不再强制「必须先开一个策略」：
    #   引擎空转无害（无可下注项时 tick 直接返回 pre-no-prediction 不发注），
    #   用户可以「先启动引擎，再慢慢配置」。
    #   同时把追号 / 普通下注 / 特殊杀组三张卡一并计入启用项。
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
    dispatch.reset_runtime()
    _save_state()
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
    _save_state()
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
                    "main_coin": STATE.get("settings", {}).get("mainCoin", "")})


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
    """位置目录 + 系列（前端筛选用）"""
    try:
        import plan_hall as ph
        return jsonify({"code": 0, "data": {"positions": ph.positions(),
            "series": [{"key": k, "label": v} for k, v in ph.SERIES_LABEL.items()]}})
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划数据加载失败: %s" % e})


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
    """系列 -> 玩法 两级目录（自定义玩法的下拉数据）"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    return jsonify({"code": 0, "data": {"series": ph.catalog(), "sorts": ph.PICK_SORTS}})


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
@app.route("/api/rkill/hall")
def rkill_hall_api():
    """随机杀号：17 个位置的当期杀号卡片（每期随机，同期固定可查）"""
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
    return jsonify({"code": 0, "data": data})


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
    return jsonify({"code": 0, "data": {
        "before": before, "after": after,
        "fetched": r.get("fetched"), "total": r.get("total"), "err": r.get("err")}})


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
    return jsonify({"code": 0, "data": {"series": RK.catalog(),
                                         "sorts": [{"key": "rate", "label": "随机"},
                                                   {"key": "lg", "label": "随机2"}]}})


@app.route("/api/plan/top")
def plan_top_api():
    """各位置最优计划（算法大厅首屏卡片）"""
    try:
        import plan_hall as ph
    except Exception as e:
        return jsonify({"code": 1, "msg": "计划模块加载失败: %s" % e})
    try:
        limit = max(1, min(int(request.args.get("limit", 20)), 100))
    except Exception:
        limit = 20
    try:
        mr = float(request.args.get("minRate", 60))
    except Exception:
        mr = 60.0
    return jsonify({"code": 0, "data": {"list": ph.top(limit, mr)}})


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
        # 开启自定义玩法 -> 自动拉起引擎
        if want and not STATE.get("engine_running"):
            _auto_start_engine("自定义玩法开关")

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
        return jsonify({"code": 0, "data": CH.view()})

    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    ok, msg, data = CH.apply_body(body, log=log)
    if not ok:
        return jsonify({"code": 1, "msg": msg, "data": CH.view()})
    # 开启自动追号 -> 自动拉起引擎（用户只开开关也能真的下注）
    if body.get("enabled") and not STATE.get("engine_running"):
        _auto_start_engine("自动追号开关")
        return jsonify({"code": 0, "msg": (msg or "") + "；引擎已自动启动",
                        "data": data, "engineStarted": True})
    return jsonify({"code": 0, "msg": msg, "data": data})


@app.route("/api/bet", methods=["GET", "POST"])
def bet_api():
    """普通下注（大小/单双/组合盘）+ 倍投 + 对接算法大厅杀组。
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
    # 开启普通下注 -> 自动拉起引擎
    if body.get("enabled") and not STATE.get("engine_running"):
        _auto_start_engine("普通下注开关")
        return jsonify({"code": 0, "msg": (msg or "") + "；引擎已自动启动",
                        "data": data, "engineStarted": True})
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
    """特殊杀组（独立于普通下注）：一注组合 + 一注单双，等价杀剩下那 1 个。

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
    # 开启特殊杀组 -> 自动拉起引擎
    if body.get("enabled") and not STATE.get("engine_running"):
        _auto_start_engine("特殊杀组开关")
        return jsonify({"code": 0, "msg": (msg or "") + "；引擎已自动启动",
                        "data": data, "engineStarted": True})
    return jsonify({"code": 0, "msg": msg, "data": data})


@app.route("/api/recent_bets")
def recent_bets_api():
    """最近下注：期号 / 下注内容 / 开奖结果 / 盈亏。

    聚合 自动追号(chase) + 普通下注(bet) + 特殊杀组(pair) 三个独立模块，
    每个模块最多出两条：
      - 本期已下单但尚未开奖  -> status="pending"
      - 最近一次已结算        -> status="win" / "lose"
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

    def _bet_text(key, lb):
        if key == "chase":
            nums = lb.get("numbers") or []
            if not nums:
                return ""
            # 追号历史：和值列表 + 单注额，跟随下注格式
            per = lb.get("perAmount")
            if per is None:
                try:
                    tot = float(lb.get("amount") or 0)
                    per = round(tot / len(nums), 2) if nums else 0
                except Exception:
                    per = 0
            try:
                import betfmt as _bf
                return _bf.join_numbers(nums, per)
            except Exception:
                return "\u548c\u503c " + "/".join(str(x) for x in nums)
        # 其余玩法：内容 + 金额，跟随下注格式
        try:
            import betfmt as _bf
            return _bf.join_pairs([{"content": it.get("content"),
                                    "amount": it.get("amount")}
                                   for it in (lb.get("items") or [])
                                   if it.get("content")])
        except Exception:
            return " ".join("%s/%s" % (it.get("content"), _fmt_amt(it.get("amount")))
                            for it in (lb.get("items") or []) if it.get("content"))

    limit = int(request.args.get("limit", 8) or 8)
    out = []
    mods = []
    for key, name, modname in (("chase", "\u81ea\u52a8\u8ffd\u53f7", "chase_store"),
                               ("bet", "\u666e\u901a\u4e0b\u6ce8", "bet_store"),
                               ("pair", "\u7279\u6b8a\u6740\u7ec4", "pair_store")):
        try:
            mod = __import__(modname)
        except Exception:
            continue
        mods.append((key, name, mod))

    for key, name, mod in mods:
        try:
            d = mod.load()
        except Exception:
            continue
        st = d.get("state") or {}
        lb = st.get("lastBet")
        lr = st.get("lastResult")
        # 本期已下、还没开奖
        if isinstance(lb, dict) and lb.get("issue"):
            out.append({
                "issue": str(lb.get("issue")),
                "core": key, "coreName": name,
                "betText": _bet_text(key, lb),
                "killed": lb.get("killed"),
                "amount": float(lb.get("amount") or 0),
                "status": "pending",
                "sum": None, "draw": None, "profit": None,
                "ts": int(lb.get("ts") or 0),
            })
        # 最近一次已结算
        if isinstance(lr, dict) and lr.get("issue"):
            s = lr.get("sum")
            out.append({
                "issue": str(lr.get("issue")),
                "core": key, "coreName": name,
                "betText": (lr.get("betText") or " ".join(lr.get("hit") or [])),
                "killed": lr.get("killed"),
                "amount": float(lr.get("amount") or 0),
                "status": "win" if lr.get("win") else "lose",
                "sum": (int(s) if s is not None else None),
                "draw": _draw_of(s),
                "profit": float(lr.get("profit") or 0),
                "hits": lr.get("hit") or [],
                "ts": int(lr.get("ts") or 0),
            })

    def _sort_key(x):
        try:
            n = -int(str(x.get("issue") or 0))
        except Exception:
            n = 0
        return (n, 0 if x.get("status") == "pending" else 1)

    out.sort(key=_sort_key)
    return jsonify({"code": 0, "data": {"list": out[:limit], "total": len(out)}})


@app.route("/api/pair/kill")
def pair_kill_api():
    """算法大厅杀组预览（特殊杀组视角）：某算法杀哪个组合 → 该同下哪两注。"""
    try:
        import pair_store as PS
    except Exception as e:
        return jsonify({"code": 1, "msg": "特殊杀组模块加载失败: %s" % e})
    algo = (request.args.get("algo") or "").strip() or None
    return jsonify({"code": 0, "data": PS.kill_preview(algo)})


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
            # 开启自带策略 -> 自动拉起引擎（用户只点这个开关也能真的下注）
            if want and not STATE.get("engine_running"):
                _auto_start_engine("自带策略开关")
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
@app.route("/api/auth/login", methods=["POST"])
def login():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    if not u or not p:
        return jsonify({"code": 1, "msg": "请输入账号和密码"})
    if not _verify(u, p):
        log("登录失败: %s" % u, "warn")
        return jsonify({"code": 1, "msg": "账号或密码错误"})
    tk = _issue_token(u)
    _record_login(u)
    _save_users()
    log("用户 %s 登录成功" % u, "success")
    return jsonify({"code": 0, "msg": "登录成功", "token": tk,
                    "data": _user_public(USERS.get(u))})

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


@app.route("/api/auth/register", methods=["POST"])
def register():
    body = request.get_json(silent=True) or {}
    if not isinstance(body, dict):
        body = {}
    u = (body.get("username") or "").strip()
    p = body.get("password") or ""
    card = (body.get("card") or "").strip().upper()
    if not re.match(r"^[A-Za-z0-9_]{3,20}$", u):
        return jsonify({"code": 1, "msg": "账号需 3-20 位字母/数字/下划线"})
    if len(p) < 6:
        return jsonify({"code": 1, "msg": "密码至少 6 位"})
    if u in USERS:
        return jsonify({"code": 1, "msg": "该账号已注册"})
    # 注册必须消费一张有效未激活卡密
    if not card:
        return jsonify({"code": 1, "msg": "请输入卡密"})
    cards = _load_cards()
    info = cards.get(card)
    if not info:
        return jsonify({"code": 1, "msg": "卡密无效"})
    if info.get("used_by"):
        return jsonify({"code": 1, "msg": "该卡密已被使用"})
    days = int(info.get("days", 30))
    USERS[u] = _new_user(u, p)
    USERS[u]["vip_expire"] = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")
    info["used_by"] = u
    info["used_at"] = int(time.time())
    _save_cards(cards)
    _save_users()
    tk = _issue_token(u)
    log("新用户注册(卡密): %s +%d天 %s" % (u, days, card), "success")
    return jsonify({"code": 0, "msg": "注册成功，会员 +%d 天" % days, "token": tk,
                    "data": _user_public(USERS[u])})

@app.route("/api/user/info")
@require_auth
def user_info():
    return jsonify({"code": 0, "data": _user_public(USERS.get(request.username))})

@app.route("/api/card/use", methods=["POST"])
@require_auth
def card_use():
    body = request.get_json(silent=True) or {}
    card = (body.get("card") or "").strip().upper()
    if not card:
        return jsonify({"code": 1, "msg": "请输入卡密"})
    cards = _load_cards()
    info = cards.get(card)
    if not info:
        return jsonify({"code": 1, "msg": "卡密无效"})
    if info.get("used_by"):
        return jsonify({"code": 1, "msg": "该卡密已被使用"})
    days = int(info.get("days", 30))
    u = USERS.get(request.username)
    base = datetime.now()
    try:
        cur = datetime.strptime(u["vip_expire"], "%Y-%m-%d") if u.get("vip_expire") else None
        if cur and cur > base:
            base = cur
    except Exception:
        pass
    u["vip_expire"] = (base + timedelta(days=days)).strftime("%Y-%m-%d")
    info["used_by"] = request.username
    info["used_at"] = int(time.time())
    _save_cards(cards)
    _save_users()
    log("卡密 %s 激活成功，%s +%d 天" % (card, request.username, days), "success")
    return jsonify({"code": 0, "msg": "续费成功，会员已延长 %d 天" % days,
                    "data": _user_public(u)})


@app.route("/api/site-config")
def site_config():
    return jsonify({"code": 0, "data": {
        "site_name": "战神飞投", "slogan": "算法 预测 自动投注",
        "game_type": GAME_TYPE, "uptime": int(time.time() - START_TS),
        "version": "1.0.0",
    }})


# ---------- TG 账号绑定（真实 telethon 实现） ----------
import tg_api as tg
# ---------- 跟投模式（自动跟注） ----------
import follow_watch as fw
def _follow_boot():
    try:
        fw.WATCHER.load()
        fw.WATCHER.set_logger(log)
        fw.WATCHER.set_windows_provider(lambda: STATE.get("windows", []))
        fw.WATCHER.set_settings_provider(lambda: STATE.get("settings", {}) or {})
        fw.WATCHER.attach(tg)
        log("跟投模块已加载: %s" % json.dumps(fw.WATCHER.status(), ensure_ascii=False), "info")
    except Exception as e:
        log("跟投模块加载失败: %s" % e, "error")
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
        return jsonify({"code": 1, "msg": r.get("msg", "验证失败")})
    log("TG 验证码登录成功: %s" % (r.get("account") or {}).get("username"))
    return jsonify({"code": 0, "msg": "登录成功", "data": r})


@app.route("/api/tg/verify_2fa", methods=["POST"])
def tg_verify_2fa():
    body = request.get_json(silent=True) or {}
    pwd = str(body.get("password") or "").strip()
    if not pwd:
        return jsonify({"code": 1, "msg": "请输入二级密码"})
    r = tg.WORKER.verify_2fa(pwd)
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg", "二级密码错误")})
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


@app.route("/api/tg/qr_status")
def tg_qr_status():
    return jsonify({"code": 0, "data": tg.WORKER.qr_status_of()})


@app.route("/api/tg/qr_image")
def tg_qr_image():
    """把当前 qr_url 直接渲染成 PNG，前端 <img src> 即可显示。
    避免前端引入二维码库，也不用担心 tg:// 协议无法在浏览器打开。"""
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


@app.route("/api/tg/qr_recreate", methods=["POST"])
def tg_qr_recreate():
    r = tg.WORKER.qr_recreate()
    return jsonify({"code": 0 if r.get("ok") else 1, "data": r,
                    "msg": r.get("msg", "已刷新二维码")})


@app.route("/api/tg/qr_2fa", methods=["POST"])
def tg_qr_2fa():
    body = request.get_json(silent=True) or {}
    pwd = str(body.get("password") or "").strip()
    if not pwd:
        return jsonify({"code": 1, "msg": "请输入二级密码"})
    r = tg.WORKER.qr_2fa(pwd)
    if not r.get("ok"):
        return jsonify({"code": 1, "msg": r.get("msg", "二级密码错误")})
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
    bound_at = STATE.get("tg_bound_at") or ""
    last_login = STATE.get("tg_last_login") or ""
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
        r = WORKER.ask_balance(tg_target, wait=wait)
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


@app.route("/api/tg/bet_window/toggle", methods=["POST"])
def tg_window_toggle():
    body = request.get_json(silent=True) or {}
    for w in STATE.get("windows", []):
        if str(w.get("id")) == str(body.get("id")):
            w["enabled"] = bool(body.get("enabled", not w.get("enabled", True)))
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
    w = {"id": wid if wid else (len(wlist) + 1),
         "title": body.get("name") or ("窗口%d" % (len(wlist) + 1)),
         "name": body.get("name") or ("窗口%d" % (len(wlist) + 1)),
         "username": body.get("username") or "",
         "kind": body.get("kind") or "",
         "enabled": True, "is_main": len(wlist) == 0}
    wlist.append(w)
    _save_state()
    return jsonify({"code": 0, "msg": "已添加", "data": w})


@app.route("/api/tg/bet_window/list")
def tg_window_list():
    return jsonify({"code": 0, "data": STATE.get("windows", [])})


@app.route("/api/tg/bet_window/del", methods=["POST"])
def tg_window_del():
    body = request.get_json(silent=True) or {}
    wlist = STATE.get("windows", [])
    for i, w in enumerate(wlist):
        if str(w.get("id")) == str(body.get("id")):
            wlist.pop(i)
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
        log("跟投配置已保存: %s 个任务, 启用 %s 个" % (len((r.get("data") or {}).get("tasks") or []), sum(1 for t in ((r.get("data") or {}).get("tasks") or []) if t.get("enabled"))))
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
    items = AS.list_algos(cat=cat, keyword=kw, author=author,
                          only_fav=only_fav, sort=sort, order=order, limit=limit)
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

# 主币种 -> 图标文件名（web/icons/ 下）
COIN_ICON_NAME = {
    "USDT": "USDT.svg",
    "CNY": "CNY.svg",
    "KKCOIN": "KKCOIN.png",
    "TRX": "TRX.png",
}


def _load_settings():
    """启动时回读，缺失则落一份 DEFAULT。"""
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            raw = f.read()
        obj = sm.parse(raw) or sm.parse(json.loads(raw) if raw.strip().startswith("{") else None)
        if obj:
            STATE["settings"] = obj
            return
    except Exception:
        pass
    STATE["settings"] = sm.parse(sm.dump(sm.DEFAULT))


def _save_settings():
    try:
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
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


def _load_play_cfg():
    """从磁盘读取 12 玩法配置；文件缺失/损坏则回退默认值。"""
    raw = None
    try:
        if os.path.exists(PLAY_CFG_FILE):
            with open(PLAY_CFG_FILE, "r", encoding="utf-8") as f:
                raw = json.load(f)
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
        with open(PLAY_CFG_FILE, "w", encoding="utf-8") as f:
            json.dump(STATE["play_cfg"], f, ensure_ascii=False, indent=2)
    except Exception as e:
        log("玩法配置保存失败: %s" % e, "error")
        return False
    return True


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
            "extra_fields": pm.module_extra_fields(k),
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

    items = AS.list_algos(cat=cat, sort=sort, order="desc", limit=max(limit * 4, 40))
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
        items = AS.list_algos(cat=c, sort=sort, order="desc", limit=max(limit, 1))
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
    _load_state()
    _load_users()
    _load_sessions()
    _load_cards()
    threading.Thread(target=_poll_loop, daemon=True).start()
    threading.Thread(target=_dataset_loop, daemon=True).start()
    try:
        tg.WORKER.start()
    except Exception as e:
        log("TG thread start failed: %s" % e, "error")
    _follow_boot()
    log("fuwu qidong http://127.0.0.1:8899")
    app.run(host="0.0.0.0", port=8899, debug=False, threaded=True)