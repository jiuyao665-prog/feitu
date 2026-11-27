# -*- coding: utf-8 -*-
"""app.py —— Telegram Mini App 服务端

2026-11-21 修复：
  A1【致命】/api/groups/dialogs 在引擎运行时用同一个 session 文件另开
            TelegramClient → SQLite "database is locked"。已改为优先复用
            worker 里正在运行的 client（worker.runtime_dialogs）。
  A2【严重】返回的群 id 是正数 entity.id，而 worker 用同一正数建 targets，
            与 event.chat_id(-100xxx) 对不上。现在同时返回 id 与 chat_id，
            worker 侧也已做归一匹配，双保险。
  A3【严重】没有「验证 AI 真的能说话」的入口 —— 用户配完只能等群里来消息。
            新增 POST /api/ai/preview：用你配置的 Key/模型，基于一段样例群聊
            完整跑一遍人格 + 过滤 + 开奖注入，直接返回 AI 会发的那句话。
  A4【严重】/api/ai/save 传空 key 表示"不修改"，导致用户永远无法清空 Key。
            现在空 key = 不修改，显式 {"key": null} = 清空。
  A5【中】新增 GET /api/diag 自检：依赖、session、Key、模型、群、引擎状态一次看全。
  A6【中】日志接口支持 kind 过滤与更大 limit，便于定位"为什么不发"。
  A7【中】initData 校验：auth_date 缺失时不再静默放过，而是记录（仍放行，
            避免旧版 WebView 被误伤）。
"""
import io
import os
import sys
import json
import time
import hmac
import hashlib
import threading
import urllib.parse

from flask import Flask, request, jsonify, send_from_directory, Response

import store
import worker
import ai_client
import persona
import ai_filter
import tgdevice

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

BOT_TOKEN = os.environ.get("WATER_BOT_TOKEN") or ""
BOT_USERNAME = os.environ.get("WATER_BOT_USERNAME") or "siyaojiulyl_bot"
API_ID = int(os.environ.get("WATER_API_ID") or 32682144)
API_HASH = os.environ.get("WATER_API_HASH") or "fd782f6b73f173bb5efe4d56c38048fc"

DATA = store.DATA

app = Flask(__name__, static_folder=os.path.join(HERE, "static"))


# ==================== Telegram initData 校验 ====================

def verify_init_data(init_data, verbose=False):
    """校验 Telegram WebApp initData，返回 user dict 或 None。"""
    if not init_data:
        if verbose:
            print("[auth] FAIL: initData 为空", flush=True)
        return None

    try:
        pairs = urllib.parse.parse_qsl(init_data, keep_blank_values=True)
        d = dict(pairs)
        recv_hash = d.pop("hash", "")
        if not recv_hash:
            if verbose:
                print("[auth] FAIL: 缺 hash，字段有 %s" % list(d.keys()), flush=True)
            return None

        items = sorted("%s=%s" % (k, v) for k, v in d.items())
        check_str = "\n".join(items)

        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check_str.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, recv_hash):
            if verbose:
                print("[auth] FAIL: hash 不匹配", flush=True)
            return None

        try:
            at = int(d.get("auth_date") or 0)
            if at and (time.time() - at) > 86400 * 30:
                if verbose:
                    print("[auth] FAIL: auth_date 过期", flush=True)
                return None
            if not at and verbose:
                print("[auth] WARN: initData 无 auth_date（旧版 WebView）", flush=True)
        except Exception:
            pass

        u = json.loads(d.get("user") or "{}")
        if not u.get("id"):
            if verbose:
                print("[auth] FAIL: user 无 id", flush=True)
            return None
        return u
    except Exception as e:
        if verbose:
            print("[auth] FAIL: 异常 %r" % e, flush=True)
        return None


def current_user():
    init = request.headers.get("X-Init-Data") or ""
    if not init:
        init = request.args.get("initData") or ""
    if not init:
        try:
            b = request.get_json(silent=True) or {}
            init = b.get("initData") or ""
        except Exception:
            pass

    u = verify_init_data(init, verbose=True)
    if u:
        return store.ensure_user(u["id"], u.get("username") or "",
                                 (u.get("first_name") or "") + (u.get("last_name") or ""))

    try:
        print("[auth] 401 path=%s ua=%s init_len=%d" % (
            request.path,
            (request.headers.get("User-Agent") or "")[:50],
            len(init or "")), flush=True)
    except Exception:
        pass

    if os.environ.get("WATER_DEV_UID") and request.remote_addr in ("127.0.0.1", "::1"):
        return store.ensure_user(int(os.environ["WATER_DEV_UID"]), "dev", "Dev")
    return None


def need_user(fn):
    from functools import wraps

    @wraps(fn)
    def inner(*a, **kw):
        u = current_user()
        if not u:
            return jsonify({"ok": False, "err": "未授权：请在 Telegram 内打开"}), 401
        request.uid = u["tg_uid"]
        request.user = u
        return fn(*a, **kw)
    return inner


def pub(u):
    key_plain = store.dec_key(u.get("ai_key_enc") or "")
    cfg = u.get("cfg") or {}
    return {
        "uid": u["tg_uid"],
        "username": u.get("tg_username") or "",
        "name": u.get("tg_name") or "",
        "enabled": bool(u.get("enabled")),
        "tg_bound": bool(u.get("tg_session")),
        "tg_phone": u.get("tg_phone") or "",
        "ai": {
            "base": u.get("ai_base") or "",
            "provider": u.get("ai_provider") or "",
            "model": u.get("ai_model") or "",
            "has_key": bool(key_plain),
            "key_mask": store.mask_key(key_plain),
        },
        "cfg": cfg,
        "stat": store.get_stat(u["tg_uid"]),
        # 兼容老前端：没有 accounts 时返回单账号状态
        "runtime": worker.status(store.rk_of(u["tg_uid"])),
        # 多账号已取消（2026-11-21 回退），不再返回 accounts
    }


def _pub_accounts(uid):
    """输出该用户绑定的所有 TG 号 + 各自运行状态。"""
    out = []
    for a in store.list_accounts(uid):
        rk = a["rk"]
        st = worker.status(rk)
        cfg = a.get("cfg") or {}
        out.append({
            "slot": a["slot"],
            "rk": rk,
            "label": a.get("label") or ("账号%d" % (a["slot"] + 1)),
            "phone": a.get("phone") or "",
            "bound": bool(a.get("session")),
            "tg_id": a.get("tg_id"),
            "tg_name": a.get("tg_name") or "",
            "enabled": bool(a.get("enabled")),
            "cfg": cfg,
            "groups": len(cfg.get("groups") or []),
            "running": bool(st.get("running")),
            "run_groups": st.get("groups", 0),
            "me": st.get("me", ""),
            "last_error": st.get("last_error", ""),
        })
    return out


# ==================== 静态页 ====================

def _nocache(body, mime):
    resp = Response(body, mimetype=mime)
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@app.route("/")
def index():
    p = os.path.join(HERE, "static", "index.html")
    if not os.path.exists(p):
        return "UI 尚未部署", 404
    with open(p, "r", encoding="utf-8") as f:
        html = f.read()

    # 把静态资源的版本号换成「文件修改时间」，每次改完前端版本号自动变，
    # 浏览器/WebView 就不可能再拿旧缓存。这是踩了多次坑之后的固定做法。
    try:
        ver = str(int(os.path.getmtime(p)))
    except Exception:
        ver = str(int(time.time()))
    html = html.replace("__VER__", ver)
    html = html.replace("__BOT_USERNAME__", BOT_USERNAME)

    return _nocache(html, "text/html")


@app.route("/app")
@app.route("/app/")
def app_page():
    return index()


