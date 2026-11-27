#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""site_store.py —— 站点级配置存储（公告 / 开关 / 品牌 / 首页文案 …）

设计要点：
  * 独立于 users.json，存 sites.json，与 users.json 同级（服务器 /opt/n28/tgauto/web）
  * 原子写（写 .tmp 再 os.replace），避免并发写坏配置
  * 提供 get/set/patch 与字段白名单，前端传未知字段不会被落盘
  * 主站读它渲染公告；管理站写它
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()

try:
    import user_ctx as _uc
except Exception:
    _uc = None

_DATA_DIR = _HERE
try:
    if _uc is not None and getattr(_uc, "DATA_DIR", None):
        _DATA_DIR = os.path.dirname(_uc.DATA_DIR.rstrip("/")) or _HERE
except Exception:
    _DATA_DIR = _HERE


def _file():
    return os.path.join(_DATA_DIR, "sites.json")


# --------------------------------------------------------------------------
# 默认配置：字段即「管理后台能改的一切站点级内容」
# --------------------------------------------------------------------------
DEFAULT = {
    # ---- 品牌 / 首页 ----
    "site_name": "419FT 控制台",
    "slogan": "算法 预测 自动投注",
    "logo_text": "419FT",
    "footer_text": "",
    "contact": "",

    # ---- 公告 ----
    "announce_enabled": False,
    "announce_title": "",
    "announce_body": "",
    "announce_level": "info",      # info | warn | danger
    "announce_updated_at": 0,

    # ---- 功能开关 ----
    "register_open": True,          # 是否开放注册
    "login_open": True,             # 是否允许登录
    "redeem_open": True,            # 是否开放卡密兑换
    "engine_enabled": True,         # 是否允许用户启动引擎
    # 【mk237】免费模式总开关：关闭后所有用户强制 VIP 模式
    "free_mode_enabled": True,
    "maintenance_mode": False,      # 维护模式（非管理员一律拦）
    "maintenance_msg": "系统维护中，请稍后再试",

    # ---- 【mk440】疯狂的一天：指定日期全站免费 VIP ----
    #   free_day_enabled : 总开关
    #   free_dates       : 生效日期列表，格式 "YYYY-MM-DD"，可多个
    #   free_comp_hours  : 给「当天之前就已激活 VIP」用户的时长补偿（小时）
    #   注意 free_dates 是 list，_coerce 对 list 不认识，所以单独处理，
    #   见下方的 _COERCE_LIST / patch() 里的分支。
    "free_day_enabled": False,
    # 【mk440 护栏】自动补偿开关：默认关，需管理员显式打开才会
    #   在后台定时任务 / 用户登录时自动发补偿。
    #   关闭时只能手动点「立即结算」。
    "free_auto_comp": False,
    "free_dates": [],
    "free_comp_hours": 12,

    # ---- 注册 / 试用策略 ----
    "register_need_invite": False,  # 注册是否需要邀请码
    "trial_days": 0,                # 新用户赠送会员天数（0=不送）
    "default_balance": 0,           # 新用户初始余额

    # ---- 通知 / 提示 ----
    "notice_top": "",               # 全站顶部提示条
    "notice_top_enabled": False,

    # ---- 其它 ----
    "icp": "",
    "updated_at": 0,
}

# 只有这些字段允许被管理后台写入（白名单，防脏数据）
WRITABLE = set(DEFAULT.keys())

_STR_KEYS = {k for k, v in DEFAULT.items() if isinstance(v, str)}
_BOOL_KEYS = {k for k, v in DEFAULT.items() if isinstance(v, bool)}
_INT_KEYS = {k for k, v in DEFAULT.items() if isinstance(v, int) and not isinstance(v, bool)}
# announce_level 只允许枚举值
_ENUMS = {"announce_level": ("info", "warn", "danger")}


def _load():
    """读配置，缺字段用默认补齐（升级后旧文件也能用）。"""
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
    out = dict(DEFAULT)
    out.update({k: v for k, v in d.items() if k in DEFAULT})
    return out


def _save(d):
    p = _file()
    tmp = p + ".tmp"
    d = dict(d)
    d["updated_at"] = int(time.time())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return d


def get():
    with _LOCK:
        return _load()


def _coerce(key, val):
    """按默认值的类型做转换；类型不对就丢弃该字段（返回 None 表示不写）。"""
    # 【mk440】free_dates 是日期列表，单独处理：
    #   允许传 list，也允许传 "2026-11-20,2026-11-21" / 换行分隔的字符串，
    #   统一规范化成 ["YYYY-MM-DD", ...]，非法日期直接丢弃。
    if key == "free_dates":
        from datetime import datetime as _dt
        if isinstance(val, str):
            parts = val.replace(",", "\n").split("\n")
        elif isinstance(val, (list, tuple)):
            parts = list(val)
        else:
            return None
        out = []
        for x in parts:
            s = str(x or "").strip()
            if not s:
                continue
            try:
                _dt.strptime(s, "%Y-%m-%d")
            except Exception:
                continue           # 非法格式丢弃
            if s not in out:
                out.append(s)
        out.sort()
        return out[:120]           # 最多 120 个日期，防滥用
    if key in _ENUMS:
        v = str(val or "").strip()
        return v if v in _ENUMS[key] else None
    if key in _BOOL_KEYS:
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        s = str(val).strip().lower()
        if s in ("true", "1", "on", "yes"):
            return True
        if s in ("false", "0", "off", "no", ""):
            return False
        return None
    if key in _INT_KEYS:
        try:
            return int(float(val))
        except Exception:
            return None
    if key in _STR_KEYS:
        return str(val if val is not None else "")
    return None


def patch(data):
    """局部更新；只接受白名单字段。返回 (更新后的配置, 实际写入的字段名列表)。"""
    if not isinstance(data, dict):
        return get(), []
    with _LOCK:
        cur = _load()
        changed = []
        for k, v in data.items():
            if k not in WRITABLE:
                continue
            nv = _coerce(k, v)
            if nv is None:
                continue
            if cur.get(k) != nv:
                cur[k] = nv
                changed.append(k)
        if "announce_body" in changed or "announce_title" in changed:
            cur["announce_updated_at"] = int(time.time())
        if changed:
            cur = _save(cur)
        return cur, changed


def reset():
    with _LOCK:
        return _save(dict(DEFAULT))
