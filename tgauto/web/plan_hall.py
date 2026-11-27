# -*- coding: utf-8 -*-
"""plan_hall.py —— 计划大厅（ABC 等预测计划 → 算法大厅展示 / 可跟用）

数据来源：ft-28.com 计划大厅快照（plan_hall_data.json）
  结构：data.data.period_1 = [ {position,label,series,plans:[{planName,prediction,
        zg,winnum,curLz,curLg,awardRate,todayMaxLz,todayMaxLg,histMaxLz,histMaxLg}]} ]

语义（对齐站点）：
  prediction  本期预测内容（如「小单」「3」「368」= 杀码/单双/大小/不定位）
  awardRate   历史命中率（%）
  curLg       当前连中；curLz 当前连挂
  todayMaxLz / histMaxLz   今日/历史最大连挂（风险评估）
  zg          -1=未结算
"""
import json
import os
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(_HERE, "plan_hall_data.json")

SERIES_LABEL = {
    "combo_kill": "组合杀码",
    "odd_even": "球单双",
    "big_small": "球大小",
    "abc_unfixed": "ABC不定位",
    "a_kill": "A球杀码",
    "b_kill": "B球杀码",
    "c_kill": "C球杀码",
}

SERIES_DESC = {
    "combo_kill": ("组合杀码", "杀的组合形态（如「小单」意即小单不开），可用于排除"),
    "odd_even": ("单双预测", "直接猜该位置单/双"),
    "big_small": ("大小预测", "直接猜该位置大/小"),
    "abc_unfixed": ("ABC 不定位", "三位中开出其中指定数字即为命中，如「368」"),
    "a_kill": ("A 球杀码", "预测 A 位不会开出的数字，如「3」「34」"),
    "b_kill": ("B 球杀码", "预测 B 位不会开出的数字"),
    "c_kill": ("C 球杀码", "预测 C 位不会开出的数字"),
}

_cache = {"ts": 0, "data": None, "mtime": 0}
_TTL = 60


def _read():
    try:
        with open(DATA, encoding="utf-8") as f:
            j = json.load(f)
        return (j.get("data") or {}).get("data") or {}
    except Exception:
        return {}


def _mtime():
    try:
        return os.path.getmtime(DATA)
    except Exception:
        return 0.0


def positions():
    """位置目录（不含 plans，轻量）

    【mk169 性能修复】原来这里直接走 _read()，每次请求都全量解析 778KB JSON
    （实测 11~15ms/次）。改为走 load_all() 的 TTL 缓存 → 首次之后 <1ms。
    """
    out = []
    for pk, arr in (load_all() or {}).items():
        for it in (arr or []):
            out.append({"position": it.get("position"), "label": it.get("label"),
                        "series": it.get("series"),
                        "seriesLabel": SERIES_LABEL.get(it.get("series"), it.get("series")),
                        "count": len(it.get("plans") or [])})
    return out


def load_all(force=False):
    """全量计划数据（带 TTL 缓存 + 文件 mtime 失效）。

    【mk169 性能修复】原实现只看 TTL；改为「TTL + mtime 双判」，
    并让 positions()/catalog() 也走这里（原先每次请求都全量解析 778KB JSON）。
    """
    now = time.time()
    mt = _mtime()
    if (not force) and _cache["data"] is not None and _cache["mtime"] == mt \
            and (now - _cache["ts"] < _TTL):
        return _cache["data"]
    d = _read()
    _cache["data"] = d
    _cache["ts"] = now
    _cache["mtime"] = mt
    return d


def clear_cache():
    """数据文件被重写后主动失效（供导入/刷新脚本调用）。"""
    _cache["data"] = None
    _cache["ts"] = 0
    _cache["mtime"] = 0