@app.route("/tg.js")
def tg_js():
    fp = os.path.join(HERE, "static", "tg.js")
    if not os.path.exists(fp):
        return "", 404
    with open(fp, "r", encoding="utf-8") as f:
        return _nocache(f.read(), "application/javascript")


@app.route("/static/<path:fn>")
def static_files(fn):
    return send_from_directory(os.path.join(HERE, "static"), fn)


@app.route("/ping")
def ping():
    return jsonify({"ok": True, "t": int(time.time()),
                    "dry_run": worker.DRY_RUN})


# ==================== 用户信息 ====================

@app.route("/api/me")
@need_user
def api_me():
    return jsonify({"ok": True, "data": pub(request.user)})


# ==================== 自检 ====================

@app.route("/api/diag")
@need_user
def api_diag():
    u = store.get_user(request.uid)
    key = store.dec_key(u.get("ai_key_enc") or "")
    cfg = u.get("cfg") or {}
    groups = cfg.get("groups") or []

    checks = []

    def add(name, ok, detail=""):
        checks.append({"name": name, "ok": bool(ok), "detail": detail})

    try:
        import telethon
        add("Telethon 已安装", True, getattr(telethon, "__version__", ""))
    except Exception as e:
        add("Telethon 已安装", False, repr(e))

    sess = u.get("tg_session") or ""
    sp = os.path.join(DATA, sess) if sess and not os.path.isabs(sess) else sess
    add("TG 账号已绑定", bool(sess) and os.path.exists(sp), sp or "无")

    add("AI 接口地址已填", bool(u.get("ai_base")), u.get("ai_base") or "")
    add("AI Key 已保存", bool(key), store.mask_key(key))
    add("AI 模型已选", bool(u.get("ai_model")), u.get("ai_model") or "")
    add("已选择群", bool(groups), "%d 个" % len(groups))

    rt = worker.status(request.uid)
    add("引擎运行中", rt.get("running"), "监听 %s 个群" % rt.get("groups", 0))
    if rt.get("last_error"):
        add("引擎最后错误", False, rt["last_error"])

    draw = worker._latest_draw()
    add("开奖数据可读", bool(draw),
        ("第%s期 和%s %s" % (draw.get("issue"), draw.get("total"), draw.get("combo")))
        if draw else "读不到（不影响发言，只是 AI 不知道开奖）")

    # 干跑开关是「信息」不是「异常」：单独放到 info 字段，
    # 不混进 ok/异常 计数，否则用户每次自检都会看到一条莫名其妙的红项。
    mode = {"dry_run": worker.DRY_RUN,
            "text": ("干跑模式：会走完决策但绝不真发" if worker.DRY_RUN
                     else "正常模式：会真实发送到群里")}

    return jsonify({"ok": True, "data": checks, "mode": mode,
                    "summary": {"total": len(checks),
                                "fail": sum(1 for c in checks if not c["ok"])}})


# ==================== AI 配置 ====================

@app.route("/api/ai/presets")
@need_user
def api_presets():
    return jsonify({"ok": True, "data": ai_client.list_presets()})


@app.route("/api/ai/save", methods=["POST"])
@need_user
def api_ai_save():
    d = request.get_json(force=True, silent=True) or {}
    kw = {}
    if (d.get("base") or "").strip():
        kw["ai_base"] = d["base"].strip()
    if (d.get("model") or "").strip():
        kw["ai_model"] = d["model"].strip()
    if (d.get("provider") or "").strip():
        kw["ai_provider"] = d["provider"].strip()

    # A4：key 不传 = 不改；传 "" = 不改；传 null = 清空；传值 = 覆盖
    if "key" in d:
        k = d.get("key")
        if k is None:
            kw["ai_key_enc"] = ""
        elif str(k).strip() != "":
            kw["ai_key_enc"] = store.enc_key(str(k).strip())

    if kw:
        store.update_user(request.uid, **kw)
    return jsonify({"ok": True, "data": pub(store.get_user(request.uid))})


@app.route("/api/ai/models", methods=["POST"])
@need_user
def api_ai_models():
    d = request.get_json(force=True, silent=True) or {}
    u = store.get_user(request.uid)

    base = (d.get("base") or u.get("ai_base") or "").strip()
    key = d.get("key")
    if not key:
        key = store.dec_key(u.get("ai_key_enc") or "")

    if not base:
        return jsonify({"ok": False, "err": "请先填写接口地址"})
    if not key:
        return jsonify({"ok": False, "err": "请先填写 API Key"})

    provider = (d.get("provider") or u.get("ai_provider") or "OPENAI_GENERIC").strip()
    ok, res = ai_client.list_models(base, key, provider_type=provider, timeout=25)
    if not ok:
        return jsonify({"ok": False, "err": res})
    return jsonify({"ok": True, "data": res, "count": len(res)})


@app.route("/api/ai/test", methods=["POST"])
@need_user
def api_ai_test():
    d = request.get_json(force=True, silent=True) or {}
    u = store.get_user(request.uid)
    base = (d.get("base") or u.get("ai_base") or "").strip()
    model = (d.get("model") or u.get("ai_model") or "").strip()
    key = d.get("key")
    if not key:
        key = store.dec_key(u.get("ai_key_enc") or "")
    if not key:
        return jsonify({"ok": False, "err": "请先填写 API Key"})
    if not model:
        return jsonify({"ok": False, "err": "请先选择模型"})
    provider = (d.get("provider") or u.get("ai_provider") or "OPENAI_GENERIC").strip()
    ok, msg = ai_client.test_key(base, key, model, provider_type=provider, timeout=30)
    return jsonify({"ok": ok, "msg": msg})


@app.route("/api/ai/preview", methods=["POST"])
@need_user
def api_ai_preview():
    """A3：不依赖 TG，直接验证「AI 到底会不会说话、说的是不是人话」。

    完整走一遍：垃圾过滤 → 人格 prompt → 开奖注入 → AI 调用 → 输出净化
    → 长度裁剪 → 广告拦截 → 相似度去重。
    """
    d = request.get_json(force=True, silent=True) or {}
    u = store.get_user(request.uid)

    base = (d.get("base") or u.get("ai_base") or "").strip()
    model = (d.get("model") or u.get("ai_model") or "").strip()
    provider = (d.get("provider") or u.get("ai_provider") or "OPENAI_GENERIC").strip()
    key = d.get("key") or store.dec_key(u.get("ai_key_enc") or "")

    if not key:
        return jsonify({"ok": False, "err": "请先填写 API Key"})
    if not base:
        return jsonify({"ok": False, "err": "请先填写接口地址"})
    if not model:
        return jsonify({"ok": False, "err": "请先选择模型"})

    chat = d.get("chat") or []
    target = d.get("target")
    if not chat:
        chat = [
            {"nick": "阿龙", "text": "今天又输了两千 麻了"},
            {"nick": "老周", "text": "我昨天梭哈大单 直接起飞"},
            {"nick": "阿龙", "text": "你们说这把开啥"},
            {"nick": "小胖", "text": "我觉得还是小"},
        ]
    if not isinstance(target, dict) or not target.get("text"):
        target = {"nick": "小胖", "text": "我觉得还是小", "allow_at": True}

    # 过滤演示：把被拦的也告诉用户
    kept, dropped = [], []
    for m in chat:
        t = (m.get("text") or "")
        if ai_filter.is_usable(t, False):
            kept.append(m)
        else:
            dropped.append({"text": t, "reason": ai_filter.classify(t)})

    draw = worker._latest_draw()
    sys_p = persona.build_system(draw=draw)
    user_p = persona.build_decide(kept, target=target)

    t0 = time.time()
    try:
        # max_tokens 给 300：推理型模型会把额度耗在思考上，
        # 80 会导致正文被截断返回空串（预览时表现为"AI 决定不说话"）。
        r = ai_client.chat(base, key, model,
                           [{"role": "system", "content": sys_p},
                            {"role": "user", "content": user_p}],
                           temperature=0.95, max_tokens=300,
                           provider_type=provider, timeout=60)
    except ai_client.AIError as e:
        return jsonify({"ok": False, "err": str(e),
                        "debug": {"system_prompt": sys_p, "user_prompt": user_p,
                                  "draw": draw}})
    except Exception as e:
        return jsonify({"ok": False, "err": "异常: %r" % e})

    raw = r.get("text") or ""
    text, skip = persona.clean_output(raw)
    out = {"raw": raw, "skip": skip}
    if not skip:
        text = persona.enforce_length(text, 20)
        out["final"] = text
        out["is_ad"] = persona.looks_like_ad(text)
        out["would_send"] = not out["is_ad"]
        if out["is_ad"]:
            out["reason"] = "命中广告特征被丢弃"
    else:
        out["reason"] = "AI 判断此刻不该说话（正常，说明它在遵守人格）"

    return jsonify({
        "ok": True,
        "elapsed_ms": int((time.time() - t0) * 1000),
        "tokens": r.get("tokens"),
        "result": out,
        "input": {"kept": kept, "dropped": dropped, "target": target},
        "draw": draw,
        "prompt": {"system": sys_p, "user": user_p},
    })


