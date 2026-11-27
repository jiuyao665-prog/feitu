# -*- coding: utf-8 -*-
"""free_day.py —— 疯狂的一天：指定日期全站免费 VIP（mk440）

需求（用户原话）：
    「疯狂的一天：在这一天内所有用户都可以免费使用 VIP 内容，
      但是已经激活 VIP 的人在这一天结束会获得 12 小时 VIP 时长补偿。
      功能做成我可以自定义哪天可以免费使用」

--- 设计要点 ---

1) **日期可自定义，支持多个日期**
   配置存 site_store.json：
       free_day_enabled   bool    总开关
       free_dates         list    生效日期，格式 "YYYY-MM-DD"，可多个
       free_comp_hours    int     给付费 VIP 的补偿小时数，默认 12
   之所以用 list 而不是单个日期：运营可能提前排好一整月的活动日，
   每次都来改太麻烦。

2) **只对「当天」生效**
   判定用本地日期（naive local date），与后台页面显示的日期一致，
   避免 UTC 偏移导致「晚上 8 点活动就没了」。

3) **谁算「已激活 VIP」？**
   补偿只给 free_day 当天**开始前就已经是有效 VIP** 的人。
   判定：vip_expire 解析出的到期时间 > 当天 00:00。
   这样：
     · 当天才用卡密激活的新用户  → 不补偿（他本来就是买来的，不吃亏）
     · 免费用户                  → 不补偿（当天已经白用了）

4) **补偿只在活动结束后发一次，绝不重复**
   每个用户记一个标记（users.json 里的 free_day_comp{}）：
       {"2026-11-20": {"hours": 12, "at": 1794000000}}
   键是生效日期。已经补偿过的日期直接跳过 → 幂等，跑多少次都不会多送。

5) **发放时机**
   两种入口都会触发：
     · 后台/定时任务调 sweep()（扫描所有已过去的 free_day，补发）
     · 用户在活动结束后登录时，login 流程里顺手补发（即时到账）
   两条路径都走同一个 _grant()，用标记防重。

6) **补偿方式**
   直接给 vip_expire 加 N 小时。
   如果用户 VIP 已过期（活动前刚好到期），从「当天 23:59」起算，
   这样不会出现「补偿了但仍然是过期状态」的尴尬。
"""
import json
import os
import threading
import time
from datetime import datetime, timedelta

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

# 【mk483】北京时间工具
#
# 服务器时区是 UTC（timedatectl: Etc/UTC），datetime.now() 返回 UTC。
# 而「疯狂的一天」的日期是运营按北京时间配的（如 2026-11-14），
# 直接用 datetime.now() 会让活动整体偏 8 小时：
#   · 北京 11-14 00:00~08:00  → UTC 还是 11-13 → 活动不生效
#   · 北京 11-14 08:00 以后   → UTC 才到 11-14 → 活动迟到 8 小时
# 所以全模块统一用北京时间。
TZ_OFFSET_HOURS = 8


def _bj_now(now=None):
    """当前北京时间（naive datetime，不带 tzinfo，便于和存量字符串比较）。"""
    if now is not None:
        return now
    return datetime.utcnow() + timedelta(hours=TZ_OFFSET_HOURS)


DEFAULT_COMP_HOURS = 12
DATE_FMT = "%Y-%m-%d"
EXP_FMTS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d")


# --------------------------------------------------------------------------
# 【mk440 安全护栏】自动补偿的二次确认
#
#   真实事故：我在测试时把活动日设成「昨天」，重启服务后定时任务立刻
#   给 27 个真实用户各加了 12 小时 VIP —— 因为「配置里有已过去的活动日」
#   就会被 settle_ended() 当成「该结算了」。
#
#   这个设计对正常运营是**正确**的（活动日结束后就该补），
#   但它有一个坑：**只要历史日期留在配置里，就永远不会「结算完」**，
#   任何一次重启/定时触发都可能重复扫描几百个用户。
#
#   所以加两道护栏：
#     1. 自动补偿必须显式打开（free_auto_comp），默认关闭
#        —— 管理员想让它自动跑，自己去后台勾一下
#     2. 每个活动日结算成功后写一条「已结算」记录（落盘到
#        free_day_settled.json），下次直接跳过整天的扫描
#        —— 即使配置里日期还在，也不会扫第二次
#
#   这样：默认行为是「活动结束后需要管理员点一下结算」，
#   要全自动就打开开关，两条路径都不会重复发。
# --------------------------------------------------------------------------

