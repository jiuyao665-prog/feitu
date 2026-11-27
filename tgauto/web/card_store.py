# -*- coding: utf-8 -*-
"""card_store.py —— 卡密系统（付费功能预留）

设计：
  * 卡密文件 cards.json，按用户隔离目录之外单独存放（全局共享）。
  * 卡密类型（kind）：
      vip     —— 会员卡，兑换后给 vip_expire 加 days 天
      balance —— 余额卡，兑换后给 balance 加 amount
      trial   —— 试用卡，兑换后给 vip_expire 加 days 天（同一账号仅可用一次）
  * 卡密状态：unused（未用）/ used（已用）/ disabled（已停用）
  * 批量生成：一次生成 N 张，返回明文码（只在生成时返回一次）
  * 兑换幂等：同一张卡不可重复使用；兑换写入 used_by / used_at
  * 无新增依赖，只用 json / os / time / secrets / threading

供 admin_api 与 api 调用：
    CS.create_batch(kind="vip", days=30, count=10, memo="", amount=0)
    CS.redeem(code, username)  -> (ok, msg, data)
    CS.list_cards(kw="", status="", page=1, size=50)
    CS.disable(code, disabled=True)
    CS.del_card(code)
    CS.stats()
"""
import json
import os
import secrets
import string
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

try:
    import user_ctx as _uc
except Exception:
    _uc = None

# 数据根目录：与 users.json 同级（该目录在服务器上是 /opt/n28/tgauto/web）
_DATA_DIR = _HERE
try:
    if _uc is not None and getattr(_uc, "DATA_DIR", None):
        _DATA_DIR = os.path.dirname(_uc.DATA_DIR.rstrip("/")) or _HERE
except Exception:
    _DATA_DIR = _HERE


def _file():
    return os.path.join(_DATA_DIR, "cards.json")


# ==========================================================================
# 【mk444】跨进程文件锁
#
# 为什么需要：
#   _LOCK 是 threading.RLock，**只在单个进程内有效**。
#   主站（api.py，8899）、后台（admin_site.py，8898）、以及新的
#   TG 机器人（tgbot.py）是三个独立进程，都会读-改-写 cards.json。
#   典型丢数据场景：
#       A 进程 load() 拿到 100 张
#       B 进程 load() 同样拿到 100 张，并追加 1 张 → save() 写回 101 张
#       A 进程 save() 把 101 张覆盖成 100 张 → B 刚发出去的卡**凭空消失**，
#       用户拿着一张系统里不存在的卡去兑换，提示「卡密无效」。
#
#   用 fcntl.flock 对 cards.json.lock 加独占锁，把「读-改-写」整体串行化。
#   flock 是文件描述符级的，进程退出/崩溃时由内核自动释放，不会留下死锁。
# ==========================================================================
try:
    import fcntl as _fcntl
except Exception:
    _fcntl = None


_LOCK_STATE = threading.local()


class _FileLock(object):
    """跨进程独占锁 + 同线程可重入。

    ⚠ 为什么必须可重入：
      调用链 claim() → CS.create_batch()，两层都 with _flock()。
      fcntl.flock 对「同一进程的另一个 fd」**不会**自动放行，
      第二次 LOCK_EX 会把线程永久阻塞（实测直接卡死）。

    ⚠ 为什么计数要放线程局部而不是实例属性：
      _flock() 每次调用返回**新实例**，实例属性计数永远是 0，重入判断失效。
      必须把 "本线程已持有哪些锁" 存到 threading.local 里。
    """

    def __init__(self, path):
        self.path = os.path.abspath(path)
        self.fh = None

    def _held(self):
        h = getattr(_LOCK_STATE, "held", None)
        if h is None:
            h = {}
            _LOCK_STATE.held = h
        return h

    def __enter__(self):
        if _fcntl is None:
            return self
        held = self._held()
        if self.path in held:
            held[self.path] += 1          # 同线程重入：只加计数
            return self
        try:
            self.fh = open(self.path, "a+")
            _fcntl.flock(self.fh.fileno(), _fcntl.LOCK_EX)
            held[self.path] = 1
        except Exception:
            # 拿不到文件锁时退化为「只用进程内锁」——宁可弱一点也不能卡死业务
            try:
                if self.fh:
                    self.fh.close()
            except Exception:
                pass
            self.fh = None
        return self

    def __exit__(self, *exc):
        held = self._held()
        if self.path in held:
            held[self.path] -= 1
            if held[self.path] > 0:
                return False              # 还有外层没退，别真解锁
            held.pop(self.path, None)
        if self.fh is not None:
            try:
                _fcntl.flock(self.fh.fileno(), _fcntl.LOCK_UN)
            except Exception:
                pass
            try:
                self.fh.close()
            except Exception:
                pass
            self.fh = None
        return False