# ==================== 行为配置 ====================

ALLOW_CFG = ("groups", "min_gap_sec", "max_per_day", "think_gap_sec",
             "quiet_hours", "quote_prob", "allow_at", "allow_reply")


def _norm_group(g):
    """统一群条目结构：{id, chat_id, title, username}。

    id   = entity.id（正数），用于 get_entity 反查
    chat_id = Telegram 真实形态（超级群 -100xxx / 普通群 -xxx）
    两个都保留：引擎用 id 反查，频率统计与日志用 chat_id。
    """
    out = {}
    gid = g.get("id")
    cid = g.get("chat_id")
    kind = str(g.get("kind") or "")
    mega = g.get("megagroup")
    is_bcast = (kind == "channel")

    try:
        if gid is not None:
            out["id"] = int(gid)
    except Exception:
        pass

    try:
        if cid is not None:
            out["chat_id"] = int(cid)
    except Exception:
        pass

    # 用 id + 类型推导 chat_id（chat_id 缺失或形态不对时兜底）
    if "id" in out and ("chat_id" not in out or out["chat_id"] > 0):
        eid = out["id"]
        if mega is not None or is_bcast:
            out["chat_id"] = worker.entity_chat_id(
                {"megagroup": bool(mega), "broadcast": is_bcast}, eid)
        elif str(abs(eid)).startswith("100") and len(str(abs(eid))) > 7:
            out["chat_id"] = -abs(eid)
        else:
            out["chat_id"] = -eid

    if g.get("title"):
        out["title"] = str(g["title"])[:80]
    if g.get("username"):
        out["username"] = str(g["username"]).lstrip("@")[:64]
    if kind:
        out["kind"] = kind
    return out


@app.route("/api/cfg/save", methods=["POST"])
@need_user
def api_cfg_save():
    d = request.get_json(force=True, silent=True) or {}
    uid = request.uid
    try:
        slot = int(d.get("slot")) if d.get("slot") is not None else None
    except Exception:
        slot = None

    # 多账号：配置写到 accounts.cfg；单账号：写 users.cfg
    if slot is not None:
        acc = store.get_account(uid, slot)
        if not acc:
            return jsonify({"ok": False, "err": "账号不存在"})
        cfg = dict(acc.get("cfg") or {})
    else:
        u = store.get_user(uid)
        cfg = dict(u.get("cfg") or {})

    if "groups" in d:
        gs = d.get("groups")
        if isinstance(gs, list):
            cfg["groups"] = [_norm_group(g) for g in gs
                             if isinstance(g, dict) and (g.get("id") or g.get("chat_id")
                                                         or g.get("username"))]

    for k in ("min_gap_sec", "max_per_day", "think_gap_sec",
              "allow_at", "allow_reply", "quiet_hours", "quote_prob"):
        if k in d:
            cfg[k] = d[k]

    try:
        cfg["max_per_day"] = max(1, int(cfg.get("max_per_day") or 100))
        cfg["min_gap_sec"] = max(0, int(cfg.get("min_gap_sec") or 120))
        cfg["think_gap_sec"] = max(5, int(cfg.get("think_gap_sec") or 20))
        cfg["quote_prob"] = min(1.0, max(0.0, float(
            cfg.get("quote_prob") if cfg.get("quote_prob") is not None else 0.3)))
        cfg["quiet_hours"] = sorted({int(x) for x in (cfg.get("quiet_hours") or [])
                                     if 0 <= int(x) <= 23})
    except Exception:
        pass

    # 清掉已废弃的老参数，避免前端/日志里还残留
    for k in store.DEPRECATED_CFG:
        cfg.pop(k, None)

    if slot is not None:
        store.update_account(uid, slot, cfg=cfg)
    else:
        store.update_user(uid, cfg=cfg)
    return jsonify({"ok": True, "data": pub(store.get_user(uid))})


# ==================== TG 账号绑定 ====================

_bind_state = {}
_bind_lock = threading.Lock()

# 验证码发送冷却：同一 uid / 同一号码的最小间隔（秒）
#
# 线上真实事故：03:27–03:32 五分钟内被点了 10 次 sendcode。
# Telegram 对同一号码有防刷策略，请求太密会「静默不发」——
# 接口返回 200，但手机一条也收不到。用户以为是程序坏了。
# 这里加两道闸：账号级冷却 + 号码级冷却。
SENDCODE_COOLDOWN = 90     # 同一账号两次请求最少间隔
SENDCODE_COOLDOWN_SAME_PHONE = 180   # 同一号码（跨账号）最少间隔

_last_send = {}      # uid -> ts
_last_phone = {}     # phone -> ts


def _save_bound_account(uid, slot, session_name, phone, me):
    """绑定成功后落库。

    多账号：写进 accounts（slot 不为 None）
    单账号：写进 users（保持向后兼容）
    """
    now = int(time.time())
    tg_id = getattr(me, "id", None)
    tg_un = getattr(me, "username", "") or ""
    tg_nm = (getattr(me, "first_name", "") or "")

    if slot is not None:
        acc = store.get_account(uid, slot)
        if not acc:
            acc = store.create_account(uid, phone=phone, session=session_name)
        store.update_account(uid, acc["slot"],
                             session=session_name, phone=phone,
                             tg_id=tg_id, tg_username=tg_un, tg_name=tg_nm,
                             bound_at=now)
        _log_bind(uid, "bound slot=%s phone=%s tg=%s" % (
            acc["slot"], phone, tg_nm or tg_un or tg_id))
        return

    store.update_user(uid, tg_session=session_name, tg_phone=phone,
                      tg_bound_at=now)
    _log_bind(uid, "bound legacy phone=%s tg=%s" % (
        phone, tg_nm or tg_un or tg_id))


def _log_bind(uid, detail):
    """记录绑号过程的真实返回，用于排查「收不到验证码」。"""
    try:
        store.add_log(uid, "bind", detail)
    except Exception:
        pass
    print("[bind][%s] %s" % (uid, detail), flush=True)



# ==================== 多账号管理 ====================

def _get_rk(req):
    """从请求里取 slot，换算成运行键 rk。

    slot 不传 -> None（老单账号模式，rk=uid）
    slot=0,1,2 -> 该用户下的第几个 TG 号
    """
    slot = None
    d = {}
    try:
        d = req.get_json(silent=True) or {}
    except Exception:
        d = {}
    if req.args.get("slot") is not None:
        try:
            slot = int(req.args.get("slot"))
        except Exception:
            slot = None
    elif d.get("slot") is not None:
        try:
            slot = int(d.get("slot"))
        except Exception:
            slot = None
    return store.rk_of(req.uid, slot), slot


