# -*- coding: utf-8 -*-
"""yu28_api.py —— 【mk169】与28开放平台（yu28.top）对接客户端

契约来源（唯一依据，勿爬 HTML）：
    https://yu28.top/developers/open-api.llms.md

契约硬性规则（本项目实现时逐条遵守）：
  1. 只调用白名单路径：kj / qh / keno / yk / yl / cl / ds / dx / sz / sha / dt / sf
  2. 鉴权走请求头 `X-Api-Key: <key>`（**禁止**放进 URL query，否则个人 Key → 401）
  3. `nbr` 两种含义：kj/keno/ds/dx/sz/sha 是**条数**(1~100)；qh 是**期号**(必填)；
     dt 的 nbr 是**胜率窗口别名**(20/100)，不是条数
  4. 路径用 `.json`；超时约 10 秒
  5. 400/401 停下来改参数，503/网络失败隔几秒再试
  6. 进程内复用一个 HTTP 客户端（requests.Session），不要每次新建
  7. **不要每秒无脑打**：本模块自带 TTL 缓存
  8. 待开值：预测接口用 JSON null；`predict`/`predictNbr` 尚无下期时为 null
  9. `number` 在 kj/sf.records 是三位和式（1+8+3=12）；预测接口 number 是开奖串，和值在 num

分类键（dt.category，与本站 series 对齐）：
    big_small=大小 / odd_even=单双 / combo_predict=组合(大+单)
    kill_group=杀组 / double_group=双组(小单+大双)
"""
import json
import os
import threading
import time

BASE = "https://yu28.top"
TIMEOUT = 10
_HERE = os.path.dirname(os.path.abspath(__file__))

# Key 来源：环境变量优先，其次配置文件 yu28_key.txt（不入库、不打日志）
_KEY_ENV = "YU28_API_KEY"
_KEY_FILE = os.path.join(_HERE, "yu28_key.txt")

_cache = {}            # path -> {"ts": float, "data": ...}
_LOCK = threading.RLock()

# 各接口合理 TTL（秒）——按「数据变化频率」定，别一律 0
# 【mk169 修复】键必须带 `.json`，与真正请求的 path 完全一致；
#   原来写的是 `/api/dt`，而请求路径是 `/api/dt.json?...` → _ttl_of 永远查不到，
#   落到兜底 15 秒，且语义错位（开奖 3 秒 vs 算法列表 120 秒）。
TTL = {
    "/api/kj.json": 3,        # 开奖：约 210s 一期，3s 足够新
    "/api/qh.json": 300,      # 单期历史：已开奖不再变
    "/api/keno.json": 3,
    "/api/yk.json": 120,      # 日统计
    "/api/yl.json": 30,       # 遗漏
    "/api/cl.json": 30,       # 长龙
    "/api/ds.json": 30,       # 单双预测
    "/api/dx.json": 30,       # 大小预测
    "/api/sz.json": 30,       # 双组预测
    "/api/sha.json": 30,      # 杀组预测
    "/api/dt.json": 120,      # 算法大厅列表（1 万多条，不必频繁拉）
    "/api/sf.json": 30,       # 单个算法详情
}

# 磁盘缓存：yu28 单次请求实测 0.65~6.5s（站点波动大），
# 进程重启后如果内存缓存为空，首个用户要等好几秒 → 落盘复用，显著改善冷启动。
_CACHE_FILE = os.path.join(_HERE, ".yu28_cache.json")
_DISK_TTL = 300           # 磁盘缓存最多认 5 分钟（超时即视为过期，仍打网络）

try:
    import requests as _rq
    _HAS_REQ = True
except Exception:
    _rq = None
    _HAS_REQ = False

_SESSION = None
_SESSION_LOCK = threading.RLock()


def _session():
    """进程内复用一个 HTTP 客户端（契约要求）。"""
    global _SESSION
    if not _HAS_REQ:
        return None
    with _SESSION_LOCK:
        if _SESSION is None:
            s = _rq.Session()
            s.headers.update({"Accept": "application/json", "User-Agent": "n28-tgauto/1.0"})
            _SESSION = s
        return _SESSION