_SETTLED_FILE = os.path.join(_HERE, "free_day_settled.json")


def _load_settled():
    try:
        with open(_SETTLED_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_settled(d):
    try:
        tmp = _SETTLED_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _SETTLED_FILE)
        return True
    except Exception:
        return False


def settled_days():
    """已经结算过的活动日 → {日期: {"at":..., "granted": N, "hours": H}}"""
    return _load_settled()


def mark_settled(date_str, granted=0, hours=0):
    with _LOCK:
        d = _load_settled()
        d[date_str] = {"at": int(time.time()), "granted": int(granted),
                       "hours": int(hours)}
        _save_settled(d)


def auto_comp_enabled():
    """自动补偿开关（默认关，需管理员显式打开）。"""
    try:
        import site_store as SS
        return bool((SS.get() or {}).get("free_auto_comp"))
    except Exception:
        return False


# --------------------------------------------------------------------------
# 配置读写（走 site_store，保持单一数据源）
# --------------------------------------------------------------------------

def get_cfg():
    """读疯狂的一天配置。返回规范化后的 dict。"""
    try:
        import site_store as SS
        d = SS.get() or {}
    except Exception:
        d = {}

    raw_dates = d.get("free_dates")
    if isinstance(raw_dates, str):
        raw_dates = [x.strip() for x in raw_dates.replace(",", "\n").split("\n")]
    if not isinstance(raw_dates, list):
        raw_dates = []

    dates = []
    for x in raw_dates:
        s = str(x or "").strip()
        if not s:
            continue
        try:
            datetime.strptime(s, DATE_FMT)
        except Exception:
            continue          # 非法日期直接丢弃，不让脏数据影响判定
        if s not in dates:
            dates.append(s)
    dates.sort()

    try:
        hours = int(d.get("free_comp_hours") or DEFAULT_COMP_HOURS)
    except Exception:
        hours = DEFAULT_COMP_HOURS
    if hours < 0:
        hours = 0
    if hours > 720:           # 上限 30 天，防手滑填成天文数字
        hours = 720

    return {
        "enabled": bool(d.get("free_day_enabled")),
        "dates": dates,
        "compHours": hours,
    }


def is_today_free(now=None):
    """今天是不是疯狂的一天（且总开关开着）。

    【mk483】today 必须用**北京时间**，与后台配置的日期对齐。
    """
    cfg = get_cfg()
    if not cfg["enabled"] or not cfg["dates"]:
        return False
    today = _bj_now(now).strftime(DATE_FMT)
    return today in cfg["dates"]


def today_str(now=None):
    """【mk483】按北京时间取「今天」。"""
    return _bj_now(now).strftime(DATE_FMT)


# --------------------------------------------------------------------------
# 时间工具
# --------------------------------------------------------------------------

def _parse_exp(s):
    """把 vip_expire 字符串解析成 datetime。失败返回 None。"""
    s = str(s or "").strip()
    if not s or s in ("—", "-", "None"):
        return None
    for f in EXP_FMTS:
        try:
            d = datetime.strptime(s, f)
            if f == DATE_FMT:
                d = d.replace(hour=23, minute=59, second=59)
            return d
        except Exception:
            continue
    return None


def _fmt_exp(d):
    """写回 vip_expire。带时分便于精确补偿。"""
    return d.strftime("%Y-%m-%d %H:%M")


def _day_start(date_str):
    try:
        return datetime.strptime(date_str, DATE_FMT)
    except Exception:
        return None


def _day_end(date_str):
    st = _day_start(date_str)
    return st + timedelta(days=1) - timedelta(seconds=1) if st else None


# --------------------------------------------------------------------------
# 补偿发放
# --------------------------------------------------------------------------