@app.route("/api/accounts")
@need_user
def api_accounts_list():
    """列出我绑定的所有 TG 号。"""
    return jsonify({"ok": True, "data": _pub_accounts(request.uid)})


@app.route("/api/accounts/add", methods=["POST"])
@need_user
def api_accounts_add():
    """新增一个账号位（还没绑手机号，只占个位）。"""
    uid = request.uid
    accs = store.list_accounts(uid)
    if len(accs) >= 10:
        return jsonify({"ok": False, "err": "最多绑定 10 个账号"})
    d = request.get_json(force=True, silent=True) or {}
    label = (d.get("label") or "").strip()[:20]
    acc = store.create_account(uid, label=label)
    return jsonify({"ok": True, "data": _pub_accounts(uid),
                    "slot": acc["slot"]})


@app.route("/api/accounts/rename", methods=["POST"])
@need_user
def api_accounts_rename():
    d = request.get_json(force=True, silent=True) or {}
    slot = d.get("slot")
    label = (d.get("label") or "").strip()[:20]
    if slot is None:
        return jsonify({"ok": False, "err": "缺少 slot"})
    if not store.get_account(request.uid, slot):
        return jsonify({"ok": False, "err": "账号不存在"})
    store.update_account(request.uid, slot, label=label)
    return jsonify({"ok": True, "data": _pub_accounts(request.uid)})


@app.route("/api/accounts/delete", methods=["POST"])
@need_user
def api_accounts_delete():
    """删除一个账号（同时停引擎、删 session 文件）。

    【2026-11-21 修】原来只删 accounts.session 指向的那个文件，
    但实测发现会漏删：
      · session 字段是空的（还没绑手机号就占了个位）
      · 或者换了 slot 导致文件名对不上
    残留的 session 是真实风险：用户重新绑同一个 slot 时，
    新号可能直接复用旧 session，等于继承了上一个号的登录态。

    现在改成「按 slot 通配」把所有可能的文件名都删掉。
    """
    d = request.get_json(force=True, silent=True) or {}
    slot = d.get("slot")
    if slot is None:
        return jsonify({"ok": False, "err": "缺少 slot"})
    acc = store.get_account(request.uid, slot)
    if not acc:
        return jsonify({"ok": False, "err": "账号不存在"})

    worker.stop_user(acc["rk"])

    uid = request.uid
    # 候选文件名：数据库里记的 + 规范命名的 + 各种历史形态
    cands = set()
    sess = acc.get("session") or ""
    if sess:
        cands.add(sess)
    cands.add("u%d_s%d.session" % (uid, slot))
    cands.add("u%d_s%d.session-journal" % (uid, slot))
    # 老单账号形态（slot=0 时可能是 u<uid>.session）
    if int(slot) == 0:
        cands.add("u%d.session" % uid)

    removed = []
    for name in cands:
        fp = name if os.path.isabs(name) else os.path.join(DATA, name)
        for f_ in (fp, fp + "-wal", fp + "-shm", fp + "-journal"):
            try:
                if os.path.exists(f_):
                    os.remove(f_)
                    removed.append(os.path.basename(f_))
            except Exception:
                pass
        # Telethon 还会生成同名目录形式的 session（用 SQLite 文件时不会，但兼容一下）
        try:
            if os.path.isdir(fp):
                import shutil as _sh
                _sh.rmtree(fp, ignore_errors=True)
                removed.append(os.path.basename(fp) + "/")
        except Exception:
            pass

    if removed:
        _log_bind(uid, "delete slot=%s 清理文件: %s" % (slot, ",".join(removed)))

    store.delete_account(uid, slot)
    return jsonify({"ok": True, "data": _pub_accounts(uid),
                    "removed": removed})