def api_key(key=None):
    """取 API Key：显式传入 > 环境变量 > 配置文件 yu28_key.txt。"""
    if key:
        return str(key).strip()
    v = os.environ.get(_KEY_ENV)
    if v and str(v).strip():
        return str(v).strip()
    try:
        with open(_KEY_FILE, encoding="utf-8") as f:
            v = f.read().strip()
        if v:
            return v
    except Exception:
        pass
    return ""


def _ttl_of(path):
    base = str(path).split("?")[0]
    return TTL.get(base, 15)


def _http_get(path, key):
    """真正发请求（带 Key 头，超时 10s）。返回 (ok, body_or_err)。"""
    url = BASE + path
    headers = {"X-Api-Key": key}
    s = _session()
    if s is not None:
        try:
            r = s.get(url, headers=headers, timeout=TIMEOUT)
        except Exception as e:
            return False, "网络失败: %r" % (e,)
        try:
            body = r.json()
        except Exception:
            body = None
        if r.status_code != 200:
            _msg = ""
            try:
                _msg = (body or {}).get("error", {}).get("message") or ""
            except Exception:
                _msg = ""
            return False, "HTTP %s %s" % (r.status_code, _msg or (r.text or "")[:160])
        if not isinstance(body, (dict, list)):
            return False, "响应不是 JSON"
        return True, body
    # ---- 无 requests 时的 urllib 兜底 ----
    import urllib.request
    import urllib.error
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as fp:
            raw = fp.read()
            body = json.loads(raw.decode("utf-8"))
        return True, body
    except urllib.error.HTTPError as e:
        try:
            _b = json.loads(e.read().decode("utf-8"))
            _m = (_b or {}).get("error", {}).get("message") or ""
        except Exception:
            _m = ""
        return False, "HTTP %s %s" % (e.code, _m)
    except Exception as e:
        return False, "网络失败: %r" % (e,)


def _disk_load():
    """从磁盘缓存回填内存（进程刚起来时用）。"""
    global _cache
    if _cache:
        return
    try:
        with open(_CACHE_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("cache"), dict):
            _cache = d["cache"]
    except Exception:
        pass


def _disk_save():
    """把内存缓存落盘（best-effort，失败不影响业务）。"""
    try:
        snap = {k: v for k, v in list(_cache.items())[-40:]}
        tmp = _CACHE_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"ts": time.time(), "cache": snap}, f)
        os.replace(tmp, _CACHE_FILE)
    except Exception:
        pass


def warm(paths=None):
    """预热：拉一次关键端点，让首个用户不用等网络。

    用户在算法大厅感知到的「加载一辈子」很大一部分来自 yu28 冷拉
    （实测 0.65~6.5s）→ 启动即预热可直接消掉这段。

    ★ 必须走**与真实请求完全相同的路径**：缓存键就是完整 path，
      手写一条 `/api/dt.json?...pageSize=50` 而真实请求是 pageSize=20
      就等于没预热（曾踩过）。所以这里直接调用 hall_source 的取数函数。
    """
    _disk_load()
    # ① 先按真实业务入口预热（与 /api/rkill/hall 默认参数一致）
    try:
        import hall_source as HS
        HS.top(limit=20)
    except Exception:
        pass
    # ② 再补几个基础端点（路径与语义封装里的写法一致）
    for p in (paths or ("/api/kj.json?nbr=1", "/api/sz.json?nbr=1")):
        try:
            get(p)
        except Exception:
            pass


def _bg_refresh(path, key):
    """后台线程里刷新一条过期缓存（用户不等）。"""
    def _run():
        try:
            ok, body = _http_get(path, key)
            if ok:
                with _LOCK:
                    _cache[path] = {"ts": time.time(), "data": body}
                _disk_save()
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass


