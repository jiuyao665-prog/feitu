# -*- coding: utf-8 -*-
"""redpacket_grab.py —— 自动抢红包引擎（mk400）

需求来源（用户原文）
--------------------
「我只想让他抢个普通的红包，不想让他处理带图形或者其他人机验证码的红包」
「必须用户指定一个群聊，不能够全部抢」
「只抢新的红包」
「口令红包不抢」「转账不抢」「表情算式不抢」「网页/小程序不抢」
「算式点错了就跳过」「只算成功抢到的」「500 条 / 每 3 天清理」

设计原则（最重要的一条）
------------------------
**宁可漏抢，不可误点。**
抢不到没有任何损失；点错按钮会在群里留下可见动作、可能触发风控、最坏被踢。
所以只在「三项同时成立」时才动手：
    ① 文字命中红包模板
    ② 存在可回调按钮（不是纯文字 / 不是网页按钮）
    ③ 没有任何验证信号（文字 / 按钮文案 / 按钮 URL / 回调数据 四处都查）
另外按钮回调数据本身还要过一遍「危险前缀」黑名单。

来源
----
分类与领取逻辑移植自 https://github.com/shuaiqideyu/meiguan
（grab/detect.py、grab/chat.py、charset.py 的纯策略部分），
去掉了：炒群 / 签到 / 加群 / 投稿 / 通知机器人 / 多节点 / 打码 / Playwright。

线程模型
--------
Flask 是多线程同步的，telethon 是 asyncio 的。这里不在自己的线程里跑 loop，
而是复用 tg_api.TGWorker 的常驻 loop（与 service_notice.attach 完全同款），
所有网络动作都通过 worker.submit() 提交进去，避免两套 loop 打架。
"""
import asyncio
import json
import os
import re
import threading
import time
import unicodedata

try:
    import user_ctx as _uc
except Exception:
    _uc = None

HERE = os.path.dirname(os.path.abspath(__file__))

CONFIG_NAME = "redpacket.json"
RECORD_NAME = "redpacket_records.json"

MAX_RECORDS = 500            # 记录上限
RECORD_KEEP_DAYS = 3         # 超过 3 天的记录清掉
MAX_SEEN = 4000              # 去重表上限（内存 + 落盘）
ATTEMPT_TIMEOUT = 25         # 单次点击等回调的超时（秒）

_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# 文案判定词表（移植自 meiguan grab/detect.py，按用户要求做了删减）
# ---------------------------------------------------------------------------

# 出现这些词，认为这条消息「像红包」
_KEYWORDS = (
    "发送了一个红包", "手气红包", "拼手气红包", "抽奖红包", "能量红包",
    "💵总金额", "红包",
)

# 「已领完 / 过期」这类直接放弃（注意排除「开奖」「抽奖」场景）
_EXHAUSTED = re.compile(r"剩余[:：]\s*0\s*/")

# 明确表示「需要人机验证 / 图形验证」的信号 —— 命中就不抢（用户核心要求）
_VERIFY_WORDS = (
    "验证码", "驗證碼", "人机验证", "人機驗證", "安全验证", "安全驗證",
    "请先验证", "請先驗證", "完成验证", "完成驗證", "未完成验证",
    "验证身份", "驗證身份", "滑块", "滑塊", "拖动", "拖動",
    "turnstile", "cloudflare", "hcaptcha", "recaptcha", "captcha",
    "请回答", "請回答", "点击验证", "點擊驗證", "图形验证", "圖形驗證",
)

# 按钮文案里的危险词 —— 比正文更宽松：按钮上出现「验证」两个字就绝不点。
#   （正文里「验证」可能只是普通叙述，按钮上几乎只出现在验证流程里）
_BTN_VERIFY_WORDS = (
    "验证", "驗證", "校验", "校驗", "识别", "識別", "人机", "人機",
    "滑块", "滑塊", "拖动", "拖動", "captcha", "turnstile", "cloudflare",
    "网页", "網頁", "打开链接", "打開鏈接", "去完成", "答题", "答題",
)

# 按钮 URL / 回调数据里出现这些，判定为「网页/小程序类」，不碰
_VERIFY_URL_MARKS = (
    "startapp=", "tgwebappdata", "web_app", "simplewebview",
)

_VERIFY_CB_PREFIX = (
    b"envelope_global_human_verify", b"verify", b"captcha", b"human_verify",
    b"turnstile", b"cloudflare",
)

# 明确安全的按钮文案（直接点）
_DIRECT_LABELS = ("领取", "领取红包", "抢红包", "开红包", "拆红包", "会员红包", "抢")

# 明确不点的按钮文案（列表 / 记录 / 规则 之类，点了会刷出别的东西）
_SKIP_LABELS = ("列表", "记录", "規則", "规则", "帮助", "说明", "详情", "查看")

# 口令红包特征 —— 用户明确不抢
_PHRASE = re.compile(r"口令[:：]\s*([^\n]+)")

# 金额 / 个数提取
_TOTAL = re.compile(r"总金额[:：]?\s*([\d,]+(?:\.\d+)?)\s*([A-Za-z]+)?")
_YUAN = re.compile(r"总额\s*[¥￥]\s*([\d,]+(?:\.\d+)?)")
_PACK_TOTAL = re.compile(r"总额[:：]\s*([\d,]+(?:\.\d+)?)\s*([A-Za-z]+)?")
_SLOTS = re.compile(
    r"(?:剩余(?:红包)?(?:个数|数量|數量)?|剩餘|个数|数量|數量)[:：\s]*(\d+)\s*/\s*(\d+)"
)

# 领取成功的回执（从机器人 reply 里抠金额）
_COINS = "USDT|USD|CNY|TRX|TON|KKCOIN|KK币|WLCOIN|WL币|RMB|U"
_TAKEN = re.compile(
    r"(?:你已领取了|你已经领取了|您已领取了|你领取了|已领取了|领取了|領取了|"
    r"你已领取(?!过)|您已领取(?!过)|已领取(?!过)|"
    r"抢到了|搶到了|抢到|搶到|"
    r"恭喜您获得了|恭喜您获得红包|恭喜您获得|恭喜获得|获得了|獲得了|"
    r"已到账|已存入|手气最佳|(?<![值总總])金额\s*[:：])"
    r"\s*([\d,]+(?:\.\d+)?)(?:\s*(" + _COINS + r"))?",
    re.I,
)
_BARE_AMOUNT = re.compile(r"^\s*([\d,]+(?:\.\d+)?)(?:\s*(" + _COINS + r"))?\s*$", re.I)

_SUCCESS_WORDS = ("领取了", "領取了", "成功", "领取红包", "領取紅包", "抢到", "搶到", "已参与")
_EMPTY_WORDS = (
    "已被领完", "已被領完", "手慢", "已领完", "已過期", "已过期",
    "被抢完", "已抢完", "已领取过", "已領取過",
)
_WRONG_WORDS = (
    "验证码错误", "驗證碼錯誤", "答案错误", "答案錯誤", "回答错误",
    "回答錯誤", "答错", "選擇錯誤", "选择错误",
)

# 算式（纯文字）： 3×5=？  12+7=?  只认 ASCII / 全角数字与四则运算符
_OP_CHARS = r"+\-−×✖*/÷＋－＊／"
_MATH_RE = re.compile(rf"(\S+)\s*([{_OP_CHARS}])\s*(\S+)\s*[=＝]\s*[?？]")

