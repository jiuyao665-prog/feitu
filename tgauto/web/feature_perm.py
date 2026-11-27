#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""feature_perm.py —— 【mk169】新功能特批权限（默认全关，只有管理员后台点开才可用）

用户要求（原文）：
    「这个功能不要让所有用户能使用，只有那些特定用户才可以使用，
      重新开放管理员后台，只有管理员后台指定的用户可以使用这个功能」
    「不要让所有用户可以使用，只有管理员后台想让谁用谁就能用，
      其他用户保持不变，这些新功能只有管理员后台特批用户才可以使用」

设计：
  * 文件 feature_perm.json（与 admins.json 同级、全局共享，不按用户隔离）
  * 结构： {feature: ["username1", "username2", ...]}
  * **默认空 = 所有用户都没有这些新功能**，老功能完全不受影响
  * 主站只读；只有独立管理后台（admin_site.py）能改

功能键：
  report_dual          —— 自动报数·双组格式（带预测和值 / 🈵 特码）
  report_restart_delay —— 自动报数·重开间隔（隔 N 分钟重开）
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

# 与 admins.json 保持同一目录（线上 = /opt/n28/tgauto/web/；本地 = tgauto/web/）
#
# 【mk169 修复】原来的推导读的是 `_uc.DATA_DIR`，但 user_ctx 里没有这个属性
#   （它叫 USERS_DIR）→ getattr 拿到 None → 回落 _HERE。
#   后果：TGAUTO_USERDATA_DIR 隔离对权限文件**完全无效**，
#   测试会把授权直接写进真实的 web/feature_perm.json，污染线上数据（已发生）。
#   修法：**默认位置保持不变**（_HERE，与既有的 admins.json 同级），
#   只在显式给了 TGAUTO_USERDATA_DIR 时才重定向——这样测试隔离生效、线上零变化。
_DATA_DIR = os.environ.get("TGAUTO_USERDATA_DIR") or _HERE
if not _DATA_DIR:
    _DATA_DIR = _HERE

FEATURES = [
    ("report_dual", "自动报数·双组格式", "双组形态 + 预测和值（🕰️/🀄/🍉/🈵）"),
    ("report_restart_delay", "自动报数·重开间隔", "报满 N 期或两连挂后，隔指定分钟数再重开"),
    ("service_notice", "服务通知", "接收并查看 Telegram 官方服务通知（777000）"),
]
FEATURE_KEYS = [k for k, _a, _b in FEATURES]


def _file():
    return os.path.join(_DATA_DIR, "feature_perm.json")


def _load():
    p = _file()
    d = {}
    try:
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                d = json.load(f) or {}
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    # 归一：键必须是已知功能，值必须是去重后的字符串列表
    out = {}
    for k in FEATURE_KEYS:
        v = d.get(k)
        if isinstance(v, list):
            out[k] = [str(x) for x in v if str(x).strip()]
        elif isinstance(v, dict):          # 兼容 {user: true} 形式
            out[k] = [str(u) for u, on in v.items() if on]
        else:
            out[k] = []
    return out


def _save(d):
    p = _file()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return d


def all_perm():
    """返回全部功能的特批名单：{feature: [user, ...]}"""
    with _LOCK:
        return _load()


DEFAULT_OPEN = ()   # 定时消息已下线，暂无默认开放的功能


def is_allowed(username, feature):
    """该用户是否有该功能权限。

    - DEFAULT_OPEN 里的功能：只要登录就给（无需特批）
    - 其余功能：**默认 False**（未特批一律不可用）
    """
    u = str(username or "").strip()
    if not u or feature not in FEATURE_KEYS:
        return False
    if feature in DEFAULT_OPEN:
        return True
    with _LOCK:
        return u in (_load().get(feature) or [])


def allowed_features(username):
    """该用户被特批的功能列表。"""
    u = str(username or "").strip()
    if not u:
        return []
    with _LOCK:
        d = _load()
    return [k for k in FEATURE_KEYS if u in (d.get(k) or [])]


def grant(username, feature):
    u = str(username or "").strip()
    if not u:
        return False, "请指定用户名"
    if feature not in FEATURE_KEYS:
        return False, "未知功能: %s" % feature
    with _LOCK:
        d = _load()
        lst = d.get(feature) or []
        if u not in lst:
            lst.append(u)
        d[feature] = lst
        _save(d)
    return True, "已授权 %s → %s" % (u, feature)


def revoke(username, feature):
    u = str(username or "").strip()
    if feature not in FEATURE_KEYS:
        return False, "未知功能: %s" % feature
    with _LOCK:
        d = _load()
        lst = [x for x in (d.get(feature) or []) if x != u]
        d[feature] = lst
        _save(d)
    return True, "已取消 %s → %s" % (u, feature)


def set_feature(feature, usernames):
    """整体覆盖某功能的特批名单。"""
    if feature not in FEATURE_KEYS:
        return False, "未知功能: %s" % feature
    lst = []
    for x in (usernames or []):
        s = str(x or "").strip()
        if s and s not in lst:
            lst.append(s)
    with _LOCK:
        d = _load()
        d[feature] = lst
        _save(d)
    return True, "已更新 %s（%d 人）" % (feature, len(lst))


def view():
    """给管理后台用的完整视图。"""
    d = all_perm()
    return {
        "features": [{"key": k, "label": a, "desc": b,
                      "users": d.get(k) or []} for k, a, b in FEATURES],
        "file": _file(),
        "ts": int(time.time()),
    }