def get(path, key=None, ttl=None, force=False):
    """带缓存的 GET。

    返回 {"ok": bool, "data": ..., "error": str, "cached": bool, "stale": bool}

    【mk169】三级策略，目的是「用户永不等网络」：
      1) 内存缓存新鲜 → 直接返回（cached=True）
      2) 有陈旧缓存（内存或磁盘）→ **立刻返回旧数据**，同时后台线程刷新
         （stale=True）——算法大厅秒开，数据下一轮自动变新
      3) 完全没缓存 → 同步拉一次（首次必然要等，随后由 warm() 兜住）
    """
    path = str(path or "")
    if not path.startswith("/api/"):
        return {"ok": False, "error": "路径必须在 /api/ 白名单内", "data": None}
    k = api_key(key)
    if not k:
        return {"ok": False, "error": "未配置 yu28 API Key", "data": None}
    _t = _ttl_of(path) if ttl is None else int(ttl)
    now = time.time()

    # ---- 1) 内存新鲜缓存 ----
    if not force and _t > 0:
        with _LOCK:
            c = _cache.get(path)
        if c and (now - float(c.get("ts") or 0)) < _t:
            return {"ok": True, "data": c.get("data"), "error": "", "cached": True}

    # ---- 2) 陈旧缓存：先返旧 + 后台刷新 ----
    if not force:
        _disk_load()
        with _LOCK:
            c = _cache.get(path)
        if c and (now - float(c.get("ts") or 0)) < max(_t, _DISK_TTL):
            _bg_refresh(path, k)
            return {"ok": True, "data": c.get("data"), "error": "",
                    "cached": True, "stale": True}

    # ---- 3) 同步拉 ----
    ok, body = _http_get(path, k)
    if not ok:
        with _LOCK:
            c = _cache.get(path)
        if c:
            return {"ok": True, "data": c.get("data"), "error": str(body),
                    "cached": True, "stale": True}
        return {"ok": False, "error": str(body), "data": None}
    with _LOCK:
        _cache[path] = {"ts": now, "data": body}
    _disk_save()
    return {"ok": True, "data": body, "error": "", "cached": False}


# ---------------------------------------------------------------------------
# 语义封装（按契约 §接口）
# ---------------------------------------------------------------------------
def latest(n=1, key=None):
    """GET /api/kj.json?nbr=N → 最新 N 期（最新在前）。"""
    n = max(1, min(100, int(n or 1)))
    r = get("/api/kj.json?nbr=%d" % n, key=key)
    if not r.get("ok"):
        return r
    d = r.get("data") or {}
    return {"ok": True, "list": d.get("data") or [],
            "countdown": d.get("countdown") or "", "error": ""}


def by_issue(issue, key=None):
    """GET /api/qh.json?nbr={期号} → 指定期号单期。"""
    q = str(issue or "").strip()
    if not q or not q.isdigit():
        return {"ok": False, "error": "期号必须为正整数", "data": None}
    r = get("/api/qh.json?nbr=%s" % q, key=key, ttl=300)
    if not r.get("ok"):
        return r
    d = r.get("data") or {}
    arr = d.get("data") or []
    return {"ok": True, "item": (arr[0] if arr else None),
            "countdown": d.get("countdown") or "", "error": ""}


def pred(kind, n=1, key=None):
    """预测接口：kind in (dx 大小, ds 单双, sz 双组, sha 杀组)。

    返回 {"ok":True, "list":[{nbr,predict,number,num,result,hit}], "error":""}
    待开期：number/num/result/hit 均为 None。
    """
    m = {"dx": "/api/dx.json", "ds": "/api/ds.json",
         "sz": "/api/sz.json", "sha": "/api/sha.json"}
    if kind not in m:
        return {"ok": False, "error": "未知预测类型: %s" % kind, "data": None}
    n = max(1, min(100, int(n or 1)))
    r = get("%s?nbr=%d" % (m[kind], n), key=key)
    if not r.get("ok"):
        return r
    d = r.get("data") or {}
    return {"ok": True, "list": d.get("data") or [], "error": ""}


