# -*- coding: utf-8 -*-
"""activity.py —— 用户活动追踪（mk441）

为什么需要它
------------
「清理 30 天没登录的用户」这个功能，前提是**能准确知道谁真的 30 天没动过**。

实测当前数据（2026-11-07）：
    · 465 个用户，只有 76 个有 last_login 字段
    · 389 个（84%）是空的 —— last_login 是后期才加的功能，老用户从没写过
    · 用户数据目录里，464 个是空目录，只有 2 个真有文件
    · 目录 mtime 被批量复制操作刷成了同一时刻，**不能当活动证据**

结论：以现有数据无法判断活跃度。按「last_login 为空」删，会一次删掉 84% 的人。

所以本模块负责「从现在开始」建立可信记录：
    users.json 里每个用户加两个字段
        last_active_at   最后一次「有实质操作」的时间
        active_src       最后一次是什么操作（login / engine / settings / ...）

触发点（由 api.py 调用）：
    touch(username, "login")    登录
    touch(username, "engine")   启停引擎
    touch(username, "settings") 改设置
    touch(username, "report")   改报数配置
    ...

设计要点：
    · **只写内存 + 标记脏，由调用方决定何时落盘**，
      避免每次操作都 fsync 整个 users.json（465 用户，每次都写全表很重）
    · 同一用户的写入做 10 秒节流，频繁操作不会反复改时间戳
    · 时间戳统一用 int(time.time())，与项目其它模块一致
"""
import time

# 节流：同一用户 10 秒内只更新一次，避免热路径频繁写
_THROTTLE_SEC = 10
_last_write = {}          # username -> ts


def touch(username, src="other", rec=None, force=False):
    """记录一次活动。

    参数:
        username : 用户名
        src      : 活动来源（login / engine / settings / report / chase / …）
        rec      : 用户记录 dict（传了就直接改它，避免重复查表）
        force    : True 时忽略节流

    返回:
        True  表示这次真的更新了时间戳（调用方可据此决定要不要落盘）
        False 表示被节流跳过，或用户不存在
    """
    u = str(username or "").strip()
    if not u:
        return False

    now = int(time.time())
    if not force:
        prev = _last_write.get(u) or 0
        if now - prev < _THROTTLE_SEC:
            return False

    if rec is None:
        try:
            import sys
            api = sys.modules.get("api")
            if api is not None:
                rec = (getattr(api, "USERS", None) or {}).get(u)
        except Exception:
            rec = None
    if not isinstance(rec, dict):
        return False

    rec["last_active_at"] = now
    rec["active_src"] = str(src or "other")[:24]
    _last_write[u] = now
    return True


def last_active_of(rec):
    """取一个用户的「最后活动时间」。

    优先级（取最大值，因为老数据字段可能缺失）：
        last_active_at  ← 新字段，最准
        last_login      ← 老字段
        login_logs[-1]  ← 更老的流水
        created_at      ← 兜底下限（注册也算一次活动）

    返回 (时间戳, 来源名)。完全没有记录时返回 (0, "none")。
    """
    if not isinstance(rec, dict):
        return 0, "none"
    cands = []

    def _add(v, name):
        try:
            n = int(v or 0)
            if n > 0:
                cands.append((n, name))
        except Exception:
            pass

    _add(rec.get("last_active_at"), "last_active_at")
    _add(rec.get("last_login"), "last_login")
    logs = rec.get("login_logs")
    if isinstance(logs, list) and logs:
        try:
            _add((logs[-1] or {}).get("ts"), "login_logs")
        except Exception:
            pass
    _add(rec.get("created_at"), "created_at")

    if not cands:
        return 0, "none"
    cands.sort(reverse=True)
    return cands[0][0], cands[0][1]


def fmt_ts(ts):
    if not ts:
        return "-"
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(int(ts)))


def days_since(ts):
    if not ts:
        return None
    return (time.time() - int(ts)) / 86400.0