def _flock():
    return _FileLock(_file() + ".lock")


def locked_rw(fn):
    """在「进程内锁 + 跨进程文件锁」下执行 fn()，用于读-改-写。

    用法：
        ok, res = locked_rw(lambda: _do_something())
    这样即使多个进程同时生成/兑换卡密，也不会互相覆盖。
    """
    with _LOCK:
        with _flock():
            return fn()


# 卡密字符集：去掉易混淆的 0/O/1/I/L
_CHARS = "".join(c for c in (string.ascii_uppercase + string.digits)
                 if c not in "0O1IL")

KINDS = {
    "vip":     {"label": "会员卡", "unit": "天",   "field": "days"},
    "balance": {"label": "余额卡", "unit": "元",   "field": "amount"},
    "trial":   {"label": "试用卡", "unit": "天",   "field": "days"},
}
STATUS = {"unused": "未使用", "used": "已使用", "disabled": "已停用",
          # 【mk445】TG 机器人日卡过了当天 24 点
          "expired": "已过期"}


def _gen_code(prefix="", seg=4, groups=4):
    """生成卡密，形如 ZS-XXXX-XXXX-XXXX-XXXX。"""
    body = "-".join("".join(secrets.choice(_CHARS) for _ in range(seg))
                    for _ in range(groups))
    return (prefix + "-" if prefix else "") + body


def _blank():
    return {"version": 1, "cards": [], "created_at": int(time.time())}


def load():
    d = _blank()
    p = _file()
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if isinstance(raw.get("cards"), list):
                d["cards"] = raw["cards"]
            d["version"] = raw.get("version", 1)
            d["created_at"] = raw.get("created_at", d["created_at"])
        elif isinstance(raw, list):
            d["cards"] = raw
    except Exception:
        pass
    return d


def save(d):
    p = _file()
    tmp = p + ".tmp"
    with _LOCK:
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False, indent=2)
            os.replace(tmp, p)
            return True
        except Exception as e:
            print("[card] save failed:", repr(e), flush=True)
            return False


def _find(d, code):
    c = str(code or "").strip().upper()
    for x in (d.get("cards") or []):
        if str(x.get("code") or "").upper() == c:
            return x
    return None


def _norm_kind(k):
    k = str(k or "vip").strip().lower()
    return k if k in KINDS else "vip"


def _status_of(c):
    if c.get("disabled"):
        return "disabled"
    if c.get("used_by"):
        return "used"
    # 【mk445】有过期时间且已过 → expired
    exp = c.get("expire_at")
    if exp:
        try:
            if float(exp) <= time.time():
                return "expired"
        except Exception:
            pass
    return "unused"


# --------------------------------------------------------------------------
# 【mk445】卡密「领取当天 24 点过期」
#
# 只给带 expire_at 的卡生效 —— 也就是**只有 TG 机器人发的那种日卡**，
# 后台手动生成、卡密商城卖的卡都不写这个字段，完全不受影响。
#
# 为什么按「当天 24 点」而不是「领取后 24 小时」：
#   后者会让每个人的过期时刻都不一样（今天 15:30 领的明天 15:30 才过期），
#   用户每天都在漂移，运营也说不清"今天这批卡什么时候统一失效"。
#   按自然日 24 点统一过期，一句话就能解释清楚。
# --------------------------------------------------------------------------
def _day_end_ts(day=None, tz_hours=8):
    """北京时间的某天 24 点（= 次日 0 点）的 unix 时间戳。

    day: "YYYY-MM-DD"，None 表示北京时间今天。
    """
    from datetime import datetime as _dt, timedelta as _td, timezone as _tzc
    tz = _tzc(_td(hours=tz_hours))
    if day:
        try:
            d = _dt.strptime(str(day).strip(), "%Y-%m-%d").replace(tzinfo=tz)
        except Exception:
            d = _dt.now(tz)
    else:
        d = _dt.now(tz)
    # 次日 0 点 = 当天 24 点
    end = _dt(d.year, d.month, d.day, tzinfo=tz) + _td(days=1)
    return int(end.timestamp())


