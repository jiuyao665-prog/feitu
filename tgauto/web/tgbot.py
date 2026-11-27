# -*- coding: utf-8 -*-
"""tgbot.py —— 419FT 每日卡密机器人（mk444）

需求（用户原话）：
    「每个用户每天都可以获取一张一天的卡密」
    「按照北京时间，每个用户每个 tg 账户只能领取一张，
      如果多次领取，给的卡密永远是领取的第一张」

--------------------------------------------------------------------------
核心规则
--------------------------------------------------------------------------
1. **一天一张**：按 **北京时间（UTC+8）** 自然日计算，0 点重置。
2. **重复领取返回同一张**：同一 TG 账户在同一天内无论点多少次，
   返回的永远是那天第一次领到的那张卡密 —— 不会产生一堆废卡。
3. **卡密是真的**：直接写进主站的 cards.json（kind=vip, days=1），
   用户在主站「个人中心 → 卡密激活」里兑换，VIP 时长 +1 天。
   ★ 只给这种日卡写 expire_at（当天北京时间 24 点），过点作废；
     后台手动生成的卡没有这个字段，行为完全不变。
4. **不替用户建账号**：用户自己在站点注册（注册是开放的），
   机器人只管发卡 —— 少一层耦合，也不会占别人的用户名。
4. **只在私聊发卡**：群里发会被别人看到，一律回「请私聊我领取」。

--------------------------------------------------------------------------
为什么用"领取记录"而不是"查卡密表"
--------------------------------------------------------------------------
不能靠「查这个 TG 用户今天有没有一张卡」来判断，因为卡密表里没有
TG 用户的概念。所以单独维护一张领取记录：claim_index.json
    { "<日期>|<tg_user_id>": {code, username, ts, tg_username} }

领取流程（全程在跨进程文件锁内）：
    1. 先查 claim_index：今天领过 → 直接把那张 code 还回去（幂等）
    2. 没领过 → 生成新卡 → 同时写 claim_index + cards.json
       ★ 两步必须在同一把锁里完成，否则并发双击会生成两张卡

--------------------------------------------------------------------------
与主站的兼容
--------------------------------------------------------------------------
* 卡密格式、字段完全由 card_store.create_batch() 生成，后台「卡密列表」
  里能正常看到、能停用、能删除。
* 兑换走主站原有的 /api/user/redeem（card_store.redeem），
  这里不需要任何改动。
* 并发安全依赖 card_store 的 fcntl 跨进程锁（mk444 已加）。

用法：
    python tgbot.py            # 前台跑，看日志
    ./restart.sh bot           # 后台跑

环境变量：
    TG_BOT_TOKEN             不设则用本文件里的默认 token
    N28_BOT_REQUIRE_JOIN       1=领取前必须已加入必需频道（默认 1，设 0 关闭）
    N28_BOT_DAILY_DAYS         每日卡密天数，默认 1
    N28_BOT_TZ_OFFSET          时区偏移小时，默认 8（北京时间）
"""
import json
import os
import re
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone

import requests

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE)

import card_store as CS          # noqa: E402

# ==========================================================================
# 配置
# ==========================================================================
TOKEN = (os.environ.get("TG_BOT_TOKEN")
         or "").strip()
API = "https://api.telegram.org/bot%s/" % TOKEN

DAILY_DAYS = int(os.environ.get("N28_BOT_DAILY_DAYS") or 1)      # 每天给几天
TZ_HOURS = float(os.environ.get("N28_BOT_TZ_OFFSET") or 8)       # 北京 = +8
# ==========================================================================
# 【mk446】领取前置条件：必须同时加入这两个频道
#
# 用户要求：
#   「每次领取卡密前都必须进入这两个频道，如果没有进入禁止发放，
#     会提示先让他进入再发放卡密」
#   https://t.me/siyaojiu     → 419飞投交流群（supergroup）
#   https://t.me/pc28_419ft   → 419飞投频道（channel）
#
# 实现方式：getChatMember 逐个查。能查到的前提是**机器人是这两个会话的管理员**
# （实测两个都已经是 administrator，否则会返回 400/403）。
#
# 判定为「已加入」的状态：creator / administrator / member
# 判定为「未加入」：left / kicked
# 查询失败（网络/权限）：**不放行**，但提示是"暂时无法校验"而不是"请先加入"，
#   避免因为 API 抖动把真实用户挡在门外还骂他。
# ==========================================================================
# [(chat_id, 名字, 邀请链接), ...]
REQUIRED_CHATS = [
    {"id": "-1003777465232", "title": "419飞投交流群",
     "url": "https://t.me/siyaojiu"},
    {"id": "-1004483852452", "title": "419飞投频道",
     "url": "https://t.me/pc28_419ft"},
]
REQUIRE_JOIN = (os.environ.get("N28_BOT_REQUIRE_JOIN") or "1") not in (
    "0", "false", "no")

# 【mk466 关键修复】`restricted` 必须算作「已加入」！
#
# 用户反馈：「明明进群了机器人还提示没进群」。
# 实测三个真实用户（日志里被拒的那几个）：
#     getChatMember → status = "restricted"
# 而原白名单只有 creator/administrator/member → 判为未加入 → 拒绝发卡。
#
# restricted 是什么：Telegram 的「受限成员」——
#   人**确实在群里**，但被群规则限制了部分权限，常见原因：
#     · 群开了慢速模式 / 新人限制
#     · 群设置了「进群需管理员批准」，已进但仍是受限态
#     · 用户自己限制了隐私（仍能在群里）
#   这类用户是正经群成员，不该挡在门外。
#
# 注意：真正的「没进群」只有 left / kicked 两种，
#       所以下面的判定改为**黑名单式**（left/kicked 才算没进），
#       比原来的白名单式更宽容，也更能适应 Telegram 以后新增的状态值。
_JOINED_STATUS = ("creator", "administrator", "member", "restricted")
_NOT_JOINED_STATUS = ("left", "kicked")

# 【mk458 性能优化】频道校验结果缓存
#   原来每次 /start、/get 都实打实发 2 个 getChatMember，
#   用户连点几下就是 6~8 个请求，全压在同一条链路上。
#   这里缓存 90 秒：既能挡住连点，又不至于「刚加频道却还提示未加入」。
#   关键点：**只缓存成功/明确未加入的结果**；校验出错（网络/权限）不缓存，
#           否则一次抖动会让用户在 90 秒内反复收到「暂时不可用」。
_JOIN_CACHE = {}
_JOIN_CACHE_TTL = 90.0
_JOIN_CACHE_LOCK = threading.Lock()


def _cache_put(uid, val, ttl=None):
    """写入缓存。ttl 不传则用默认 _JOIN_CACHE_TTL。"""
    try:
        _t = float(ttl if ttl is not None else _JOIN_CACHE_TTL)
    except Exception:
        _t = _JOIN_CACHE_TTL
    with _JOIN_CACHE_LOCK:
        # 简单容量控制，防止无限增长
        if len(_JOIN_CACHE) > 5000:
            _JOIN_CACHE.clear()
        _JOIN_CACHE[uid] = (time.time(), val, _t)


def _cache_get(uid):
    with _JOIN_CACHE_LOCK:
        it = _JOIN_CACHE.get(uid)
        if not it:
            return None
        # 兼容旧的二元组与新的三元组
        if len(it) >= 3:
            ts, val, _ttl = it[0], it[1], it[2]
        else:
            ts, val = it[0], it[1]
            _ttl = _JOIN_CACHE_TTL
        try:
            _ttl = float(_ttl)
        except Exception:
            _ttl = _JOIN_CACHE_TTL
        if time.time() - ts > _ttl:
            _JOIN_CACHE.pop(uid, None)
            return None
        return val


def _one_chat_member(ch, user_id):
    """查单个频道，返回 (ch, status_or_None, err) 。"""
    r = tg_call("getChatMember",
                {"chat_id": ch["id"], "user_id": user_id}, timeout=8, retries=0)
    if not r.get("ok"):
        return ch, None, "%s: %s" % (ch["title"],
                                     r.get("description") or "查询失败")
    st = str((r.get("result") or {}).get("status") or "")
    return ch, st, ""


def check_join(user_id, use_cache=True):
    """检查用户是否已加入全部必需频道。

    【mk458 性能优化】两个频道**并发查询**：
      原来串行发 2 个请求 = 2 × RTT（实测 RTT ~90ms，抖动时更久）；
      改成并发后 ≈ 1 × RTT，直接省掉一半等待。

    返回 (ok, missing, err)
        ok      : True 表示全部已加入
        missing : 未加入的会话列表 [(title, url), ...]
        err     : 校验过程出错时的说明（此时 ok=False 但不是用户的错）
    """
    if not REQUIRE_JOIN:
        return True, [], ""

    if use_cache:
        hit = _cache_get(user_id)
        if hit is not None:
            return hit

    # 并发查两个频道
    results = []
    if len(REQUIRED_CHATS) == 1:
        results.append(_one_chat_member(REQUIRED_CHATS[0], user_id))
    else:
        try:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=len(REQUIRED_CHATS)) as ex:
                results = list(ex.map(
                    lambda ch: _one_chat_member(ch, user_id), REQUIRED_CHATS))
        except Exception:
            # 线程池不可用时退回串行（功能优先于速度）
            results = [_one_chat_member(ch, user_id) for ch in REQUIRED_CHATS]

    missing = []
    errs = []
    for ch, st, err in results:
        if err:
            errs.append(err)
            continue
        # 【mk466】黑名单式判定：只有明确「不在群里」才算未加入。
        #   原写法 `if st not in _JOINED_STATUS` 是白名单式，
        #   一旦 Telegram 返回没预料到的状态（如 restricted）就误判，
        #   把正经群成员挡在门外 —— 这正是用户反馈的那个问题。
        _s = str(st or "").strip().lower()
        if (not _s) or _s in _NOT_JOINED_STATUS:
            missing.append((ch["title"], ch["url"]))
        elif _s not in _JOINED_STATUS:
            # 未知状态：宁可放行并记日志，也不要误挡用户
            try:
                log("未知成员状态 %r（%s 用户%s），按已加入处理"
                    % (_s, ch["title"], user_id), "warn")
            except Exception:
                pass

    if errs:
        # 出错的这一次不写缓存 —— 让用户重试时能拿到真实结果
        log("频道校验失败: %s" % "; ".join(errs), "warn")
        return (len(missing) == 0 and len(errs) == 0), missing, "; ".join(errs)

    # 【mk466】未加入的结果缓存要短得多。
    #   原因：用户经常「刚点进群链接加群 → 立刻回来发 /get」，
    #   如果 90 秒内都返回旧的「未加入」，他就会觉得机器人坏了。
    #   成功结果仍缓存 90 秒（省请求），失败只缓存 15 秒（够挡连点，
    #   又不至于让刚进群的人白等）。
    res = (len(missing) == 0, missing, "")
    if use_cache:
        if res[0]:
            _cache_put(user_id, res)
        else:
            _cache_put(user_id, res, ttl=15.0)
    return res


def tpl_need_join(missing):
    """未加入时的提示。"""
    lines = ["❗️ 领取前请先加入下面两个频道："]
    for title, url in missing:
        lines.append("· [%s](%s)" % (title, url))
    lines += ["", "加入后发 /buy 购买卡密。"]
    return "\n".join(lines)

SITE_NAME = "419FT 控制台"

# 【mk478】客服与隐私（/support /privacy 用）
SUPPORT_CONTACT = (os.environ.get("N28_BOT_SUPPORT") or "@mie114514").strip()
PRIVACY_TEXT = (os.environ.get("N28_BOT_PRIVACY") or "").strip()

# 【mk478】买满 N 次赠一张 24h（0 = 关闭）
GIFT_AFTER_BUYS = int(os.environ.get("N28_BOT_GIFT_AFTER") or 3)
GIFT_DAYS = 1
# 每人最多领几次赠卡。0 = 不限制（每满 N 次就能领一张）
GIFT_MAX_PER_USER = int(os.environ.get("N28_BOT_GIFT_MAX") or 0)

def gift_on():
    """【mk496】赠卡活动总开关。

    N28_BOT_GIFT_AFTER <= 0（或 N28_BOT_GIFT_ENABLED=0）视为活动已结束：
      · 主菜单 / 我的卡密空态 不再出现「赠卡活动」按钮
      · 老消息里的按钮点进来只会看到「活动已结束」
      · 领取接口一律拒绝
    恢复活动：环境变量改回正数并重启 n28-bot 即可，无需改代码。
    """
    try:
        if int(os.environ.get("N28_BOT_GIFT_ENABLED") or 1) <= 0:
            return False
    except Exception:
        pass
    return GIFT_AFTER_BUYS > 0


