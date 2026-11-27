# -*- coding: utf-8 -*-
"""store.py —— SQLite 数据层（水群小程序）

设计要点：
  · 单文件 SQLite，WAL 模式（多线程够用）
  · 每用户一行 users，配置存 JSON，避免频繁改表结构
  · AI key 加密存储（机器级 salt 派生密钥，不存明文）
  · 职责：只管读写，不含业务逻辑
"""
import os
import json
import time
import sqlite3
import threading
import hashlib
import base64

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get("WATER_DATA") or os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)
DB = os.path.join(DATA, "water.db")

_local = threading.local()


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_uid      INTEGER PRIMARY KEY,
    tg_username TEXT,
    tg_name     TEXT,
    created_at  INTEGER,
    last_seen   INTEGER,
    tg_session  TEXT,
    tg_phone    TEXT,
    tg_bound_at INTEGER,
    ai_base     TEXT,
    ai_provider TEXT,
    ai_key_enc  TEXT,
    ai_model    TEXT,
    nick        TEXT,
    persona     TEXT,
    cfg         TEXT,
    enabled     INTEGER DEFAULT 0
);

-- ============================================================
-- accounts：多账号支持（2026-11-21 新增）
-- ============================================================
-- 背景：原来 users 表一个用户只能绑一个 TG 账号（tg_session 单值），
--       用户要求「可以登录多个账号，同时用 AI 回复」。
-- 设计：
--   · users           = 平台用户（用 TG Mini App 打开的那个身份）
--   · accounts        = 该用户绑定的多个 TG 账号，每个独立 session
--   · 内部引擎用「运行键」rk 统一寻址：单账号沿用老 uid，多账号用 uid*1000+slot
--   · AI 配置（base/key/model）留在 users 上，所有账号共用同一套 AI
--   · 发言配置（groups/频率）每个账号独立，因为不同号要在不同群
CREATE TABLE IF NOT EXISTS accounts (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_uid      INTEGER NOT NULL,        -- 属主（users.tg_uid）
    slot        INTEGER NOT NULL,        -- 该用户下的第几个号 0,1,2...
    label       TEXT,                    -- 用户可改的备注名
    phone       TEXT,                    -- 绑定的手机号
    session     TEXT,                    -- session 文件名
    tg_id       INTEGER,                 -- 该 TG 账号自己的 user id
    tg_username TEXT,
    tg_name     TEXT,
    cfg         TEXT,                    -- 该账号独立的群/频率配置
    enabled     INTEGER DEFAULT 0,       -- 是否开机自启
    created_at  INTEGER,
    bound_at    INTEGER,
    UNIQUE(tg_uid, slot)
);
CREATE INDEX IF NOT EXISTS idx_acc_uid ON accounts(tg_uid, slot);

CREATE TABLE IF NOT EXISTS logs (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_uid  INTEGER,
    ts      INTEGER,
    kind    TEXT,
    detail  TEXT
);
CREATE INDEX IF NOT EXISTS idx_logs_uid_ts ON logs(tg_uid, ts DESC);