def _is_expired(c):
    exp = c.get("expire_at")
    if not exp:
        return False
    try:
        return float(exp) <= time.time()
    except Exception:
        return False


def expire_of(c, tz_hours=None):
    """把 expire_at 格式化成「北京时间」可读字符串（没有就返回空）。

    ⚠ 必须按北京时间显示。
      服务器是 UTC，直接用 time.localtime() 会把「北京 24:00」
      显示成「16:00」，用户完全看不懂什么时候过期（第一版就踩了这坑）。
    """
    exp = c.get("expire_at")
    if not exp:
        return ""
    try:
        from datetime import datetime as _dt, timedelta as _td, timezone as _tzc
        h = 8 if tz_hours is None else tz_hours
        return _dt.fromtimestamp(float(exp),
                                 _tzc(_td(hours=float(h)))).strftime(
                                     "%Y-%m-%d %H:%M")
    except Exception:
        try:
            return time.strftime("%Y-%m-%d %H:%M", time.localtime(float(exp)))
        except Exception:
            return ""


# ------------------------------------------------------------------ 生成
def create_batch(kind="vip", days=30, amount=0, count=10, memo="",
                 prefix="", batch=None, max_total=100000, expire_at=None):
    """批量生成卡密。返回 {ok, codes:[...], batch}。"""
    kind = _norm_kind(kind)
    try:
        count = int(count)
    except Exception:
        count = 1
    count = max(1, min(count, 500))          # 单次最多 500 张
    try:
        days = int(days or 0)
    except Exception:
        days = 0
    try:
        amount = float(amount or 0)
    except Exception:
        amount = 0.0
    if kind in ("vip", "trial") and days <= 0:
        return {"ok": False, "msg": "天数必须大于 0"}
    if kind == "balance" and amount <= 0:
        return {"ok": False, "msg": "金额必须大于 0"}

    with _LOCK:
      with _flock():          # 【mk444】跨进程锁：与主站/后台/机器人串行
        d = load()
        if len(d.get("cards") or []) + count > max_total:
            return {"ok": False, "msg": "卡密总量超限（%d）" % max_total}
        exist = set(str(x.get("code") or "").upper() for x in (d.get("cards") or []))
        batch = str(batch or ("B%d" % int(time.time()))).strip()
        now = int(time.time())
        codes = []
        made = 0
        guard = 0
        while made < count and guard < count * 20:
            guard += 1
            code = _gen_code(prefix=prefix)
            if code.upper() in exist:
                continue
            exist.add(code.upper())
            d.setdefault("cards", []).append({
                "code": code,
                "kind": kind,
                "days": days if kind in ("vip", "trial") else 0,
                "amount": round(amount, 2) if kind == "balance" else 0,
                "batch": batch,
                "memo": str(memo or "")[:100],
                "created_at": now,
                "used_by": None,
                "used_at": None,
                "disabled": False,
                # 【mk445】过期时间戳（unix）。只有传了才写；
                #   不传 → 不写这个字段 → 老逻辑完全不变（永久有效）。
                #   TG 机器人的日卡会传「当天 24 点」。
                **({"expire_at": int(expire_at)} if expire_at else {}),
            })
            codes.append(code)
            made += 1
        save(d)
    return {"ok": True, "codes": codes, "batch": batch, "kind": kind,
            "count": len(codes)}


# ------------------------------------------------------------------ 兑换
VIP_FMT = "%Y-%m-%d %H:%M"