_FULLWIDTH_OP = {"＋": "+", "－": "-", "＊": "*", "／": "/", "＝": "=", "？": "?"}

_OPERATORS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "−": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "×": lambda a, b: a * b,
    "✖": lambda a, b: a * b,
    "/": lambda a, b: a // b if b else None,
    "÷": lambda a, b: a // b if b else None,
}

_ZERO_WIDTH = "\u200b\u200c\u200d\ufeff\u2060"


# ---------------------------------------------------------------------------
# 路径
# ---------------------------------------------------------------------------

def _path(name, username=None, create=True):
    if _uc is not None:
        try:
            return _uc.path_of(name, username, create=create)
        except Exception:
            pass
    return os.path.join(HERE, name)


def _now():
    return int(time.time())


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------

def blank_config():
    return {
        "enabled": False,
        "slot": 0,               # 用哪个 TG 账号槽位抢
        "target": "",            # 【兼容】老字段：单个群
        "targetTitle": "",
        "targetId": 0,
        # 【mk499】多群支持：每个元素 {input, title, chatId, enabled}
        "targets": [],
        # 【mk402】「看到后延迟」已永久固定为 0（看到就抢），不再作为配置项。
        #   原因：拼手气红包比的就是速度，晚 1 秒红包可能已经被抢完；
        #   meiguan 那边也是零延迟直抢。前端入口已删除，这里也不再读取。
        #   保留字段只为兼容老配置文件，写入时统一清成 0。
        "delay": 0.0,
        "since": 0,              # 开始监听的时刻，比它早的消息一律不理
        "lastError": "",
        "lastAt": 0,
        "createdAt": 0,
    }


def load_config(username=None):
    d = blank_config()
    p = _path(CONFIG_NAME, username, create=False)
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in d:
                if k in raw:
                    d[k] = raw[k]
    except Exception:
        pass
    # 类型收敛
    try:
        d["slot"] = max(0, int(d.get("slot") or 0))
    except Exception:
        d["slot"] = 0
    try:
        d["targetId"] = int(d.get("targetId") or 0)
    except Exception:
        d["targetId"] = 0
    try:
        d["delay"] = 0.0            # 【mk402】强制清零，老配置里残留的值一律作废
    except Exception:
        d["delay"] = 0.0
    d["enabled"] = bool(d.get("enabled"))
    d["target"] = str(d.get("target") or "").strip()
    d["targetTitle"] = str(d.get("targetTitle") or "").strip()
    return d


# ---------------------------------------------------------------------------
# 【mk431 性能修复】热路径配置缓存
#
#   _quick_reject() 是**每条群消息**都会跑的函数，而它原来每次都调
#   load_config() → 一次 open+json.load（典型 0.1~1ms，还要抢 GIL）。
#   群里一分钟几百条消息时，这部分纯磁盘 IO 会把 telethon 更新循环拖慢，
#   表现就是「红包来了抢不到」。
#
#   本缓存在 save_config() 时失效刷新，并从内存回填；
#   进程重启后第一次访问才读盘。配置变更路径只有 save_config 一处，
#   所以不会出现「改了配置但不生效」。
# ---------------------------------------------------------------------------
_CFG_CACHE = {}          # username -> dict
_CFG_CACHE_LOCK = threading.RLock()


def cached_config(username=None):
    """热路径专用：取该用户的配置（内存缓存，save_config 自动失效）。"""
    key = str(username or "")
    with _CFG_CACHE_LOCK:
        c = _CFG_CACHE.get(key)
        if c is not None:
            return c
    c = load_config(username)
    with _CFG_CACHE_LOCK:
        _CFG_CACHE[key] = c
    return c


def invalidate_config(username=None):
    """让该用户的缓存失效（改配置后必须调用）。"""
    key = str(username or "")
    with _CFG_CACHE_LOCK:
        _CFG_CACHE.pop(key, None)


def save_config(cfg, username=None):
    p = _path(CONFIG_NAME, username)
    tmp = p + ".tmp"
    with _LOCK:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    # 【mk431】落盘后同步刷新热路径缓存（否则 _quick_reject 还在用旧配置）
    try:
        key = str(username or "")
        with _CFG_CACHE_LOCK:
            _CFG_CACHE[key] = dict(cfg)
    except Exception:
        invalidate_config(username)
    return True


# ---------------------------------------------------------------------------
# 领取记录（只记「真正抢到」的；跳过的只记最近若干条原因，用于排错）
# ---------------------------------------------------------------------------

def blank_records():
    return {"items": [], "skips": [], "updatedAt": 0}


def _prune(rec):
    """清掉超过 3 天的记录，并限制总条数。"""
    cutoff = _now() - RECORD_KEEP_DAYS * 86400
    items = [r for r in (rec.get("items") or []) if int(r.get("ts") or 0) >= cutoff]
    if len(items) > MAX_RECORDS:
        items = items[-MAX_RECORDS:]
    rec["items"] = items
    skips = [s for s in (rec.get("skips") or []) if int(s.get("ts") or 0) >= cutoff]
    if len(skips) > 200:
        skips = skips[-200:]
    rec["skips"] = skips
    return rec


def load_records(username=None):
    d = blank_records()
    p = _path(RECORD_NAME, username, create=False)
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            d["items"] = [r for r in (raw.get("items") or []) if isinstance(r, dict)]
            d["skips"] = [r for r in (raw.get("skips") or []) if isinstance(r, dict)]
            d["updatedAt"] = int(raw.get("updatedAt") or 0)
    except Exception:
        pass
    return d


def save_records(rec, username=None):
    rec = _prune(rec)
    rec["updatedAt"] = _now()
    p = _path(RECORD_NAME, username)
    tmp = p + ".tmp"
    with _LOCK:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    return rec


def add_record(row, username=None):
    """抢到一条。row 需含 amount / coin / chat / msgId 等。"""
    rec = load_records(username)
    if not any(int(x.get("msgId") or 0) == int(row.get("msgId") or 0)
               and int(x.get("chatId") or 0) == int(row.get("chatId") or 0)
               for x in rec["items"]):
        rec["items"].append(row)
    return save_records(rec, username)


def add_skip(reason, detail="", username=None, title="", msgId=0):
    """记一条「看到了但没收」的原因，只用于排错。"""
    rec = load_records(username)
    rec["skips"].append({
        "ts": _now(), "reason": str(reason or "")[:40],
        "detail": " ".join(str(detail or "").split())[:60],
        "title": " ".join(str(title or "").split())[:40],
        "msgId": int(msgId or 0),
    })
    return save_records(rec, username)


def totals(rec=None):
    """按币种分开合计（用户要求：只算成功抢到的，分币种）。"""
    rec = rec or load_records()
    today0 = _today_start()
    out = {"count": 0, "todayCount": 0, "coins": {}, "todayCoins": {}}
    for r in rec.get("items") or []:
        coin = str(r.get("coin") or "").upper() or "?"
        try:
            amt = float(r.get("amount") or 0)
        except Exception:
            amt = 0.0
        out["count"] += 1
        out["coins"][coin] = round(out["coins"].get(coin, 0.0) + amt, 8)
        if int(r.get("ts") or 0) >= today0:
            out["todayCount"] += 1
            out["todayCoins"][coin] = round(out["todayCoins"].get(coin, 0.0) + amt, 8)
    for k in ("coins", "todayCoins"):
        out[k] = {c: out[k][c] for c in sorted(out[k], key=lambda x: -out[k][x])}
    return out