# 【mk478】绑定账号用的数据文件
# 【mk485】免费领卡时段配置（北京时间）
FREE_CFG_FILE = os.path.join(
    os.environ.get("N28_BOT_DATA_DIR") or
    os.path.dirname(os.path.abspath(__file__)), "bot_free.json")

ACCOUNT_FILE = os.path.join(
    os.environ.get("N28_BOT_DATA_DIR") or
    os.path.dirname(os.path.abspath(__file__)), "bot_accounts.json")

SITE_URL = (os.environ.get("N28_SITE_URL") or "").strip()

DATA_DIR = os.environ.get("N28_BOT_DATA_DIR") or _HERE
CLAIM_FILE = os.path.join(DATA_DIR, "bot_claims.json")


_log_lock = threading.Lock()


def log(msg, level="info"):
    line = "[%s][%s] %s" % (time.strftime("%Y-%m-%d %H:%M:%S"), level, msg)
    with _log_lock:
        try:
            print(line, flush=True)
        except Exception:
            pass


# ==========================================================================
# 北京时间「今天」
# ==========================================================================
def _tz():
    return timezone(timedelta(hours=TZ_HOURS))


def bj_now():
    return datetime.now(_tz())


def bj_today():
    """北京时间的今天，格式 YYYY-MM-DD。"""
    return bj_now().strftime("%Y-%m-%d")


def bj_midnight_ts():
    """北京时间今天 0 点的 unix 时间戳（给用户提示"几点重置"）。"""
    n = bj_now()
    return int(datetime(n.year, n.month, n.day, tzinfo=_tz()).timestamp())


# ==========================================================================
# 领取记录（读写都在 card_store 的跨进程锁里，避免并发双击发两张）
# ==========================================================================
def _load_claims():
    try:
        with open(CLAIM_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("claims"), dict):
            return d
    except FileNotFoundError:
        pass
    except Exception as e:
        log("领取记录读取失败（按空处理）：%r" % (e,), "warn")
    return {"claims": {}}


def _save_claims(d):
    tmp = CLAIM_FILE + ".tmp"
    try:
        os.makedirs(os.path.dirname(CLAIM_FILE) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CLAIM_FILE)
        try:
            os.chmod(CLAIM_FILE, 0o600)
        except Exception:
            pass
        return True
    except Exception as e:
        log("领取记录写入失败：%r" % (e,), "error")
        return False


def _claim_key(tg_id, day=None):
    return "%s|%s" % (day or bj_today(), tg_id)


# ==========================================================================
# 【mk485】免费领卡时段（北京时间）
# ==========================================================================
_free_lock = threading.Lock()


def _load_free_cfg():
    """读 bot_free.json。结构非法时返回空配置。"""
    try:
        with open(FREE_CFG_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            if not isinstance(d.get("windows"), list):
                d["windows"] = []
            return d
    except FileNotFoundError:
        pass
    except Exception as e:
        log("免费时段配置读取失败: %r" % (e,), "warn")
    return {"enabled": False, "windows": []}


def _save_free_cfg(d):
    tmp = FREE_CFG_FILE + ".tmp"
    try:
        os.makedirs(os.path.dirname(FREE_CFG_FILE) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, FREE_CFG_FILE)
        return True
    except Exception as e:
        log("免费时段配置写入失败: %r" % (e,), "error")
        return False


def _parse_bj(s):
    """把 "YYYY-MM-DD HH:MM" 解析成 naive 北京时间 datetime。"""
    s = str(s or "").strip()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt)
            if fmt == "%Y-%m-%d":
                d = d.replace(hour=0, minute=0, second=0)
            return d
        except Exception:
            continue
    return None


def _now_bj():
    """当前北京时间（naive，便于和配置字符串直接比较）。

    【关键】服务器时区是 UTC，必须 +8 才是北京时间，
    否则免费时段会整体偏 8 小时（这个坑之前在 free_day 里踩过）。
    """
    return datetime.utcnow() + timedelta(hours=8)


def active_window(now=None):
    """当前是否有生效中的免费时段。返回该时段 dict 或 None。

    【mk492】支持两类规则：
      1) 每周固定免费（weekendFree）：每周六/周日（北京时间）全天免费
      2) 具体时段（windows）：start/end 精确到分钟
    """
    cfg = _load_free_cfg()
    n = now or _now_bj()

    # ---- ① 每周固定免费（周六=5，周日=6）----
    try:
        if cfg.get("weekendFree"):
            if n.weekday() in (5, 6):
                _d = n.strftime("%Y-%m-%d")
                return {
                    "start": "%s 00:00" % _d,
                    "end": "%s 23:59" % _d,
                    "days": int(cfg.get("weekendDays") or 1),
                    "label": cfg.get("weekendLabel") or "周末免费",
                    "enabled": True,
                    "weekly": True,
                }
    except Exception:
        pass

    # ---- ② 具体时段 ----
    if not cfg.get("enabled"):
        return None
    for w in (cfg.get("windows") or []):
        if not isinstance(w, dict):
            continue
        if not w.get("enabled", True):
            continue
        st = _parse_bj(w.get("start"))
        en = _parse_bj(w.get("end"))
        if st is None or en is None:
            continue
        if len(str(w.get("end") or "").strip()) == 10:
            en = en.replace(hour=23, minute=59, second=59)
        if st <= n <= en:
            return w
    return None


def _window_key(window):
    """时段唯一标识（用于领取记录去重）。"""
    return "%s~%s" % (window.get("start"), window.get("end"))


def _free_claim_key(tg_id, window=None):
    """【mk486】改为按「天」限领：每人每天只能领 1 张。

    原来按「时段」做 key（FREE|起~止|uid），
    导致同一天配两个时段能领两张 —— 与「每天一张」的要求不符。
    现在用北京日期做 key：FREE|2026-11-14|uid
    """
    day = (_now_bj()).strftime("%Y-%m-%d")
    return "FREE|%s|%s" % (day, tg_id)


def free_claim(tg_user):
    """在免费时段内领一张卡（每时段每人限 1 张，幂等）。

    返回 {ok, code, reused, expire_text, window, msg}
    """
    w = active_window()
    if w is None:
        return {"ok": False, "no_window": True,
                "msg": "当前没有免费领取活动"}
    tg_id = tg_user.get("id")
    if not tg_id:
        return {"ok": False, "msg": "无法识别你的 TG 账户"}

    days = int(w.get("days") or 1)
    key = _free_claim_key(tg_id, w)

    with CS._LOCK:
        with CS._flock():
            claims = _load_claims()
            old = (claims.get("claims") or {}).get(key)
            if isinstance(old, dict) and old.get("code"):
                d = CS.load()
                card = CS._find(d, old["code"])
                if card and not CS._is_expired(card):
                    return {"ok": True, "code": old["code"], "reused": True,
                            "expire_text": CS.expire_of(card)
                            or "今日 24:00 前兑换有效",
                            "window": w,
                            "msg": "今天已经领过了，还是这张"}
                log("时段记录里的卡 %s 已失效，补发" % old["code"], "warn")

            # 【mk486】卡密带 expire_at = 北京当天 24 点 → 过点作废
            #   目的：防止用户囤卡（领了不兑换，攒着以后用）。
            #   注意这里用 CS._day_end_ts(今天, 8)，与站内「当天有效」口径一致。
            _today = _now_bj().strftime("%Y-%m-%d")
            try:
                _exp_at = CS._day_end_ts(_today, 8)
            except Exception:
                _exp_at = None
            r = CS.create_batch(
                kind="vip", days=days, count=1, prefix="",
                memo="每日免费 TG%s @%s %s"
                     % (tg_id, tg_user.get("username") or "-",
                        w.get("label") or _window_key(w)),
                batch="FREE-%s" % _today.replace("-", ""),
                expire_at=_exp_at)
            if not r.get("ok") or not r.get("codes"):
                return {"ok": False, "msg": r.get("msg") or "生成卡密失败"}
            code = r["codes"][0]

            claims.setdefault("claims", {})[key] = {
                "code": code,
                "tg_id": tg_id,
                "tg_username": str(tg_user.get("username") or ""),
                "ts": int(time.time()),
                "day": _today,
                "window": _window_key(w),
                "days": days,
                "expire_at": _exp_at,
            }
            if len(claims["claims"]) > 40000:
                items = sorted(claims["claims"].items(),
                               key=lambda kv: (kv[1] or {}).get("ts") or 0)
                claims["claims"] = dict(items[-40000:])
            _save_claims(claims)

    log("时段免费发卡 %s → TG %s @%s（%s）"
        % (code, tg_id, tg_user.get("username") or "-",
           w.get("label") or _window_key(w)), "success")
    return {"ok": True, "code": code, "reused": False,
            "expire_text": "今日 24:00 前兑换有效",
            "expire_at": _exp_at,
            "window": w, "days": days, "msg": "领取成功"}


# ==========================================================================
# 领取主体
# ==========================================================================
def claim(tg_user):
    """给一个 TG 用户发今天的日卡（当天 24 点过期）。

    返回 dict:
      {ok, code, reused, day, expire_text, msg}
      reused=True 表示「今天已经领过，把第一张还给他」

    ⚠ 这里不再给用户创建主站账号。
      用户自己在站点注册即可（主站注册是开放的），
      机器人只负责发卡 —— 少一层账号耦合，也不会占别人的用户名。
    """
    # 【mk485】改为「指定时段内免费」：
    #   · 有生效时段 → 走 free_claim()（每时段每人限 1 张）
    #   · 无生效时段 → 沿用熔断，引导付费
    _w = active_window()
    if _w is not None:
        return free_claim(tg_user)
    return {"ok": False,
            "msg": "当前没有免费领取活动，请发 /buy 购买（8.8 元 / 24 小时）"}

    tg_id = tg_user.get("id")
    if not tg_id:
        return {"ok": False, "msg": "无法识别你的 TG 账户"}

    day = bj_today()
    key = _claim_key(tg_id, day)

    # ★ 整个「查记录 → 发卡 → 写记录」放进同一把跨进程锁，
    #   否则用户连点两次会各发一张卡（两个线程都读到"没领过"）。
    with CS._LOCK:
        with CS._flock():
            claims = _load_claims()
            old = (claims.get("claims") or {}).get(key)

            # ---- 幂等：今天领过，原样还回去 ----
            if isinstance(old, dict) and old.get("code"):
                d = CS.load()
                card = CS._find(d, old["code"])
                # 卡还在、且没过期 → 原样返回
                if card and not CS._is_expired(card):
                    return {"ok": True, "code": old["code"],
                            "reused": True, "day": day,
                            "expire_text": CS.expire_of(card),
                            "msg": "今天已经领过了，这还是你那张"}
                # 卡被删了或过了期（理论上过了 24 点就换天了，这里是兜底），补一张
                log("记录里的卡 %s 已失效，补发新卡" % old["code"], "warn")

            # ---- 生成卡密：kind=vip, days=N, 当天 24 点过期 ----
            expire_at = CS._day_end_ts(day, int(TZ_HOURS) if TZ_HOURS == int(TZ_HOURS)
                                       else TZ_HOURS)
            r = CS.create_batch(
                kind="vip", days=DAILY_DAYS, count=1,
                memo="TG日卡 %s @%s %s" % (
                    tg_id, tg_user.get("username") or "-", day),
                prefix="",
                batch="DAILY-%s-%s" % (day, bj_now().strftime("%H")),
                expire_at=expire_at)
            if not r.get("ok") or not r.get("codes"):
                return {"ok": False, "msg": r.get("msg") or "生成卡密失败"}
            code = r["codes"][0]
            exp_text = CS.expire_of({"expire_at": expire_at})

            # ---- 写领取记录 ----
            claims.setdefault("claims", {})[key] = {
                "code": code,
                "tg_id": tg_id,
                "tg_username": str(tg_user.get("username") or ""),
                "ts": int(time.time()),
                "day": day,
                "expire_at": expire_at,
            }
            if len(claims["claims"]) > 40000:
                items = sorted(claims["claims"].items(),
                               key=lambda kv: (kv[1] or {}).get("ts") or 0)
                claims["claims"] = dict(items[-40000:])
            _save_claims(claims)

            log("发卡 %s → TG %s @%s（%s 过期）"
                % (code, tg_id, tg_user.get("username") or "-", exp_text))

            return {"ok": True, "code": code, "reused": False, "day": day,
                    "expire_text": exp_text, "msg": "领取成功"}


# ==========================================================================
# Telegram API
#
# 【mk458 性能优化】为什么必须复用 Session：
#   实测同一台服务器上调用 api.telegram.org：
#     · 每次新建连接（裸 requests.post）: ~320ms
#     · 复用 Session（keep-alive）     : ~100ms
#   差的那 220ms 全是 TCP + TLS 握手。机器人一次 /get 要发 3~4 个请求
#   （getChatMember ×2 + sendMessage + 可能的 Markdown 重发），
#   光是握手就白扔 600~900ms，用户感知就是「点了半天没反应」。
# ==========================================================================
_session = None
_session_lock = threading.Lock()


