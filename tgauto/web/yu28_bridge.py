# -*- coding: utf-8 -*-
"""yu28_bridge.py —— 【mk170】把 yu28.top 的算法接进「引擎 / 自动报数」。

背景（用户原话）：
    「对接的与28算法也没有办法在自动报数或者引擎里面使用」

原因：yu28 的算法在本地只是个「展示卡片」（只有命中统计，没有杀值串），
     而引擎/报数走的是 random_kill → bet_store.kill_of(algo, position)，
     只认本地那几个内置算法键（random/hot/cold/tg_sz2…）。

做法：不改引擎、不改报数的取值链路，而是做一个**适配层**——
     把 yu28 的一个算法（id）包装成本地「杀组算法键」的形式：
         y28:<id>         例：y28:5692
     然后提供与 random_kill 同形的取值函数：
         kill_of(algo, position) -> 杀值串（与本地口径完全一致）

映射规则（实测 yu28 predict 语义 → 本地杀组维度）：
     kill_group     predict="杀大单"    → group_combo 用的杀值 "大单"（原样）
     combo_predict  predict="小+单"     → group_combo → "小单"
     big_small      predict="大"        → group_bs     → "大"
     odd_even       predict="单"        → group_oe     → "单"
     double_group   predict="大单+小双" → 双组（两个形态）

关键点：
  · 取值时 **实时** 调 sf.json 拿 predict（带 TTL 缓存，不每秒打）
  · 拿不到 → 返回 None（引擎会按「无值」跳过，不会乱下注）
  · 用户没配 yu28 key → 返回 None（安全降级，绝不猜）
"""

import os
import re
import threading
import time

_LOCK = threading.RLock()
# 取值缓存：{id: (ts, predict, predictNbr)}   避免同一期内反复打网络
_VAL_CACHE = {}
_VAL_TTL = 25.0          # 同一 id 的 predict 缓存 25 秒（yu28 一期约 210s，足够）
_NEG_CACHE = {}          # 取失败也短缓存，防止异常时打爆上游
_NEG_TTL = 10.0

PREFIX = "y28:"
_RE_PREFIX = re.compile(r"^y28:(\d+)$")


def is_yu28(algo):
    """这个算法键是不是 yu28 的。"""
    return bool(_RE_PREFIX.match(str(algo or "").strip()))


def make_key(sid):
    """yu28 算法 id → 本地算法键。"""
    return "%s%d" % (PREFIX, int(sid))


def parse_key(algo):
    """本地算法键 → yu28 id；不是 yu28 返回 None。"""
    m = _RE_PREFIX.match(str(algo or "").strip())
    return int(m.group(1)) if m else None


# ---------------------------------------------------------------------------
# 分类 → 本地杀组维度
# ---------------------------------------------------------------------------
# 本地 position（= random_kill.GROUP_DEFS 的第 0 项）允许的杀值：
_POS_CANDS = {
    "group_bs":     ("大", "小"),
    "group_oe":     ("单", "双"),
    "group_combo":  ("大单", "大双", "小单", "小双"),
    "group_combo2": ("大单", "大双", "小单", "小双"),
    "group_lh":     ("龙", "虎"),
    "group_edge":   ("边", "中"),
}
# yu28 category → 能服务的本地 position 列表
CAT_POS = {
    "big_small":     ["group_bs"],
    "odd_even":      ["group_oe"],
    "combo_predict": ["group_combo", "group_combo2"],
    "kill_group":    ["group_combo", "group_combo2"],
    "double_group":  ["group_combo2"],
}
# 卡片上显示的维度名
CAT_POS_LABEL = {
    "big_small": "杀大小", "odd_even": "杀单双", "combo_predict": "杀组合",
    "kill_group": "杀组合", "double_group": "杀两组",
}