def algo_list(sort="rate20_desc", window=20, page=1, page_size=20,
              category=None, q=None, key=None):
    """GET /api/dt.json —— 公开算法大厅列表。

    注意：此处 nbr/window 是**胜率窗口别名**(20/100)，不是条数。
    category: big_small | odd_even | combo_predict | kill_group | double_group
    """
    win = 100 if int(window or 20) == 100 else 20
    ps = max(1, min(50, int(page_size or 20)))
    pg = max(1, int(page or 1))
    qs = ["sort=%s" % sort, "nbr=%d" % win, "page=%d" % pg, "pageSize=%d" % ps]
    if category:
        qs.append("category=%s" % category)
    if q:
        import urllib.parse as _up
        qs.append("q=%s" % _up.quote(str(q)))
    r = get("/api/dt.json?" + "&".join(qs), key=key)
    if not r.get("ok"):
        return r
    d = r.get("data") or {}
    return {"ok": True, "items": d.get("items") or [],
            "page": d.get("page"), "pageSize": d.get("pageSize"),
            "total": d.get("total"), "sort": d.get("sort"), "error": ""}


def algo_detail(show_id, key=None):
    """GET /api/sf.json?id={展示序号} —— 单个算法详情（含 predict/records）。"""
    sid = str(show_id or "").strip().lstrip("#")
    if not sid.isdigit():
        return {"ok": False, "error": "id 必须是展示序号（整数）", "data": None}
    r = get("/api/sf.json?id=%s" % sid, key=key)
    if not r.get("ok"):
        return r
    return {"ok": True, "item": r.get("data") or {}, "error": ""}


def keno(n=1, key=None):
    r = get("/api/keno.json?nbr=%d" % max(1, min(100, int(n or 1))), key=key)
    if not r.get("ok"):
        return r
    return {"ok": True, "list": (r.get("data") or {}).get("data") or [], "error": ""}


def stats(date=None, date_from=None, date_to=None, key=None):
    qs = []
    if date_from and date_to:
        qs = ["from=%s" % date_from, "to=%s" % date_to]
    elif date:
        qs = ["date=%s" % date]
    r = get("/api/yk.json" + (("?" + "&".join(qs)) if qs else ""), key=key)
    if not r.get("ok"):
        return r
    return {"ok": True, "data": r.get("data") or {}, "error": ""}


def missing(key=None):
    r = get("/api/yl.json", key=key)
    if not r.get("ok"):
        return r
    return {"ok": True, "data": (r.get("data") or {}).get("data") or {}, "error": ""}


def longdragon(key=None):
    r = get("/api/cl.json", key=key)
    if not r.get("ok"):
        return r
    return {"ok": True, "list": (r.get("data") or {}).get("data") or [], "error": ""}


# ---------------------------------------------------------------------------
# 与本站 plan_hall 的数据结构对齐（适配层）
# ---------------------------------------------------------------------------
# yu28 dt.category -> 本站 series 键（与 plan_hall.SERIES_LABEL 对齐）
CAT_TO_SERIES = {
    "big_small": "group_bs",
    "odd_even": "group_oe",
    "combo_predict": "yu28_combo_predict",
    "kill_group": "group_combo",
    "double_group": "group_combo2",
}
CAT_LABEL = {
    "big_small": "大小",
    "odd_even": "单双",
    "combo_predict": "组合",
    "kill_group": "杀组",
    "double_group": "双组（两形态）",
}


def _rate(hit_str):
    """'20/20' → 100.0；失败 → 0.0"""
    try:
        a, b = str(hit_str or "").split("/")[:2]
        a, b = int(a), int(b)
        return round(a * 100.0 / b, 2) if b else 0.0
    except Exception:
        return 0.0