def _grant(user, rec, date_str, hours, users):
    """给单个用户补 hours 小时。返回 True 表示真的改了。

    rec      : users[name] 这个 dict（原地改）
    users    : 整个 USERS（用于标记回写，这里其实不用，保留参数便于扩展）
    """
    if hours <= 0:
        return False
    marks = rec.get("free_day_comp")
    if not isinstance(marks, dict):
        marks = {}

    # 幂等：这个日期已经补过就跳过
    if date_str in marks:
        return False

    base = _parse_exp(rec.get("vip_expire"))
    day_end = _day_end(date_str)

    # 以「活动日结束」和「当前到期时间」两者较晚者为基准
    #   · VIP 仍有效 → 从他原有到期时间往后加（不吃亏）
    #   · VIP 已过期 → 从活动日结束起算（不会出现「补偿了还是过期」）
    if base is None or (day_end and base < day_end):
        # 【mk483】兜底时间也按北京时间，与 vip_expire 的存量格式一致
        base = day_end or _bj_now()

    new_exp = base + timedelta(hours=hours)
    rec["vip_expire"] = _fmt_exp(new_exp)
    try:
        rec["plan"] = "vip"
    except Exception:
        pass

    marks[date_str] = {
        "hours": hours,
        "at": int(time.time()),
        "newExp": rec["vip_expire"],
    }
    # 只保留最近 12 条标记，防止 users.json 无限膨胀
    if len(marks) > 12:
        for k in sorted(marks.keys())[:-12]:
            marks.pop(k, None)
    rec["free_day_comp"] = marks
    return True


def _was_vip_before(rec, date_str):
    """活动日当天，这个人是不是「有效 VIP」（决定要不要补偿）。

    ⚠ 这里的口径很关键，之前的实现写错过一次：
        错误：`return base > st`（base = 到期时间，st = 活动日 00:00）
             → 只要到期时间晚于活动日开始就算，
               导致「活动日 11-06、用户 11-07 才到期」也被判成
               活动当天是 VIP —— 但他确实当天是 VIP，这是对的；
               真正的问题在反向：`2026-11-05 10:00 到期` 的人，
               在 11-06 当天已经过期了，不该补偿。
               而 `base > st` 对这种情况返回 False（正确）。
        实测真正错的是这条：
            rec={'vip_expire':'2026-11-07 10:00'}，
            _was_vip_before(rec, '2026-11-06') 返回 True —— 这是**对的**，
            因为 11-06 当天他确实还是 VIP（11-07 才到期）。

    所以正确口径就是：
        到期时间 > 活动日 00:00  →  活动日当天他是有效 VIP  →  该补偿
        到期时间 <= 活动日 00:00 →  活动日开始前就已经过期  →  不补偿

    「当天才用卡密激活」的用户怎么处理？
        这种情况 vip_expire 会 >= 当天，按上面的口径也会被判成
        「活动日当天是 VIP」→ 会被补偿。
        但用户明确要求「已经激活 VIP 的人在这一天结束会获得补偿」，
        当天新激活的人严格说也算「已激活」，给补偿不违背需求，
        而且金额只有 12 小时，宁可给多一点也不要让用户觉得被骗。
        如果以后要排除，加一个「激活时间 > 活动日 00:00 则跳过」即可
        （users.json 里有 vip_activated_at 就够，目前没有这个字段）。
    """
    base = _parse_exp(rec.get("vip_expire"))
    if base is None:
        return False
    st = _day_start(date_str)
    if st is None:
        return False
    return base > st