def _norm_predict(pred):
    """把 yu28 的 predict 字符串规范化成本地杀值串。

    实测样例：
        "大"           → "大"
        "单"           → "单"
        "大单"         → "大单"
        "杀大单"       → "大单"          （去掉「杀」字前缀）
        "小+单"        → "小单"          （去 + 号拼起来）
        "大单+小双"    → "大单+小双"     （双组：两个形态，保留 +）
        "大一"         → ""（不认识 → 拒）
    """
    s = str(pred or "").strip()
    if not s:
        return ""
    s = s.replace(" ", "").replace("＋", "+")
    # 去掉「杀」/「预测」等前缀词
    for w in ("杀掉", "杀", "预测", "下注", "下", "买"):
        if s.startswith(w) and len(s) > len(w):
            s = s[len(w):]
            break
    s = s.upper()
    # 单形态校验（大小 / 单双 / 组合 / 龙虎 / 边中）
    known1 = set(["大", "小", "单", "双", "龙", "虎", "边", "中",
                  "大单", "大双", "小单", "小双"])
    if s in known1:
        return s
    # "小+单" → "小单"
    if "+" in s:
        parts = [p for p in s.split("+") if p]
        # 两个完整形态（双组）：大单+小双
        if len(parts) == 2 and all(p in known1 and len(p) == 2 for p in parts):
            return "+".join(parts)
        # 拆开的原子（大小 + 单双）：小 + 单 → 小单
        if len(parts) == 2 and all(len(p) == 1 for p in parts):
            j = "".join(parts)
            if j in known1:
                return j
        if len(parts) == 3:
            j = parts[0] + parts[2] if parts[1] in ("+",) else "".join(parts)
            if j in known1:
                return j
    # "大单小双"（无双组的 + 号，但明显是两个形态）
    if len(s) == 4 and s[:2] in known1 and s[2:] in known1:
        return s[:2] + "+" + s[2:]
    return ""


def _fetch_predict(sid):
    """实时取某算法的人话预测值。返回 (predict_raw, predictNbr) 或 (None, None)。"""
    now = time.time()
    with _LOCK:
        c = _VAL_CACHE.get(sid)
        if c and (now - c[0]) < _VAL_TTL:
            return c[1], c[2]
        n = _NEG_CACHE.get(sid)
        if n and (now - n[0]) < _NEG_TTL:
            return None, None
    try:
        import yu28_api as Y
        r = Y.get("/api/sf.json?id=%d" % int(sid), ttl=20)
        d = r.get("data") if r.get("ok") else None
        if isinstance(d, dict) and d.get("predict"):
            pv = str(d.get("predict"))
            nb = str(d.get("predictNbr") or "")
            with _LOCK:
                _VAL_CACHE[sid] = (now, pv, nb)
            return pv, nb
    except Exception:
        pass
    with _LOCK:
        _NEG_CACHE[sid] = (now, None, None)
    return None, None


def pairs_of(sid):
    """yu28 算法 → [(本地position, 杀值串)]。取不到返回 []。"""
    raw, _nb = _fetch_predict(sid)
    if not raw:
        return []
    # 先把 yu28 的原文规范化成本地杀值串（"杀大单"→"大单"、"小+单"→"小单"）
    norm = _norm_predict(raw)
    if not norm:
        return []
    # 该算法的分类决定了它能给哪些 position 用
    cat = _cat_of(sid)
    return _pairs_for(norm, cat)


def _cat_of(sid):
    """查某算法的 category（带缓存，走 yu28 的算法列表）。"""
    key = "cat:%d" % int(sid)
    now = time.time()
    with _LOCK:
        c = _VAL_CACHE.get(key)
        if c and (now - c[0]) < 300:
            return c[1]
    cat = ""
    try:
        import yu28_api as Y
        # 用分类枚举 + 关键词回退，避免全量拉 11180 条
        for _cat in ("kill_group", "combo_predict", "big_small",
                     "odd_even", "double_group"):
            r = Y.get("/api/dt.json?pageSize=50&category=%s" % _cat, ttl=180)
            for it in ((r.get("data") or {}).get("items") or []):
                if int(it.get("id") or 0) == int(sid):
                    cat = _cat
                    break
            if cat:
                break
    except Exception:
        cat = ""
    with _LOCK:
        _VAL_CACHE[key] = (now, cat, "")
    return cat