def to_hall_rows(items, window=20, with_predict=False):
    """把 /api/dt 的 items 转成本站算法大厅卡片结构（与 plan_hall.top 同构）。

    【mk169】补齐前端真正用到的字段：
      awardRate   ← hit100（近 100 期口径，与前端「近100期胜率」标题一致）
      awardRate20 ← hit20 （近 20 期口径）
      group=True  → 前端按「杀组」卡渲染（会优先显示 note）
      note        → 与28 来源、作者、两个口径的原始命中比
      每卡 position 用 **算法 id** 唯一化，避免同分类多卡 position 撞车。

    【mk170】with_predict=True 时额外取 sf.json 的 predict（下期预测值），
      并生成**可下注 spec**，让 yu28 算法能直接进引擎/自动报数：
        predict  "杀大单" → 杀值 "大单" → GROUP_BETS["大单"] = ["大双","小单","小双"]
    """
    out = []
    win = 100 if int(window or 20) == 100 else 20
    for it in (items or []):
        if not isinstance(it, dict):
            continue
        cat = str(it.get("category") or "")
        h20 = str(it.get("hit20") or "")
        h100 = str(it.get("hit100") or "")
        r20 = _rate(h20 or h100)
        r100 = _rate(h100 or h20)
        rate = r100 if win == 100 else r20
        ser = CAT_TO_SERIES.get(cat, "combo_kill")
        _id = it.get("id")
        _name = it.get("name")
        _author = it.get("author") or ""
        note = "与28算法 · %s%s · 近20期 %s · 近100期 %s" % (
            ("作者 " + str(_author) + " · ") if _author else "",
            CAT_LABEL.get(cat, cat or "算法"), h20 or "—", h100 or "—")
        row = {
            # 与 plan_hall.top / random_kill 卡片对齐，前端无需改动
            "position": "yu28_%s" % (_id if _id is not None else (cat or "algo")),
            "label": CAT_LABEL.get(cat, cat or "算法"),
            "series": ser,
            "seriesLabel": CAT_LABEL.get(cat, cat),
            "planName": _name,
            "algoName": _name,
            "prediction": _name,
            "group": True,                     # 走「杀组」卡样式，优先显示 note
            "note": note,
            # 【mk169 原文，mk170 会尽量替换成真实可下注 spec】
            "spec": {"kind": "custom", "items": [],
                     "note": "与28算法「%s」仅提供命中统计，无杀值串，暂不支持一键下注；"
                             "可点算法详情查看它的预测" % (_name or "")},
            "awardRate": rate,
            "awardRate20": r20,
            "curLg": int(it.get("streak") or 0),        # 当前连中
            "curLz": int(it.get("miss") or 0),          # 当前连挂
            "histMaxLz": int(it.get("maxMiss") or 0),
            "todayMaxLz": int(it.get("miss") or 0),
            "histMaxLg": int(it.get("maxStreak") or 0),
            "yu28": {
                "id": _id, "name": _name, "category": cat, "author": _author,
                "hit20": h20, "hit100": h100, "streak": it.get("streak"),
                "miss": it.get("miss"), "maxStreak": it.get("maxStreak"),
                "maxMiss": it.get("maxMiss"),
            },
            "source": "yu28",
            # 【mk170】引擎/报数可直接选用这个算法键
            "algoKey": ("y28:%d" % int(_id)) if _id is not None else "",
        }
        # ---- 【mk170】取真实预测值 + 生成可下注 spec ----
        if with_predict and _id is not None:
            try:
                _fill_predict(row, int(_id))
            except Exception:
                pass
        out.append(row)
    out.sort(key=lambda x: (-x["awardRate"], x["curLz"]))
    return out


def _fill_predict(row, sid):
    """把 yu28 的真实预测值写进卡片（prediction/note/spec），失败静默保留原样。"""
    try:
        import yu28_bridge as YB
    except Exception:
        return
    pairs = YB.pairs_of(sid)
    if not pairs:
        return
    _pos, val = pairs[0]
    _id = row.get("yu28", {}).get("id")
    _name = row.get("planName")
    row["prediction"] = val
    row["algoKey"] = "y28:%d" % int(sid)
    row["note"] = "%s ｜ 下期杀「%s」" % (row.get("note") or "", val)
    # 生成可下注规格（与 random_kill.spec_for 同形）
    try:
        import sys as _s
        _root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import random_kill as RK
        spec = RK.spec_for(_pos, val)
        row["spec"] = spec
        row["killPos"] = _pos
    except Exception:
        row["spec"] = {"kind": "custom", "items": [],
                       "note": "与28算法「%s」下期杀「%s」（一键下注暂不可用）"
                               % (_name or "", val)}
    if len(pairs) > 1:
        row["note"] += "（也可用于 %s）" % "、".join(
            YB.CAT_POS_LABEL.get("", "") or p for p, _ in pairs[1:])