@app.route("/api/tg/sendcode", methods=["POST"])
@need_user
def api_tg_sendcode():
    d = request.get_json(force=True, silent=True) or {}
    phone = (d.get("phone") or "").strip().replace(" ", "")
    if not phone:
        return jsonify({"ok": False, "err": "请输入手机号"})
    if not phone.startswith("+"):
        return jsonify({"ok": False, "err": "手机号必须带国际区号，如 +8613800138000"})
    uid = request.uid
    # 多账号：指定 slot 就绑到那个号上；不传走老单账号路径
    _d0 = request.get_json(force=True, silent=True) or {}
    try:
        slot = int(_d0.get("slot")) if _d0.get("slot") is not None else None
    except Exception:
        slot = None

    # —— 冷却检查（放在最前面，避免白跑一次 Telegram 请求）——
    now = time.time()
    with _bind_lock:
        t1 = _last_send.get(uid, 0)
        t2 = _last_phone.get(phone, 0)
    if now - t1 < SENDCODE_COOLDOWN:
        wait = int(SENDCODE_COOLDOWN - (now - t1))
        return jsonify({
            "ok": False,
            "err": "操作太频繁了，请等 %d 秒再试。" % wait,
            "cooldown": wait,
            "hint": "Telegram 对同一号码有防刷限制，连续点会收不到验证码。",
        })
    if now - t2 < SENDCODE_COOLDOWN_SAME_PHONE:
        wait = int(SENDCODE_COOLDOWN_SAME_PHONE - (now - t2))
        return jsonify({
            "ok": False,
            "err": "这个号码刚刚请求过验证码，请再等 %d 秒。" % wait,
            "cooldown": wait,
            "hint": "频繁请求会让 Telegram 静默不发。等一会儿再试，或者检查手机短信/Telegram 官方号。",
        })

    # 引擎在跑时不允许换号，否则同 session 双开会锁库
    if worker.status(uid).get("running"):
        return jsonify({"ok": False, "err": "请先停止水群引擎，再重新绑定账号"})

    try:
        from telethon.sync import TelegramClient
    except Exception as e:
        return jsonify({"ok": False, "err": "Telethon 未安装: %s" % e})

    # 多账号的 session 文件要分开放，否则两个号会抢同一个文件
    if slot is not None:
        sess = os.path.join(DATA, "u%d_s%d.session" % (uid, slot))
    else:
        sess = os.path.join(DATA, "u%d.session" % uid)
    try:
        c = TelegramClient(sess, API_ID, API_HASH, **tgdevice.client_kwargs(uid))
        c.connect()
        if c.is_user_authorized():
            me = c.get_me()
            c.disconnect()
            _save_bound_account(uid, slot, os.path.basename(sess), phone, me)
            return jsonify({"ok": True, "already": True,
                            "msg": "该账号已登录：%s" % (getattr(me, "first_name", "") or "")})
        # 【fixb·B】核心修复：不让验证码走「已登录的 TG 客户端」通道。
        #
        # 线上实证（近 7 天 22 次请求，全部同一结果）：
        #   [bind][1000000012] sendcode: phone=+8615335111436 delivery=SentCodeTypeApp
        #   [bind][1000000014] sendcode: phone=+15125617626 delivery=SentCodeTypeApp
        # 22/22 次都是 SentCodeTypeApp —— 验证码被投进用户「另一台已登录 TG 的设备」，
        # 不是短信。中国大陆用户没装/没在另一台设备登录 TG，就永远等不到。
        #
        # 这就是「同一个站、有的号能收到、有的号收不到」的真正分界线：
        #   号码是否已在某台设备上登录过 Telegram。
        #
        # Telethon 1.45 的 send_code_request(force_sms=True) 已废弃（内部改回 False，
        # 只 emit warning），必须直接发 SendCodeRequest + CodeSettings(allow_app_hash=False)。
        # 【fixb·I】发码时传完整 CodeSettings。
        #
        # 依据（telethon/client/auth.py:444）：标准 send_code_request 传的是
        #     types.CodeSettings()   ← 所有 allow_* 都是 None
        # Telegram 收到全 None 时不会启用 flashcall / missed_call / firebase，
        # 也不声明 current_number，只剩「App 或普通短信」两条路。
        #
        # 官方客户端会明确声明这些能力，所以同一号码：
        #     官方平台发 -> 手机收到
        #     我们程序发 -> 收不到
        #
        # 这里显式打开所有可用通道，并禁止 App 投递（allow_app_hash=False），
        # 让 Telegram 优先走短信/闪信/未接来电。
        try:
            from telethon import functions as _tlf
            from telethon.tl import types as _tlt
            _cs = _tlt.CodeSettings(
                allow_flashcall=True,      # 允许闪信
                current_number=True,       # 声明号码是当前使用的
                allow_app_hash=False,      # 不要只投 App
                allow_missed_call=True,    # 允许未接来电方式
                allow_firebase=True,       # 允许 Firebase 短信
                unknown_number=False,
            )
            sent = c(_tlf.auth.SendCodeRequest(
                phone, API_ID, API_HASH, _cs))
            try:
                c._phone_code_hash[phone] = sent.phone_code_hash
            except Exception:
                pass
        except Exception as _e0:
            _log_bind(uid, "完整 CodeSettings 发码失败，回退标准: %r" % (_e0,))
            sent = c.send_code_request(phone)
        # 【重要】不要自动 ResendCodeRequest。
        #   实测：紧接一次 ResendCodeRequest 会触发 SendCodeUnavailableError，
        #   把该号码仅有的重发次数烧光，反而让用户更收不到。
        #   正确策略：把真实投递方式回给前端，由用户自己决定。
        # 让后续 resend 能拿到 hash
        try:
            c._phone_code_hash[phone] = sent.phone_code_hash
        except Exception:
            pass

        # —— 关键：记录 Telegram 到底用什么方式投递 ——
        #
        # send_code_request 返回的 SentCode.type 会明确说明：
        #   SentCodeTypeApp        → 发到「已登录的 Telegram 客户端」里（不是短信）
        #   SentCodeTypeSms        → 真发短信
        #   SentCodeTypeCall       → 打电话念
        #   SentCodeTypeFlashCall  → 闪断来电，看来电号码
        #   SentCodeTypeEmailCode  → 发邮箱
        #   SentCodeTypeFragmentSms→ 走 Fragment
        #
        # 之前完全不看这个字段，所以「用户收不到」时我无从判断。
        dt = getattr(sent, "type", None)
        delivery = type(dt).__name__ if dt is not None else "Unknown"
        next_tp = getattr(sent, "next_type", None)
        next_name = type(next_tp).__name__ if next_tp is not None else ""
        timeout_sec = getattr(sent, "timeout", None)
        code_len = getattr(dt, "length", None) if dt is not None else None

        _log_bind(uid, "sendcode: phone=%s delivery=%s next=%s timeout=%s len=%s"
                  % (phone, delivery, next_name, timeout_sec, code_len))

        # 给用户一句人话解释「去哪里收」
        where = {
            "SentCodeTypeApp": "验证码已发到你的 Telegram 里（官方号消息，不是短信）",
            "SentCodeTypeSms": "验证码短信已发出",
            "SentCodeTypeCall": "会有人工电话打过来念验证码",
            "SentCodeTypeFlashCall": "会闪断来电，验证码是来电号码的一部分",
            "SentCodeTypeEmailCode": "验证码发到了你的邮箱",
            "SentCodeTypeFragmentSms": "验证码通过 Fragment 发送",
        }.get(delivery, "验证码已提交，投递方式未知")

        with _bind_lock:
            _bind_state[uid] = {"phone": phone,
                                "code_hash": sent.phone_code_hash,
                                "sess": sess, "ts": time.time(),
                                "delivery": delivery,
                                "slot": slot}
            _last_send[uid] = now
            _last_phone[phone] = now
        c.disconnect()
        return jsonify({
            "ok": True,
            "msg": where,
            "delivery": delivery,
            "next_type": next_name,
            "timeout": timeout_sec,
            "cooldown": SENDCODE_COOLDOWN,
            "hint": ("去 Telegram 里找「Telegram」官方号的聊天，验证码在那里。"
                     "如果一直没收到，可以过一会儿点下面的「改用其它方式接收」。")
                    if delivery == "SentCodeTypeApp" else
                    ("1 分钟没收到就检查短信拦截；还不行可以用「改用其它方式接收」。"
                     if delivery == "SentCodeTypeSms" else "")
        })
    except Exception as e:
        msg = str(e)[:180]
        hint = ""
        if "PHONE_NUMBER_INVALID" in msg:
            hint = "（号码格式不对，务必带 + 和区号）"
        elif "PHONE_NUMBER_BANNED" in msg:
            hint = "（该号码已被 Telegram 封禁）"
        elif "PHONE_NUMBER_FLOOD" in msg or "FLOOD" in msg:
            hint = ("（Telegram 已限制该号码，需要等待。"
                    "如果数字后面有秒数，等够那么久再试）")
        elif "PHONE_NUMBER_UNOCCUPIED" in msg:
            hint = "（这个号码还没注册 Telegram）"
        return jsonify({"ok": False, "err": "发送失败：%s%s" % (msg, hint)})


@app.route("/api/tg/resend", methods=["POST"])
@need_user
def api_tg_resend():
    """改用其它方式接收验证码。

    这是解决「收不到验证码」的关键手段：
    Telegram 首次请求可能走 SentCodeTypeApp（发到已登录的 TG 客户端），
    用户如果没装/没登录 TG，就永远收不到。
    这时候调用 ResendCodeRequest，把 delivery 换成 Sms / Call，
    Telegram 就会真的发短信或打电话。

    线上真实案例：用户换了 2 个号（+1 和 +86）都收不到，
    极可能就是一直走 App 通道，而他手机上没有对应的 TG 登录态。
    """
    uid = request.uid
    with _bind_lock:
        st = _bind_state.get(uid)
    if not st:
        return jsonify({"ok": False, "err": "请先获取验证码"})
    if time.time() - st["ts"] > 900:
        with _bind_lock:
            _bind_state.pop(uid, None)
        return jsonify({"ok": False, "err": "验证码阶段已超时，请重新获取"})

    # 允许指定方式：sms / call / flash
    d = request.get_json(force=True, silent=True) or {}
    want = (d.get("via") or "").strip().lower()
    from telethon.sync import TelegramClient
    from telethon import functions as tlf


    # 冷却：改方式也别狂点
    now = time.time()
    with _bind_lock:
        t = _last_send.get(uid, 0)
    if now - t < 45:
        return jsonify({"ok": False,
                        "err": "请等 %d 秒后再改方式" % int(45 - (now - t)),
                        "cooldown": int(45 - (now - t))})

    # 上一次 Telegram 告诉我们「可以改用哪种」
    prev_next = st.get("next_type") or ""

    try:
        c = TelegramClient(st["sess"], API_ID, API_HASH, **tgdevice.client_kwargs(uid))
        c.connect()
        sent = None
        errs = []

        # ResendCodeRequest 本身不指定投递方式，
        # Telegram 会按 next_type 自动切换（App → Sms → Call）。
        # 我们传 resp_code 让它知道这是「改用其它方式」而不是重复请求。
        try:
            sent = c(tlf.auth.ResendCodeRequest(
                phone_number=st["phone"],
                phone_code_hash=st["code_hash"]))
        except Exception as e:
            errs.append("resend: %s" % str(e)[:110])

        # 高层方法兜底（内部也是同一个 RPC）
        if sent is None:
            try:
                sent = c.resend_code_request(st["phone"], st["code_hash"])
            except Exception as e:
                errs.append("api: %s" % str(e)[:110])

        c.disconnect()

        if sent is None:
            return jsonify({"ok": False,
                            "err": "改用其它方式失败：%s" % ("; ".join(errs)[:180] or "未知")})

        dt = getattr(sent, "type", None)
        delivery = type(dt).__name__ if dt is not None else "Unknown"
        next_tp = getattr(sent, "next_type", None)
        next_name = type(next_tp).__name__ if next_tp is not None else ""

        _log_bind(uid, "resend: phone=%s delivery=%s next=%s errs=%s"
                  % (st["phone"], delivery, next_name, errs[:2]))

        with _bind_lock:
            st["delivery"] = delivery
            st["next_type"] = next_name
            _last_send[uid] = time.time()

        where = {
            "SentCodeTypeApp": "还是发到了 Telegram 客户端里",
            "SentCodeTypeSms": "这次改发短信了，检查手机短信",
            "SentCodeTypeCall": "马上会有电话打来，接听会念验证码",
            "SentCodeTypeFlashCall": "会闪断来电，验证码是来电号码",
            "SentCodeTypeEmailCode": "发到邮箱了",
        }.get(delivery, "已重新提交")

        return jsonify({"ok": True, "msg": where, "delivery": delivery,
                        "next_type": next_name, "cooldown": 45,
                        "tried": errs[:3]})
    except Exception as e:
        return jsonify({"ok": False, "err": "改用其它方式失败：%s" % str(e)[:180]})