def _pairs_for(raw, cat):
    """给定 predict 原文与分类，算出可用的 (position, 杀值) 列表。"""
    out = []
    # 双组形态（含 + 且两段都是完整形态）→ 只能用于 group_combo2
    if "+" in raw:
        parts = [p for p in raw.split("+") if p]
        if len(parts) == 2 and all(len(p) == 2 for p in parts):
            ks = [p for p in parts if p in _POS_CANDS["group_combo2"]]
            if len(set(ks)) == 2:
                return [("group_combo2", "+".join(v for v in _POS_CANDS["group_combo2"] if v not in ks))] if cat == "double_group" else [("group_combo2", "+".join(ks))]
    if cat == "kill_group":
        # 「杀大单」是一个完整的组杀值
        if len(raw) == 2 and raw in _POS_CANDS["group_combo"]:
            return [("group_combo", raw)]
        if len(raw) == 3 and raw[:2] in ("大单", "大双", "小单", "小双") \
                and raw[2] in ("大", "小"):
            pass
        if len(raw) in (1, 2):
            for pos in ("group_bs", "group_oe", "group_combo"):
                if raw in _POS_CANDS.get(pos, ()):
                    out.append((pos, raw))
            return out
    if cat == "combo_predict":
        if raw in _POS_CANDS["group_combo"]:
            return [("group_combo", raw)]
    if cat == "big_small":
        if raw in _POS_CANDS["group_bs"]:
            return [("group_bs", raw)]
    if cat == "odd_even":
        if raw in _POS_CANDS["group_oe"]:
            return [("group_oe", raw)]
    if cat == "double_group":
        if "+" in raw:
            ks = [p for p in raw.split("+") if p in _POS_CANDS["group_combo2"]]
            if len(set(ks)) == 2:
                return [("group_combo2", "+".join(v for v in _POS_CANDS["group_combo2"] if v not in ks))] if cat == "double_group" else [("group_combo2", "+".join(ks))]
    # 分类缺失时按值本身兜底推断
    if not out:
        for pos in ("group_bs", "group_oe", "group_combo"):
            if raw in _POS_CANDS.get(pos, ()):
                out.append((pos, raw))
    return out


def kill_of(algo, position):
    """与 bet_store.kill_of 同形的取值口：yu28 算法在本地某 position 的杀值。

    返回杀值串（如 "大单" / "大单+小双"），取不到返回 None。
    """
    sid = parse_key(algo)
    if sid is None:
        return None
    for pos, val in pairs_of(sid):
        if pos == position:
            return val
    return None


# ---------------------------------------------------------------------------
# 给报数/引擎用的算法目录（追加到自定义算法区块末尾）
# ---------------------------------------------------------------------------
def _fav_yu28_keys():
    """【mk263】当前用户收藏的「与28算法」key 集合。

    收藏数据在 algo_fav（每用户一份），key 形如 "y28:123"。
    只取 source="yu28" 或 key 以 "y28:" 开头的条目。
    取不到时返回空集合。
    """
    try:
        import algo_fav as AF
        import user_ctx as _uc2
        try:
            u = _uc2.get_current()
        except Exception:
            u = None
        if not u:
            return set()
        out = set()
        for x in (AF.load(u) or []):
            if not isinstance(x, dict):
                continue
            k = str(x.get("key") or "").strip()
            if not k:
                continue
            _src = str(x.get("source") or "")
            # 【mk276】兼容两种历史格式：
            #   y28:6308    （新格式，algoKey）
            #   yu28_6308   （旧格式，position）
            if _src == "yu28" or k.startswith("y28:") or k.startswith("yu28_"):
                # 统一归一化成冒号格式
                if k.startswith("yu28_"):
                    _sid = k[len("yu28_"):]
                    if _sid.isdigit():
                        k = "y28:" + _sid
                out.add(k)
        return out
    except Exception:
        return set()