CREATE TABLE IF NOT EXISTS said (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    tg_uid  INTEGER,
    chat_id INTEGER,
    ts      INTEGER,
    text    TEXT
);
CREATE INDEX IF NOT EXISTS idx_said_uid_chat ON said(tg_uid, chat_id, ts DESC);
CREATE TABLE IF NOT EXISTS stats (
    tg_uid      INTEGER PRIMARY KEY,
    sent        INTEGER DEFAULT 0,
    skipped     INTEGER DEFAULT 0,
    ai_calls    INTEGER DEFAULT 0,
    tokens      INTEGER DEFAULT 0,
    failed      INTEGER DEFAULT 0,
    updated_at  INTEGER
);
"""


def conn():
    c = getattr(_local, "c", None)
    if c is None:
        c = sqlite3.connect(DB, timeout=20)
        c.row_factory = sqlite3.Row
        try:
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
        except Exception:
            pass
        _local.c = c
    return c


def init():
    c = conn()
    c.executescript(SCHEMA)
    c.commit()


# ---------- 加密（AI key 不明文落盘） ----------
_SALT_FILE = os.path.join(DATA, ".salt")


def _salt():
    if not os.path.exists(_SALT_FILE):
        with open(_SALT_FILE, "wb") as f:
            f.write(os.urandom(32))
        try:
            os.chmod(_SALT_FILE, 0o600)
        except Exception:
            pass
    with open(_SALT_FILE, "rb") as f:
        return f.read()


def _xor(data: bytes, key: bytes) -> bytes:
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def enc_key(plain):
    """可逆混淆（避免明文落盘 / 避免看一眼就抄走）。"""
    if not plain:
        return ""
    k = hashlib.sha256(_salt()).digest()
    raw = plain.encode("utf-8")
    return base64.b64encode(_xor(raw, k)).decode("ascii")


def dec_key(blob):
    if not blob:
        return ""
    try:
        k = hashlib.sha256(_salt()).digest()
        return _xor(base64.b64decode(blob), k).decode("utf-8")
    except Exception:
        return ""


def mask_key(plain):
    """返回给前端看的打码版本：sk-****abcd"""
    if not plain:
        return ""
    p = str(plain)
    if len(p) <= 8:
        return "****"
    return p[:4] + "****" + p[-4:]


# ---------- users ----------
DEFAULT_CFG = {
    "groups": [],
    # —— 唯一硬约束：每天最多发多少条 ——
    "max_per_day": 100,
    # —— 防连发：两条发言之间至少隔多久（秒）——
    # 实测：真人接话中位间隔 6 秒，但那是「整个群」的节奏。
    # 单个 AI 账号如果也 15 秒一条，看起来就是在刷屏对骂。
    # 120 秒 = 两分钟一条，既不失活跃，也不会显得像机器人。
    "min_gap_sec": 120,
    # —— 思考节流：距上次让 AI 判断至少隔多久（秒）。
    #     这不是限制发言，而是避免滚屏群里每 6 秒来一条消息就烧一次 token。
    #     属于内部成本参数，不暴露给用户。 ——
    "think_gap_sec": 20,
    # —— 引用回复概率。实测真人引用率 33.8%，
    #     原来 allow_reply=True 就每条都引用，满屏蓝框一眼假。 ——
    "quote_prob": 0.3,
    # —— 静默时段（北京时间）。默认关闭，让 AI 自己看群里的作息 ——
    "quiet_hours": [],
    "allow_at": True,
    "allow_reply": True,
}

# 已废弃的旧参数：读了也忽略，只为兼容老配置不报错。
#   reply_prob   —— 原「随机抽样决定要不要说话」，这是本末倒置：
#                   AI 是否发言应该由它看上下文判断，不该由随机数决定。
#   max_per_hour —— 原每小时上限，与「看情况自动聊天」冲突。
DEPRECATED_CFG = ("reply_prob", "max_per_hour")


def _normalize(row):
    d = dict(row)
    try:
        d["cfg"] = {**DEFAULT_CFG, **(json.loads(d.get("cfg") or "{}"))}
    except Exception:
        d["cfg"] = dict(DEFAULT_CFG)
    return d


def get_user(uid):
    c = conn()
    r = c.execute("SELECT * FROM users WHERE tg_uid=?", (int(uid),)).fetchone()
    return _normalize(r) if r else None


def ensure_user(uid, username="", name=""):
    c = conn()
    now = int(time.time())
    r = c.execute("SELECT tg_uid FROM users WHERE tg_uid=?", (int(uid),)).fetchone()
    if not r:
        c.execute(
            "INSERT INTO users(tg_uid, tg_username, tg_name, created_at, last_seen, cfg) "
            "VALUES(?,?,?,?,?,?)",
            (int(uid), username, name, now, now,
             json.dumps(DEFAULT_CFG, ensure_ascii=False)))
        c.commit()
    else:
        c.execute("UPDATE users SET last_seen=?, tg_username=?, tg_name=? WHERE tg_uid=?",
                  (now, username, name, int(uid)))
        c.commit()
    return get_user(uid)


def update_user(uid, **kw):
    if not kw:
        return
    allow = {"tg_username", "tg_name", "tg_session", "tg_phone", "tg_bound_at",
             "ai_base", "ai_provider", "ai_key_enc", "ai_model", "nick", "persona", "cfg", "enabled"}
    fields, vals = [], []
    for k, v in kw.items():
        if k not in allow:
            continue
        if k == "cfg" and isinstance(v, dict):
            v = json.dumps(v, ensure_ascii=False)
        fields.append("%s=?" % k)
        vals.append(v)
    if not fields:
        return
    vals.append(int(uid))
    c = conn()
    c.execute("UPDATE users SET %s WHERE tg_uid=?" % ", ".join(fields), vals)
    c.commit()


def list_enabled():
    c = conn()
    rows = c.execute("SELECT * FROM users WHERE enabled=1").fetchall()
    return [_normalize(r) for r in rows]


# ============================================================
# accounts —— 多账号
# ============================================================
def rk_of(uid, slot=None):
    """运行键：引擎用它寻址一个「具体要跑的 TG 号」。

    单账号（slot=None）沿用老规则 rk=uid，保证老数据/老 session 不用迁移。
    多账号用 uid*1000+slot，offset 取 1000 是为了留足位（每用户最多 1000 个号，
    实际远用不到），且不会和纯 uid 冲突（uid 都是 5 亿以上的 TG id）。
    """
    uid = int(uid)
    if slot is None:
        return uid
    return uid * 1000 + int(slot)


def split_rk(rk):
    """rk 反解出 (uid, slot)。slot=None 表示单账号老模式。"""
    rk = int(rk)
    if rk >= 10 ** 12:          # uid*1000+slot 必然 >= 10^12（uid>=10^9）
        return rk // 1000, rk % 1000
    return rk, None


def list_accounts(uid):
    """列出某用户绑定的所有 TG 号。"""
    c = conn()
    rows = c.execute(
        "SELECT * FROM accounts WHERE tg_uid=? ORDER BY slot ASC",
        (int(uid),)).fetchall()
    return [_norm_account(r) for r in rows]


def _norm_account(row):
    d = dict(row)
    try:
        d["cfg"] = {**DEFAULT_CFG, **json.loads(d.get("cfg") or "{}")}
    except Exception:
        d["cfg"] = dict(DEFAULT_CFG)
    d["rk"] = rk_of(d["tg_uid"], d["slot"])
    return d


def get_account(uid, slot):
    c = conn()
    r = c.execute(
        "SELECT * FROM accounts WHERE tg_uid=? AND slot=?",
        (int(uid), int(slot))).fetchone()
    return _norm_account(r) if r else None


def next_slot(uid):
    """下一个可用 slot（找最小空位，删掉的号会复用）。"""
    c = conn()
    used = {r["slot"] for r in c.execute(
        "SELECT slot FROM accounts WHERE tg_uid=?", (int(uid),))}
    i = 0
    while i in used:
        i += 1
    return i


def create_account(uid, phone="", session="", label=""):
    """新建一个账号记录，返回 account dict。"""
    c = conn()
    now = int(time.time())
    slot = next_slot(uid)
    c.execute(
        "INSERT INTO accounts(tg_uid, slot, label, phone, session, cfg, "
        "enabled, created_at) VALUES(?,?,?,?,?,?,0,?)",
        (int(uid), slot, label or ("账号%d" % (slot + 1)), phone, session,
         json.dumps(DEFAULT_CFG, ensure_ascii=False), now))
    c.commit()
    return get_account(uid, slot)


def update_account(uid, slot, **kw):
    allow = {"label", "phone", "session", "tg_id", "tg_username", "tg_name",
             "cfg", "enabled"}
    fields, vals = [], []
    for k, v in kw.items():
        if k not in allow:
            continue
        if k == "cfg" and isinstance(v, dict):
            v = json.dumps(v, ensure_ascii=False)
        fields.append("%s=?" % k)
        vals.append(v)
    if not fields:
        return
    vals += [int(uid), int(slot)]
    c = conn()
    c.execute("UPDATE accounts SET %s WHERE tg_uid=? AND slot=?" % ", ".join(fields),
              vals)
    c.commit()


def delete_account(uid, slot):
    c = conn()
    c.execute("DELETE FROM accounts WHERE tg_uid=? AND slot=?",
              (int(uid), int(slot)))
    c.commit()


def list_enabled_accounts():
    """所有开机自启的账号，供 restore_all 使用。"""
    c = conn()
    rows = c.execute("SELECT * FROM accounts WHERE enabled=1").fetchall()
    return [_norm_account(r) for r in rows]


def migrate_single_to_accounts():
    """把老的单账号数据（users.tg_session）迁移成 accounts 里的一条。

    幂等：已经有 accounts 记录的用户不会重复迁移。
    这样老用户升级后不会丢号。
    """
    c = conn()
    now = int(time.time())
    n = 0
    for r in c.execute("SELECT tg_uid, tg_session, tg_phone, tg_bound_at, cfg, enabled "
                       "FROM users"):
        uid = r["tg_uid"]
        sess = r["tg_session"] or ""
        if not sess:
            continue
        has = c.execute("SELECT 1 FROM accounts WHERE tg_uid=? LIMIT 1",
                        (uid,)).fetchone()
        if has:
            continue
        c.execute(
            "INSERT INTO accounts(tg_uid, slot, label, phone, session, cfg, "
            "enabled, created_at, bound_at) VALUES(?,?,?,?,?,?,?,?,?)",
            (uid, 0, "账号1", r["tg_phone"] or "", sess,
             r["cfg"] or "{}", int(r["enabled"] or 0), now,
             r["tg_bound_at"] or now))
        n += 1
    if n:
        c.commit()
        print("[store] 迁移 %d 个旧单账号到 accounts 表" % n, flush=True)
    return n


# ---------- logs ----------
def add_log(uid, kind, detail, ts=None):
    c = conn()
    c.execute("INSERT INTO logs(tg_uid, ts, kind, detail) VALUES(?,?,?,?)",
              (int(uid), int(ts or time.time()), kind, str(detail)[:2000]))
    c.commit()


def get_logs(uid, limit=100, kind=""):
    """S1：支持按 kind 过滤 —— 否则 logs 表里 gate/skip/send 混在一起，
    用户根本看不出「为什么不发」。"""
    c = conn()
    if kind:
        rows = c.execute(
            "SELECT ts, kind, detail FROM logs WHERE tg_uid=? AND kind=? "
            "ORDER BY ts DESC LIMIT ?",
            (int(uid), str(kind), int(limit))).fetchall()
    else:
        rows = c.execute(
            "SELECT ts, kind, detail FROM logs WHERE tg_uid=? ORDER BY ts DESC LIMIT ?",
            (int(uid), int(limit))).fetchall()
    return [dict(r) for r in rows]


def reset_stat(uid):
    """S2：允许用户清零统计，避免调试期数据污染真实表现。"""
    c = conn()
    c.execute("DELETE FROM stats WHERE tg_uid=?", (int(uid),))
    c.commit()


def clear_logs(uid):
    c = conn()
    c.execute("DELETE FROM logs WHERE tg_uid=?", (int(uid),))
    c.commit()


# ---------- said（去重 / 频率控制） ----------
def add_said(uid, chat_id, text, ts=None):
    c = conn()
    c.execute("INSERT INTO said(tg_uid, chat_id, ts, text) VALUES(?,?,?,?)",
              (int(uid), int(chat_id), int(ts or time.time()), str(text)[:500]))
    c.commit()


def recent_said(uid, chat_id, limit=20):
    c = conn()
    rows = c.execute(
        "SELECT ts, text FROM said WHERE tg_uid=? AND chat_id=? ORDER BY ts DESC LIMIT ?",
        (int(uid), int(chat_id), int(limit))).fetchall()
    return [dict(r) for r in rows]


def count_said_since(uid, chat_id, since_ts):
    c = conn()
    r = c.execute(
        "SELECT COUNT(*) n FROM said WHERE tg_uid=? AND chat_id=? AND ts>=?",
        (int(uid), int(chat_id), int(since_ts))).fetchone()
    return int(r["n"]) if r else 0


def last_said_ts(uid, chat_id):
    c = conn()
    r = c.execute(
        "SELECT MAX(ts) t FROM said WHERE tg_uid=? AND chat_id=?",
        (int(uid), int(chat_id))).fetchone()
    return int(r["t"]) if r and r["t"] else 0


# ---------- stats ----------
def bump_stat(uid, **kw):
    allow = {"sent", "skipped", "ai_calls", "tokens", "failed"}
    c = conn()
    c.execute("INSERT OR IGNORE INTO stats(tg_uid, updated_at) VALUES(?,?)",
              (int(uid), int(time.time())))
    for k, v in kw.items():
        if k in allow:
            c.execute("UPDATE stats SET %s=%s+?, updated_at=? WHERE tg_uid=?" % (k, k),
                      (int(v), int(time.time()), int(uid)))
    c.commit()


def get_stat(uid):
    c = conn()
    r = c.execute("SELECT * FROM stats WHERE tg_uid=?", (int(uid),)).fetchone()
    return dict(r) if r else {"sent": 0, "skipped": 0, "ai_calls": 0,
                              "tokens": 0, "failed": 0}


init()