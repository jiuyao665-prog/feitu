# -*- coding: utf-8 -*-
"""hall_source.py —— 算法大厅数据源（纯本地算法）

原先这个模块还会把外站的「与28算法」并入大厅一起展示；
现在那批算法已整体下线，大厅只出本地算法（plan_hall_data.json 快照 +
random_kill 的本地杀组/杀号算法）。

保留本模块是为了不改动上层调用（api.py 里若干接口仍走 hall_source）：
    top() / positions() / catalog() / search() / status()
所有函数的 source 字段统一为 "local"，不会再出现 "merged"。
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
CFG = os.path.join(_HERE, "hall_source.json")   # 本地大厅配置

_LOCK = threading.RLock()

DEFAULTS = {
    "enabled": True,          # 保留字段（历史配置兼容，已无实际作用）
    "window": 20,             # 保留字段
    "sort": "rate20_desc",    # 保留字段
    "minRate": 0.0,           # 保留字段
    "pageSize": 30,           # 保留字段
}

# 契约里的排序列（写错会被 VALIDATION 拒绝 → 白名单挡一层）
SORT_WHITELIST = (
    "rate20_desc", "rate100_desc", "streak_desc", "miss_desc",
    "created_desc", "favorites_desc",
)

# 历史字段：与28 的分类目录（已下线，仅为兼容外部引用而保留）
CAT_ORDER = ("big_small", "odd_even", "combo_predict", "kill_group", "double_group")

CAT_DESC = {
    "big_small": "大小预测：猜开奖和值大/小",
    "odd_even": "单双预测：猜开奖和值单/双",
    "combo_predict": "组合预测：大小+单双组合形态",
    "kill_group": "杀组预测：给出不会开出的形态",
    "double_group": "双组预测：一次给出两组形态（如 大双,小双）",
}

SOURCE_LABEL = {"local": "本地算法"}


def _cfg_path():
    return CFG


def load_cfg():
    """读配置；文件不存在/损坏 → 用 DEFAULTS（绝不抛）。"""
    d = dict(DEFAULTS)
    try:
        with open(_cfg_path(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            for k in DEFAULTS:
                if k in raw:
                    d[k] = raw[k]
    except Exception:
        pass
    # 收敛取值，防手改配置注入异常
    try:
        d["window"] = 100 if int(d.get("window") or 20) == 100 else 20
    except Exception:
        d["window"] = 20
    if d.get("sort") not in SORT_WHITELIST:
        d["sort"] = "rate20_desc"
    try:
        d["minRate"] = float(d.get("minRate") or 0)
    except Exception:
        d["minRate"] = 0.0
    try:
        d["pageSize"] = max(1, min(50, int(d.get("pageSize") or 30)))
    except Exception:
        d["pageSize"] = 30
    d["enabled"] = bool(d.get("enabled"))
    return d


def save_cfg(patch=None):
    """原子写配置（.tmp + os.replace）。"""
    d = load_cfg()
    if isinstance(patch, dict):
        for k, v in patch.items():
            if k in DEFAULTS:
                d[k] = v
    try:
        tmp = _cfg_path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, _cfg_path())
        return True, "已保存"
    except Exception as e:
        return False, "写入失败: %r" % (e,)


# ---------------------------------------------------------------------------
# 两批数据源
# ---------------------------------------------------------------------------
def _local_top(limit, min_rate=60):
    """本地算法（你原有的 ft-28 快照）。"""
    try:
        import plan_hall as ph
        return [dict(x, source="local") for x in (ph.top(limit, min_rate) or [])]
    except Exception:
        return []


def top(limit=20, min_rate=60):
    """算法大厅首屏：只看本地算法。

    返回 (rows, meta)：
      rows  每行带 source（恒为 "local"）
      meta  {"local":n, "total":n, "source":"local", "error":str}
    """
    lim = max(1, int(limit or 20))
    loc = _local_top(lim, min_rate)
    return loc, {
        "local": len(loc), "total": len(loc),
        "source": "local", "error": "", "label": SOURCE_LABEL,
    }


def positions():
    """位置/分类目录 = 本地位置树。返回 (positions, series, meta)。"""
    import plan_hall as ph
    items = []
    for _it in ph.positions():
        _d = dict(_it)
        _d.setdefault("source", "local")
        items.append(_d)
    ser = [{"key": k, "label": v, "source": "local"}
           for k, v in ph.SERIES_LABEL.items()]
    return items, ser, {"source": "local", "error": ""}


def catalog():
    """两级目录：本地系列。"""
    import plan_hall as ph
    series = list(ph.catalog())
    for s in series:
        s.setdefault("source", "local")
    sorts = list(ph.PICK_SORTS)
    return {"series": series, "sorts": sorts, "source": "local", "error": ""}


def search(category=None, sort=None, window=None, page=1, page_size=20, q=None):
    """本地算法搜索（原与28 全量分页已下线，改为在本地计划库里过滤）。"""
    try:
        import plan_hall as ph
    except Exception as e:
        return {"ok": False, "error": "计划模块不可用: %r" % (e,), "list": []}
    try:
        ps = max(1, int(page_size or 20))
        pg = max(1, int(page or 1))
    except Exception:
        ps, pg = 20, 1
    rows = ph.query(series=category or None, kw=q or None,
                    sort="rate", limit=ps, offset=(pg - 1) * ps)
    items = (rows or {}).get("list") or []
    for x in items:
        if isinstance(x, dict):
            x.setdefault("source", "local")
    return {"ok": True, "error": "", "list": items,
            "total": (rows or {}).get("total") or len(items)}


def status():
    """状态：本地算法条数。"""
    c = load_cfg()
    out = {"cfg": c, "local": {"count": 0}, "source": "local",
           "label": SOURCE_LABEL}
    try:
        import plan_hall as ph
        out["local"]["count"] = len(ph.top(50, 60) or [])
    except Exception as e:
        out["local"]["error"] = "%r" % (e,)
    return out


def _debug():
    print("配置:", json.dumps(load_cfg(), ensure_ascii=False))
    print("状态:", json.dumps(status(), ensure_ascii=False))
    rows, meta = top(limit=5)
    print("meta:", json.dumps({k: v for k, v in meta.items() if k != "label"},
                              ensure_ascii=False))
    for x in rows:
        print("  %-10s %-16s %.1f%% 连中=%s 连挂=%s" % (
            x.get("seriesLabel"), str(x.get("planName"))[:16],
            float(x.get("awardRate") or 0), x.get("curLg"), x.get("curLz")))


if __name__ == "__main__":
    _debug()