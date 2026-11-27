# -*- coding: utf-8 -*-
"""
admin_api.py —— 管理员后台 API（挂载到主 app，不另起服务）

设计要点：
  * 所有接口统一走 require_admin：未登录 401 / 非管理员 403。
  * 用户改动用「读改写 + 落盘」的原子方式（api._save_users），避免并发覆盖。
  * 删除类操作只允许管理员（用户偏好：普通用户不能随意删东西）。
  * 不新增依赖，只用 api.py 已有的 USERS / CARDS / STATE / log 等设施。

挂载方式（api.py 末尾）：
    import admin_api
    admin_api.register(app)
"""
import time
from datetime import datetime, timedelta

from flask import request, jsonify


def _A():
    """取到「正在运行的那个 api 模块」。

    注意：api.py 是被 `python api.py` 直接启动的，此时它的模块名是 __main__，
    而不是 api。若这里写 `import api`，Python 会把 api.py 再加载一遍
    （那条路径又会执行 admin_api.register(app) → 无限递归）。
    因此优先从 sys.modules 里取已经加载好的模块。
    """
    import sys
    for _name in ("api", "__main__"):
        m = sys.modules.get(_name)
        if m is not None and hasattr(m, "USERS"):
            return m
    import api  # 兜底：被其它模块 import 时
    return api


# ---------------------------------------------------------------- 权限