@app.route("/api/tg/verify", methods=["POST"])
@need_user
def api_tg_verify():
    d = request.get_json(force=True, silent=True) or {}
    code = (d.get("code") or "").strip()
    pwd = (d.get("password") or "").strip()
    uid = request.uid

    with _bind_lock:
        st = _bind_state.get(uid)
    if not st:
        return jsonify({"ok": False, "err": "请先获取验证码"})
    if time.time() - st["ts"] > 900:
        with _bind_lock:
            _bind_state.pop(uid, None)
        return jsonify({"ok": False, "err": "验证码阶段已超时，请重新获取"})

    from telethon.sync import TelegramClient
    from telethon.errors import SessionPasswordNeededError

    try:
        c = TelegramClient(st["sess"], API_ID, API_HASH, **tgdevice.client_kwargs(uid))
        c.connect()
        try:
            c.sign_in(st["phone"], code=code, phone_code_hash=st["code_hash"])
        except SessionPasswordNeededError:
            if not pwd:
                c.disconnect()
                return jsonify({"ok": False, "need_password": True,
                                "err": "该账号开了两步验证，请输入密码"})
            c.sign_in(password=pwd)
        me = c.get_me()
        c.disconnect()
        _save_bound_account(uid, st.get("slot"), os.path.basename(st["sess"]),
                            st["phone"], me)
        with _bind_lock:
            _bind_state.pop(uid, None)
        return jsonify({"ok": True,
                        "msg": "绑定成功：%s" % (getattr(me, "first_name", "") or ""),
                        "data": _pub_accounts(uid)})
    except Exception as e:
        msg = str(e)[:180]
        hint = ""
        if "PHONE_CODE_INVALID" in msg:
            hint = "（验证码错了）"
        elif "PHONE_CODE_EXPIRED" in msg:
            hint = "（验证码过期，重新获取）"
        elif "PASSWORD_HASH_INVALID" in msg:
            hint = "（两步验证密码错）"
        return jsonify({"ok": False, "err": "验证失败：%s%s" % (msg, hint)})


# ============================================================
# 【fixb·QR】扫码登录
# ------------------------------------------------------------
# 为什么要扫码：Telegram 只要认为该号码有任何一台已登录设备，就把
# Login code 投进那台设备的 App，永不发短信。本站服务器保存着大量
# 用户 session，本身就是一台"已登录设备"—— 这就是"码发了但用户
# 在 TG 里也收不到"的根因。
#
# 扫码不走发码，彻底绕开该机制；也不用 logOut，不踢任何人的会话。
# ============================================================
_qr_state = {}          # uid -> state dict（由后台线程写，poll 只读）
_qr_lock = threading.Lock()


def _qr_sess_path(uid, slot):
    if slot is not None:
        return os.path.join(DATA, "u%d_s%d_qrlogin" % (uid, slot))
    return os.path.join(DATA, "u%d_qrlogin" % uid)


def _qr_cleanup_files(sess):
    for sf in ("", ".session", ".session-journal",
               ".session-wal", ".session-shm"):
        try:
            p = sess + sf
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass


def _qr_finish_bind(uid, slot, qr_sess, state):
    """把扫码会话落盘成正式会话，并写入账号表。在后台线程里调用。"""
    dst = (os.path.join(DATA, "u%d_s%d.session" % (uid, slot))
           if slot is not None else os.path.join(DATA, "u%d.session" % uid))
    src = qr_sess + ".session"
    if not os.path.exists(src):
        raise RuntimeError("扫码会话文件不存在: %s" % src)
    if os.path.getsize(src) <= 0:
        raise RuntimeError("扫码会话文件为空")
    # 【fixb·J2】空壳保护：28672 是 Telethon 新建空库的确切大小。
    #   若复制源就是这么小，说明授权数据没落盘，复制也没用。
    _sz = os.path.getsize(src)
    if _sz <= 30000:
        raise RuntimeError(
            "扫码会话文件不完整（%d bytes ≈ 空库）：授权数据未落盘，请重新扫码"
            % _sz)

    for sf in ("-wal", "-shm", "-journal"):
        try:
            if os.path.exists(dst + sf):
                os.remove(dst + sf)
        except Exception:
            pass
    shutil.copy2(src, dst)
    for sf in ("-journal",):
        try:
            if os.path.exists(src + sf):
                shutil.copy2(src + sf, dst + sf)
        except Exception:
            pass

    # 用落盘后的正式会话再确认一次，确保不是空壳
    from telethon.sync import TelegramClient as _TC
    vc = _TC(dst[:-8], API_ID, API_HASH, **tgdevice.client_kwargs(uid))
    vc.connect()
    try:
        if not vc.is_user_authorized():
            raise RuntimeError("复制后的会话未授权")
        me = vc.get_me()
    finally:
        try:
            vc.disconnect()
        except Exception:
            pass

    _save_bound_account(uid, slot, os.path.basename(dst),
                        getattr(me, "phone", "") or "", me)
    return me


def _qr_watch(uid, slot, qr_sess, qr, client):
    """后台线程：一次性 wait 到底，成功后自动落盘绑定。"""
    from telethon.errors import SessionPasswordNeededError

    def _set(**kw):
        with _qr_lock:
            st = _qr_state.get(uid)
            if st is not None:
                st.update(kw)

    try:
        # 60 秒足够用户扫码；QRLogin 也会在这个窗口内自动换 token
        client.loop.run_until_complete(qr.wait(timeout=60))
        _set(status="connected")
    except SessionPasswordNeededError:
        _set(status="need_2fa")
        return
    except Exception as e:
        nm = type(e).__name__
        if "Timeout" in nm or "timeout" in str(e).lower():
            _set(status="expired", err="二维码已过期，请重新生成")
        else:
            _set(status="expired", err="%s: %s" % (nm, str(e)[:120]))
        try:
            client.disconnect()
        except Exception:
            pass
        return

    # 走到这里说明扫码成功
    try:
        me = client.get_me()
        # 【fixb·J2】2FA 通过后同样要先落盘再复制
        try:
            _ss = getattr(client, "session", None)
            _cc = (getattr(_ss, "_conn", None) or getattr(_ss, "conn", None))
            if _cc is not None:
                _cc.commit()
        except Exception:
            pass
        try:
            client.disconnect()
        except Exception:
            pass
        try:
            _ss = getattr(client, "session", None)
            _cc = (getattr(_ss, "_conn", None) or getattr(_ss, "conn", None))
            if _cc is not None:
                _cc.commit()
                _cc.close()
        except Exception:
            pass
        me2 = _qr_finish_bind(uid, slot, qr_sess, None)
        _set(status="done",
             msg="扫码成功，已绑定：%s"
                 % (getattr(me2 or me, "first_name", "") or ""),
             account=getattr(me2 or me, "username", "") or "")
        _log_bind(uid, "扫码登录成功: %s"
                  % (getattr(me2 or me, "username", "") or ""))
    except Exception as e:
        _set(status="failed", err="保存登录态失败：%s" % str(e)[:140])
        _log_bind(uid, "扫码落盘失败: %r" % (e,))
        try:
            client.disconnect()
        except Exception:
            pass
    finally:
        _qr_cleanup_files(qr_sess)