def parse_vip_expire(v):
    """【mk231】解析 vip_expire，兼容两种格式。

    · "2026-11-24"        旧格式（天粒度）→ 视为当天 23:59:59 到期
    · "2026-11-24 15:30"  新格式（分钟粒度）
    返回 datetime 或 None。
    """
    from datetime import datetime as _dt
    t = str(v or "").strip()
    if not t or t in ("—", "-", "None"):
        return None
    for fmt in (VIP_FMT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            d = _dt.strptime(t, fmt)
            if fmt == "%Y-%m-%d":
                # 旧格式：当天有效，23:59:59 才到期
                d = d.replace(hour=23, minute=59, second=59)
            return d
        except Exception:
            continue
    return None


def fmt_vip_expire(d):
    """datetime → "YYYY-MM-DD HH:MM" """
    try:
        return d.strftime(VIP_FMT)
    except Exception:
        return ""


def redeem(code, username):
    """兑换卡密。返回 (ok, msg, data)。"""
    code = str(code or "").strip().upper()
    if not code:
        return False, "请输入卡密", None
    if not username:
        return False, "请先登录", None

    with _LOCK:
      with _flock():          # 【mk444】跨进程锁：防止与机器人/后台并发兑换覆盖
        d = load()
        c = _find(d, code)
        if not c:
            return False, "卡密无效", None
        if c.get("disabled"):
            return False, "该卡密已停用", None
        if c.get("used_by"):
            return False, "该卡密已被使用", None
        # 【mk445】过期卡不可兑换。只对带 expire_at 的卡（TG 机器人日卡）生效，
        #   后台手动生成的卡没有这个字段，行为完全不变。
        if _is_expired(c):
            return False, "该卡密已过期（当日 24 点失效），请重新领取", None

        kind = _norm_kind(c.get("kind"))
        # 回写用户数据需要 api 模块（延后取，避免循环导入）
        try:
            import sys
            # 【mk242】优先取 __main__：线上以 `python api.py` 启动，
            #   真正的运行实例是 __main__，而 sys.modules["api"] 可能是
            #   被 admin_api 等模块 import 出来的「另一个空实例」。
            api = None
            _cands = []
            for _n in ("__main__", "api"):
                m = sys.modules.get(_n)
                if m is not None and hasattr(m, "USERS"):
                    _cands.append(m)
            # 优先选 USERS 非空的实例
            for m in _cands:
                if getattr(m, "USERS", None):
                    api = m
                    break
            if api is None and _cands:
                api = _cands[0]
                # 都为空：主动加载一次
                try:
                    if hasattr(api, "_load_users"):
                        api._load_users()
                except Exception:
                    pass
            if api is None:
                import api  # 兜底
        except Exception as e:
            return False, "系统未就绪: %r" % (e,), None

        u = (api.USERS or {}).get(username)
        if not u:
            return False, "用户不存在", None

        from datetime import datetime, timedelta
        out = {"kind": kind, "code": code}
        if kind == "balance":
            amt = float(c.get("amount") or 0)
            u["balance"] = round(float(u.get("balance", 0.0)) + amt, 2)
            out["amount"] = amt
            out["balance"] = u["balance"]
            msg = "兑换成功，余额 +%s" % amt
        else:
            days = int(c.get("days") or 0)
            if kind == "trial" and u.get("trial_used"):
                return False, "试用卡该账号已使用过", None
            # 【mk231】按分钟累加：从「当前时间」或「未到期的旧到期时间」往后加。
            base = datetime.now()
            try:
                cur = parse_vip_expire(u.get("vip_expire"))
                if cur and cur > base:
                    base = cur
            except Exception:
                pass
            u["vip_expire"] = fmt_vip_expire(base + timedelta(days=days))
            # 【mk444 关键修复】兑换会员卡必须把 plan 置为 vip。
            #
            # 之前这里只改 vip_expire、不改 plan。而前端判锁屏看的是 plan：
            #     app.js:151  if (VIP_ONLY_ROUTES[key] && plan !== 'vip') → 锁屏
            # 结果是：用户 plan='free'（老账号、或机器人新建的号），
            # 兑换了卡、vip_expire 明明还没过期，页面却一直是 🔒 锁屏，
            # 用户会认为「卡密是假的」。后台也不会自动纠正（后台只处理 vip_expire）。
            #
            # 现在兑换成功即升级为 vip 套餐，与「有有效 VIP 就是 VIP 用户」一致。
            try:
                u["plan"] = "vip"
            except Exception:
                pass
            if kind == "trial":
                u["trial_used"] = True
            out["days"] = days
            out["vip_expire"] = u["vip_expire"]
            msg = "兑换成功，会员 +%d 天" % days

        c["used_by"] = username
        c["used_at"] = int(time.time())
        save(d)
        try:
            api._save_users()
        except Exception:
            pass
        try:
            api.log("卡密兑换: %s 使用 %s（%s）" % (username, code, msg), "success")
        except Exception:
            pass
    return True, msg, out


# ------------------------------------------------------------------ 查询
def list_cards(kw="", status="", kind="", batch="", page=1, size=50):
    kw = str(kw or "").strip().upper()
    status = str(status or "").strip().lower()
    kind = str(kind or "").strip().lower()
    batch = str(batch or "").strip()
    try:
        page = max(1, int(page))
        size = min(500, max(1, int(size)))
    except Exception:
        page, size = 1, 50

    d = load()
    rows = []
    for c in (d.get("cards") or []):
        if kw and kw not in str(c.get("code") or "").upper() \
                and kw not in str(c.get("used_by") or "").upper() \
                and kw not in str(c.get("batch") or "").upper():
            continue
        if status and _status_of(c) != status:
            continue
        if kind and _norm_kind(c.get("kind")) != kind:
            continue
        if batch and str(c.get("batch") or "") != batch:
            continue
        rows.append({
            "code": c.get("code"),
            "kind": _norm_kind(c.get("kind")),
            "kind_label": KINDS[_norm_kind(c.get("kind"))]["label"],
            "days": c.get("days") or 0,
            "amount": c.get("amount") or 0,
            "batch": c.get("batch") or "",
            "memo": c.get("memo") or "",
            "status": _status_of(c),
            "status_label": STATUS[_status_of(c)],
            "used_by": c.get("used_by"),
            "used_at": c.get("used_at"),
            "created_at": c.get("created_at"),
            "expire_at": c.get("expire_at"),
            "expire_text": expire_of(c),
        })
    rows.sort(key=lambda r: (-(r.get("created_at") or 0),))
    total = len(rows)
    return {"list": rows[(page - 1) * size: page * size],
            "total": total, "page": page, "size": size}


def stats():
    d = load()
    cards = d.get("cards") or []
    out = {"total": len(cards), "unused": 0, "used": 0, "disabled": 0,
           "expired": 0,
           "by_kind": {}, "batches": []}
    bt = {}
    for c in cards:
        s = _status_of(c)
        out[s] = out.get(s, 0) + 1
        k = _norm_kind(c.get("kind"))
        out["by_kind"][k] = out["by_kind"].get(k, 0) + 1
        b = str(c.get("batch") or "")
        if b:
            bt.setdefault(b, {"batch": b, "total": 0, "unused": 0})
            bt[b]["total"] += 1
            if s == "unused":
                bt[b]["unused"] += 1
    out["batches"] = sorted(bt.values(), key=lambda x: -x["total"])[:20]
    return out


# ------------------------------------------------------------------ 变更
def disable(code, disabled=True):
    with _LOCK:
        d = load()
        c = _find(d, code)
        if not c:
            return False, "卡密不存在"
        c["disabled"] = bool(disabled)
        save(d)
    return True, ("已停用" if disabled else "已启用")


def del_card(code):
    with _LOCK:
        d = load()
        before = len(d.get("cards") or [])
        d["cards"] = [x for x in (d.get("cards") or [])
                      if str(x.get("code") or "").upper() != str(code or "").strip().upper()]
        if len(d["cards"]) == before:
            return False, "卡密不存在"
        save(d)
    return True, "已删除"


def del_batch(batch):
    """删除整批（仅限未使用的可删，防误删已发放卡）。"""
    batch = str(batch or "").strip()
    if not batch:
        return False, "缺少批次号"
    with _LOCK:
        d = load()
        keep, drop, block = [], 0, 0
        for x in (d.get("cards") or []):
            if str(x.get("batch") or "") == batch:
                if _status_of(x) == "used":
                    block += 1
                    keep.append(x)
                else:
                    drop += 1
            else:
                keep.append(x)
        d["cards"] = keep
        save(d)
    return True, "已删除 %d 张未使用卡密%s" % (
        drop, ("，%d 张已使用保留" % block) if block else "")