def register(app):
    """把全部 /api/admin/* 路由注册到 app。"""

    def require_admin(fn):
        """必须先认证（拿到 request.username）再判管理员。

        装饰顺序很关键：@api.require_auth 在外层，它负责解析 token 并写入
        request.username；内层才做 is_admin 判定。若反过来（先判 admin 再认证），
        此时 request.username 还不存在，会把所有人都误判成 403 而不是 401。
        """
        from functools import wraps
        api = _A()

        @api.require_auth
        @wraps(fn)
        def wrapper(*a, **kw):
            u = api.USERS.get(getattr(request, "username", None))
            if not api._is_admin(u):
                api.log("越权访问管理员接口: %s" % getattr(request, "username", "?"), "warn")
                return jsonify({"code": 403, "msg": "无权限：仅管理员可访问"}), 403
            return fn(*a, **kw)
        return wrapper

    # ------------------------------------------------------------ 概览

    @app.route("/api/admin/overview", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_overview():
        api = _A()
        now = time.time()
        users = api.USERS or {}
        total = len(users)
        vip_alive = 0
        expired = 0
        for u in users.values():
            exp = u.get("vip_expire")
            if not exp:
                expired += 1
                continue
            try:
                if datetime.strptime(exp, "%Y-%m-%d") >= datetime.now():
                    vip_alive += 1
                else:
                    expired += 1
            except Exception:
                expired += 1
        cards = api.CARDS or {}
        card_unused = sum(1 for c in cards.values() if not c.get("used_by"))
        # 今日新增
        today0 = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        new_today = sum(1 for u in users.values() if int(u.get("created_at") or 0) >= today0)
        recs = api.STATE.get("records") or []
        return jsonify({"code": 0, "data": {
            "users_total": total,
            "users_vip_alive": vip_alive,
            "users_expired": expired,
            "users_new_today": new_today,
            "cards_total": len(cards),
            "cards_unused": card_unused,
            "sessions": len(api.SESSIONS),
            "engine_running": bool(api.STATE.get("engine_running")),
            "engine_started_at": api.STATE.get("engine_started_at"),
            "records": len(recs),
            "current_issue": api.STATE.get("current_issue"),
            "uptime": int(now - api.START_TS),
            "server_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        }})

    # ------------------------------------------------------------ 用户管理

    @app.route("/api/admin/users", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_users():
        api = _A()
        kw = (request.args.get("kw") or "").strip().lower()
        page = max(1, int(request.args.get("page") or 1))
        size = min(200, max(1, int(request.args.get("size") or 50)))
        rows = []
        for name, u in (api.USERS or {}).items():
            if kw and kw not in name.lower():
                continue
            exp = u.get("vip_expire")
            alive = False
            try:
                alive = bool(exp) and datetime.strptime(exp, "%Y-%m-%d") >= datetime.now()
            except Exception:
                alive = False
            rows.append({
                "username": name,
                "vip_expire": exp,
                "vip_alive": alive,
                "balance": u.get("balance", 0.0),
                "invite_code": u.get("invite_code"),
                "invite_by": u.get("invite_by"),
                "created_at": u.get("created_at"),
                "created_text": datetime.fromtimestamp(u["created_at"]).strftime("%Y-%m-%d %H:%M")
                                if u.get("created_at") else "",
                "is_admin": api._is_admin(u),
                "online": any(s.get("username") == name and s.get("expires", 0) > time.time()
                              for s in (api.SESSIONS or {}).values()),
            })
        rows.sort(key=lambda r: (not r["is_admin"], r["created_at"] or 0))
        total = len(rows)
        rows = rows[(page - 1) * size: page * size]
        return jsonify({"code": 0, "data": {"list": rows, "total": total,
                                            "page": page, "size": size}})

    @app.route("/api/admin/user/save", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_save():
        """新增用户或改密码/会员/管理员标记。username 已存在 = 编辑。"""
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        pwd = (b.get("password") or "").strip()
        vip = (b.get("vip_expire") or "").strip()
        is_admin = bool(b.get("is_admin"))
        if not api.re.match(r"^[A-Za-z0-9_]{3,20}$", name):
            return jsonify({"code": 1, "msg": "账号需 3-20 位字母/数字/下划线"})
        exists = name in (api.USERS or {})
        if not exists:
            if len(pwd) < 6:
                return jsonify({"code": 1, "msg": "新建用户密码至少 6 位"})
            api.USERS[name] = api._new_user(name, pwd)
            api.USERS[name]["vip_expire"] = vip or None
        else:
            if pwd:
                if len(pwd) < 6:
                    return jsonify({"code": 1, "msg": "密码至少 6 位"})
                u = api.USERS[name]
                u["salt"] = api.secrets.token_hex(16)
                u["pwd_hash"] = api._hash_pwd(pwd, u["salt"])
            if vip:
                api.USERS[name]["vip_expire"] = vip
        api.USERS[name]["is_admin"] = is_admin
        api._save_users()
        api.log("管理员 %s %s 用户 %s" % (request.username, "新建" if not exists else "编辑", name), "success")
        return jsonify({"code": 0, "msg": ("已创建 " if not exists else "已更新 ") + name})

    @app.route("/api/admin/user/vip", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_vip():
        """会员续期：days>0 追加天数；days<0 减少；set 直接设定日期。"""
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        u = (api.USERS or {}).get(name)
        if not u:
            return jsonify({"code": 1, "msg": "用户不存在"})
        if b.get("set"):
            u["vip_expire"] = str(b["set"])[:10]
        else:
            days = int(b.get("days") or 0)
            base = datetime.now()
            try:
                cur = datetime.strptime(u["vip_expire"], "%Y-%m-%d") if u.get("vip_expire") else None
                if cur and cur > base:
                    base = cur
            except Exception:
                pass
            u["vip_expire"] = (base + timedelta(days=days)).strftime("%Y-%m-%d")
        api._save_users()
        api.log("管理员 %s 调整会员 %s -> %s" % (request.username, name, u["vip_expire"]), "success")
        return jsonify({"code": 0, "msg": "已更新", "data": {"vip_expire": u["vip_expire"]}})

    @app.route("/api/admin/user/balance", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_balance():
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        u = (api.USERS or {}).get(name)
        if not u:
            return jsonify({"code": 1, "msg": "用户不存在"})
        if b.get("set") is not None:
            u["balance"] = float(b["set"])
        else:
            u["balance"] = float(u.get("balance", 0.0)) + float(b.get("delta") or 0)
        api._save_users()
        api.log("管理员 %s 调整余额 %s -> %s" % (request.username, name, u["balance"]), "success")
        return jsonify({"code": 0, "msg": "已更新", "data": {"balance": u["balance"]}})

    @app.route("/api/admin/user/del", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_del():
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        if name == getattr(request, "username", None):
            return jsonify({"code": 1, "msg": "不能删除当前登录的管理员自己"})
        if name not in (api.USERS or {}):
            return jsonify({"code": 1, "msg": "用户不存在"})
        if name == "admin":
            return jsonify({"code": 1, "msg": "内置 admin 账号不可删除"})
        api.USERS.pop(name, None)
        for tk in [k for k, s in (api.SESSIONS or {}).items() if s.get("username") == name]:
            api.SESSIONS.pop(tk, None)
        api._save_users()
        api.log("管理员 %s 删除用户 %s" % (request.username, name), "warn")
        return jsonify({"code": 0, "msg": "已删除 " + name})

    @app.route("/api/admin/user/kick", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_kick():
        """踢下线：清掉该用户全部会话。"""
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        n = 0
        for tk in [k for k, s in (api.SESSIONS or {}).items() if s.get("username") == name]:
            api.SESSIONS.pop(tk, None)
            n += 1
        api.log("管理员 %s 踢下线 %s（%d 个会话）" % (request.username, name, n), "warn")
        return jsonify({"code": 0, "msg": "已踢下线，清理 %d 个会话" % n})

    # ------------------------------------------------------------ 卡密管理

    @app.route("/api/admin/cards", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_cards():
        api = _A()
        kw = (request.args.get("kw") or "").strip().upper()
        only_unused = request.args.get("unused") == "1"
        rows = []
        for code, c in (api.CARDS or {}).items():
            if kw and kw not in code.upper():
                continue
            if only_unused and c.get("used_by"):
                continue
            rows.append({
                "card": code,
                "days": c.get("days"),
                "used_by": c.get("used_by"),
                "used_at": c.get("used_at"),
                "used_text": datetime.fromtimestamp(c["used_at"]).strftime("%Y-%m-%d %H:%M")
                             if c.get("used_at") else "",
            })
        rows.sort(key=lambda r: (bool(r["used_by"]), r["card"]))
        return jsonify({"code": 0, "data": {"list": rows, "total": len(rows)}})

    @app.route("/api/admin/card/gen", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_card_gen():
        api = _A()
        b = request.get_json(silent=True) or {}
        days = int(b.get("days") or 30)
        count = max(1, min(500, int(b.get("count") or 1)))
        prefix = (b.get("prefix") or "ZS").strip().upper() or "ZS"
        if days <= 0:
            return jsonify({"code": 1, "msg": "天数需大于 0"})
        made = []
        guard = 0
        while len(made) < count and guard < count * 20:
            guard += 1
            code = "%s-%s-%s" % (prefix,
                                 api.secrets.token_hex(3).upper(),
                                 api.secrets.token_hex(2).upper())
            if code in (api.CARDS or {}):
                continue
            api.CARDS[code] = {"days": days, "used_by": None, "used_at": None,
                               "created_at": int(time.time()),
                               "created_by": request.username}
            made.append(code)
        api._save_cards()
        api.log("管理员 %s 生成 %d 张 %d 天卡密" % (request.username, len(made), days), "success")
        return jsonify({"code": 0, "msg": "已生成 %d 张" % len(made), "data": {"cards": made}})

    @app.route("/api/admin/card/del", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_card_del():
        api = _A()
        b = request.get_json(silent=True) or {}
        codes = b.get("cards")
        if isinstance(codes, str):
            codes = [codes]
        codes = [str(c).strip().upper() for c in (codes or []) if str(c).strip()]
        if not codes:
            return jsonify({"code": 1, "msg": "请指定要删除的卡密"})
        n = 0
        for c in codes:
            if c in (api.CARDS or {}):
                api.CARDS.pop(c, None)
                n += 1
        api._save_cards()
        api.log("管理员 %s 删除 %d 张卡密" % (request.username, n), "warn")
        return jsonify({"code": 0, "msg": "已删除 %d 张" % n})

    # ------------------------------------------------------------ 日志 / 引擎

    @app.route("/api/admin/logs", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_logs():
        api = _A()
        n = min(1000, max(1, int(request.args.get("n") or 200)))
        lv = (request.args.get("level") or "").strip()
        rows = list(api.STATE.get("log") or [])
        if lv:
            rows = [r for r in rows if r.get("level") == lv]
        return jsonify({"code": 0, "data": {"list": rows[-n:], "total": len(rows)}})

    @app.route("/api/admin/logs/clear", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_logs_clear():
        api = _A()
        api.STATE["log"] = []
        api.log("管理员 %s 清空系统日志" % request.username, "warn")
        return jsonify({"code": 0, "msg": "日志已清空"})

    @app.route("/api/admin/engine/stop", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_engine_stop():
        """强制停引擎（用于无人值守时兜底）。"""
        api = _A()
        api.STATE["engine_running"] = False
        api.STATE["engine_started_at"] = None
        try:
            api._save_state()
        except Exception:
            pass
        api.log("管理员 %s 强制停止引擎" % request.username, "warn")
        return jsonify({"code": 0, "msg": "引擎已强制停止"})

    @app.route("/api/admin/whoami", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_whoami():
        return jsonify({"code": 0, "data": {"username": request.username,
                                            "is_admin": True}})

    _admin_routes = len([r for r in app.url_map.iter_rules() if str(r).startswith("/api/admin")])
    _A().log("[admin] 管理后台接口已挂载 (%d 个路由)" % _admin_routes, "info")
    return app