@app.route("/api/tg/qr_start", methods=["POST"])
@need_user
def api_tg_qr_start():
    """开始扫码登录，返回 tg:// 链接。"""
    uid = request.uid
    d = request.get_json(force=True, silent=True) or {}
    try:
        slot = int(d.get("slot")) if d.get("slot") is not None else None
    except Exception:
        slot = None

    if worker.status(uid).get("running"):
        return jsonify({"ok": False,
                        "err": "请先停止水群引擎，再绑定账号"})

    try:
        from telethon.sync import TelegramClient
    except Exception as e:
        return jsonify({"ok": False, "err": "Telethon 未安装: %s" % e})

    # 收掉上一次未完成的扫码
    with _qr_lock:
        old = _qr_state.pop(uid, None)
    if old:
        try:
            old.get("client").disconnect()
        except Exception:
            pass
        try:
            _qr_cleanup_files(old.get("sess"))
        except Exception:
            pass

    qr_sess = _qr_sess_path(uid, slot)
    _qr_cleanup_files(qr_sess)

    try:
        c = TelegramClient(qr_sess, API_ID, API_HASH,
                           **tgdevice.client_kwargs(uid))
        c.connect()
        if c.is_user_authorized():
            me = c.get_me()
            c.disconnect()
            _save_bound_account(uid, slot, os.path.basename(qr_sess) + ".session",
                                getattr(me, "phone", "") or "", me)
            _qr_cleanup_files(qr_sess)
            return jsonify({"ok": True, "already": True,
                            "msg": "这个号已经登录过了：%s"
                                   % (getattr(me, "first_name", "") or "")})
        qr = c.qr_login()
    except Exception as e:
        return jsonify({"ok": False,
                        "err": "生成二维码失败：%s" % str(e)[:150]})

    url = ""
    try:
        url = qr.url
    except Exception:
        pass

    with _qr_lock:
        _qr_state[uid] = {"status": "pending", "url": url,
                          "sess": qr_sess, "client": c, "qr": qr,
                          "slot": slot, "ts": time.time(), "err": ""}

    th = threading.Thread(target=_qr_watch,
                          args=(uid, slot, qr_sess, qr, c),
                          name="qr-watch-%s" % uid, daemon=True)
    th.start()

    _log_bind(uid, "扫码登录已开始")
    return jsonify({"ok": True, "status": "pending", "url": url,
                    "expires": 60})


@app.route("/api/tg/qr_img")
@need_user
def api_tg_qr_img():
    """把当前扫码 url 渲染成 PNG。前端 <img src="/api/tg/qr_img?t=...">。

    为什么用图片而不是前端画：
      线上没有前端二维码库，纯手写 QR 编码器风险高。
      服务器已有 qrcode + PIL，直接出图最稳（主站同款做法）。
    """
    uid = request.uid
    with _qr_lock:
        st = _qr_state.get(uid)
        url = (st or {}).get("url") or ""
    if not url:
        return jsonify({"ok": False, "err": "暂无二维码，请先生成"}), 404
    try:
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
        return jsonify({"ok": False, "err": "二维码渲染失败: %s" % e}), 500

@app.route("/api/tg/qr_poll", methods=["GET"])
@need_user
def api_tg_qr_poll():
    """只读状态，不做任何网络/落盘动作。"""
    uid = request.uid
    with _qr_lock:
        st = _qr_state.get(uid)
        snap = dict(st) if st else None
    if not snap:
        return jsonify({"ok": False, "status": "idle",
                        "err": "没有进行中的扫码，请重新生成二维码"})

    status = snap.get("status") or "pending"
    out = {"ok": True, "status": status}
    for k in ("url", "err", "msg"):
        if snap.get(k):
            out[k] = snap[k]

    if status in ("done", "failed", "expired"):
        with _qr_lock:
            _qr_state.pop(uid, None)
        if status == "done":
            out["ok"] = True
            out["data"] = _pub_accounts(uid)
        else:
            out["ok"] = False
    return jsonify(out)


@app.route("/api/tg/qr_pass", methods=["POST"])
@need_user
def api_tg_qr_pass():
    """扫码后需要二级密码时提交。"""
    uid = request.uid
    d = request.get_json(force=True, silent=True) or {}
    pwd = str(d.get("password") or "")
    if not pwd:
        return jsonify({"ok": False, "err": "请输入二级密码"})

    with _qr_lock:
        st = _qr_state.get(uid)
    if not st:
        return jsonify({"ok": False,
                        "err": "没有进行中的扫码，请重新生成二维码"})

    try:
        from telethon.errors import SessionPasswordNeededError
        st["client"].sign_in(password=pwd)
    except SessionPasswordNeededError:
        return jsonify({"ok": False, "need_2fa": True,
                        "err": "二级密码不正确"})
    except Exception as e:
        return jsonify({"ok": False, "need_2fa": True,
                        "err": "二级密码校验失败：%s" % str(e)[:120]})

    # 2FA 通过：复用同一个后台流程落盘
    slot = st.get("slot")
    qr_sess = st.get("sess")
    client = st.get("client")
    try:
        me = client.get_me()
        # 【fixb·J2】2FA 通过后同样要先落盘再复制
        try:
            _ss = getattr(client, "session", None)
            _cc = (getattr(_ss, "_conn", None) or getattr(_ss, "conn", None))
            if _cc is not None:
                _cc.commit()
        except Exception:
            pass
        try:
            client.disconnect()
        except Exception:
            pass
        try:
            _ss = getattr(client, "session", None)
            _cc = (getattr(_ss, "_conn", None) or getattr(_ss, "conn", None))
            if _cc is not None:
                _cc.commit()
                _cc.close()
        except Exception:
            pass
        me2 = _qr_finish_bind(uid, slot, qr_sess, None)
        with _qr_lock:
            st.update({"status": "done",
                       "msg": "二级密码通过，已绑定：%s"
                              % (getattr(me2 or me, "first_name", "") or "")})
    except Exception as e:
        with _qr_lock:
            st.update({"status": "failed",
                       "err": "保存登录态失败：%s" % str(e)[:140]})
    finally:
        _qr_cleanup_files(qr_sess)

    with _qr_lock:
        cur = _qr_state.get(uid) or {}
    if cur.get("status") == "done":
        return jsonify({"ok": True, "status": "done",
                        "msg": cur.get("msg", "绑定成功"),
                        "data": _pub_accounts(uid)})
    return jsonify({"ok": False, "status": "failed",
                    "err": cur.get("err", "绑定失败")})