def _get_session():
    """全局复用一个连接池（线程安全地懒初始化）。"""
    global _session
    if _session is not None:
        return _session
    with _session_lock:
        if _session is None:
            s = requests.Session()
            # 连接池放大一点，避免长轮询 + 回调并发时互相挤占
            try:
                from requests.adapters import HTTPAdapter
                ad = HTTPAdapter(pool_connections=8, pool_maxsize=16,
                                 max_retries=0)
                s.mount("https://", ad)
                s.mount("http://", ad)
            except Exception:
                pass
            # 显式给 UA，某些链路会对空 UA 做额外处理
            s.headers.update({"User-Agent": "419ft-bot/1.0"})
            _session = s
    return _session


def tg_call(method, payload=None, timeout=15, retries=1):
    """调 Telegram API。

    【mk458 优化】
      1) 复用 Session（省掉每次 TCP+TLS 握手 ~220ms）
      2) 超时从 30s 降到 15s：网络抖动时快速失败重试，
         而不是让用户干等 30 秒（原来一次抖动就能卡半分钟）
      3) 对「网络类」失败做一次快速重连重试（连接池里的旧连接可能已死）

    注意：retries 只重试**网络异常**，不重试「Telegram 明确返回 ok=false」，
          因为那属于业务错误（参数/权限），重试没意义还浪费额度。
    """
    s = _get_session()
    last = None
    for _attempt in range(max(0, retries) + 1):
        try:
            r = s.post(API + method, json=payload or {}, timeout=timeout)
            d = r.json()
            if not d.get("ok"):
                log("TG %s 失败: %s" % (method, d.get("description")), "warn")
            return d
        except Exception as e:
            last = e
            # 连接池里的连接可能已被对端关闭 → 丢弃，下次重建
            try:
                s.close()
            except Exception:
                pass
            global _session
            with _session_lock:
                _session = None
            if _attempt < retries:
                time.sleep(0.2)
                continue
            break
    log("TG %s 异常: %r" % (method, last), "error")
    return {"ok": False}


def tg_call_get(method, params=None, timeout=70):
    """GET 形式调用（长轮询用）。同样复用 Session。"""
    s = _get_session()
    r = s.get(API + method, params=params or {}, timeout=timeout)
    return r.json()


def send(chat_id, text, reply_to=None, markdown=True, keyboard=None):
    """发消息。keyboard = [[{"text":.., "callback_data":..}, ...], ...]"""
    payload = {"chat_id": chat_id, "text": text,
               "disable_web_page_preview": True}
    if markdown:
        payload["parse_mode"] = "Markdown"
    if reply_to:
        payload["reply_parameters"] = {"message_id": reply_to,
                                       "allow_sending_without_reply": True}
    if keyboard:
        payload["reply_markup"] = {"inline_keyboard": keyboard}
    r = tg_call("sendMessage", payload)
    if not r.get("ok") and markdown:
        # Markdown 解析失败（用户名里有下划线等）→ 退回纯文本再发一次
        payload.pop("parse_mode", None)
        r = tg_call("sendMessage", payload)
    return r


def answer_cb(cb_id, text="", alert=False):
    """回应 callback_query（必须调，否则按钮一直转圈）"""
    try:
        return tg_call("answerCallbackQuery", {
            "callback_query_id": cb_id, "text": str(text or "")[:200],
            "show_alert": bool(alert)})
    except Exception:
        return {"ok": False}


def edit_message(chat_id, message_id, text, markdown=True, keyboard=None):
    """改已有消息的文字/按钮（下单后把「选择支付方式」改成订单详情）"""
    payload = {"chat_id": chat_id, "message_id": message_id, "text": text}
    if markdown:
        payload["parse_mode"] = "Markdown"
    payload["disable_web_page_preview"] = True
    if keyboard is not None:
        payload["reply_markup"] = {"inline_keyboard": keyboard}
    r = tg_call("editMessageText", payload)
    if not r.get("ok") and markdown:
        payload.pop("parse_mode", None)
        r = tg_call("editMessageText", payload)
    return r


# ==========================================================================
# 文案
# ==========================================================================
def tpl_help(missing=None):
    """帮助文案。
    【mk473】免费领卡已下线，帮助改讲付费。
      missing 参数保留以兼容旧调用，但不再展示「需先加入频道」——
      因为现在没有免费领取，加不加频道都不影响购买。
    """
    return "\n".join([
        "*8.8CNY24H · 卡密购买*",
        "",
        "金额：*8.8 CNY*",
        "时长：*24 小时*",
        "福利：*买三可找管理员另一张天卡*",
        "目前只有 24H 卡密，方便后续继续公益的时候不影响 VIP 用户。",
        "支付后立即自动发卡，全天可买。",
        "",
        "*怎么买*",
        "· 发 /buy 选支付方式",
        "· 或直接点下方按钮",
        "",
        "支持 KKPay / OKPay 两个钱包，扣自己的余额。",
        "卡密直接在主站「兑换卡密」里输入即可。",
    ])

def tpl_card(res):
    """只要两个关键信息：卡密 + 什么时候过期。"""
    code = res.get("code") or "-"
    exp = res.get("expire_text") or ""
    head = "今天已经领过，还是这张" if res.get("reused") else "领取成功"
    lines = [
        "*%s*" % head,
        "```",
        code,
        "```",
    ]
    if exp:
        lines.append("⏰ *%s* 前兑换，过期作废" % exp)
    if SITE_URL:
        lines.append("[👉 打开站点兑换](%s)" % SITE_URL)
    lines.append("_明天 0 点后可领新的_")
    return "\n".join(lines)


# ==========================================================================
# 【mk474】支付 UI 重做 + 卡密自动送达
# ==========================================================================
import pay_order as PO

PLAN_LABEL = "8.8CNY24H"   # mk481 mk482b mk485 mk492_weekend mk493 mk494


def _brand_of(source):
    s = str(source or "").lower()
    if s == "okpay":
        return "OKPAY"
    if s == "kkpay":
        return "KKPAY"
    return (s.upper() or "-")


# ==========================================================================
# 【mk478】Bot 命令菜单（让 TG 客户端底部出现「/」列表）
# ==========================================================================
BOT_COMMANDS = [
    {"command": "start", "description": "🏠 启动机器人"},
    {"command": "buy", "description": "🛒 购买卡密"},
    {"command": "my", "description": "🎫 我的卡密"},
    {"command": "bind", "description": "🔗 绑定飞投账号"},
    {"command": "vip", "description": "📅 查询会员到期"},
    {"command": "gift", "description": "🎁 领取赠送卡密"},
    {"command": "orders", "description": "📋 我的订单"},
    {"command": "help", "description": "❓ 帮助"},
    {"command": "support", "description": "💬 客服支持"},
    {"command": "privacy", "description": "🛡 隐私政策"},
]

_CMD_APPLIED = [False]


def set_my_commands(force=False):
    """把命令列表注册到 Telegram（幂等，启动时调一次）。"""
    if _CMD_APPLIED[0] and not force:
        return True
    try:
        r = tg_call("setMyCommands", {"commands": BOT_COMMANDS}, timeout=15)
        if r.get("ok"):
            _CMD_APPLIED[0] = True
            log("已注册 %d 个命令菜单" % len(BOT_COMMANDS))
            return True
        log("注册命令菜单失败: %s" % r.get("description"), "warn")
    except Exception as e:
        log("注册命令菜单异常: %r" % (e,), "warn")
    return False


# ==========================================================================
# 【mk478】绑定飞投账号（bot_accounts.json）
# ==========================================================================
_acc_lock = threading.Lock()


def _load_bindings():
    try:
        with open(ACCOUNT_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("bindings"), dict):
            return d
    except FileNotFoundError:
        pass
    except Exception as e:
        log("绑定记录读取失败: %r" % (e,), "warn")
    return {"bindings": {}}


def _save_bindings(d):
    tmp = ACCOUNT_FILE + ".tmp"
    try:
        os.makedirs(os.path.dirname(ACCOUNT_FILE) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ACCOUNT_FILE)
        try:
            os.chmod(ACCOUNT_FILE, 0o600)
        except Exception:
            pass
        return True
    except Exception as e:
        log("绑定记录写入失败: %r" % (e,), "error")
        return False


def get_binding(tg_id):
    """取某 TG 用户绑定的站内账号名。"""
    with _acc_lock:
        d = _load_bindings()
    v = (d.get("bindings") or {}).get(str(tg_id))
    return (v or {}).get("site_user") or ""


def bind_account(tg_id, site_user, tg_username=""):
    """绑定站内账号。会校验该账号是否真实存在。"""
    site_user = str(site_user or "").strip()
    if not site_user:
        return {"ok": False, "msg": "请提供站内账号名"}
    if not re.match(r"^[A-Za-z0-9_]{3,20}$", site_user):
        return {"ok": False, "msg": "账号名格式不对（3-20 位字母/数字/下划线）"}

    # 校验账号存在 + 读 VIP 信息
    info = _read_site_user(site_user)
    if not info.get("exists"):
        return {"ok": False,
                "msg": "站内找不到账号 `%s`，请先在官网注册" % site_user}

    with _acc_lock:
        d = _load_bindings()
        d.setdefault("bindings", {})[str(tg_id)] = {
            "site_user": site_user,
            "tg_username": str(tg_username or ""),
            "bound_at": int(time.time()),
        }
        if not _save_bindings(d):
            return {"ok": False, "msg": "保存失败，请稍后重试"}
    log("绑定账号 TG %s → %s" % (tg_id, site_user))
    return {"ok": True, "site_user": site_user, "vip": info.get("vip")}


def unbind_account(tg_id):
    with _acc_lock:
        d = _load_bindings()
        b = d.get("bindings") or {}
        if str(tg_id) not in b:
            return {"ok": False, "msg": "你还没绑定账号"}
        b.pop(str(tg_id), None)
        _save_bindings(d)
    return {"ok": True}