def _hall_top_build(limit=20, window=20, sort="rate20_desc", key=None, with_predict=True):
    """算法大厅首屏：取 yu28 公开算法 Top N。

    【mk170】with_predict=True 时会给每张卡补上「下期预测值 + 可下注 spec」，
    这样 yu28 算法才能真的用起来（进引擎/自动报数），而不是只有命中统计。
    为了不把上游打爆：只有前 N 条会去取 sf.json，且带 25s 缓存。
    """
    lim = max(1, min(50, int(limit or 20)))
    r = algo_list(sort=sort, window=window, page=1, page_size=lim, key=key)
    if not r.get("ok"):
        return r
    items = r.get("items")
    # 只对前 12 条取预测值（再多会明显拖慢首屏）
    if with_predict and items:
        items = list(items)
    rows = to_hall_rows(items, window=window, with_predict=False)
    if with_predict and rows:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(_fill_predict, row, int(row["yu28"]["id"]))
                       for row in rows if row.get("yu28", {}).get("id") is not None]
            for future in futures:
                try:
                    future.result()
                except Exception:
                    pass
    return {"ok": True, "list": rows, "total": r.get("total"), "error": ""}


def _enrich_top(rows, n=12):
    """只给前 n 张卡补预测值（控制上游压力）。"""
    for row in rows[:max(0, int(n))]:
        _id = (row.get("yu28") or {}).get("id")
        if _id is None:
            continue
        try:
            _fill_predict(row, int(_id))
        except Exception:
            pass


def probe(key=None):
    """自检：返回 Key 是否可用 + 各关键端点时延。"""
    out = {"key_ok": False, "key_tail": "", "checks": []}
    k = api_key(key)
    if k:
        out["key_tail"] = k[-4:] if len(k) > 4 else "****"
    for path, name in (("/api/kj.json?nbr=1", "开奖"),
                       ("/api/dt.json?pageSize=1", "算法大厅"),
                       ("/api/sz.json?nbr=1", "双组预测"),
                       ("/api/sha.json?nbr=1", "杀组预测")):
        t = time.time()
        r = get(path, key=key, force=True)
        out["checks"].append({
            "name": name, "path": path, "ok": bool(r.get("ok")),
            "ms": int((time.time() - t) * 1000),
            "error": r.get("error") or "",
        })
        if r.get("ok"):
            out["key_ok"] = True
    return out
# fix187: refresh complete hall snapshots off the request path.
_HALL_SNAP = {}
_HALL_BUSY = set()
_HALL_LOCK = __import__('threading').Lock()
def hall_top(limit=20, window=20, sort="rate20_desc", key=None, with_predict=True):
    import time, threading, copy
    cache_key = (int(limit), int(window), str(sort), key, bool(with_predict))
    now = time.monotonic()
    with _HALL_LOCK:
        cached = _HALL_SNAP.get(cache_key)
        busy = cache_key in _HALL_BUSY
        if not busy and (not cached or now-cached[0] >= 15):
            _HALL_BUSY.add(cache_key)
            def refresh():
                try:
                    data = _hall_top_build(limit, window, sort, key, with_predict)
                    if data.get('ok') and data.get('list'):
                        with _HALL_LOCK:
                            _HALL_SNAP[cache_key] = (time.monotonic(), data)
                finally:
                    with _HALL_LOCK:
                        _HALL_BUSY.discard(cache_key)
            threading.Thread(target=refresh, daemon=True).start()
        if cached and now-cached[0] <= 30:
            return copy.deepcopy(cached[1])
    # No previous snapshot: return the directory first, never wait for 50 details.
    return _hall_top_build(limit, window, sort, key, False)
