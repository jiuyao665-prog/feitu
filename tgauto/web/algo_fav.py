# -*- coding: utf-8 -*-
"""algo_fav.py —— 算法大厅收藏（mk257 新建）

api.py 的 /api/rkill/fav 一直在调用本模块，但文件从未存在过，
导致「收藏」按钮点了必然报「收藏模块加载失败」。这里补齐。

对外接口（与 api.py 调用签名严格一致）：
    load(username)                      -> list[dict]
    keys_of(username)                   -> set[str]
    add(username, key, label, dim, category, source, positions) -> (bool, str)
    remove(username, key)               -> (bool, str)
    toggle(username, key, ...)          -> (bool, str)

存储：每用户一份 data/users/<用户名>/algo_fav.json
结构：{"items": [{"key","label","dim","category","source","positions","at"}]}
写入：.tmp + os.replace 原子写，权限 600
"""
import json
import os
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

try:
    import user_ctx as _uc
except Exception:
    _uc = None


def _store_path(username):
    """优先走 user_ctx（与其它 *_store 一致），否则退回 data/users/<用户名>/"""
    if _uc is not None:
        try:
            return _uc.path_of("algo_fav.json")
        except Exception:
            pass
    return os.path.join(HERE, "data", "users", str(username), "algo_fav.json")


def _load_raw(username):
    fp = _store_path(username)
    if not os.path.exists(fp):
        return {"items": []}
    try:
        with open(fp, "r", encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return {"items": []}
        if not isinstance(d.get("items"), list):
            d["items"] = []
        return d
    except Exception:
        return {"items": []}


def _save_raw(username, d):
    fp = _store_path(username)
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    try:
        os.chmod(tmp, 0o600)
    except Exception:
        pass
    os.replace(tmp, fp)


def load(username):
    """返回该用户收藏的算法列表（新的在前）"""
    if not username:
        return []
    with _LOCK:
        d = _load_raw(username)
    items = [x for x in d.get("items", []) if isinstance(x, dict) and x.get("key")]
    items.sort(key=lambda x: x.get("at") or 0, reverse=True)
    return items


def keys_of(username):
    """返回该用户收藏的算法 key 集合（前端用来点亮星标）"""
    return set(x.get("key") for x in load(username) if x.get("key"))


def add(username, key, label=None, dim=None, category=None,
        source=None, positions=None):
    """收藏一个算法。已存在则更新元信息。返回 (ok, msg)"""
    key = str(key or "").strip()
    if not username:
        return False, "未登录"
    if not key:
        return False, "缺少算法标识"
    with _LOCK:
        d = _load_raw(username)
        items = d.setdefault("items", [])
        for it in items:
            if it.get("key") == key:
                # 已收藏：刷新元信息，不重复插入
                if label:
                    it["label"] = label
                if dim:
                    it["dim"] = dim
                if category:
                    it["category"] = category
                if source:
                    it["source"] = source
                if positions is not None:
                    it["positions"] = positions
                _save_raw(username, d)
                return True, "已收藏"
        items.append({
            "key": key,
            "label": label or key,
            "dim": dim or "",
            "category": category or "",
            "source": source or "",
            "positions": positions if positions is not None else [],
            "at": int(time.time()),
        })
        _save_raw(username, d)
    return True, "已收藏"


def remove(username, key):
    """取消收藏。返回 (ok, msg)"""
    key = str(key or "").strip()
    if not username:
        return False, "未登录"
    if not key:
        return False, "缺少算法标识"
    with _LOCK:
        d = _load_raw(username)
        items = d.get("items", [])
        n = len(items)
        d["items"] = [x for x in items if x.get("key") != key]
        if len(d["items"]) == n:
            return False, "未收藏该算法"
        _save_raw(username, d)
    return True, "已取消收藏"


def toggle(username, key, label=None, dim=None, category=None,
           source=None, positions=None):
    """切换收藏状态。返回 (ok, msg)"""
    if key in keys_of(username):
        return remove(username, key)
    return add(username, key, label, dim, category, source, positions)


def clear(username):
    """清空该用户全部收藏"""
    if not username:
        return False, "未登录"
    with _LOCK:
        _save_raw(username, {"items": []})
    return True, "已清空"


def stats(username):
    """收藏统计：总数 + 按维度分组"""
    items = load(username)
    by_dim = {}
    for x in items:
        d = x.get("dim") or "未分类"
        by_dim[d] = by_dim.get(d, 0) + 1
    return {"total": len(items), "by_dim": by_dim}