def _read_site_user(site_user):
    """读 users.json 里某个账号的 VIP 状态。

    直接读文件（而不是走 HTTP），因为 bot 和 api 在同一台机器，
    读文件更快也不会因为登录态问题失败。
    """
    out = {"exists": False, "vip": None}
    try:
        up = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "users.json")
        with open(up, encoding="utf-8") as f:
            users = json.load(f)
        u = users.get(site_user)
        if not isinstance(u, dict):
            return out
        out["exists"] = True
        exp = str(u.get("vip_expire") or "").strip()
        ok, left = False, 0
        if exp and exp not in ("—", "-", "None"):
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
                try:
                    d = datetime.strptime(exp, fmt)
                    if fmt == "%Y-%m-%d":
                        d = d.replace(hour=23, minute=59, second=59)
                    _left = (d - datetime.now()).total_seconds()
                    ok = _left > 0
                    left = int(_left // 86400) + (1 if _left % 86400 > 0 else 0) \
                        if _left > 0 else int(_left // 86400)
                    break
                except Exception:
                    continue
        out["vip"] = {
            "ok": ok, "expire": exp or "未开通",
            "days_left": left,
            "balance": u.get("balance", 0),
            "created_at": u.get("created_at"),
        }
    except Exception as e:
        log("读取 users.json 失败: %r" % (e,), "warn")
    return out


# ==========================================================================
# 【mk478】满 N 次付费赠一张 24h 卡
# ==========================================================================
def _paid_count(tg_id):
    """该 TG 用户已支付的订单数。"""
    try:
        items = PO.by_tg(tg_id, limit=200)
    except Exception:
        return 0
    return sum(1 for o in items if str(o.get("status") or "") == "paid")


def _gift_state(tg_id):
    """已领赠卡次数。"""
    with _acc_lock:
        d = _load_bindings()
    v = (d.get("bindings") or {}).get(str(tg_id)) or {}
    return int(v.get("gift_count") or 0)


def gift_status(tg_id):
    """【mk479】查赠卡资格与进度。

    改成「按轮次」计算：
      · GIFT_MAX_PER_USER = 0 时无限轮：买 3 次领 1 张，再买 3 次再领 1 张
      · 已领 N 张 → 需要已付 3*(N+1) 次才能领下一张
    """
    bought = _paid_count(tg_id)
    used = _gift_state(tg_id)
    need = GIFT_AFTER_BUYS

    # 无限轮：下一张需要 bought >= need*(used+1)；买得更多也能一次领多张
    can_claim = 0
    if need > 0:
        can_claim = max(0, bought // need - used)
        if GIFT_MAX_PER_USER > 0:
            can_claim = min(can_claim, max(0, GIFT_MAX_PER_USER - used))

    # 进度条：当前这一轮的进度
    if need > 0:
        cur_round_bought = bought - used * need
        remain = max(0, need - cur_round_bought)
        # 已达标本轮 → 进度显示满
        if can_claim > 0:
            cur_round_bought = need
            remain = 0
    else:
        cur_round_bought = 0
        remain = 0

    return {
        "bought": bought,
        "need": need,
        "used": used,                 # 已免费领取次数
        "max": GIFT_MAX_PER_USER,     # 0 = 不限
        "eligible": can_claim > 0,
        "can_claim": can_claim,       # 还能领几张
        "cur": max(0, min(cur_round_bought, need)),
        "remain": remain,
    }


def claim_gift(tg_id, tg_username=""):
    """领取赠卡（幂等 + 并发安全）。"""
    st = gift_status(tg_id)
    if not gift_on():
        return {"ok": False, "msg": "赠送活动未开启"}
    # 【mk479】无限轮支持：可能一次能领多张
    if st.get("can_claim", 0) <= 0:
        if GIFT_MAX_PER_USER > 0 and st["used"] >= GIFT_MAX_PER_USER:
            return {"ok": False,
                    "msg": "你已领过 %d 次赠卡（上限 %d 次）"
                           % (st["used"], GIFT_MAX_PER_USER)}
        return {"ok": False,
                "msg": "还差 %d 次付费购买（已购 %d 次，每满 %d 次送一张）"
                       % (st["remain"], st["bought"], GIFT_AFTER_BUYS)}

    # 生成卡：24 小时，兑换时起算（expire_at=None）
    try:
        r = CS.create_batch(
            kind="vip", days=GIFT_DAYS, count=1, prefix="",
            memo="满%d次赠卡 TG%s @%s" % (GIFT_AFTER_BUYS, tg_id,
                                       tg_username or "-"),
            batch="GIFT-%s-%s" % (bj_today(), tg_id))
    except Exception as e:
        log("赠卡生成异常: %r" % (e,), "error")
        return {"ok": False, "msg": "生成失败，请稍后重试"}
    if not r.get("ok") or not r.get("codes"):
        return {"ok": False, "msg": r.get("msg") or "生成失败"}
    code = r["codes"][0]

    # 记账（放在卡生成之后，避免领了没卡）
    with _acc_lock:
        d = _load_bindings()
        b = d.setdefault("bindings", {})
        v = b.get(str(tg_id)) or {"site_user": "", "tg_username": ""}
        v["gift_count"] = int(v.get("gift_count") or 0) + 1
        v["last_gift_at"] = int(time.time())
        v["last_gift_code"] = code
        # 【mk479】保留历史，/my 才能列出所有赠卡
        _hist = v.get("gift_history")
        if not isinstance(_hist, list):
            _hist = []
        _hist.append({"code": code, "at": int(time.time())})
        v["gift_history"] = _hist[-50:]
        b[str(tg_id)] = v
        _save_bindings(d)

    log("赠卡发放 TG %s → %s" % (tg_id, code), "success")
    return {"ok": True, "code": code, "days": GIFT_DAYS}


# ==========================================================================
# 【mk480】时间格式化
# ==========================================================================
def _fmt_ts(ts):
    """unix 时间戳 → 北京时间 MM-DD HH:MM。"""
    try:
        t = float(ts or 0)
        if t <= 0:
            return "—"
        dt = datetime.fromtimestamp(t) + timedelta(hours=TZ_HOURS)
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return "—"


# ==========================================================================
# 【mk479】我的卡密：汇总所有来源
# ==========================================================================
def collect_my_cards(tg_id, limit=20):
    """把这个 TG 用户名下所有卡密找出来，按时间倒序。

    三个来源：
      1) 付费订单（pay_orders.json）—— 每个 paid 订单带一个 code
      2) 赠卡（bot_accounts.json 的 last_gift_code / 历史）
      3) 旧免费日卡（bot_claims.json）

    返回 [{code, source, status, ts, days}]
    """
    tg_id = str(tg_id or "")
    out = []
    seen = set()

    def push(code, source, ts, days=1):
        code = str(code or "").strip().upper()
        if not code or code in seen:
            return
        seen.add(code)
        out.append({"code": code, "source": source,
                    "ts": float(ts or 0), "days": int(days or 1)})

    # 1) 付费订单
    try:
        for o in PO.by_tg(tg_id, limit=200):
            if str(o.get("status") or "") != "paid":
                continue
            push(o.get("code"), "paid",
                 o.get("paid_at") or o.get("created_at"),
                 o.get("days") or 1)
    except Exception as e:
        log("读取付费订单失败: %r" % (e,), "warn")

    # 2) 赠卡
    try:
        with _acc_lock:
            d = _load_bindings()
        v = (d.get("bindings") or {}).get(tg_id) or {}
        if v.get("last_gift_code"):
            push(v.get("last_gift_code"), "gift",
                 v.get("last_gift_at") or 0, GIFT_DAYS)
        for g in (v.get("gift_history") or []):
            push(g.get("code"), "gift", g.get("at") or 0, GIFT_DAYS)
    except Exception as e:
        log("读取赠卡记录失败: %r" % (e,), "warn")

    # 3) 旧免费日卡
    try:
        with CS._LOCK:
            claims = _load_claims()
        for k, val in (claims.get("claims") or {}).items():
            if not isinstance(val, dict):
                continue
            if str(val.get("tg_id") or "") != tg_id:
                continue
            push(val.get("code"), "free", val.get("ts") or 0,
                 DAILY_DAYS)
    except Exception as e:
        log("读取旧领卡记录失败: %r" % (e,), "warn")

    # 查每张卡的真实状态
    try:
        cards = CS.load()
    except Exception:
        cards = {"cards": []}
    for it in out:
        c = CS._find(cards, it["code"])
        if not c:
            it["status"] = "missing"      # cards.json 里没了
        elif c.get("used_by"):
            it["status"] = "used"
            it["used_by"] = c.get("used_by")
        elif c.get("disabled"):
            it["status"] = "disabled"
        elif CS._is_expired(c):
            it["status"] = "expired"
        else:
            it["status"] = "unused"

    out.sort(key=lambda x: x["ts"], reverse=True)
    return out[:max(1, int(limit))]


def _src_label(s):
    return {"paid": "购买", "gift": "赠卡", "free": "免费"}.get(s, s)


def _st_label(s):
    return {"unused": "未使用", "used": "已使用", "expired": "已过期",
            "disabled": "已停用", "missing": "已失效"}.get(s, s)


def tpl_my_cards(cards, site_user=""):
    """我的卡密页。

    【mk481】关键：bot 用的是 parse_mode=Markdown，不是 HTML。
      · `<code>x</code>` 在 Markdown 里不解析 → 用户看到的就是字面量
        （线上已确认这个 bug：显示成 "<code>94ZT-...</code>"）
      · Markdown 的正确写法是反引号 `x`
        Telegram 会把它渲染成灰底等宽块，**点一下直接进剪贴板**
    所以全部改成反引号。
    """
    if not cards:
        lines = [
            "🎫 *我的卡密*",
            "",
            "你还没有卡密。",
            "",
            "购买后会自动发到这里 👇",
        ]
        return "\n".join(lines)

    unused = [c for c in cards if c["status"] == "unused"]
    lines = ["🎫 *我的卡密*", ""]
    lines.append(f"共 {len(cards)} 张，可用 *{len(unused)}* 张")
    lines.append("")

    # 优先展示未使用的
    ordered = unused + [c for c in cards if c["status"] != "unused"]
    for i, c in enumerate(ordered[:10], 1):
        tag = "✅" if c["status"] == "unused" else "·"
        # 【mk481】卡密用反引号包裹 → 灰底 + 点一下即复制
        lines.append("%s `%s`（%s）"
                     % (tag, c["code"], _src_label(c["source"])))
        # 【mk480】加上获取时间
        lines.append("    %s · %d 小时 · 获取 %s"
                     % (_st_label(c["status"]), 24 * c["days"],
                        _fmt_ts(c.get("ts"))))
        lines.append("")

    if len(ordered) > 10:
        lines.append(f"_只显示前 10 张，共 {len(ordered)} 张_")
        lines.append("")

    lines.append("👆 *点卡密即可复制*")
    return "\n".join(lines)


# ==========================================================================
# 【mk478】文案模板
# ==========================================================================
def admin_free_cmd(text, frm=None):
    """【mk485】管理员设置免费时段。

    用法（全部北京时间）：
      /free                      查看当前配置
      /free on                   总开关打开
      /free off                  总开关关闭
      /free add 起始 结束 [天数] [备注]
      /free add 2026-11-15 00:00 2026-11-15 23:59 1 双十一
      /free del 编号             删除第 N 个时段（从 1 开始）
      /free clear                清空所有时段
    """
    parts = str(text or "").split()
    sub = (parts[1].lower() if len(parts) > 1 else "").strip()
    cfg = _load_free_cfg()

    if sub in ("", "list", "show"):
        cfg.setdefault("windows", [])
        lines = ["🎛 *免费领卡时段*（北京时间）",
                 "", "总开关：%s" % ("✅ 开" if cfg.get("enabled") else "❌ 关"),
                 ""]
        if not cfg["windows"]:
            lines.append("_还没有配置任何时段_")
        else:
            for i, w in enumerate(cfg["windows"], 1):
                _on = "✅" if w.get("enabled", True) else "⏸"
                lines.append("%d. %s %s ~ %s"
                             % (i, _on, w.get("start"), w.get("end")))
                lines.append("    %d 天 · %s"
                             % (int(w.get("days") or 1),
                                w.get("label") or "-"))
        _now = _now_bj()
        _w = active_window(_now)
        lines += ["", "现在（北京 %s）：%s"
                  % (_now.strftime("%m-%d %H:%M"),
                     ("🔥 " + (_w.get("label") or "活动进行中"))
                     if _w else "无活动")]
        lines += ["", "*用法*",
                  "`/free add 2026-11-15 00:00 2026-11-15 23:59 1 备注`",
                  "`/free on` / `/free off` / `/free del 1` / `/free clear`"]
        return "\n".join(lines)

    if sub in ("weekend", "wk"):
        # 【mk492】周末固定免费（周六/周日全天，北京时间）
        arg = (parts[2].lower() if len(parts) > 2 else "").strip()
        if arg in ("on", "1", "true", "yes"):
            cfg["weekendFree"] = True
            cfg.setdefault("weekendLabel", "周末免费")
            cfg.setdefault("weekendDays", 1)
            _save_free_cfg(cfg)
            return "✅ 周末免费已开启：每周六、周日全天可免费领卡"
        if arg in ("off", "0", "false", "no"):
            cfg["weekendFree"] = False
            _save_free_cfg(cfg)
            return "⏸ 周末免费已关闭"
        _cur = "开" if cfg.get("weekendFree") else "关"
        return ("周末免费：%s\n\n"
                "`/fr weekend on`  开启\n"
                "`/fr weekend off` 关闭\n\n"
                "_开启后每周六、周日（北京时间）全天都能免费领卡_" % _cur)


    if sub == "on":
        cfg["enabled"] = True
        _save_free_cfg(cfg)
        return "✅ 免费领取总开关已打开"
    if sub == "off":
        cfg["enabled"] = False
        _save_free_cfg(cfg)
        return "⏸ 免费领取总开关已关闭"
    if sub == "clear":
        cfg["windows"] = []
        _save_free_cfg(cfg)
        return "🧹 已清空所有免费时段"
    if sub == "del":
        try:
            n = int(parts[2]) - 1
        except Exception:
            return "❌ 用法：`/free del 1`"
        ws = cfg.get("windows") or []
        if n < 0 or n >= len(ws):
            return "❌ 编号不存在"
        ws.pop(n)
        cfg["windows"] = ws
        _save_free_cfg(cfg)
        return "🗑 已删除第 %d 个时段" % (n + 1)

    if sub == "add":
        # /free add <start...> <end...> [days] [label]
        rest = parts[2:]
        if len(rest) < 4:
            return ("❌ 用法：`/free add 2026-11-15 00:00 2026-11-15 23:59 1 备注`\n"
                    "（时间是北京时间，日期和时间之间用空格或用下划线连接）")
        # 支持两种写法：
        #   A: 2026-11-15 00:00 2026-11-15 23:59   （4 段）
        #   B: 2026-11-15_00:00 2026-11-15_23:59   （2 段，下划线连接）
        _s1 = _s2 = None
        _tail = []
        if "_" in rest[0] and len(rest) >= 2:
            _s1 = rest[0].replace("_", " ")
            _s2 = rest[1].replace("_", " ") if len(rest) > 1 else ""
            _tail = rest[2:]
        else:
            _s1 = "%s %s" % (rest[0], rest[1])
            _s2 = "%s %s" % (rest[2], rest[3])
            _tail = rest[4:]

        d1 = _parse_bj(_s1)
        d2 = _parse_bj(_s2)
        if d1 is None:
            return "❌ 起始时间格式不对：%s" % _s1
        if d2 is None:
            return "❌ 结束时间格式不对：%s" % _s2
        if d2 <= d1:
            return "❌ 结束时间必须晚于起始时间"

        days = 1
        label = ""
        if _tail:
            try:
                days = int(_tail[0])
                _tail = _tail[1:]
            except Exception:
                pass
        if _tail:
            label = " ".join(_tail)

        ws = cfg.get("windows") or []
        ws.append({
            "start": d1.strftime("%Y-%m-%d %H:%M"),
            "end": d2.strftime("%Y-%m-%d %H:%M"),
            "days": max(1, min(days, 30)),
            "label": label or "免费领卡",
            "enabled": True,
        })
        cfg["windows"] = ws
        cfg["enabled"] = True
        _save_free_cfg(cfg)
        return ("✅ 已添加免费时段\n\n"
                "起始：%s\n结束：%s\n时长：%d 天卡\n备注：%s\n\n"
                "_（北京时间，总开关已自动打开）_"
                % (ws[-1]["start"], ws[-1]["end"], ws[-1]["days"],
                   ws[-1]["label"]))

    return ("❓ 未知子命令\n\n"
            "`/free` 查看\n`/free on|off` 开关\n"
            "`/free add 起 止 [天] [备注]`\n`/free del N`\n`/free clear`")


def tpl_free_card(r):
    """【mk485】时段免费领卡的成功文案（卡密可点复制）。"""
    w = r.get("window") or {}
    code = r.get("code") or ""
    lines = [
        "🎉 *免费卡密已发放*" if not r.get("reused") else "🎫 *本时段已领过*",
        "",
        "`%s`" % code,
        "",
    ]
    if w.get("label"):
        lines.append("活动：%s" % w["label"])
    if w.get("end"):
        lines.append("时段：至 %s（北京时间）" % w["end"])
    # 【mk486】明确「当天有效，过点作废」，避免用户以为能囤
    lines += [
        "⏰ *今日 24:00 前兑换，过期作废*",
        "",
        "_每人每天限领 1 张 · 点上面卡密即可复制_",
        "_官网 → 个人中心 → 兑换卡密_",
    ]
    return "\n".join(lines)


def tpl_menu(frm=None):
    """主菜单文案。

    【mk482】极简：按钮上已经把功能写清楚了，
      正文再重复一遍只会显得啰嗦，全删掉。
    """
    return "\n".join([
        "🏠 *419FT 卡密助手*",
        "",
        "自动发卡 · 秒级到账",
    ])


def tpl_help_page():
    """【mk482】真正的帮助页。

    原来 info:help 是把主菜单再发一遍 → 内容相同，
    Telegram 返回 message is not modified，用户看到的就是「点了没反应」。
    现在单独写一页，内容永远不同。
    """
    return "\n".join([
        "❓ *帮助*",
        "",
        "*怎么买卡密*",
        "点「购买卡密」→ 选支付方式 → 付款后自动发卡",
        "",
        "*卡密怎么用*",
        "官网 → 个人中心 → 兑换卡密",
        "",
        "*付了钱没收到*",
        "点「我的订单」→ 查单，或联系客服",
        "",
        "*怎么绑定账号*",
        "直接发你的站内账号名，例如：",
        "`myname123`",
        "",
        ("*赠卡怎么拿*" if gift_on() else "*赠卡活动*"),
        (("每买满 %d 次自动获得 1 张 24h 卡" % GIFT_AFTER_BUYS)
         if gift_on() else "当前活动已结束，感谢各位支持"),
    ])


def tpl_support():
    lines = [
        "💬 *客服支持*",
        "",
        "遇到问题请通过以下方式联系我们：",
        "",
    ]
    if SUPPORT_CONTACT:
        lines.append("· 客服：%s" % SUPPORT_CONTACT)
    lines += [
        "· 官方频道：https://t.me/pc28_419ft",
        "· 交流群：https://t.me/siyaojiu",
        "",
        "*常见问题*",
        "· 付了钱没收到卡 → 发 /orders 点「查询发卡」",
        "· 卡密怎么用 → 官网「个人中心 → 兑换卡密」",
        "· 会员到期时间 → 发 /vip 查询",
    ]
    return "\n".join(lines)


def tpl_privacy():
    return "\n".join([
        "🛡 *隐私政策*",
        "",
        "我们收集什么：",
        "· TG 用户 ID 与用户名（用于发卡与订单归属）",
        "· 订单信息（订单号、金额、支付渠道、卡密）",
        "· 你主动绑定的站内账号名",
        "",
        "我们不收集：",
        "· 你的 TG 密码或验证码",
        "· 支付平台的账户密码",
        "",
        "数据用途：",
        "· 仅用于订单履约与客服支持",
        "· 不向任何第三方出售或共享",
        "",
        "数据保留：",
        "· 订单记录保留 30 天，超期自动清理",
        "· 绑定关系保留至你主动解绑",
        "",
        "你的权利：",
        "· 发 /unbind 可随时解除账号绑定",
        "· 可联系客服要求删除你的数据",
    ])


def tpl_bind(status=None):
    """绑定页文案。status 传 _read_site_user 的结果。"""
    if not status or not status.get("exists"):
        # 【mk482】不再要求打 /bind，直接把账号名发过来就行
        return "\n".join([
            "🔗 *绑定飞投账号*",
            "",
            "把你的站内账号名发给我即可",
            "",
            "_例：账号是 myname123，直接发 myname123_",
        ])
    v = status.get("vip") or {}
    if v.get("ok"):
        st_txt = "✅ 有效（剩 %d 天）" % v.get("days_left", 0)
    else:
        st_txt = "❌ 已过期，请续费"
    return "\n".join([
        "🔗 *已绑定*",
        "",
        "站内账号：`%s`" % status.get("site_user_hint", "—"),
        "会员状态：*%s*" % st_txt,
        "到期时间：%s" % v.get("expire", "—"),
        "账户余额：%s" % v.get("balance", 0),
    ])


def tpl_gift(st):
    """【mk479】赠卡页：显示已领次数 + 无限轮进度。"""
    if not gift_on():
        return "🎁 *赠送活动*\n\n当前没有进行中的赠送活动。"

    cur = st.get("cur", 0)
    need = st["need"]
    bar = "█" * cur + "░" * max(0, need - cur)

    lines = [
        "🎁 *满 %d 次赠 24 小时卡*" % need,
        "",
        f"已付费购买：*{st['bought']}* 次",
        f"已免费领取：*{st['used']}* 次",
        "",
        "本轮进度：`%s` %d/%d" % (bar, cur, need),
        "",
    ]
    if st.get("can_claim", 0) > 0:
        n = st["can_claim"]
        lines.append(f"✅ *已达标，可领 {n} 张！*")
        lines.append("")
        lines.append("点下面按钮领取 👇")
    else:
        lines.append(f"再买 *{st['remain']}* 次就能再免费领一张")
        lines.append("")
        lines.append("_活动长期有效，每满 %d 次送一张，上不封顶_" % need)
    return "\n".join(lines)


def kb_menu():
    """主菜单。

    【mk486】有免费时段时，顶部多一个「免费领卡」按钮
      —— 用户不用记 /get，点一下就领。
    """
    rows = []
    _w = active_window()
    if _w is not None:
        _lbl = _w.get("label") or "免费领卡"
        rows.append([{"text": "🎁 %s" % _lbl, "callback_data": "free:claim"}])
    rows += [
        [{"text": "🛒 购买卡密", "callback_data": "buy:menu"}],
        [{"text": "🎫 我的卡密", "callback_data": "my:cards"},
         {"text": "📋 我的订单", "callback_data": "order:mine"}],
        ([{"text": "🎁 赠卡活动", "callback_data": "gift:show"},
          {"text": "🔗 绑定账号", "callback_data": "acct:bind"}]
         if gift_on() else  # 【mk496】活动结束则只留「绑定账号」
         [{"text": "🔗 绑定账号", "callback_data": "acct:bind"}]),
        [{"text": "💬 客服", "callback_data": "info:support"},
         {"text": "❓ 帮助", "callback_data": "info:help"}],
    ]
    return rows


def kb_bind(status=None):
    if not status or not status.get("exists"):
        return [[{"text": "❓ 怎么绑定", "callback_data": "acct:howto"}],
                [{"text": "⬅️ 返回", "callback_data": "home"}]]
    return [
        [{"text": "🔄 刷新状态", "callback_data": "acct:vip"}],
        [{"text": "解绑账号", "callback_data": "acct:unbind"}],
        [{"text": "⬅️ 返回", "callback_data": "home"}],
    ]


def kb_gift(st):
    rows = []
    if st.get("eligible"):
        rows.append([{"text": "🎁 立即领取 24h 卡密",
                      "callback_data": "gift:claim"}])
    rows.append([{"text": "🛒 去购买", "callback_data": "buy:menu"}])
    rows.append([{"text": "⬅️ 返回", "callback_data": "home"}])
    return rows


def kb_my_cards(cards):
    """【mk481】卡密页按钮。

    【mk481】为什么要改：
      用户明确说「点卡密本身就能复制」（图2 那个灰底块），
      不需要一排「📋 复制 XXX」按钮 —— 那样按钮太长还会被截断。
      现在列表里每张卡的卡密都是灰底可点，按钮只留操作项。
    """
    rows = []
    unused = [c for c in cards if c["status"] == "unused"]
    # 未使用的卡给一个「单独发一张」入口（方便只想要最新那张时直接拿）
    if unused:
        rows.append([{"text": "📋 单独展示最新一张",
                      "callback_data": "card:copy:%s" % unused[0]["code"]}])
    rows.append([{"text": "🛒 购买卡密", "callback_data": "buy:menu"}])
    rows.append([{"text": "⬅️ 返回", "callback_data": "home"}])
    return rows


def tpl_card_one(code):
    """【mk480】单张卡的复制页：只放卡密，方便点选。"""
    return "\n".join([
        "📋 *卡密（点一下即可复制）*",
        "",
        "`%s`" % code,
        "",
        "_官方兑换：首页 → 个人中心 → 兑换卡密_",
    ])


def kb_plans(plan_list, promo_left=0):
    """【mk492】三档套餐按钮：每个套餐一行，选了再挑渠道。"""
    rows = []
    for p in (plan_list or []):
        _amt = p.get("amount")
        _lab = p.get("label") or p.get("id")
        _d = int(p.get("days") or 1)
        _tag = ""
        if p.get("promo_left"):
            _tag = " 🔥"
        rows.append([{
            "text": "%s %s元/%d天%s" % (_lab, _amt, _d, _tag),
            "callback_data": "plan:%s" % p.get("id"),
        }])
    rows.append([{"text": "🎫 我的卡密", "callback_data": "my:cards"},
                 {"text": "📋 我的订单", "callback_data": "order:mine"}])
    rows.append([{"text": "⬅️ 返回", "callback_data": "home"}])
    return rows


def tpl_plans(plan_list, promo_left=0):
    """【mk492】套餐说明文案。"""
    lines = ["🎫 *卡密套餐*", ""]
    for p in (plan_list or []):
        _amt = p.get("amount")
        _lab = p.get("label") or p.get("id")
        _d = int(p.get("days") or 1)
        _desc = p.get("desc") or ""
        if p.get("promo_left"):
            lines.append("*%s —— %s 元 / %d 天* 🔥" % (_lab, _amt, _d))
            lines.append("    前 10 名特价，还剩 *%d* 个名额"
                         % int(p.get("promo_left") or 0))
        else:
            lines.append("*%s —— %s 元 / %d 天*" % (_lab, _amt, _d))
            if _desc:
                lines.append("    %s" % _desc)
    lines += ["", "👇 点套餐下单，付款后自动发卡",
              "", "_卡密在官网「个人中心 → 兑换卡密」使用_"]
    return "\n".join(lines)


def kb_buy():
    """购买入口：三层布局
       第一行「购买卡密」整行
       第二行「查询订单」「我的订单」并排
    """
    return [
        [{"text": "🛒 购买卡密 %s" % PLAN_LABEL,
          "callback_data": "buy:menu"}],
        [{"text": "🎫 我的卡密", "callback_data": "my:cards"},
         {"text": "📋 我的订单", "callback_data": "order:mine"}],
    ]


def _plan_of_order(order):
    """【mk494】按订单的 plan 字段取套餐信息（标签/天数）。"""
    pid = str((order or {}).get("plan") or "daily").strip().lower()
    try:
        import plans as _PL
        p = _PL.get(pid, 0)
        return {
            "id": p.get("id") or pid,
            "label": p.get("label") or pid,
            "days": int(p.get("days") or (order or {}).get("days") or 1),
        }
    except Exception:
        _d = int((order or {}).get("days") or 1)
        return {"id": pid, "label": pid, "days": _d}


def _duration_text(days):
    """【mk494】时长文案：1 天显示「24 小时」，多天显示「N 天」。"""
    try:
        d = int(days or 1)
    except Exception:
        d = 1
    if d <= 1:
        return "24 小时"
    return "%d 天" % d


def kb_order(order):
    """订单详情页的按钮：支付链接做成 URL 按钮 + 查单 + 回购买页"""
    ou = str(order.get("userOrder") or "")
    pay_url = str(order.get("pay_url") or "")
    rows = []
    if pay_url:
        _pi = _plan_of_order(order)
        rows.append([{"text": "💳 立即支付 · %s" % _pi["label"],
                      "url": pay_url}])
    rows.append([{"text": "✅ 我已完成支付，查询发卡",
                  "callback_data": "order:q:%s" % ou}])
    rows.append([{"text": "⬅️ 返回购买", "callback_data": "buy:menu"}])
    return rows


def tpl_order(order, pay_url=""):
    """订单详情文案（链接不再贴在正文里，改由按钮承载）"""
    ou = str(order.get("userOrder") or "")
    st = str(order.get("status") or "pending")
    st_cn = {"pending": "等待付款", "paid": "已支付",
             "expired": "已过期", "failed": "失败"}.get(st, st)
    # 【mk494】商品名与时长按订单的真实套餐显示
    _pi = _plan_of_order(order)
    lines = [
        "*订单详情*",
        "",
        "订单号：`%s`" % ou,
        "商品：*%s*" % _pi["label"],
        "金额：*%s %s*" % (order.get("amount"),
                          str(order.get("coin") or "").upper()),
        "时长：*%s*" % _duration_text(_pi["days"]),
        "支付：%s" % _brand_of(order.get("source")),
        "状态：*%s*" % st_cn,
    ]
    if st == "pending":
        lines += ["", "👇 点下面按钮在钱包内支付", "",
                  "_只需支付一次，到账后自动发卡_"]
    return "\n".join(lines)


def tpl_card_deliver(order, title="🎉 *支付成功，卡密已发放*"):
    """发卡成功后的交付文案"""
    code = str(order.get("code") or "")
    ou = str(order.get("userOrder") or "")
    # 【mk479】用 <code> 让卡密可一键复制
    lines = [
        title,
        "",
        "👉 *点下面卡密即可复制*",
        "",
        "`%s`" % code,
        "",
        "商品：%s（%s）" % (_plan_of_order(order)["label"],
                           _duration_text(_plan_of_order(order)["days"])),
        "订单：`%s`" % ou,
        "",
        "*兑换方式*：官网 → 个人中心 → 兑换卡密",
    ]
    if SITE_URL:
        lines.append("[👉 打开站点兑换](%s)" % SITE_URL)
    return "\n".join(lines)


def _send_card_to_user(o, chat_id=None):
    """把某个订单的卡密发给下单的 TG 用户（幂等：发过就跳过）

    返回 True 表示「用户已经拿到了」（本次新发或之前发过都算）
    """
    ou = str(o.get("userOrder") or "")
    code = str(o.get("code") or "")
    if not code:
        return False
    if int(o.get("notified_at") or 0):
        return True
    tid = str(o.get("tg_id") or "").strip()
    target = chat_id or tid
    if not str(target).isdigit() and not str(target).startswith("-"):
        # tg_id 不是纯数字（例如测试数据）→ 没法私聊推送
        try:
            PO.mark_notified(ou)
        except Exception:
            pass
        return False
    r = send(target, tpl_card_deliver(o))
    if not r.get("ok"):
        log("卡密推送失败 %s → %s: %s"
            % (ou, target, r.get("description")), "warn")
        return False
    try:
        PO.mark_notified(ou)
    except Exception:
        pass
    log("已推送卡密 %s → TG %s" % (ou, target), "success")
    return True


def notify_paid_orders():
    """巡检：api 回调发的卡，由这里补通知到用户（bot 与 api 的桥）"""
    n = 0
    try:
        items = PO.pending_notify(max_age_sec=172800)
    except Exception as e:
        log("读取待通知订单失败: %r" % (e,), "warn")
        return 0
    for o in items:
        try:
            if _send_card_to_user(o):
                n += 1
        except Exception as e:
            log("补通知异常 %s: %r" % (o.get("userOrder"), e), "warn")
    return n


def _flow_of(order):
    """按订单渠道拿到对应的业务模块"""
    src = str(order.get("source") or "").lower()
    if src == "okpay":
        import pay_flow_okpay as PF
    else:
        import pay_flow as PF
    return PF


def _do_query_order(chat_id, mid, order, reply_to=None):
    """主动查一笔订单的支付状态；已付就发卡，并给用户回执"""
    ou = str(order.get("userOrder") or "")
    try:
        PF = _flow_of(order)
        r = PF.check_and_issue(user_order=ou)
    except Exception as e:
        log("查询订单异常 %s: %r" % (ou, e), "error")
        send(chat_id, "❌ 查询失败，请稍后再试", reply_to=reply_to or mid)
        return None

    st = str(r.get("status") or "")
    if st == "paid" and r.get("code"):
        o = r.get("order") or order
        _send_card_to_user(o, chat_id=chat_id)
        return r
    if st == "pending":
        send(chat_id,
             "⏳ 还没收到你的付款\n\n订单：`%s`\n金额：%s %s\n\n"
             "付完再点一次「我已完成支付，查询发卡」。\n"
             "_通常到账后 10 秒内自动发卡，最多等 1 分钟。_"
             % (ou, order.get("amount"),
                str(order.get("coin") or "").upper()),
             reply_to=reply_to or mid)
        return r

    send(chat_id, "❌ 查询未成功：%s" % (r.get("err") or st),
         reply_to=reply_to or mid)
    return r

# ==========================================================================
# 消息处理
# ==========================================================================
def _do_pay_order(chat_id, mid, frm, choice, plan=None):
    """【mk474】下单并把支付链接做成按钮（不再贴长链接）

    【mk492】plan 指定套餐（daily/weekly/monthly）
    """
    try:
        if choice == "kkpay":
            import pay_flow as PF
        else:
            import pay_flow_okpay as PF
        r = PF.create_order(tg_id=frm.get("id"),
                            username=frm.get("username") or "",
                            plan=plan)
    except Exception as e:
        send(chat_id, "❌ 支付模块异常，请稍后再试", reply_to=mid)
        log("付费下单异常(%s): %r" % (choice, e), "error")
        return None
    if not r.get("ok"):
        send(chat_id, "❌ 下单失败：%s" % (r.get("error") or "未知错误"),
             reply_to=mid)
        return None

    _oid = r.get("userOrder") or r.get("unique_id") or ""
    o = PO.get(user_order=_oid) or {}
    pay_url = str(r.get("pay_url") or o.get("pay_url") or "")
    # 老订单没有 pay_url 字段时补写一份，供「我的订单」复用
    if pay_url and not o.get("pay_url"):
        try:
            PO.set_pay_url(_oid, pay_url)
            o = PO.get(user_order=_oid) or o
        except Exception:
            pass

    send(chat_id, tpl_order(o or {"userOrder": _oid,
                                  "amount": r.get("amount"),
                                  "coin": r.get("coin"),
                                  "days": r.get("days"),
                                  "status": "pending",
                                  "source": choice}),
         reply_to=mid, keyboard=kb_order(dict(
             o or {}, userOrder=_oid, pay_url=pay_url)))
    log("付费下单(%s) TG %s @%s → %s（%s %s）" % (
        choice, frm.get("id"), frm.get("username") or "-",
        _oid, r.get("amount"), r.get("coin")), "info")
    return r


def _cb_buy_menu(chat_id, mid):
    """【mk493】第1步：选购买天数。

    用户要的流程：点「购买卡密」→ 先问买多少天 → 再进付款页。
    这里只列三档套餐（日/周/月），点一档才进下一步。
    """
    try:
        import plans as _PL
        _left = _PL.promo_left()
        _ps = _PL.all_plans(promo_left=_left)
    except Exception:
        _left, _ps = 0, []

    rows = []
    for p in _ps:
        _lab = p.get("label") or p.get("id")
        _d = int(p.get("days") or 1)
        _amt = p.get("amount")
        _tag = " 🔥" if p.get("promo_left") else ""
        rows.append([{
            "text": "%s · %d天 · %s元%s" % (_lab, _d, _amt, _tag),
            "callback_data": "plan:%s" % p.get("id"),
        }])
    rows.append([{"text": "⬅️ 返回", "callback_data": "home"}])

    lines = ["🍎 *购买卡密*", "", "请选择要买的天数 👇", ""]
    for p in _ps:
        _lab = p.get("label") or p.get("id")
        _d = int(p.get("days") or 1)
        _amt = p.get("amount")
        if p.get("promo_left"):
            lines.append("· *%s*：%d 天 / %s 元 🔥 前10名特价"
                         % (_lab, _d, _amt))
        else:
            lines.append("· *%s*：%d 天 / %s 元" % (_lab, _d, _amt))
    lines += ["", "_选好后进入支付页面_"]

    txt = "\n".join(lines)
    try:
        edit_message(chat_id, mid, txt, keyboard=rows)
    except Exception:
        send(chat_id, txt, keyboard=rows)


def _cb_home(chat_id, mid):
    """【mk478】首页统一用主菜单。"""
    txt = tpl_menu()
    try:
        edit_message(chat_id, mid, txt, keyboard=kb_menu())
    except Exception:
        send(chat_id, txt, keyboard=kb_menu())


def _cb_my_orders(chat_id, mid, frm, page=0):
    """我的订单列表"""
    tg_id = str(frm.get("id") or "")
    all_orders = PO.by_tg(tg_id, limit=30)
    if not all_orders:
        txt = ("📋 *我的订单*\n\n"
               "你还没有订单。\n\n"
               "点下方「购买卡密」开始 👇")
        try:
            edit_message(chat_id, mid, txt, keyboard=kb_buy())
        except Exception:
            send(chat_id, txt, keyboard=kb_buy())
        return

    lines = ["📋 *我的订单*（最近 %d 笔）" % len(all_orders), ""]
    st_cn = {"pending": "⏳ 待付款", "paid": "✅ 已支付",
             "expired": "⚰️ 已过期", "failed": "❌ 失败"}
    kb = []
    for i, o in enumerate(all_orders[:8], 1):
        st = str(o.get("status") or "")
        ou = str(o.get("userOrder") or "")
        lines.append("%d. `%s`" % (i, ou[-10:] if len(ou) > 10 else ou))
        lines.append("    %s · %s %s · %s"
                     % (st_cn.get(st, st),
                        o.get("amount"), str(o.get("coin") or "").upper(),
                        _brand_of(o.get("source"))))
        if st == "paid" and o.get("code"):
            lines.append("    卡密：`%s`" % o.get("code"))
        # 待付款的给一个「去支付/查单」入口
        if st == "pending":
            kb.append([{"text": "💳 支付 %s"
                        % (ou[-8:] if len(ou) > 8 else ou),
                        "callback_data": "order:pick:%s" % ou}])
    if len(all_orders) > 8:
        lines.append("")
        lines.append("_只显示最近 8 笔_")
    kb.append([{"text": "⬅️ 返回", "callback_data": "home"}])
    txt = "\n".join(lines)
    try:
        edit_message(chat_id, mid, txt, keyboard=kb)
    except Exception:
        send(chat_id, txt, keyboard=kb)


def _cb_pick_order(chat_id, mid, frm, ou):
    """点进某笔订单：显示详情 + 支付按钮"""
    o = PO.get(user_order=ou)
    if not o:
        send(chat_id, "❌ 订单不存在或已清理", reply_to=mid)
        return
    if str(o.get("tg_id") or "") != str(frm.get("id") or ""):
        send(chat_id, "❌ 这不是你的订单", reply_to=mid)
        return
    st = str(o.get("status") or "")
    if st == "paid" and o.get("code"):
        # 已发卡：直接把卡密给他
        send(chat_id, tpl_card_deliver(o, title="✅ *这笔订单已支付*"),
             reply_to=mid, keyboard=[[{"text": "⬅️ 返回", "callback_data": "home"}]])
        try:
            PO.mark_notified(ou)
        except Exception:
            pass
        return
    kb = kb_order(o)
    try:
        edit_message(chat_id, mid, tpl_order(o), keyboard=kb)
    except Exception:
        send(chat_id, tpl_order(o), keyboard=kb)


def _cb_order_check(chat_id, mid, frm):
    """查询订单：优先查最近一笔待付款的，没有就查最近一笔"""
    orders = PO.by_tg(str(frm.get("id") or ""), limit=10)
    if not orders:
        txt = ("🔍 *查询订单*\n\n"
               "你还没有下过单。\n\n"
               "点下方「购买卡密」开始 👇")
        try:
            edit_message(chat_id, mid, txt, keyboard=kb_buy())
        except Exception:
            send(chat_id, txt, keyboard=kb_buy())
        return
    target = None
    for o in orders:
        if str(o.get("status") or "") == "pending":
            target = o
            break
    if target is None:
        target = orders[0]
    _do_query_order(chat_id, mid, target, reply_to=mid)


def handle_callback_query(cq):
    """处理按钮点击（inline keyboard）【mk474 重写】"""
    cb_id = cq.get("id")
    chat_id = None
    mid = None
    try:
        data = str(cq.get("data") or "")
        msg = cq.get("message") or {}
        chat = msg.get("chat") or {}
        frm = cq.get("from") or {}
        chat_id = chat.get("id")
        mid = msg.get("message_id")

        if not data:
            answer_cb(cb_id, "")
            return

        # ---------- 返回首页 ----------
        if data == "home":
            answer_cb(cb_id, "")
            _cb_home(chat_id, mid)
            return

        # ---------- 【mk492】选套餐 → 选渠道 ----------
        if data.startswith("plan:"):
            _pid = data.split(":", 1)[1].strip()
            answer_cb(cb_id, "")
            try:
                import plans as _PL
                _pi = _PL.get(_pid, _PL.promo_left())
            except Exception:
                _pi = {"id": _pid, "label": _pid, "amount": "-", "days": 1}
            _kb = [[{"text": "💳 OKPAY", "callback_data": "buyc:%s:okpay" % _pid}],
                   [{"text": "💳 KKPAY", "callback_data": "buyc:%s:kkpay" % _pid}],
                   [{"text": "⬅️ 返回套餐", "callback_data": "buy:menu"}]]
            _txt = ("🛒 *%s*\n\n金额：*%s CNY*\n时长：*%d 天*\n\n"
                    "请选择支付方式 👇"
                    % (_pi.get("label"), _pi.get("amount"),
                       int(_pi.get("days") or 1)))
            try:
                edit_message(chat_id, mid, _txt, keyboard=_kb)
            except Exception:
                send(chat_id, _txt, keyboard=_kb)
            return

        # ---------- 【mk492】选渠道下单（带套餐） ----------
        if data.startswith("buyc:"):
            _parts = data.split(":")
            _pid = _parts[1] if len(_parts) > 1 else "daily"
            _ch = _parts[2] if len(_parts) > 2 else "kkpay"
            if _ch not in ("kkpay", "okpay"):
                answer_cb(cb_id, "未知支付方式", True)
                return
            answer_cb(cb_id, "正在创建订单…")
            _do_pay_order(chat_id, mid, frm, _ch, plan=_pid)
            return

        # ---------- 【mk486】免费领卡按钮 ----------
        if data == "free:claim":
            _w = active_window()
            if _w is None:
                answer_cb(cb_id, "当前没有免费活动", alert=True)
                return
            answer_cb(cb_id, "正在发放…")
            _r = free_claim(frm)
            if not _r.get("ok"):
                answer_cb(cb_id, _r.get("msg") or "领取失败", alert=True)
                return
            _kb = [[{"text": "🎫 我的卡密", "callback_data": "my:cards"}],
                   [{"text": "⬅️ 返回", "callback_data": "home"}]]
            try:
                edit_message(chat_id, mid, tpl_free_card(_r), keyboard=_kb)
            except Exception:
                send(chat_id, tpl_free_card(_r), keyboard=_kb)
            return

        # ---------- 【mk480】复制单张卡密 ----------
        if data.startswith("card:copy:"):
            _cc = data.split(":", 2)[2].strip()
            # TG 不允许机器人直接写剪贴板，但可以单独发一条「只含卡密」
            # 的消息：<code> 在手机上点一下就会进剪贴板。
            answer_cb(cb_id, "已发送，点卡密即可复制")
            _kb1 = [[{"text": "⬅️ 返回卡密列表",
                      "callback_data": "my:cards"}]]
            try:
                send(chat_id, tpl_card_one(_cc), keyboard=_kb1)
            except Exception as _e:
                log("发送单卡失败: %r" % (_e,), "warn")
            return

        # ---------- 【mk479】我的卡密 ----------
        if data == "my:cards":
            answer_cb(cb_id, "")
            _cards = collect_my_cards(frm.get("id"), limit=30)
            if _cards:
                _kb = kb_my_cards(_cards)
            else:
                _kb = [[{"text": "🛒 立即购买 8.8CNY24H",
                         "callback_data": "buy:menu"}]]
            try:
                edit_message(chat_id, mid, tpl_my_cards(_cards), keyboard=_kb)
            except Exception:
                send(chat_id, tpl_my_cards(_cards), keyboard=_kb)
            return

        if data == "info:help":
            answer_cb(cb_id, "")
            _kb = [[{"text": "⬅️ 返回", "callback_data": "home"}]]
            # 【mk482】用独立帮助页，不能复用主菜单（会被 TG 判为未修改）
            try:
                edit_message(chat_id, mid, tpl_help_page(), keyboard=_kb)
            except Exception:
                send(chat_id, tpl_help_page(), keyboard=_kb)
            return

        # ---------- 【mk478】客服 / 隐私 ----------
        if data == "info:support":
            answer_cb(cb_id, "")
            kb = [[{"text": "⬅️ 返回", "callback_data": "home"}]]
            try:
                edit_message(chat_id, mid, tpl_support(), keyboard=kb)
            except Exception:
                send(chat_id, tpl_support(), keyboard=kb)
            return

        if data == "info:privacy":
            answer_cb(cb_id, "")
            kb = [[{"text": "⬅️ 返回", "callback_data": "home"}]]
            try:
                edit_message(chat_id, mid, tpl_privacy(), keyboard=kb)
            except Exception:
                send(chat_id, tpl_privacy(), keyboard=kb)
            return

        # ---------- 【mk478】绑定账号 ----------
        if data in ("acct:bind", "acct:vip"):
            answer_cb(cb_id, "查询中…")
            cur = get_binding(frm.get("id"))
            st = _read_site_user(cur) if cur else None
            if st and st.get("exists"):
                st["site_user_hint"] = cur
            txt = tpl_bind(st)
            kb = kb_bind(st)
            try:
                edit_message(chat_id, mid, txt, keyboard=kb)
            except Exception:
                send(chat_id, txt, keyboard=kb)
            return

        if data == "acct:howto":
            answer_cb(cb_id, "")
            txt = ("🔗 *怎么绑定账号*\n\n"
                   "直接把你的站内账号名发给我就行\n\n"
                   "_例：账号是 myname123，就发 myname123_")
            kb = [[{"text": "⬅️ 返回", "callback_data": "acct:bind"}]]
            try:
                edit_message(chat_id, mid, txt, keyboard=kb)
            except Exception:
                send(chat_id, txt, keyboard=kb)
            return

        if data == "acct:unbind":
            r = unbind_account(frm.get("id"))
            answer_cb(cb_id, "已解绑" if r.get("ok") else r.get("msg", ""))
            txt = ("✅ 已解除绑定" if r.get("ok")
                   else "❌ %s" % r.get("msg"))
            try:
                edit_message(chat_id, mid, txt, keyboard=kb_menu())
            except Exception:
                send(chat_id, txt, keyboard=kb_menu())
            return

        # ---------- 【mk478】赠卡 ----------
        if data == "gift:show":
            answer_cb(cb_id, "")
            st = gift_status(frm.get("id"))
            try:
                edit_message(chat_id, mid, tpl_gift(st), keyboard=kb_gift(st))
            except Exception:
                send(chat_id, tpl_gift(st), keyboard=kb_gift(st))
            return

        if data == "gift:claim":
            r = claim_gift(frm.get("id"), frm.get("username") or "")
            if not r.get("ok"):
                answer_cb(cb_id, r.get("msg") or "领取失败", alert=True)
                return
            answer_cb(cb_id, "领取成功！")
            txt = ("🎉 *赠卡已发放*\n\n"
                   "👉 *点下面卡密即可复制*\n\n"
                   "`%s`\n\n"
                   "时长：%d 小时（兑换时起算）\n\n"
                   "*兑换方式*：官网 → 个人中心 → 兑换卡密"
                   % (r["code"], 24 * int(r.get("days") or 1)))
            if SITE_URL:
                txt += "\n\n[👉 打开站点兑换](%s)" % SITE_URL
            kb = [[{"text": "⬅️ 返回", "callback_data": "home"}]]
            try:
                edit_message(chat_id, mid, txt, keyboard=kb)
            except Exception:
                send(chat_id, txt, keyboard=kb)
            return

        # ---------- 购买 ----------
        if data == "buy:menu":
            answer_cb(cb_id, "")
            _cb_buy_menu(chat_id, mid)
            return

        if data.startswith("buy:"):
            choice = data.split(":", 1)[1].strip().lower()
            if choice not in ("kkpay", "okpay"):
                answer_cb(cb_id, "未知支付方式", True)
                return
            answer_cb(cb_id, "正在创建订单…")
            r = _do_pay_order(chat_id, mid, frm, choice)
            if not r:
                return
            # 把「选择支付方式」那条消息改成订单详情，链接放按钮里
            try:
                _oid = r.get("userOrder") or r.get("unique_id") or ""
                o = PO.get(user_order=_oid) or {}
                pay_url = str(o.get("pay_url") or r.get("pay_url") or "")
                edit_message(chat_id, mid,
                             tpl_order(o, pay_url) if o else "已创建订单",
                             keyboard=kb_order(dict(
                                 o or {}, userOrder=_oid, pay_url=pay_url)))
            except Exception:
                pass
            return

        # ---------- 查单 / 我的订单 ----------
        if data == "order:check":
            answer_cb(cb_id, "正在查询…")
            _cb_order_check(chat_id, mid, frm)
            return

        if data == "order:mine":
            answer_cb(cb_id, "")
            _cb_my_orders(chat_id, mid, frm)
            return

        if data.startswith("order:q:"):
            ou = data.split(":", 2)[2].strip()
            answer_cb(cb_id, "正在查询支付结果…")
            o = PO.get(user_order=ou)
            if not o:
                send(chat_id, "❌ 订单不存在", reply_to=mid)
                return
            _do_query_order(chat_id, mid, o, reply_to=mid)
            return

        if data.startswith("order:pick:"):
            ou = data.split(":", 2)[2].strip()
            answer_cb(cb_id, "")
            _cb_pick_order(chat_id, mid, frm, ou)
            return

        answer_cb(cb_id, "")
    except Exception as e:
        log("callback 处理异常: %r" % (e,), "error")
        try:
            traceback.print_exc()
        except Exception:
            pass
        try:
            answer_cb(cb_id, "出错了，请重试", True)
        except Exception:
            pass


def handle_message(msg):
    chat = msg.get("chat") or {}
    frm = msg.get("from") or {}
    text = (msg.get("text") or "").strip()
    chat_type = chat.get("type")
    mid = msg.get("message_id")
    chat_id = chat.get("id")

    if frm.get("is_bot"):
        return

    # 群里：只回答"去私聊"，不当场发卡（避免卡密被全群看到）
    if chat_type in ("group", "supergroup"):
        if text.startswith("/get") or text.startswith("/start"):
            send(chat_id, "卡密里含账号密码，请*私聊*我购买 👉 @siyaojiu_bot",
                 reply_to=mid)
        return

    if chat_type != "private":
        return

    low = text.lower()

    # ---------- 【mk478】客服 ----------
    if low in ("/support", "support", "客服", "/客服"):
        send(chat_id, tpl_support(), reply_to=mid,
             keyboard=[[{"text": "⬅️ 返回", "callback_data": "home"}]])
        return

    # ---------- 【mk478】隐私 ----------
    if low in ("/privacy", "privacy", "隐私", "/隐私"):
        send(chat_id, tpl_privacy(), reply_to=mid,
             keyboard=[[{"text": "⬅️ 返回", "callback_data": "home"}]])
        return

    # ---------- 【mk478】绑定 / 解绑 ----------
    if low.startswith("/bind") or low.startswith("/绑定"):
        parts = text.split(None, 1)
        arg = parts[1].strip() if len(parts) > 1 else ""
        if not arg:
            # 已绑定就显示状态，否则显示说明
            cur = get_binding(frm.get("id"))
            st = _read_site_user(cur) if cur else None
            if st and st.get("exists"):
                st["site_user_hint"] = cur
            send(chat_id, tpl_bind(st), reply_to=mid, keyboard=kb_bind(st))
            return
        r = bind_account(frm.get("id"), arg, frm.get("username") or "")
        if not r.get("ok"):
            send(chat_id, "❌ %s" % r.get("msg"), reply_to=mid)
            return
        st = {"exists": True, "site_user_hint": r["site_user"],
              "vip": r.get("vip")}
        send(chat_id, tpl_bind(st), reply_to=mid, keyboard=kb_bind(st))
        return

    if low in ("/unbind", "/解绑"):
        r = unbind_account(frm.get("id"))
        send(chat_id, ("✅ 已解除绑定" if r.get("ok")
                       else "❌ %s" % r.get("msg")),
             reply_to=mid, keyboard=kb_menu())
        return

    # ---------- 【mk478】查会员到期 ----------
    if low in ("/vip", "/会员", "/到期"):
        cur = get_binding(frm.get("id"))
        if not cur:
            send(chat_id,
                 "🔗 你还没绑定账号\n\n先发 `/bind 你的站内账号名` 绑定，"
                 "就能查会员到期时间了。",
                 reply_to=mid, keyboard=kb_menu())
            return
        st = _read_site_user(cur)
        st["site_user_hint"] = cur
        send(chat_id, tpl_bind(st), reply_to=mid, keyboard=kb_bind(st))
        return

    # ---------- 【mk478】赠卡 ----------
    if low in ("/gift", "/赠卡", "/活动"):
        st = gift_status(frm.get("id"))
        send(chat_id, tpl_gift(st), reply_to=mid, keyboard=kb_gift(st))
        return

    # ---------- 【mk478】我的订单（文本入口）----------
    if low in ("/orders", "/订单"):
        send(chat_id, "📋 *我的订单*\n\n点下面按钮查看全部历史订单 👇",
             reply_to=mid,
             keyboard=[[{"text": "📋 查看我的订单",
                         "callback_data": "order:mine"}],
                       [{"text": "⬅️ 返回", "callback_data": "home"}]])
        return

    if low in ("/start", "/help", "start", "帮助"):
        # 【mk447】先查一下他到底还缺哪个频道，只把缺的列出来。
        #   已经全部加入的老用户 → 不显示任何"需先加入"，避免误导。
        #
        # 【mk458 性能优化】这里**只在缓存命中时才查频道**：
        #   /start 的目的只是看帮助，让用户为了看一段文字先等 1~2 个
        #   网络往返很不划算。缓存没命中就直接回一版通用帮助，
        #   真正的校验留到 /get 时再做（那时才必须准确）。
        # 【mk478】改成完整主菜单（含全部命令入口）
        send(chat_id, tpl_menu(frm), reply_to=mid, keyboard=kb_menu())
        return

    # 【mk473】免费领卡已下线：/get 等命令改为引导付费
    #   用户要求「删了免费获取卡密的，只能付费获取」
    #   频道校验、claim()、缓存清理全部不再执行
    if low in ("/get", "/card", "/ling", "领取", "/领取", "/free",
               "免费领卡", "/免费"):
        # 【mk485】有生效时段 → 直接发卡；否则引导付费
        _w = active_window()
        if _w is not None:
            _r = free_claim(frm)
            if _r.get("ok"):
                kb = [[{"text": "🎫 我的卡密", "callback_data": "my:cards"}],
                      [{"text": "🛒 购买卡密", "callback_data": "buy:menu"}]]
                send(chat_id, tpl_free_card(_r), reply_to=mid, keyboard=kb)
                return
            send(chat_id, "❌ %s" % (_r.get("msg") or "领取失败"),
                 reply_to=mid)
            return

        kb = kb_buy()
        txt = ("🎫 *获取卡密*\n\n"
               "当前没有免费领取活动。\n\n"
               "商品：8.8CNY24H\n"
               "金额：8.8 CNY\n"
               "时长：24 小时（从兑换时起算）\n\n"
               "支付后*立即自动发卡* 👇")
        send(chat_id, txt, reply_to=mid, keyboard=kb)
        return

    # 【mk470/471/472】付费 24 小时卡密：按钮式选择支付渠道
    #   免费日卡（/get）完全不动，两者并存
    if low.startswith("/buy") or low.startswith("/pay") or \
            low in ("购买", "/购买", "/vip"):
        parts = text.split()
        choice = parts[1].lower() if len(parts) > 1 else ""
        if choice in ("kkpay", "okpay"):
            _do_pay_order(chat_id, mid, frm, choice)
            return
        # 【mk492】三档套餐按钮
        try:
            import plans as _PL
            _left = _PL.promo_left()
            _ps = _PL.all_plans(promo_left=_left)
        except Exception:
            _left, _ps = 0, []
        kb = kb_plans(_ps, _left)
        txt = tpl_plans(_ps, _left)
        send(chat_id, txt, reply_to=mid, keyboard=kb)
        return

    if low in ("/my", "/me", "我的", "/卡密", "/cards"):
        # 【mk479】原来只查旧免费领卡记录（bot_claims），
        #   付费买/赠卡拿到的都查不到。改成汇总三个来源。
        _cards = collect_my_cards(frm.get("id"), limit=30)
        if _cards:
            _kb = kb_my_cards(_cards)
        else:
            _kb = [[{"text": "🛒 立即购买 8.8CNY24H",
                     "callback_data": "buy:menu"}]]
        send(chat_id, tpl_my_cards(_cards), reply_to=mid, keyboard=_kb)
        return

    # ---------- 【mk485】管理员：免费时段设置 ----------
    #   仅 @testuser01（及环境变量 N28_BOT_ADMIN 指定的用户名）可用
    #   命令前缀用 /fr，避免和用户领取命令 /free 冲突
    if low == "/fr" or low.startswith("/fr "):
        _uname = (frm.get("username") or "").lstrip("@").lower()
        _admins = [(os.environ.get("N28_BOT_ADMIN") or "testuser01").lower()]
        if _uname not in _admins:
            send(chat_id, "⛔️ 该命令仅管理员可用", reply_to=mid)
            return
        _r = admin_free_cmd(text, frm)
        send(chat_id, _r, reply_to=mid, keyboard=kb_menu())
        return

    # ---------- 【mk482】直接发账号名 = 绑定 ----------
    #   用户明确要求「不用输命令，发账号名就能绑」。
    #   判据：3-20 位纯字母数字下划线、且不是命令、且长度>=3，
    #   就去尝试绑定。失败（账号不存在）会给出明确提示，
    #   所以不会把普通聊天误判成绑定请求。
    _raw = text.strip()
    if (not _raw.startswith("/")) and re.match(r"^[A-Za-z0-9_]{3,20}$", _raw):
        _cur = get_binding(frm.get("id"))
        if _cur and _cur.lower() == _raw.lower():
            # 已经绑过同一个账号 → 显示状态
            _st = _read_site_user(_cur)
            _st["site_user_hint"] = _cur
            send(chat_id, tpl_bind(_st), reply_to=mid, keyboard=kb_bind(_st))
            return
        _info = _read_site_user(_raw)
        if _info.get("exists"):
            _r = bind_account(frm.get("id"), _raw, frm.get("username") or "")
            if _r.get("ok"):
                _st = {"exists": True, "site_user_hint": _r["site_user"],
                       "vip": _r.get("vip")}
                send(chat_id, tpl_bind(_st), reply_to=mid,
                     keyboard=kb_bind(_st))
                return
        # 不像账号 / 不存在 → 落到主菜单（不打扰普通聊天）

    # 其它任何话 → 给主菜单
    send(chat_id, tpl_menu(frm), reply_to=mid, keyboard=kb_menu())


# ==========================================================================
# 【mk474】后台巡检：保证「付了钱一定拿到卡」
#
# 为什么需要：
#   1) 平台回调可能丢（api 重启 / 网络抖动）→ 订单永远 pending
#   2) 回调发卡是在 n28-api 里做的，bot 不知道 → 用户收不到卡密
#   所以 bot 自己起一个线程，每 20 秒：
#     · 扫 pending 订单，主动查单，已付就补发卡
#     · 扫「已发卡但没通知」的订单，把卡密推给用户
# ==========================================================================
POLL_INTERVAL = float(os.environ.get("N28_BOT_POLL_SEC") or 20)


def _scan_pending():
    """主动查所有待支付订单（回调丢了也不怕）"""
    n = 0
    try:
        items = PO.pending_list(max_age_sec=1800)
    except Exception as e:
        log("读取待支付订单失败: %r" % (e,), "warn")
        return 0
    for o in items:
        ou = str(o.get("userOrder") or "")
        if not ou:
            continue
        try:
            PF = _flow_of(o)
            r = PF.check_and_issue(user_order=ou)
            if str(r.get("status") or "") == "paid" and r.get("code"):
                n += 1
                o2 = r.get("order") or o
                _send_card_to_user(o2)
                log("巡检补发卡 %s" % ou, "success")
        except Exception as e:
            log("巡检查单异常 %s: %r" % (ou, e), "warn")
    return n


def watchdog_loop():
    """常驻线程：定时查单 + 补发通知"""
    log("巡检线程启动，间隔 %.0f 秒" % POLL_INTERVAL)
    time.sleep(5)                 # 启动时先让轮询跑起来
    while True:
        try:
            a = _scan_pending()
            b = notify_paid_orders()
            if a or b:
                log("巡检一轮：补发卡 %d 笔，补通知 %d 笔" % (a, b), "success")
        except Exception as e:
            log("巡检异常: %r" % (e,), "error")
            try:
                traceback.print_exc()
            except Exception:
                pass
        time.sleep(POLL_INTERVAL)


def poll_loop():
    offset = None
    log("机器人启动，时区 UTC%+g，每日 %d 天卡" % (TZ_HOURS, DAILY_DAYS))
    # 【mk478】注册命令菜单，否则 TG 底部「/」列表是空的
    try:
        set_my_commands()
    except Exception as _ce:
        log("注册命令菜单异常: %r" % (_ce,), "warn")
    # 【mk458】预热：先建好连接并完成 TLS 握手，
    #   这样用户发来的第一条消息不用再等这 ~300ms。
    try:
        t0 = time.time()
        me = tg_call("getMe", timeout=10, retries=2)
        if me.get("ok"):
            log("已连接 @%s（预热 %.0f ms）"
                % (me["result"].get("username"), (time.time() - t0) * 1000))
        else:
            log("getMe 失败，检查 token / 网络", "error")
    except Exception as e:
        log("预热失败（不影响运行）: %r" % (e,), "warn")

    while True:
        try:
            # 【mk458 优化】
            #   1) 复用 Session 做长轮询：原来每轮都新建连接，
            #      一条空闲连接的重建 + TLS 握手 ~300ms 白等。
            #   2) timeout 50 → 25：长轮询本身是「有消息立刻返回」，
            #      50 秒只影响纯空闲时的空转周期；缩短后
            #      万一连接被中间设备悄悄掐断，恢复也更快。
            #      客户端读超时给 35 秒（比服务端 25 多留缓冲）。
            params = {"timeout": 25, "limit": 20,
                      "allowed_updates": ["message", "callback_query"]}
            if offset is not None:
                params["offset"] = offset
            r = _get_session().get(API + "getUpdates", params=params, timeout=35)
            d = r.json()
            if not d.get("ok"):
                log("getUpdates 失败: %s" % d.get("description"), "warn")
                time.sleep(3)
                continue
            for up in d.get("result") or []:
                offset = up["update_id"] + 1
                # 【mk472】按钮点击（inline keyboard）
                cq = up.get("callback_query")
                if cq:
                    try:
                        handle_callback_query(cq)
                    except Exception as e:
                        log("处理按钮异常: %r" % (e,), "error")
                        try:
                            traceback.print_exc()
                        except Exception:
                            pass
                    continue
                m = up.get("message")
                if not m:
                    continue
                try:
                    handle_message(m)
                except Exception as e:
                    log("处理消息异常: %r" % (e,), "error")
                    traceback.print_exc()
        except requests.exceptions.ReadTimeout:
            continue                      # 长轮询正常超时
        except requests.exceptions.ConnectionError as e:
            log("网络异常，5 秒后重试: %r" % (e,), "warn")
            time.sleep(5)
        except KeyboardInterrupt:
            log("收到中断，退出")
            return
        except Exception as e:
            log("轮询异常: %r" % (e,), "error")
            traceback.print_exc()
            time.sleep(3)


def main():
    log("=" * 50)
    log("419FT 每日卡密机器人")
    log("数据目录 : %s" % DATA_DIR)
    log("卡密记录 : %s" % CLAIM_FILE)
    log("北京时间 : UTC%+g" % TZ_HOURS)
    log("每日天数 : %d" % DAILY_DAYS)
    log("巡检间隔 : %.0f 秒" % POLL_INTERVAL)
    log("=" * 50)
    try:
        t = threading.Thread(target=watchdog_loop, name="watchdog")
        t.setDaemon(True)
        t.start()
    except Exception as e:
        log("巡检线程启动失败（不影响发卡回调）: %r" % (e,), "warn")
    poll_loop()


if __name__ == "__main__":
    main()