@app.route("/api/tg/unbind", methods=["POST"])
@need_user
def api_tg_unbind():
    """解绑。带 slot 就只解绑那一个号，不带就解绑老单账号。"""
    uid = request.uid
    d = request.get_json(force=True, silent=True) or {}
    try:
        slot = int(d.get("slot")) if d.get("slot") is not None else None
    except Exception:
        slot = None

    if slot is not None:
        acc = store.get_account(uid, slot)
        if not acc:
            return jsonify({"ok": False, "err": "账号不存在"})
        worker.stop_user(acc["rk"])
        sess = acc.get("session") or ""
        if sess:
            fp = sess if os.path.isabs(sess) else os.path.join(DATA, sess)
            try:
                if os.path.exists(fp):
                    os.remove(fp)
            except Exception:
                pass
        store.update_account(uid, slot, session="", enabled=0)
        return jsonify({"ok": True, "msg": "已解绑该账号",
                        "data": _pub_accounts(uid)})

    worker.stop_user(store.rk_of(uid))
    u = store.get_user(uid)
    sess = u.get("tg_session") or ""
    if sess:
        fp = sess if os.path.isabs(sess) else os.path.join(DATA, sess)
        try:
            if os.path.exists(fp):
                os.remove(fp)
        except Exception:
            pass
    store.update_user(uid, tg_session="", tg_phone="", enabled=0)
    return jsonify({"ok": True, "msg": "已解绑"})


# ==================== 群列表 ====================

@app.route("/api/groups/dialogs")
@need_user
def api_groups_dialogs():
    """拉取该用户 TG 账号加入的群/频道。

    A1：引擎在跑时复用运行中的 client，否则另开一个（拉完就断开）。

    【2026-11-21 补】线上实际报了 "database is locked"：
    引擎正在跑（持有 u<uid>.session），这里又用同一个文件新开
    TelegramClient，SQLite 写锁冲突。
    除了「优先复用运行中的 client」，还要把「另开」这条路也加保护：
      · 复制一份临时 session 去读，读完删掉
      · 绝不碰线上正在用的那个文件
    """
    uid = request.uid
    rk, slot = _get_rk(request)

    # 取 session：多账号看 accounts，单账号看 users
    if slot is not None:
        acc = store.get_account(uid, slot)
        if not acc:
            return jsonify({"ok": False, "err": "账号不存在"})
        sess = acc.get("session") or ""
        if not sess:
            return jsonify({"ok": False, "err": "该账号请先绑定手机号"})
    else:
        u = store.get_user(uid)
        sess = u.get("tg_session") or ""
        if not sess:
            return jsonify({"ok": False, "err": "请先绑定 TG 账号"})
    p = sess if os.path.isabs(sess) else os.path.join(DATA, sess)
    if not os.path.exists(p):
        return jsonify({"ok": False, "err": "session 文件丢失，请重新绑定"})

    # 1) 优先复用运行中的连接（最安全，不会锁库）
    ok, res = worker.runtime_dialogs(rk, 300)
    if ok:
        return jsonify({"ok": True, "data": res, "via": "running"})

    running = worker.status(rk).get("running")
    if running:
        return jsonify({"ok": False,
                        "err": "引擎运行中但拉取失败：%s。可以点「停止」后再加载"
                               % (res if isinstance(res, str) else "未知")})

    # 2) 引擎没跑：复制临时 session 再读，避免和任何进程抢锁
    import shutil
    tmp = os.path.join(DATA, "_tmp_read_%d.session" % int(time.time() * 1000))
    try:
        shutil.copy2(p, tmp)
        for ext in ("-wal", "-shm"):
            if os.path.exists(p + ext):
                try:
                    shutil.copy2(p + ext, tmp + ext)
                except Exception:
                    pass
    except Exception as e:
        return jsonify({"ok": False, "err": "复制 session 失败：%s" % str(e)[:120]})

    try:
        from telethon.sync import TelegramClient
        from telethon.tl.types import Channel, Chat
        c = TelegramClient(tmp, API_ID, API_HASH, **tgdevice.client_kwargs(uid))
        c.connect()
        out = []
        for dial in c.iter_dialogs(limit=300):
            ent = dial.entity
            if not isinstance(ent, (Channel, Chat)):
                continue
            # 频道（broadcast）发不了消息，直接过滤
            if bool(getattr(ent, "broadcast", False)):
                continue
            eid = int(ent.id)
            out.append({
                "id": eid,
                "chat_id": worker.entity_chat_id(ent, eid),
                "title": dial.name or "",
                "username": getattr(ent, "username", "") or "",
                "kind": "group",
                "megagroup": bool(getattr(ent, "megagroup", False)),
                "broadcast": False,
                "participants": getattr(ent, "participants_count", None),
            })
        c.disconnect()
        return jsonify({"ok": True, "data": out, "via": "copy"})
    except Exception as e:
        msg = str(e)[:200]
        if "database is locked" in msg.lower():
            msg = ("session 被占用（可能引擎刚停止还没释放）。"
                   "请等 5 秒后重试；如果一直这样，点「停止」再加载。")
        return jsonify({"ok": False, "err": "拉取失败：%s" % msg})
    finally:
        for f_ in (tmp, tmp + "-wal", tmp + "-shm"):
            try:
                if os.path.exists(f_):
                    os.remove(f_)
            except Exception:
                pass


# ==================== 启停 ====================

@app.route("/api/engine/start", methods=["POST"])
@need_user
def api_engine_start():
    """启动引擎。单账号模式：忽略 slot，一律走 users 表。"""
    uid = request.uid
    rk = store.rk_of(uid)
    u = store.get_user(uid)

    # AI 配置是所有号共用的，先检查
    if not store.dec_key(u.get("ai_key_enc") or ""):
        return jsonify({"ok": False, "err": "请先配置 AI Key"})
    if not (u.get("ai_model") or "").strip():
        return jsonify({"ok": False, "err": "请先选择模型"})

    # 老单账号路径
    if not u.get("tg_session"):
        return jsonify({"ok": False, "err": "请先绑定 TG 账号"})
    groups = (u.get("cfg") or {}).get("groups") or []
    if not groups:
        return jsonify({"ok": False, "err": "请先选择要水的群"})
    ok, msg = worker.start_user(rk)
    if not ok:
        store.update_user(uid, enabled=0)
        return jsonify({"ok": False, "err": msg,
                        "data": pub(store.get_user(uid))})
    store.update_user(uid, enabled=1)
    return jsonify({"ok": True, "msg": msg,
                    "data": pub(store.get_user(uid))})


@app.route("/api/engine/stop", methods=["POST"])
@need_user
def api_engine_stop():
    uid = request.uid
    rk = store.rk_of(uid)
    store.update_user(uid, enabled=0)
    worker.stop_user(rk)
    return jsonify({"ok": True, "msg": "已停止", "data": pub(store.get_user(uid))})


# ==================== 日志与统计 ====================

@app.route("/api/logs")
@need_user
def api_logs():
    limit = request.args.get("limit", type=int) or 150
    kind = request.args.get("kind") or ""
    return jsonify({"ok": True,
                    "data": store.get_logs(request.uid, min(limit, 500), kind)})


@app.route("/api/logs/clear", methods=["POST"])
@need_user
def api_logs_clear():
    store.clear_logs(request.uid)
    return jsonify({"ok": True})


@app.route("/api/stat/reset", methods=["POST"])
@need_user
def api_stat_reset():
    store.reset_stat(request.uid)
    return jsonify({"ok": True, "data": pub(store.get_user(request.uid))})


@app.route("/api/draw")
@need_user
def api_draw():
    d = worker._latest_draw()
    return jsonify({"ok": bool(d), "data": d})


# ==================== 启动 ====================

def _boot_restore():
    time.sleep(3)
    try:
        worker.restore_all()
    except Exception as e:
        print("[water] restore error: %r" % e, flush=True)


if __name__ == "__main__":
    print("[water] 启动 Mini App 服务 :8901  dry_run=%s" % worker.DRY_RUN, flush=True)
    threading.Thread(target=_boot_restore, daemon=True).start()
    app.run(host="127.0.0.1", port=8901, debug=False, threaded=True)