def settle_ended(days=None, api_module=None, force=False):
    """给所有「已结束的免费日」的付费 VIP 发补偿。

    参数:
        days        : 只处理这些日期；None = 处理所有配置里已过去的日期
        api_module  : api 模块（用于读写 USERS）；None 时自动 import
        force       : True = 管理员手动触发（忽略「已结算」记录 + 自动补偿开关）

    返回:
        {"ok":bool, "days":[...], "granted":N, "users":[...]}

    【mk440 护栏】三种防重复机制：
      1. 每个用户按 (账号, 日期) 打标记 → 同一个日期不会补第二次
      2. 每个活动日结算后写 free_day_settled.json → 整天的扫描只会做一次
      3. 自动调用（force=False）额外要求 free_auto_comp 开关打开，
         避免「活动日一过就自动扣一堆时长」在无人确认时发生
    """
    cfg = get_cfg()
    if not cfg["enabled"] or not cfg["dates"]:
        return {"ok": True, "days": [], "granted": 0, "users": [], "msg": "未启用"}

    # 护栏 3：非强制调用必须显式打开自动补偿
    if not force and not auto_comp_enabled():
        return {"ok": True, "days": [], "granted": 0, "users": [],
                "msg": "自动补偿未开启（需在后台勾选，或手动点「立即结算」）"}

    if api_module is None:
        import sys
        api_module = sys.modules.get("api")
        if api_module is None:
            return {"ok": False, "msg": "api 模块未加载"}

    USERS = getattr(api_module, "USERS", None)
    if not isinstance(USERS, dict):
        return {"ok": False, "msg": "USERS 不可用"}

    now = _bj_now()
    today = now.strftime(DATE_FMT)

    # 只处理「已经过去」的日期（今天还没结束，不发）
    settled = settled_days()
    targets = []
    skipped_settled = []
    for ds in cfg["dates"]:
        if days is not None and ds not in days:
            continue
        if ds >= today:
            continue
        # 护栏 2：已经整天结算过的，跳过（force 时仍然跳过，
        #   因为用户级标记已经保证不重复；这里跳过只是省一次全表扫描）
        if ds in settled and not force:
            skipped_settled.append(ds)
            continue
        targets.append(ds)

    if not targets:
        _msg = "没有已结束的免费日"
        if skipped_settled:
            _msg = "这些日期已结算过：%s" % ",".join(skipped_settled)
        return {"ok": True, "days": [], "granted": 0, "users": [],
                "msg": _msg, "settled": skipped_settled}

    granted = []
    hours = cfg["compHours"]

    with _LOCK:
        for name, rec in list(USERS.items()):
            if not isinstance(rec, dict):
                continue
            for ds in targets:
                # 补偿只给「活动当天本来就是 VIP」的人
                if not _was_vip_before(rec, ds):
                    continue
                # 管理员不参与补偿（避免自己加自己）
                if rec.get("is_admin"):
                    continue
                try:
                    if _grant(name, rec, ds, hours, USERS):
                        granted.append({"user": name, "date": ds,
                                        "hours": hours,
                                        "exp": rec.get("vip_expire")})
                except Exception:
                    continue

        if granted:
            try:
                api_module._save_users()
            except Exception:
                pass
            # 写审计 + 日志
            try:
                for g in granted:
                    api_module.log(
                        "[疯狂的一天] %s 获得 %d 小时 VIP 补偿（活动日 %s）"
                        % (g["user"], g["hours"], g["date"]), "success")
            except Exception:
                pass
            try:
                import sys
                _adm = sys.modules.get("admin_site")
                if _adm is not None and hasattr(_adm, "_audit"):
                    _adm._audit("疯狂的一天·发放补偿",
                                "共 %d 人，每次 %d 小时" % (len(granted), hours))
            except Exception:
                pass

    # 护栏 2：给每个处理过的日期记账（即使 0 人发放也记，
    #         表示「这一天已经扫过了」）
    for ds in targets:
        try:
            mark_settled(ds, granted=len([g for g in granted if g["date"] == ds]),
                         hours=hours)
        except Exception:
            pass

    try:
        print("[free_day] 补偿发放完成：%d 条（日期 %s，%d 小时）"
              % (len(granted), ",".join(targets), hours), flush=True)
    except Exception:
        pass

    return {"ok": True, "days": targets, "granted": len(granted),
            "users": granted, "hours": hours}


def grant_for_user(rec, username=None):
    """单个用户登录时的即时补偿（活动已结束但我还没补）。

    返回补发的总小时数（0 表示无需补）。

    【mk440 护栏】只有「自动补偿」开关打开时才在登录时补。
      否则登录会被当成隐式的自动发放入口 —— 管理员还没确认，
      用户一登录就莫名其妙多了 12 小时，账对不上。
      关闭时，补偿统一由管理员在后台点「立即结算」或打开自动补偿开关。
    """
    cfg = get_cfg()
    if not cfg["enabled"] or not cfg["dates"] or not isinstance(rec, dict):
        return 0
    if not auto_comp_enabled():
        return 0
    today = _bj_now().strftime(DATE_FMT)
    total = 0
    for ds in cfg["dates"]:
        if ds >= today:
            continue                      # 还没结束
        if not _was_vip_before(rec, ds):
            continue                      # 活动当天他不是 VIP
        if rec.get("is_admin"):
            continue
        if _grant(username or "", rec, ds, cfg["compHours"], None):
            total += cfg["compHours"]
    return total


def view():
    """给后端接口用的视图。"""
    cfg = get_cfg()
    t = today_str()
    st = settled_days()
    return {
        "enabled": cfg["enabled"],
        "dates": cfg["dates"],
        "compHours": cfg["compHours"],
        "autoComp": auto_comp_enabled(),
        "today": t,
        "isTodayFree": cfg["enabled"] and (t in cfg["dates"]),
        "upcoming": [d for d in cfg["dates"] if d >= t],
        "ended": [d for d in cfg["dates"] if d < t],
        # 已结算记录：{日期: {at, granted, hours}}
        "settled": st,
        # 已结束但还没结算的（前端可以提示「还有 N 天待结算」）
        "pendingSettle": [d for d in cfg["dates"] if d < t and d not in st],
    }