def _today_start():
    """按北京时间（UTC+8）切日。容器时区是 UTC，不能直接用 localtime。"""
    return int((time.time() + 8 * 3600) // 86400 * 86400 - 8 * 3600)


# ---------------------------------------------------------------------------
# 去重表： (slot, chat_id, msg_id) 三元组，落盘，重启不重复点同一条
#
# 【mk431 修复 · 多用户串扰】
#   原来 _seen / _seen_loaded 是**模块级单例**，不区分用户：
#       alice 抢了 msgId=777  →  bob 查同一条 also_done = True（直接漏抢）
#   而且 MAX_SEEN=4000 是所有用户共享的总额，超了就
#   `_seen.pop(next(iter(_seen)))` **随机淘汰** → 去重本身开始失效，
#   同一条红包可能被反复点（风控风险）。
#
#   现在按 username 分桶：_SEEN[user] -> set，配额也按用户算。
# ---------------------------------------------------------------------------

_SEEN = {}            # username -> set((slot, chat_id, msg_id))
_SEEN_LOADED = set()  # 已从磁盘加载过的 username
_SEEN_LOCK = threading.RLock()
_PER_USER_SEEN = MAX_SEEN     # 每个用户各自的上限（全站合计不再受 4000 限制）


def _seen_file(username=None):
    return _path("redpacket_seen.txt", username)


def _seen_bucket(username=None):
    """取该用户的去重集合（必要时从磁盘加载一次）。线程安全。"""
    key = str(username or "")
    with _SEEN_LOCK:
        bucket = _SEEN.get(key)
        if bucket is None:
            bucket = set()
            _SEEN[key] = bucket
        if key in _SEEN_LOADED:
            return bucket
        _SEEN_LOADED.add(key)
    # 文件 IO 放在锁外，避免阻塞其它用户
    try:
        with open(_seen_file(username), encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) == 3:
                    try:
                        it = (int(parts[0]), int(parts[1]), int(parts[2]))
                    except ValueError:
                        continue
                    with _SEEN_LOCK:
                        bucket.add(it)
    except Exception:
        pass
    return bucket


def _load_seen(username=None):
    """兼容旧调用：确保该用户的去重表已加载。"""
    _seen_bucket(username)


def already_done(slot, chat_id, msg_id, username=None):
    if not msg_id:
        return False
    key = (int(slot), int(chat_id), int(msg_id))
    with _SEEN_LOCK:
        return key in _seen_bucket(username)


def mark_done(slot, chat_id, msg_id, username=None):
    if not msg_id:
        return
    k = (int(slot), int(chat_id), int(msg_id))
    with _SEEN_LOCK:
        bucket = _seen_bucket(username)
        if k in bucket:
            return
        bucket.add(k)
        # 按用户配额淘汰最旧的（set 无序，这里退化成任意淘汰，
        # 但因为配额是按用户的，不会像原来那样被别的用户挤爆）
        if len(bucket) > _PER_USER_SEEN:
            for _ in range(len(bucket) - _PER_USER_SEEN):
                try:
                    bucket.pop()
                except Exception:
                    break
        else:
            bucket = None
    try:
        p = _seen_file(username)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write("%d %d %d\n" % k)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 文本归一化 / 金额解析
# ---------------------------------------------------------------------------

def clean(text):
    """去掉零宽字符、控制字符、纯符号 emoji，只留可读内容。"""
    out = []
    for ch in (text or ""):
        if ch in _ZERO_WIDTH:
            continue
        cat = unicodedata.category(ch)
        if cat.startswith("C") or cat == "So":
            continue
        out.append(ch)
    return "".join(out)


def raw_text(msg):
    return (getattr(msg, "raw_text", None)
            or getattr(msg, "message", None)
            or getattr(msg, "text", None)
            or "")


def rows_of(msg):
    markup = getattr(msg, "reply_markup", None)
    return getattr(markup, "rows", None) or []


def buttons_of(msg):
    """拍平成 [(label, data_or_None, url)]。"""
    out = []
    for row in rows_of(msg):
        for btn in getattr(row, "buttons", None) or []:
            label = clean(getattr(btn, "text", "") or "").strip()
            data = callback_data(btn)
            url = button_url(btn)
            out.append((label, data, url))
    return out


def callback_data(btn):
    """取按钮的 callback data（兼容 telethon 1.45 新版 / 1.44 及更早老版）。"""
    kind = getattr(btn, "type", None)
    if kind is not None:
        data = getattr(kind, "data", None)
        if isinstance(data, bytearray):
            return bytes(data)
        if isinstance(data, bytes) and data:
            return data
        return None
    data = getattr(btn, "data", None)
    if isinstance(data, bytearray):
        return bytes(data)
    if isinstance(data, bytes) and data:
        return data
    return None


def button_url(btn):
    kind = getattr(btn, "type", None)
    url = getattr(kind, "url", None) if kind is not None else None
    if not url:
        url = getattr(btn, "url", None)
    return str(url or "")


def is_web_button(btn):
    """网页 / 小程序按钮（这类要拉起浏览器，一律不碰）。"""
    kind = getattr(btn, "type", None)
    if kind is None:
        return False
    name = type(kind).__name__
    return name in ("InlineButtonTypeWebView", "ButtonTypeSimpleWebView",
                    "KeyboardButtonWebView", "KeyboardButtonSimpleWebView")


def _fmt_amount(number, unit):
    try:
        v = float(str(number).replace(",", "").strip())
    except Exception:
        return None
    unit = (unit or "").upper()
    unit = {"U": "USDT", "RMB": "CNY", "KK币": "KKCOIN", "WL币": "WLCOIN", "GRAM": "TON"}.get(unit, unit)
    return round(v, 2), unit


def packet_amount(text):
    """消息上显示的「总金额」，返回 (金额 float|None, 币种 str)。"""
    for rx in (_TOTAL, _PACK_TOTAL):
        m = rx.search(text or "")
        if m:
            got = _fmt_amount(m.group(1), m.group(2))
            if got:
                return got
    m = _YUAN.search(text or "")
    if m:
        got = _fmt_amount(m.group(1), "CNY")
        if got:
            return got
    return (None, "")


def packet_slots(text):
    """剩余个数，返回 (剩余 int|None, 总数 int|None)。"""
    m = _SLOTS.search(text or "")
    if not m:
        return (None, None)
    try:
        return (int(m.group(1)), int(m.group(2)))
    except Exception:
        return (None, None)


def taken_amount(text, hint=""):
    """从回执文本里抠「你领到了多少」。"""
    raw = text or ""
    for m in _TAKEN.finditer(raw):
        if re.match(r"\s*/", raw[m.end():]):
            continue
        got = _fmt_amount(m.group(1), m.group(2) or hint)
        if got:
            return got
    bare = _BARE_AMOUNT.match(raw.strip())
    if bare:
        got = _fmt_amount(bare.group(1), bare.group(2) or hint)
        if got:
            return got
    return (None, "")


# ---------------------------------------------------------------------------
# 算式求解（只处理纯文字，不做识图）
# ---------------------------------------------------------------------------

def _norm_char(ch):
    if ch.isascii() and ch.isalnum():
        return ch
    cp = ord(ch)
    if ch in _FULLWIDTH_OP:
        return _FULLWIDTH_OP[ch]
    num = unicodedata.numeric(ch, None)
    if num is not None and num == int(num) and 0 <= num <= 100:
        return str(int(num))
    nfkc = unicodedata.normalize("NFKC", ch)
    if nfkc != ch:
        r = "".join(c for c in nfkc if c.isascii() and c.isalnum())
        if r:
            return r
    return ""


def _norm_operand(text):
    return "".join(_norm_char(ch) for ch in (text or ""))


def _expr_body(expr):
    return re.split(r"[=＝]", expr, maxsplit=1)[0]


_SPLIT_RE = re.compile(rf"\s*([{_OP_CHARS}])\s*")


def solve_expr(expr):
    """解 3×5=？ 这种纯文字算式。解不出返回 None。"""
    body = _expr_body(expr or "").strip()
    if not body:
        return None
    bits = _SPLIT_RE.split(body)
    if len(bits) < 3 or len(bits) % 2 == 0:
        return None
    operands = [_norm_operand(x) for x in bits[0::2]]
    ops = [x for x in bits[1::2]]
    if not all(o.isdigit() for o in operands) or not ops:
        return None
    val = int(operands[0])
    for op, item in zip(ops, operands[1:]):
        fn = _OPERATORS.get(_FULLWIDTH_OP.get(op, op))
        if fn is None:
            return None
        try:
            val = fn(val, int(item))
        except Exception:
            return None
        if val is None:
            return None
    return str(val)


def match_button_by_label(buttons, answer):
    """在选项按钮里找文字等于答案的那个。"""
    target = str(answer).strip()
    if not target:
        return None
    cands = [(lab, dat) for lab, dat, _u in buttons if dat]
    for lab, dat in cands:
        if (lab or "").strip() == target:
            return dat
    for lab, dat in cands:
        if _norm_operand(lab) == target:
            return dat
        if target.isdigit() and _norm_operand(lab).lstrip("0") == target.lstrip("0") and target.lstrip("0"):
            return dat
    folded = [dat for lab, dat in cands if (lab or "").casefold() == target.casefold()]
    if len(folded) == 1:
        return folded[0]
    return None


# ---------------------------------------------------------------------------
# 分类：这条消息到底要不要抢
# ---------------------------------------------------------------------------

KIND_DIRECT = "direct"     # 普通按钮红包（主力）
KIND_CALC = "calc"         # 纯文字算式红包（用户允许，要求很低）
KIND_SKIP = "skip"         # 不抢


def _has_verify_signal(text, buttons):
    """是否带「人机验证 / 图形验证」信号。命中即放弃。"""
    low = (text or "").lower()
    for w in _VERIFY_WORDS:
        if w.lower() in low:
            return "文字含验证词：" + w
    for lab, dat, url in buttons:
        lowlab = (lab or "").lower()
        for w in _VERIFY_WORDS:
            if w.lower() in lowlab:
                return "按钮含验证词：" + lab
        for w in _BTN_VERIFY_WORDS:
            if w.lower() in lowlab:
                return "按钮含验证词：" + lab
        lowurl = (url or "").lower()
        for mark in _VERIFY_URL_MARKS:
            if mark in lowurl:
                return "按钮是网页/小程序"
        if dat:
            lowdat = dat.lower()
            for pre in _VERIFY_CB_PREFIX:
                if lowdat.startswith(pre):
                    return "回调数据像验证：" + dat[:20].decode("utf-8", "ignore")
    return ""


def _looks_like_packet(text):
    """文字层面像不像红包。"""
    body = text or ""
    if _EXHAUSTED.search(body) and "开奖" not in body and "抽奖" not in body:
        return False
    if any(w in body for w in _KEYWORDS):
        return True
    return bool(_MATH_RE.search(body))


def has_custom_emoji(msg):
    """消息里是否含「自定义 emoji」（这类算式要识图才能算，一律放弃）。"""
    for e in (getattr(msg, "entities", None) or []):
        if type(e).__name__ == "MessageEntityCustomEmoji":
            return True
    return False


def classify(msg):
    """返回 (kind, payload, reason)。

    kind = direct  → payload = 要点的 callback data (bytes)
    kind = calc    → payload = (答案 data, 题面)
    kind = skip    → payload = None, reason = 跳过原因
    """
    text = raw_text(msg)
    if not text.strip() and not rows_of(msg):
        return (KIND_SKIP, None, "空消息")

    # ① 口令红包：不抢（用户明确）
    if _PHRASE.search(text) or "口令红包" in text:
        return (KIND_SKIP, None, "口令红包（按要求不抢）")

    # ② 转账收款：不抢（用户明确）
    if "转账给你" in text or "收款" in text and "红包" not in text:
        return (KIND_SKIP, None, "转账收款（按要求不抢）")

    buttons = buttons_of(msg)

    # ③ 验证信号：命中即放弃（核心要求）
    sig = _has_verify_signal(text, buttons)
    if sig:
        return (KIND_SKIP, None, sig)

    # ④ 文字不像红包 → 不动手
    if not _looks_like_packet(text):
        return (KIND_SKIP, None, "没有红包特征")

    # ⑤ 已领完 / 过期
    if _EXHAUSTED.search(text):
        return (KIND_SKIP, None, "已被领完")

    if not buttons:
        return (KIND_SKIP, None, "没有可点击按钮")

    # ⑥ 纯文字算式（用户允许的那类）
    math = _MATH_RE.search(text)
    if math and not any(dat for _l, dat, _u in buttons if dat):
        return (KIND_SKIP, None, "算式没有选项按钮")
    if math:
        # 算式里如果带自定义 emoji（要识图），放弃
        if has_custom_emoji(msg):
            return (KIND_SKIP, None, "算式带表情，需要识图")
        answer = solve_expr(math.group(0))
        if not answer:
            return (KIND_SKIP, None, "算式算不出来")
        data = match_button_by_label(buttons, answer)
        if not data:
            return (KIND_SKIP, None, "算式答案不在选项里")
        return (KIND_CALC, (data, answer), "")

    # ⑦ 普通按钮红包：找直接点的那个按钮
    #    优先级：文案命中安全词 > 唯一一个回调按钮
    cb_only = [(lab, dat) for lab, dat, _url in buttons if dat]
    if not cb_only:
        return (KIND_SKIP, None, "没有回调按钮（疑似网页/纯文字）")

    picked = None
    best_rank = 999
    for lab, dat in cb_only:
        if any(s in lab for s in _SKIP_LABELS):
            continue
        for rank, word in enumerate(_DIRECT_LABELS):
            if word in lab and rank < best_rank:
                best_rank = rank
                picked = dat
                break
    if picked is None and len(cb_only) == 1:
        # 只有一个回调按钮，且文案不含危险词 → 它就是领取按钮
        picked = cb_only[0][1]
    if picked is None:
        return (KIND_SKIP, None, "认不出哪个是领取按钮")

    # ⑧ 回调数据黑名单兜底（不认识的 data 不点）
    low = picked.lower()
    for pre in (b"verify", b"captcha", b"human", b"turnstile", b"cloudflare",
                b"envelope_global_human_verify"):
        if low.startswith(pre):
            return (KIND_SKIP, None, "按钮回调像验证")
    return (KIND_DIRECT, picked, "")


# ===========================================================================
# 运行时：挂载监听 / 领取 / 回执
# ===========================================================================

_HANDLERS = {}          # (username, slot) -> handler
_ATTACHED = set()
# 【mk431 修复 · 这三个原来是模块级单例，会跨用户串扰】
#   _inflight   : alice 正在点的红包，bob 也会被判「正在点」→ 漏抢
#   _pause_until: alice 被 TG 限流后，**全站所有用户**一起停摆
#   _stats      : 前端统计页显示的是所有人混合的数字
#   现在全部按 username 分桶。
_INFLIGHT = {}          # username -> set((chat_id, msg_id))
_PAUSE = {}             # username -> ts（该用户自己的暂停截止时间）
_STATS = {}             # username -> {"seen","skip","click","ok","fail"}
_STATE_LOCK = threading.RLock()

# ⚠ 下面这三个旧全局名**已废弃**，仅为避免外部代码 import 时报 NameError 而保留。
#   读：请用 _stat_of(user) / _pause_of(user) / _inflight_of(user)
#   写：请用 _stat_of(user)[k] += n / _set_pause(user, ts) / _inflight_of(user).add(k)
#   千万不要再往这里写数据 —— 那会让所有用户混在一起。
_inflight = frozenset()          # 废弃占位（不可写）
_pause_until = 0.0               # 废弃占位（不可写）
_last_error = ""     # 废弃占位（真正的错误按用户存在配置文件的 lastError 里）
_stats = {"seen": 0, "skip": 0, "click": 0, "ok": 0, "fail": 0}   # 废弃占位


def _inflight_of(username):
    """该用户正在点的集合。"""
    key = str(username or "")
    with _STATE_LOCK:
        s = _INFLIGHT.get(key)
        if s is None:
            s = set()
            _INFLIGHT[key] = s
        return s


def _pause_of(username):
    key = str(username or "")
    with _STATE_LOCK:
        return float(_PAUSE.get(key) or 0)


def _set_pause(username, until):
    key = str(username or "")
    with _STATE_LOCK:
        _PAUSE[key] = float(until or 0)


def _stat_of(username):
    """该用户的统计桶（原地返回，可直接 +=）。"""
    key = str(username or "")
    with _STATE_LOCK:
        d = _STATS.get(key)
        if d is None:
            d = {"seen": 0, "skip": 0, "click": 0, "ok": 0, "fail": 0}
            _STATS[key] = d
        return d


def status(username=None):
    cfg = load_config(username)
    rec = load_records(username)
    # 【mk431】暂停时间与统计都按用户取，不再读模块级全局
    pu = _pause_of(username)
    return {
        "enabled": bool(cfg.get("enabled")),
        "attached": (username or "", int(cfg.get("slot") or 0)) in _ATTACHED,
        "pausedUntil": int(pu),
        "pausedSec": max(0, int(pu - time.time())),
        "lastError": cfg.get("lastError") or "",
        "stats": dict(_stat_of(username)),
        "totals": totals(rec),
    }


def _set_error(msg, username=None):
    """把最近一次错误写进配置，前端能看到为什么没工作。

    【mk431】不再写模块级全局 _last_error —— 那是所有用户共用的，
    alice 的报错会显示在 bob 页面上。现在只写各自的配置文件。
    """
    _m = str(msg or "")[:300]
    try:
        cfg = load_config(username)
        cfg["lastError"] = _m
        cfg["lastAt"] = _now()
        save_config(cfg, username)
    except Exception:
        pass


def _worker_for(tg, username, slot):
    try:
        return tg.get_worker(username, slot)
    except Exception:
        return None



# ---------------------------------------------------------------------------
# 【mk499】多群支持：统一取「要监听的群 id 列表」
# ---------------------------------------------------------------------------
def target_ids(cfg=None, username=None):
    """返回要监听的 chat_id 列表（去重、已启用、非 0）。

    兼容老配置：只有 targetId 没有 targets 时，就当只有一个群。
    """
    if cfg is None:
        cfg = load_config(username)
    out = []
    for t in (cfg.get("targets") or []):
        if not isinstance(t, dict):
            continue
        if t.get("enabled") is False:
            continue
        try:
            cid = int(t.get("chatId") or 0)
        except Exception:
            cid = 0
        if cid and cid not in out:
            out.append(cid)
    # 老字段兼容：targets 为空时用 targetId
    if not out:
        try:
            old = int(cfg.get("targetId") or 0)
        except Exception:
            old = 0
        if old:
            out.append(old)
    return out


def add_target(chat_id, title="", inp="", username=None):
    """添加一个群。返回 (ok, msg, cfg)。"""
    cfg = load_config(username)
    try:
        cid = int(chat_id or 0)
    except Exception:
        cid = 0
    if not cid:
        return False, "群 ID 无效", cfg
    arr = cfg.get("targets") or []
    for t in arr:
        if isinstance(t, dict) and int(t.get("chatId") or 0) == cid:
            t["enabled"] = True
            if title:
                t["title"] = title
            save_config(cfg, username)
            return True, "该群已在列表里，已启用", cfg
    if len(arr) >= 20:
        return False, "最多添加 20 个群", cfg
    arr.append({"input": inp or "", "title": title or str(cid),
                "chatId": cid, "enabled": True})
    cfg["targets"] = arr
    # 同步老字段，保证老逻辑/老前端仍能用
    if not cfg.get("targetId"):
        cfg["targetId"] = cid
        cfg["targetTitle"] = title or str(cid)
    save_config(cfg, username)
    return True, "已添加", cfg


def remove_target(chat_id, username=None):
    """移除一个群。返回 (ok, msg, cfg)。"""
    cfg = load_config(username)
    try:
        cid = int(chat_id or 0)
    except Exception:
        cid = 0
    arr = [t for t in (cfg.get("targets") or [])
           if int((t or {}).get("chatId") or 0) != cid]
    cfg["targets"] = arr
    if int(cfg.get("targetId") or 0) == cid:
        cfg["targetId"] = int(arr[0].get("chatId") or 0) if arr else 0
        cfg["targetTitle"] = (arr[0].get("title") or "") if arr else ""
    save_config(cfg, username)
    return True, "已移除", cfg


def toggle_target(chat_id, on=True, username=None):
    """开关某个群。返回 (ok, msg, cfg)。"""
    cfg = load_config(username)
    try:
        cid = int(chat_id or 0)
    except Exception:
        cid = 0
    hit = False
    for t in (cfg.get("targets") or []):
        if int((t or {}).get("chatId") or 0) == cid:
            t["enabled"] = bool(on)
            hit = True
    if not hit:
        return False, "没有这个群", cfg
    save_config(cfg, username)
    return True, "已" + ("启用" if on else "暂停"), cfg

def attach(tg_module, username, slot=0):
    """给指定用户指定账号挂一个只盯「那一个群」的监听。重复调用安全。"""
    key = (username, int(slot or 0))
    if key in _ATTACHED and _HANDLERS.get(key) is not None:
        return True, ""
    worker = _worker_for(tg_module, username, slot)
    if worker is None or not getattr(worker, "loop", None):
        return False, "TG 引擎未就绪"
    client = getattr(worker, "client", None)
    if client is None:
        return False, "TG 未连接，请先登录账号"
    cfg = load_config(username)
    # 【mk499】多群：一次挂全部启用的群
    chat_ids = target_ids(cfg, username)
    if not chat_ids:
        return False, "还没指定要抢的群，先在上方填写并解析群"

    async def _setup():
        from telethon import events

        # ⚠ 必须检查授权：未登录的 client 也能 `add_event_handler` 成功，
        #   但它永远收不到任何更新 —— 表现为「页面显示运行中，一条都不抢」。
        #   这种假成功比直接报错更难查，所以这里显式验证。
        try:
            if not await client.is_user_authorized():
                return {"error": "这个 TG 账号还没登录，请先到「TG 账号」页登录"}
        except Exception as exc:
            return {"error": "TG 连接状态异常（%s），请重新登录账号" % type(exc).__name__}

        old = _HANDLERS.get(key)
        if old:
            for h in (old if isinstance(old, (list, tuple)) else [old]):
                try:
                    client.remove_event_handler(h)
                except Exception:
                    pass

        # 只监听这一个群 —— telethon 在构造事件对象之前就过滤掉别的群，
        # 其它群的消息根本进不到下面的函数里（这是「消息太多」的第一道闸）。
        builder = events.NewMessage(chats=chat_ids, incoming=True)
        edited = events.MessageEdited(chats=chat_ids)

        async def _on_new(event):
            # ⚠ 必须立刻 return：领取最长要 25+6 秒，如果在这里 await，
            #   telethon 的更新循环会被卡住，后面进来的红包全部积压 → 过期。
            #   所以判定同步做完，真正点按钮丢到一个独立任务里。
            try:
                if _quick_reject(username, slot, event):
                    return
                asyncio.create_task(_safe_claim(client, username, int(slot or 0), event))
            except Exception as exc:
                _set_error("监听异常: %r" % (exc,), username)

        # 消息被编辑也要管：有的机器人先发文字，几秒后才补上按钮
        async def _on_edit(event):
            try:
                if _quick_reject(username, slot, event):
                    return
                asyncio.create_task(_safe_claim(client, username, int(slot or 0), event))
            except Exception as exc:
                _set_error("编辑监听异常: %r" % (exc,), username)

        client.add_event_handler(_on_new, builder)
        client.add_event_handler(_on_edit, edited)
        # 两个都要存下来，否则重复挂载 / 关闭时漏删一个 → handler 泄漏
        _HANDLERS[key] = [_on_new, _on_edit]
        return True

    try:
        res = worker.submit(_setup(), timeout=30)
    except Exception as e:
        return False, "挂载失败: %s" % e
    if isinstance(res, dict) and res.get("error"):
        return False, str(res.get("error"))
    if res is True:
        _ATTACHED.add(key)
        cfg["lastError"] = ""
        cfg["since"] = _now()
        save_config(cfg, username)
        return True, ""
    return False, "挂载失败（TG 无响应）"


def detach(tg_module, username, slot=0):
    key = (username, int(slot or 0))
    handler = _HANDLERS.get(key)
    worker = _worker_for(tg_module, username, slot) if tg_module is not None else None
    client = getattr(worker, "client", None) if worker is not None else None
    if client is not None and handler:
        handlers = list(handler) if isinstance(handler, (list, tuple)) else [handler]

        async def _remove():
            for h in handlers:
                try:
                    client.remove_event_handler(h)
                except Exception:
                    pass
            return True
        try:
            worker.submit(_remove(), timeout=15)
        except Exception:
            pass
    _HANDLERS.pop(key, None)
    _ATTACHED.discard(key)
    return True


def _quick_reject(username, slot, event):
    """同步快判：这条消息要不要处理。返回 True 表示直接丢掉。

    ⚠ 全程不 await、不读网络。去重表只在首次加载时读一次。
      这里是热路径：群里每秒可能几十条消息，必须微秒级返回。

    【mk431】暂停判定改为 per-user（原来 alice 被限流会让全站停摆）。
    """
    msg = getattr(event, "message", None)
    if msg is None:
        return True
    if getattr(msg, "out", False):
        return True                                  # 自己发的消息不管
    if time.time() < _pause_of(username):
        return True                                  # 该用户自己处于限流暂停中

    # 【mk431】热路径改用内存缓存，不再每条群消息都 open+json.load 一次
    cfg = cached_config(username)
    if not cfg.get("enabled"):
        return True
    if int(cfg.get("slot") or 0) != int(slot):
        return True                                  # 这个槽位不是用来抢包的

    chat_id = int(getattr(event, "chat_id", 0) or 0)
    # 【mk499】多群：命中任一启用群都放行
    _tids = target_ids(cfg, username)
    if not _tids or chat_id not in _tids:
        return True                                  # 二重保险：只认已启用的群

    # 只抢「开始监听之后」的新红包 —— 挂载前的旧消息一律不理
    try:
        msg_ts = int(msg.date.timestamp()) if getattr(msg, "date", None) else 0
    except Exception:
        msg_ts = 0
    since = int(cfg.get("since") or 0)
    # 【mk499】放宽：原来只认「监听开始后 5 秒内」的信息，导致
    #   机器人延迟推送、服务重启后立刻到的红包全被丢掉。
    #   现在给 120 秒回溯窗口（红包有效期通常就在这个量级），
    #   真正的去重靠 already_done()（按 chat+msgId），不会重复抢。
    if since and msg_ts and msg_ts < since - 120:
        return True

    msg_id = int(getattr(msg, "id", 0) or 0)
    if not msg_id:
        return True
    if already_done(slot, chat_id, msg_id, username):
        return True                                  # 去重表：同一条不点第二次
    if (chat_id, msg_id) in _inflight_of(username):
        return True                                  # 正在点，别重入

    # 到这里才做真正的分类（纯字符串 + 按钮结构，仍然同步、无声）
    kind, _payload, reason = classify(msg)
    if kind == KIND_SKIP:
        _stat_of(username)["skip"] += 1
        # 只给「看起来确实像红包但没收」的记原因，避免刷满噪声
        if reason and reason not in ("没有红包特征", "空消息"):
            add_skip(reason, "", username, title=_chat_title(event), msgId=msg_id)
        return True
    _stat_of(username)["seen"] += 1
    return False


async def _safe_claim(client, username, slot, event):
    """独立任务：延迟 + 领取。异常绝不能冒泡（否则任务静默消失）。"""
    msg = getattr(event, "message", None)
    chat_id = int(getattr(event, "chat_id", 0) or 0)
    msg_id = int(getattr(msg, "id", 0) or 0) if msg is not None else 0
    key = (chat_id, msg_id)
    if key in _inflight_of(username):
        return
    _inflight_of(username).add(key)
    try:
        cfg = load_config(username)
        kind, payload, _reason = classify(msg)
        if kind == KIND_SKIP:
            return
        # 【mk402】不再等待：看到就抢。delay 已从配置里彻底移除。
        _stat_of(username)["click"] += 1
        await _claim(client, username, slot, event, msg, kind, payload)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        _set_error("领取任务异常: %r" % (exc,), username)
        try:
            mark_done(slot, chat_id, msg_id, username)
        except Exception:
            pass
    finally:
        _inflight_of(username).discard(key)


def _chat_title(event):
    chat = getattr(event, "chat", None)
    if chat is None:
        msg = getattr(event, "message", None)
        chat = getattr(msg, "_chat", None) if msg is not None else None
    if chat is None:
        return ""
    title = " ".join(str(getattr(chat, "title", None) or "").split())
    if title:
        return title[:40]
    name = " ".join(p for p in (
        str(getattr(chat, "first_name", None) or "").strip(),
        str(getattr(chat, "last_name", None) or "").strip()) if p)
    return name[:40]


async def _claim(client, username, slot, event, msg, kind, payload):
    """点按钮，等回执，写记录。全程不往群里发任何消息。"""
    from telethon.errors import FloodWaitError, PeerFloodError
    from telethon.tl.functions.messages import GetBotCallbackAnswerRequest

    chat_id = int(getattr(event, "chat_id", 0) or 0)
    msg_id = int(getattr(msg, "id", 0) or 0)
    text = raw_text(msg)
    shown_amount, shown_coin = packet_amount(text)

    if kind == KIND_CALC:
        data, answer = payload
    else:
        data = payload

    try:
        peer = await event.get_input_chat()
    except Exception:
        try:
            peer = await client.get_input_entity(chat_id)
        except Exception as e:
            _stat_of(username)["fail"] += 1
            mark_done(slot, chat_id, msg_id, username)
            add_skip("解析群失败", str(e), username, msgId=msg_id)
            return

    # 点之前挂一个回执监听：机器人可能改原消息，也可能另发一条
    got = {"text": ""}

    from telethon import events

    async def _on_reply(ev):
        try:
            if got["text"]:
                return
            m2 = ev.message
            if getattr(m2, "out", False):
                return
            body = m2.message or ""
            if not body:
                return
            if int(getattr(m2, "id", 0) or 0) == msg_id:
                got["text"] = body            # 原消息被编辑成「已领取 X」
                return
            if any(w in body for w in _SUCCESS_WORDS):
                got["text"] = body            # 另发的回执
            elif any(w in body for w in _EMPTY_WORDS):
                got["text"] = body
            elif any(w in body for w in _WRONG_WORDS):
                got["text"] = body
        except Exception:
            pass

    builder = events.NewMessage(chats=[chat_id], incoming=True)
    edited = events.MessageEdited(chats=[chat_id])
    client.add_event_handler(_on_reply, builder)
    client.add_event_handler(_on_reply, edited)

    def _drop():
        for h, b in ((_on_reply, builder), (_on_reply, edited)):
            try:
                client.remove_event_handler(h, b)
            except Exception:
                pass

    feedback = ""
    url = ""
    try:
        try:
            res = await asyncio.wait_for(
                client(GetBotCallbackAnswerRequest(peer=peer, msg_id=msg_id, data=data)),
                timeout=ATTEMPT_TIMEOUT)
            feedback = str(getattr(res, "message", "") or "")
            url = str(getattr(res, "url", "") or "")
        except asyncio.TimeoutError:
            feedback = "点击超时"
        except FloodWaitError as exc:
            secs = int(getattr(exc, "seconds", 0) or 0)
            # 【mk431】只暂停**这个用户**，不再影响其他人
            _set_pause(username, time.time() + max(secs, 30))
            _stat_of(username)["fail"] += 1
            mark_done(slot, chat_id, msg_id, username)
            _set_error("Telegram 限流，已暂停 %d 秒" % max(secs, 30), username)
            add_skip("Telegram 限流", "等待 %ds" % secs, username, msgId=msg_id)
            return
        except PeerFloodError:
            _set_pause(username, time.time() + 3600)
            _stat_of(username)["fail"] += 1
            mark_done(slot, chat_id, msg_id, username)
            _set_error("账号被 Telegram 限制对外操作，已暂停 1 小时", username)
            add_skip("账号被限制", "暂停 1 小时", username, msgId=msg_id)
            return
        except Exception as exc:
            _set_error("点击失败: %r" % (exc,), username)

        # 等编辑后的原消息 / 另发的回执（最多 4 秒，拿到就走）
        deadline = time.time() + 4
        while time.time() < deadline and not got["text"]:
            await asyncio.sleep(0.1)
    finally:
        _drop()

    combined = " ".join(x for x in (feedback, got["text"]) if x).strip()
    mark_done(slot, chat_id, msg_id, username)

    # ---- 判定结果 ----
    # ① 点完被要求验证 → 立刻放弃，不跟进任何验证流程（用户核心要求）
    low = combined.lower()
    if any(w.lower() in low for w in _VERIFY_WORDS):
        _stat_of(username)["fail"] += 1
        add_skip("点后要求验证，已放弃", combined[:60], username, msgId=msg_id)
        return

    # ② 网页 / 小程序 → 放弃
    if url:
        _stat_of(username)["fail"] += 1
        add_skip("点后跳网页，已放弃", url[:60], username, msgId=msg_id)
        return

    # ③ 已领完
    if any(w in combined for w in _EMPTY_WORDS):
        _stat_of(username)["fail"] += 1
        add_skip("已被领完/领过", combined[:60], username, msgId=msg_id)
        return

    # ④ 答案错（算式）→ 跳过，不重试（用户明确）
    if any(w in combined for w in _WRONG_WORDS):
        _stat_of(username)["fail"] += 1
        add_skip("算式点错，已跳过", combined[:60], username, msgId=msg_id)
        return

    # ⑤ 拿到金额 → 成功
    amount, coin = taken_amount(combined, shown_coin)
    if amount is None and any(w in combined for w in _SUCCESS_WORDS):
        # 说成功了但没写金额：按消息上的总金额兜底记 0，金额栏留空
        amount, coin = (0.0, shown_coin or "")
        if amount == 0.0:
            amount = None

    if amount is not None:
        _stat_of(username)["ok"] += 1
        add_record({
            "ts": _now(),
            "amount": amount,
            "coin": coin or shown_coin or "",
            "chatId": chat_id,
            "msgId": msg_id,
            "title": _chat_title(event),
            "kind": kind,
            "shownAmount": shown_amount,
            "shownCoin": shown_coin,
            "raw": " ".join(combined.split())[:120],
        }, username)
        return

    # ⑥ 说不清楚 → 记一条，不算成功
    _stat_of(username)["fail"] += 1
    add_skip("结果不明", combined[:60] or "无回执", username, msgId=msg_id)


def view(username=None):
    """前端 GET 用。"""
    cfg = load_config(username)
    rec = load_records(username)
    st = status(username)
    return {
        "enabled": cfg.get("enabled"),
        "slot": cfg.get("slot"),
        "target": cfg.get("target"),
        "targetTitle": cfg.get("targetTitle"),
        "targetId": cfg.get("targetId"),
        # delay 固定 0，不再下发给前端（前端也没有对应控件了）
        "since": cfg.get("since"),
        "attached": st["attached"],
        "pausedSec": st["pausedSec"],
        "lastError": st["lastError"],
        "stats": st["stats"],
        "totals": st["totals"],
        "items": list(reversed(rec.get("items") or []))[:100],
        "skips": list(reversed(rec.get("skips") or []))[:40],
        "maxRecords": MAX_RECORDS,
        "keepDays": RECORD_KEEP_DAYS,
    }


def clear_records(username=None):
    rec = blank_records()
    save_records(rec, username)
    return view(username)


def apply_body(tg_module, username, body):
    """前端 POST。返回 (ok, err)。"""
    cfg = load_config(username)
    # 【mk431 修复 · old_slot 必须在改 cfg["slot"] 之前取】
    #   原实现把 `old_slot = cfg.get("slot") or 0` 写在
    #   `if "slot" in body: cfg["slot"] = ...` **之后**，
    #   于是 old_slot 恒等于新值，后面的
    #       if old_slot != (cfg.get("slot") or 0): detach(..., old_slot)
    #   永远不会成立 → 换槽位时旧账号上的监听不会被摘掉，
    #   表现为「换了账号，旧账号还在抢」（handler 泄漏，重挂还会叠加）。
    old_slot = cfg.get("slot") or 0
    want_enabled = bool(body.get("enabled"))
    target = str(body.get("target") or cfg.get("target") or "").strip()
    if "target" in body and target != cfg.get("target"):
        cfg["targetId"] = 0            # 换了目标，旧 id 作废，必须重新解析
        cfg["targetTitle"] = ""
    if "target" in body:
        cfg["target"] = target
    if "targetId" in body:
        try:
            cfg["targetId"] = int(body.get("targetId") or 0)
        except Exception:
            cfg["targetId"] = 0
    if "targetTitle" in body:
        cfg["targetTitle"] = str(body.get("targetTitle") or "")[:60]
    if "slot" in body:
        try:
            cfg["slot"] = max(0, int(body.get("slot") or 0))
        except Exception:
            cfg["slot"] = 0
    if "delay" in body:
        # 【mk402】前端已无此设置，即使绕过前端直接调接口也一律忽略：
        #   延迟固定 0（看到就抢），不让任何途径把它调慢。
        cfg["delay"] = 0.0
    if not cfg.get("createdAt"):
        cfg["createdAt"] = _now()

    # 先落盘（即使后续挂载失败，配置也要留存）
    cfg["enabled"] = want_enabled
    save_config(cfg, username)

    if want_enabled:
        if not cfg.get("targetId"):
            cfg["enabled"] = False
            cfg["lastError"] = "请先填写群并点「解析」确认"
            save_config(cfg, username)
            return False, cfg["lastError"]
        # 【mk431】换槽位时先把旧槽位的监听摘掉，否则旧账号还在抢
        if old_slot != (cfg.get("slot") or 0):
            try:
                detach(tg_module, username, old_slot)
            except Exception:
                pass
        ok, err = attach(tg_module, username, cfg["slot"])
        if not ok:
            cfg["enabled"] = False
            cfg["lastError"] = err
            save_config(cfg, username)
            return False, err
        cfg["lastError"] = ""
        save_config(cfg, username)
        return True, ""

    # 关闭：解绑（如果换过槽位，把旧槽位也解掉）
    detach(tg_module, username, cfg.get("slot") or 0)
    if old_slot != (cfg.get("slot") or 0):
        detach(tg_module, username, old_slot)
    cfg["lastError"] = ""
    save_config(cfg, username)
    return True, ""


def resolve_target(tg_module, username, target, slot=0):
    """把 链接 / @username / 数字 id 解析成群，并回填到配置。

    ⚠ 关键：`chat_id` 必须用 telethon 的 `utils.get_peer_id()` 算。
      `entity.id`（如 1975935870）和事件的 `event.chat_id`（-1001975935870）
      是两个不同的数，直接拿 id 去比 chat_id 永远不会相等 —— 那会导致
      「配置看起来正常，但一条红包都不抢」。
    """
    target = str(target or "").strip()
    if not target:
        return False, "请填写群链接 / @用户名 / 数字 id", None
    worker = _worker_for(tg_module, username, slot)
    if worker is None or not getattr(worker, "loop", None):
        return False, "TG 未就绪（请先登录账号）", None

    async def _do():
        from telethon import utils as tl_utils

        client = getattr(worker, "client", None)
        if client is None:
            return {"error": "TG 未连接"}
        try:
            if not await client.is_user_authorized():
                return {"error": "TG 未登录"}
        except Exception as e:
            return {"error": "TG 状态异常: %s" % e}
        raw = target
        low = raw.lower()
        for pre in ("https://", "http://"):
            if low.startswith(pre):
                raw = raw[len(pre):]
                break
        raw = raw.strip().lstrip("@")
        for pre in ("t.me/", "telegram.me/"):
            if raw.lower().startswith(pre):
                raw = raw[len(pre):]
                break
        raw = raw.split("?")[0].split("/")[0] if "/" in raw else raw
        if raw.lstrip("-").isdigit():
            ent_key = int(raw)
        else:
            ent_key = raw
        try:
            ent = await client.get_entity(ent_key)
        except Exception as e:
            return {"error": "找不到该群：%s" % type(e).__name__}
        try:
            peer_id = int(tl_utils.get_peer_id(ent))
        except Exception:
            peer_id = int(getattr(ent, "id", 0) or 0)
        title = (" ".join(str(getattr(ent, "title", None) or "").split())
                 or " ".join(p for p in (
                     str(getattr(ent, "first_name", None) or "").strip(),
                     str(getattr(ent, "last_name", None) or "").strip()) if p))
        kind = "channel" if getattr(ent, "broadcast", False) else (
            "group" if getattr(ent, "megagroup", False) else "chat")
        return {"id": peer_id, "title": title[:60], "kind": kind,
                "username": str(getattr(ent, "username", "") or "")}

    try:
        info = worker.submit(_do(), timeout=30) or {}
    except Exception as e:
        return False, "解析异常: %s" % e, None
    if not isinstance(info, dict):
        return False, "解析返回异常", None
    if info.get("error"):
        return False, str(info.get("error")), None
    chat_id = info.get("id")
    try:
        chat_id = int(chat_id or 0)
    except Exception:
        chat_id = 0
    if not chat_id:
        return False, "解析结果里没有会话 id", info
    if info.get("kind") == "chat":
        return False, "这是一个普通群（非超级群），请改用超级群或频道", info

    cfg = load_config(username)
    if cfg.get("enabled") and int(cfg.get("targetId") or 0) != chat_id:
        # 已经开着又换群：先把旧的解绑，免得监听留在旧群上
        detach(tg_module, username, cfg.get("slot") or 0)
        cfg["enabled"] = False
    cfg["target"] = target
    cfg["targetId"] = chat_id
    cfg["targetTitle"] = info.get("title") or ""
    cfg["slot"] = max(0, int(slot or 0))
    save_config(cfg, username)
    return True, "", {"id": chat_id, "title": info.get("title") or "",
                      "kind": info.get("kind") or ""}


def restore_all(tg_module, known_users):
    """进程重启后，把之前开着抢红包的用户重新挂上。
    ⚠ 这一步不能省：否则重启后配置还显示「开启」，实际根本不抢。"""
    out = []
    for u in known_users:
        try:
            cfg = load_config(u)
            if not cfg.get("enabled") or not cfg.get("targetId"):
                continue
            ok, err = attach(tg_module, u, cfg.get("slot") or 0)
            out.append((u, ok, err))
            if not ok:
                cfg["enabled"] = False
                cfg["lastError"] = "重启后恢复失败：%s" % err
                save_config(cfg, u)
        except Exception as e:
            out.append((u, False, str(e)))
    return out