def query(position=None, series=None, kw=None, min_rate=None,
          sort="rate", limit=100, offset=0):
    """按位置/系列/关键词/最低命中率筛计划。sort: rate|lg|lz|hist"""
    d = load_all()
    rows = []
    for pk, arr in (d or {}).items():
        for it in (arr or []):
            pos = it.get("position")
            ser = it.get("series")
            if position and pos != position:
                continue
            if series and ser != series:
                continue
            for p in (it.get("plans") or []):
                if kw and kw not in str(p.get("prediction") or ""):
                    continue
                try:
                    rate = float(p.get("awardRate") or 0)
                except Exception:
                    rate = 0.0
                if min_rate is not None and rate < float(min_rate):
                    continue
                rows.append({
                    "position": pos, "label": it.get("label"), "series": ser,
                    "seriesLabel": SERIES_LABEL.get(ser, ser),
                    "planName": p.get("planName"),
                    "prediction": p.get("prediction"),
                    "zg": p.get("zg"),
                    "awardRate": rate,
                    "curLg": int(p.get("curLg") or 0),
                    "curLz": int(p.get("curLz") or 0),
                    "todayMaxLz": int(p.get("todayMaxLz") or 0),
                    "todayMaxLg": int(p.get("todayMaxLg") or 0),
                    "histMaxLz": int(p.get("histMaxLz") or 0),
                    "histMaxLg": int(p.get("histMaxLg") or 0),
                })
    key = {"rate": lambda x: (-x["awardRate"], x["curLz"]),
           "lg": lambda x: (-x["curLg"], -x["awardRate"]),
           "lz": lambda x: (x["curLz"], -x["awardRate"]),
           "hist": lambda x: (-x["histMaxLg"], -x["awardRate"])}
    rows.sort(key=key.get(sort, key["rate"]))
    total = len(rows)
    return {"total": total, "list": rows[offset:offset + limit],
            "series": [{"key": k, "label": v,
                        "desc": (SERIES_DESC.get(k) or ("", ""))[1],
                        "count": sum(1 for x in positions() if x["series"] == k)}
                       for k, v in SERIES_LABEL.items()]}


def top(limit=20, min_rate=60):
    """按位置取命中率最高的计划（算法大厅首屏用）"""
    d = load_all()
    out = []
    for pk, arr in (d or {}).items():
        for it in (arr or []):
            best = None
            for p in (it.get("plans") or []):
                try:
                    r = float(p.get("awardRate") or 0)
                except Exception:
                    r = 0.0
                if r < min_rate:
                    continue
                if best is None or r > best["awardRate"] or (
                        r == best["awardRate"] and int(p.get("curLg") or 0) > best["curLg"]):
                    best = {"planName": p.get("planName"), "prediction": p.get("prediction"),
                            "awardRate": r, "curLg": int(p.get("curLg") or 0),
                            "curLz": int(p.get("curLz") or 0),
                            "histMaxLz": int(p.get("histMaxLz") or 0),
                            "todayMaxLz": int(p.get("todayMaxLz") or 0)}
            if best:
                best.update({"position": it.get("position"), "label": it.get("label"),
                             "series": it.get("series"),
                             "seriesLabel": SERIES_LABEL.get(it.get("series"), it.get("series"))})
                out.append(best)
    out.sort(key=lambda x: -x["awardRate"])
    return out[:limit]


CATALOG_ORDER = ("big_small", "odd_even", "abc_unfixed", "combo_kill",
                 "a_kill", "b_kill", "c_kill")

PICK_SORTS = [
    {"key": "rate", "label": "胜率最高"},
    {"key": "lg", "label": "当前连中最高"},
    {"key": "lz", "label": "当前连挂最低"},
    {"key": "histlg", "label": "历史最长连中"},
]


def catalog():
    """系列 -> 玩法(位置) 两级目录（前端下拉用）"""
    ps = positions()
    out = []
    for ser in CATALOG_ORDER:
        items = [{"position": x["position"], "label": x["label"], "count": x["count"]}
                 for x in ps if x["series"] == ser]
        if not items:
            continue
        items.sort(key=lambda x: (len(x["label"]), x["label"], x["position"]))
        out.append({"key": ser, "label": SERIES_LABEL.get(ser, ser),
                    "desc": (SERIES_DESC.get(ser) or ("", ""))[1],
                    "positions": items})
    return out


_PICK_KEY = {
    "lg": lambda r: (r["curLg"], r["awardRate"]),
    "lz": lambda r: (-r["curLz"], r["awardRate"]),
    "histlg": lambda r: (r["histMaxLg"], r["awardRate"]),
    "rate": lambda r: (r["awardRate"], r["curLg"]),
}