def algo_options(limit=30, min_hit20=0.7, position=None):
    """反悔器：把 yu28 里「近 20 期命中率达标」的算法列成下拉选项。

    只列**能下注**的分类（有 predict 的），避免用户选了却拿不到值。
    【mk172】新增 position 参数：若指定（如 "group_combo2"），只返回能给该 position 用的算法。
    返回 [{"key": "y28:123", "label": "与28·组合3985（20/20）", "group": "yu28"}]
    """
    usable = ("kill_group", "combo_predict", "big_small", "odd_even", "double_group")
    out = []
    _fav_y28 = _fav_yu28_keys()   # 【mk263】收藏的与28算法集合
    try:
        import yu28_api as Y
    except Exception:
        return out
    for cat in usable:
        try:
            r = Y.get("/api/dt.json?pageSize=%d&category=%s&sort=rate20_desc" % (
                max(1, min(50, int(limit))), cat), ttl=180)
        except Exception:
            continue
        d = r.get("data") or {}
        for it in (d.get("items") or []):
            sid = int(it.get("id") or 0)
            if not sid:
                continue
            h20 = _hit_ratio(it.get("hit20"))
            if h20 is not None and h20 < min_hit20:
                continue
            # Filter by declared category, not N remote prediction requests per menu.
            allowed = {"group_bs": ("big_small",), "group_oe": ("odd_even",),
                       "group_combo": ("kill_group", "combo_predict"),
                       "group_combo2": ("double_group",), "group_dual": ("double_group",)}
            if position and cat not in allowed.get(position, ()):
                continue
            _k = make_key(sid)
            # 【mk263】只列收藏过的与28算法（没收藏就一个都不列）
            if _k not in _fav_y28:
                continue
            out.append({
                "key": _k,
                "label": "与28·%s（%s）" % (it.get("name") or sid, it.get("hit20") or "-"),
                "group": "yu28",
                "category": cat,
                "posLabel": CAT_POS_LABEL.get(cat, ""),
            })

    # 【mk279】与28 已隐藏：直接返回空列表
    if True:
        return []
    # 【mk263b】收藏的与28算法必须始终可见：
    #   上面只拉了「命中率达标 + 排名靠前」的，收藏的如果掉出去就选不到。
    #   这里把还没加进来的收藏项逐个补齐（不看命中率）。
    try:
        _have = set(x.get("key") for x in out)
        _missing = [k for k in _fav_y28 if k not in _have]
        # 【mk277】补齐时也要按维度过滤：
        #   收藏的 y28:7148 是 kill_group（组合盘），不能塞进大小/单双。
        _allowed_cats = {
            "group_bs": ("big_small",),
            "group_oe": ("odd_even",),
            "group_combo": ("kill_group", "combo_predict"),
            "group_combo2": ("double_group",),
            "group_dual": ("double_group",),
        }.get(position, None)
        for _k in _missing:
            _sid = 0
            try:
                _sid = int(str(_k).split(":", 1)[1])
            except Exception:
                _sid = 0
            _nm, _cat = "", ""
            if _sid:
                try:
                    import yu28_api as _Y2
                    _d = _Y2.algo_detail(_sid)
                    if _d.get("ok"):
                        _it = _d.get("item") or _d.get("data") or {}
                        _nm = str(_it.get("name") or "")
                        _cat = str(_it.get("category") or "")
                except Exception:
                    pass
            # 【mk277】维度不匹配就跳过
            if position and _allowed_cats is not None and _cat not in _allowed_cats:
                continue
            out.append({
                "key": _k,
                "label": "与28·%s（已收藏）" % (_nm or _k),
                "group": "yu28",
                "category": _cat,
                "posLabel": CAT_POS_LABEL.get(_cat, ""),
            })
    except Exception:
        pass
    return out


def _hit_ratio(s):
    """'20/20' → 1.0 ; '14/20' → 0.7 ; 解析失败 → None"""
    try:
        a, b = str(s).split("/")
        b = float(b)
        return (float(a) / b) if b else None
    except Exception:
        return None


def debug():
    print("PREFIX =", PREFIX)
    print("CAT_POS =", CAT_POS)
    print()
    print("规范化测试：")
    for s in ("大", "单", "大单", "杀大单", "小+单", "大单+小双",
              "大一", "", "小双", "杀大双"):
        print("   %-12r → %r" % (s, _norm_predict(s)))
    print()
    print("可选算法（前 10）：")
    for a in algo_options(limit=10)[:10]:
        print("   ", a)


if __name__ == "__main__":
    debug()