def pick(position, sort="rate", min_rate=None):
    """在指定玩法(位置)里按筛选方式取一条计划"""
    if not position:
        return None
    key = _PICK_KEY.get(sort, _PICK_KEY["rate"])
    d = load_all()
    best = None
    for pk, arr in (d or {}).items():
        for it in (arr or []):
            if it.get("position") != position:
                continue
            for p in (it.get("plans") or []):
                try:
                    rate = float(p.get("awardRate") or 0)
                except Exception:
                    rate = 0.0
                if min_rate is not None and rate < float(min_rate):
                    continue
                row = {
                    "position": position, "label": it.get("label"),
                    "series": it.get("series"),
                    "seriesLabel": SERIES_LABEL.get(it.get("series"), it.get("series")),
                    "planName": p.get("planName"), "prediction": p.get("prediction"),
                    "awardRate": rate,
                    "curLg": int(p.get("curLg") or 0), "curLz": int(p.get("curLz") or 0),
                    "todayMaxLz": int(p.get("todayMaxLz") or 0),
                    "todayMaxLg": int(p.get("todayMaxLg") or 0),
                    "histMaxLz": int(p.get("histMaxLz") or 0),
                    "histMaxLg": int(p.get("histMaxLg") or 0),
                }
                if best is None or key(row) > key(best):
                    best = row
    return best


def to_play_spec(row):
    """计划 -> 自定义玩法规格 {kind, items, note}；杀码按「覆盖其余码」处理"""
    if not row:
        return {"kind": "custom", "items": [], "note": "未取到计划"}
    ser = str(row.get("series") or "")
    pos = str(row.get("position") or "")
    pred = str(row.get("prediction") or "").strip()
    label = row.get("label") or pos

    if ser in ("a_kill", "b_kill", "c_kill"):
        ball = {"a_kill": "A", "b_kill": "B", "c_kill": "C"}[ser]
        nums = [c for c in pred if c.isdigit()]
        cover = [n for n in "0123456789" if n not in nums]
        return {"kind": "ballnum",
                "items": [{"content": "%s%s" % (ball, n)} for n in cover],
                "note": "%s 杀 %s → 覆盖 %s 位 %s（%d 码）" % (
                    label, ",".join(nums) or "-", ball, "".join(cover), len(cover))}

    if ser == "odd_even":
        if pos.startswith("special"):
            return {"kind": "base", "items": [{"content": pred}],
                    "note": "特码单双 → 「%s」（按和值单双）" % pred}
        ball = pos[:1].upper()
        return {"kind": "balloe", "items": [{"content": "%s%s" % (ball, pred)}],
                "note": "%s → %s%s" % (label, ball, pred)}

    if ser == "big_small":
        if pos.startswith("special"):
            return {"kind": "base", "items": [{"content": pred}],
                    "note": "特码大小 → 「%s」（按和值大小）" % pred}
        ball = pos[:1].upper()
        return {"kind": "ballsize", "items": [{"content": "%s%s" % (ball, pred)}],
                "note": "%s → %s%s" % (label, ball, pred)}

    if ser == "abc_unfixed":
        return {"kind": "custom", "items": [],
                "note": "ABC 不定位（%s）需平台专用玩法，暂不能自动填单" % pred}

    if ser == "combo_kill":
        return {"kind": "custom", "items": [],
                "note": "组合杀码（杀 %s）为排除型，暂不能自动填单" % pred}

    return {"kind": "custom", "items": [], "note": "该系列暂未支持自动填单"}


KILL_SERIES = ("a_kill", "b_kill", "c_kill")


def best_by_position(series_list=None, min_rate=None):
    """每个位置只留「胜率最高」的一条计划。

    - 只在【同一位置内部】比较（杀1码和杀5码命中率天然不同，跨位置比没意义）
    - 并列时取：连中更高 -> 连挂更低
    - series_list 默认 = A/B/C 杀码（即 A-C 杀1-5 共 15 个位置）
    """
    if series_list is None:
        series_list = KILL_SERIES
    d = load_all()
    out = []
    for pk, arr in (d or {}).items():
        for it in (arr or []):
            ser = it.get("series")
            if ser not in series_list:
                continue
            best = None
            for p in (it.get("plans") or []):
                try:
                    rate = float(p.get("awardRate") or 0)
                except Exception:
                    rate = 0.0
                if min_rate is not None and rate < float(min_rate):
                    continue
                lg = int(p.get("curLg") or 0)
                lz = int(p.get("curLz") or 0)
                cand = {
                    "planName": p.get("planName"), "prediction": p.get("prediction"),
                    "awardRate": rate, "curLg": lg, "curLz": lz,
                    "todayMaxLz": int(p.get("todayMaxLz") or 0),
                    "todayMaxLg": int(p.get("todayMaxLg") or 0),
                    "histMaxLz": int(p.get("histMaxLz") or 0),
                    "histMaxLg": int(p.get("histMaxLg") or 0),
                }
                if best is None:
                    best = cand
                elif (cand["awardRate"] > best["awardRate"]
                      or (cand["awardRate"] == best["awardRate"] and cand["curLg"] > best["curLg"])
                      or (cand["awardRate"] == best["awardRate"] and cand["curLg"] == best["curLg"]
                          and cand["curLz"] < best["curLz"])):
                    best = cand
            if best:
                best.update({
                    "position": it.get("position"), "label": it.get("label"),
                    "series": ser, "seriesLabel": SERIES_LABEL.get(ser, ser),
                    "plansInPosition": len(it.get("plans") or []),
                })
                out.append(best)

    order = {"a_kill": 0, "b_kill": 1, "c_kill": 2}

    def _k(x):
        pos = str(x.get("position") or "")
        try:
            idx = int(pos.rsplit("_", 1)[-1])
        except Exception:
            idx = 99
        return (order.get(x.get("series"), 9), idx)

    out.sort(key=_k)
    return out


def to_hit_spec(row):
    """把一条计划转成投注规格（为「用它下注」预留；此处只做映射不下注）。"""
    ser = row.get("series")
    pred = str(row.get("prediction") or "")
    if ser in ("odd_even", "big_small"):
        return {"kind": "base", "items": [{"content": pred, "amount": 100}],
                "note": "该位置%s预测：%s" % (row.get("label"), pred)}
    if ser in ("a_kill", "b_kill", "c_kill"):
        pos = ser[0].upper()
        nums = [c for c in pred if c.isdigit()]
        covers = [n for n in "0123456789" if n not in nums]
        return {"kind": "ballnum",
                "items": [{"content": "%s%s" % (pos, n), "amount": 100} for n in covers],
                "note": "杀 %s 位 %s，即覆盖其余 %d 码" % (pos, ",".join(nums), len(covers))}
    if ser == "abc_unfixed":
        return {"kind": "custom", "items": [], "note": "ABC 不定位需平台专用玩法，暂只展示"}
    if ser == "combo_kill":
        return {"kind": "combo", "items": [], "note": "组合杀码为排除型，暂只展示"}
    return {"kind": "custom", "items": [], "note": "该系列暂未支持一键下注"}


if __name__ == "__main__":
    ps = positions()
    print("位置数:", len(ps))
    r = query(sort="rate", limit=5)
    print("总计划:", r["total"])
    for x in r["list"]:
        print("  %-14s %-6s 预测=%-6s 命中=%.0f%% 连中=%d 连挂=%d" % (
            x["label"], x["planName"], x["prediction"], x["awardRate"], x["curLg"], x["curLz"]))
    print("\nTOP:")
    for x in top(8):
        print("  %-14s %-6s %-6s %.0f%%" % (x["label"], x["planName"], x["prediction"], x["awardRate"]))
    print("\n=== 杀码每位置最优（15 条）===")
    for x in best_by_position():
        print("  %-12s %-8s 杀=%-6s 胜率=%.0f%% 连中=%d 连挂=%d/%d" % (
            x["label"], x["planName"], x["prediction"], x["awardRate"],
            x["curLg"], x["curLz"], x["histMaxLz"]))