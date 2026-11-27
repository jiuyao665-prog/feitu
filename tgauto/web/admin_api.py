# -*- coding: utf-8 -*-
"""
admin_api.py —— 管理员后台 API（挂载到主 app，不另起服务）

设计要点：
  * 所有接口统一走 require_admin：未登录 401 / 非管理员 403。
  * 用户改动用「读改写 + 落盘」的原子方式（api._save_users），避免并发覆盖。
  * 删除类操作只允许管理员（用户偏好：普通用户不能随意删东西）。
  * 不新增依赖，只用 api.py 已有的 USERS / STATE / log 等设施。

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

def _fmt_size(n):
    """字节数转可读文本。"""
    try:
        n = float(n or 0)
    except Exception:
        return "—"
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return ("%d %s" % (n, u)) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024.0
    return "%.1f GB" % n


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
        # 今日新增
        today0 = int(datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        new_today = sum(1 for u in users.values() if int(u.get("created_at") or 0) >= today0)
        recs = api.STATE.get("records") or []
        return jsonify({"code": 0, "data": {
            "users_total": total,
            "users_vip_alive": vip_alive,
            "users_expired": expired,
            "users_new_today": new_today,
            "cards_total": 0,
            "cards_unused": 0,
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
                "banned": bool(u.get("banned")),
                "ban_reason": u.get("ban_reason") or "",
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
        # ------------------------------------------------------------------
        # 【mk431 安全修复 · 关闭 is_admin 的 HTTP 写入通道】
        #
        # 事故：本接口曾可通过请求体直接写 users[name]["is_admin"]：
        #     POST /api/admin/user/save {"username":"x","is_admin":true}
        # 而 is_admin 同时是下列三处的开关：
        #     api.py 的 VIP/免费版闸      ← 绕过付费
        #     api.py 的维护模式闸          ← 绕过维护
        #     admin_api 的全部 /api/admin/* ← 拿到后台能力
        # 等于任何 is_admin 账号都能把自己/别人提成超管，**无需密码**。
        #
        # 现在：is_admin 变**只读**。授予管理员只能：
        #   · 运维直接改 users.json（需要服务器权限）
        #   · 独立管理后台 admin_site.py 的 /admin/api/user/save（有独立 adm 会话）
        # 这里静默忽略该字段（不报错，避免前端保存用户时整条失败）。
        # ------------------------------------------------------------------
        if "is_admin" in b:
            try:
                api.log("忽略 /api/admin/user/save 里的 is_admin 字段（只读）："
                        "%s -> %s" % (getattr(request, "username", "?"), name), "warn")
            except Exception:
                pass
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

    # ============================================================ 封禁管理
    # 用户偏好：普通用户不能随意删东西，删除/封禁一律需管理员身份。

    @app.route("/api/admin/user/ban", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_user_ban():
        """封禁 / 解封用户。

        封禁后：立即踢下线 + 禁止登录（login 会拒绝）。
        body: {username, ban: true/false, reason: "违规操作"}
        """
        api = _A()
        b = request.get_json(silent=True) or {}
        name = (b.get("username") or "").strip()
        want = bool(b.get("ban", True))
        reason = str(b.get("reason") or "")[:200]
        if not name:
            return jsonify({"code": 1, "msg": "缺少用户名"})
        if name == "admin":
            return jsonify({"code": 1, "msg": "内置 admin 账号不可封禁"})
        if name == getattr(request, "username", None):
            return jsonify({"code": 1, "msg": "不能封禁自己"})
        u = (api.USERS or {}).get(name)
        if not u:
            return jsonify({"code": 1, "msg": "用户不存在"})

        u["banned"] = want
        u["ban_reason"] = reason if want else ""
        u["ban_at"] = int(time.time()) if want else None
        u["ban_by"] = request.username if want else None
        kicked = 0
        if want:
            for tk in [k for k, s in (api.SESSIONS or {}).items()
                       if s.get("username") == name]:
                api.SESSIONS.pop(tk, None)
                kicked += 1
        api._save_users()
        api.log("管理员 %s %s 用户 %s%s" % (
            request.username, "封禁" if want else "解封", name,
            ("（原因：%s）" % reason) if (want and reason) else ""), "warn")
        return jsonify({"code": 0,
                        "msg": ("已封禁 %s（清理 %d 个会话）" % (name, kicked)) if want else ("已解封 " + name),
                        "data": {"username": name, "banned": want, "kicked": kicked}})

    # ============================================================ 卡密系统

    @app.route("/api/admin/card/stats", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_card_stats():
        import card_store as CS
        s = CS.stats()
        s["kinds"] = [{"key": k, "label": v["label"], "unit": v["unit"]}
                      for k, v in CS.KINDS.items()]
        return jsonify({"code": 0, "data": s})

    @app.route("/api/admin/card/list", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_card_list():
        import card_store as CS
        r = CS.list_cards(
            kw=request.args.get("kw") or "",
            status=request.args.get("status") or "",
            kind=request.args.get("kind") or "",
            batch=request.args.get("batch") or "",
            page=request.args.get("page") or 1,
            size=request.args.get("size") or 50)
        r["kinds"] = [{"key": k, "label": v["label"], "unit": v["unit"]}
                      for k, v in CS.KINDS.items()]
        return jsonify({"code": 0, "data": r})

    @app.route("/api/admin/card/create", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_card_create():
        """批量生成卡密。body: {kind, days|amount, count, memo, prefix}"""
        import card_store as CS
        api = _A()
        b = request.get_json(silent=True) or {}
        r = CS.create_batch(
            kind=b.get("kind") or "vip",
            days=b.get("days") or 0,
            amount=b.get("amount") or 0,
            count=b.get("count") or 1,
            memo=b.get("memo") or "",
            prefix=b.get("prefix") or "")
        if not r.get("ok"):
            return jsonify({"code": 1, "msg": r.get("msg") or "生成失败"})
        api.log("管理员 %s 生成卡密 %d 张（%s / 批次 %s）" % (
            request.username, r["count"], r["kind"], r["batch"]), "success")
        return jsonify({"code": 0, "msg": "已生成 %d 张" % r["count"], "data": r})

    @app.route("/api/admin/card/disable", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_card_disable():
        import card_store as CS
        api = _A()
        b = request.get_json(silent=True) or {}
        ok, msg = CS.disable(b.get("code") or "", bool(b.get("disabled", True)))
        api.log("管理员 %s %s卡密 %s" % (
            request.username, "" if b.get("disabled", True) else "启用", b.get("code")), "warn")
        return jsonify({"code": 0 if ok else 1, "msg": msg})

    @app.route("/api/admin/card/del", methods=["POST", "OPTIONS"])
    @require_admin
    def admin_card_del():
        import card_store as CS
        api = _A()
        b = request.get_json(silent=True) or {}
        if b.get("batch"):
            ok, msg = CS.del_batch(b.get("batch"))
        else:
            ok, msg = CS.del_card(b.get("code") or "")
        api.log("管理员 %s 删除卡密（%s）：%s" % (
            request.username, b.get("batch") or b.get("code"), msg), "warn")
        return jsonify({"code": 0 if ok else 1, "msg": msg})

    @app.route("/api/admin/card/export", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_card_export():
        """导出卡密（纯文本，一行一个），用于发给用户。"""
        import card_store as CS
        r = CS.list_cards(
            status=request.args.get("status") or "",
            kind=request.args.get("kind") or "",
            batch=request.args.get("batch") or "",
            page=1, size=500)
        lines = [x["code"] for x in r["list"]]
        return jsonify({"code": 0, "data": {"text": "\n".join(lines),
                                            "count": len(lines)}})

    # ============================================================ 用户文件
    # 用户偏好：管理员可查看用户文件与数据。只允许在用户目录内读，防路径穿越。

    def _user_dir(name):
        """取某用户的专属数据目录（不存在返回 None）。"""
        import os as _os
        try:
            api = _A()
            uc = getattr(api, "_uc", None)
            if uc is not None and hasattr(uc, "path_of"):
                return _os.path.dirname(uc.path_of("engine_state.json", name))
        except Exception:
            pass
        base = None
        try:
            api = _A()
            base = getattr(getattr(api, "_uc", None), "USERS_DIR", None)
        except Exception:
            base = None
        if not base:
            base = "/opt/n28/tgauto/web/data/users"
        return _os.path.join(base, _os.path.basename(str(name or "")))

    def _safe_join(root, rel):
        """把相对路径安全地拼到 root 下，越界返回 None。"""
        import os as _os
        rel = str(rel or "").replace("\\", "/").strip("/")
        if ".." in rel.split("/"):
            return None
        full = _os.path.normpath(_os.path.join(root, rel))
        root_n = _os.path.normpath(root)
        if full != root_n and not full.startswith(root_n + _os.sep):
            return None
        return full

    @app.route("/api/admin/files", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_files():
        """列出某用户目录下的文件。?user=xxx&path=子目录"""
        import os as _os
        name = (request.args.get("user") or "").strip()
        rel = request.args.get("path") or ""
        if not name:
            return jsonify({"code": 1, "msg": "缺少 user 参数"})
        root = _user_dir(name)
        if not _os.path.isdir(root):
            return jsonify({"code": 0, "data": {"list": [], "exists": False,
                                                "path": rel}})
        full = _safe_join(root, rel)
        if full is None:
            return jsonify({"code": 1, "msg": "非法路径"})
        if not _os.path.isdir(full):
            return jsonify({"code": 1, "msg": "目录不存在"})
        rows = []
        try:
            for fn in sorted(_os.listdir(full)):
                fp = _os.path.join(full, fn)
                try:
                    st = _os.stat(fp)
                except Exception:
                    continue
                p = _os.path.join(rel, fn).replace("\\", "/").lstrip("/")
                rows.append({
                    "name": fn,
                    "path": p,
                    "dir": _os.path.isdir(fp),
                    "size": 0 if _os.path.isdir(fp) else st.st_size,
                    "size_text": _fmt_size(0 if _os.path.isdir(fp) else st.st_size),
                    "mtime": int(st.st_mtime),
                    "mtime_text": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                })
        except Exception as e:
            return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})
        rows.sort(key=lambda r: (not r["dir"], r["name"].lower()))
        return jsonify({"code": 0, "data": {
            # 不把数据根目录绝对路径返回给浏览器，避免泄露服务器布局。
            "list": rows, "exists": True, "path": rel,
            "count": len(rows)}})

    @app.route("/api/admin/file", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_file_read():
        """读取某用户目录下单个文件内容（json/txt/log 等，限制大小）。"""
        import os as _os
        name = (request.args.get("user") or "").strip()
        rel = request.args.get("path") or ""
        limit = min(1024 * 1024, max(1024, int(request.args.get("limit") or (256 * 1024))))
        if not name or not rel:
            return jsonify({"code": 1, "msg": "缺少 user / path 参数"})
        root = _user_dir(name)
        full = _safe_join(root, rel)
        if full is None or not _os.path.isfile(full):
            return jsonify({"code": 1, "msg": "文件不存在"})
        try:
            sz = _os.path.getsize(full)
            with open(full, "rb") as f:
                raw = f.read(limit)
        except Exception as e:
            return jsonify({"code": 1, "msg": "读取失败: %r" % (e,)})
        try:
            text = raw.decode("utf-8", "replace")
        except Exception:
            text = repr(raw[:4096])
        return jsonify({"code": 0, "data": {
            "path": rel, "size": sz, "size_text": _fmt_size(sz),
            "truncated": sz > limit, "text": text,
            "mtime_text": datetime.fromtimestamp(_os.path.getmtime(full)).strftime("%Y-%m-%d %H:%M:%S")}})

    @app.route("/api/admin/user/detail", methods=["GET", "OPTIONS"])
    @require_admin
    def admin_user_detail():
        """单用户详情：账号字段 + 数据目录概况 + 关键状态文件摘要。"""
        import os as _os
        import json as _json
        api = _A()
        name = (request.args.get("user") or "").strip()
        u = (api.USERS or {}).get(name)
        if not u:
            return jsonify({"code": 1, "msg": "用户不存在"})
        root = _user_dir(name)
        files, total_size = [], 0
        if _os.path.isdir(root):
            for fn in sorted(_os.listdir(root)):
                fp = _os.path.join(root, fn)
                if not _os.path.isfile(fp):
                    continue
                try:
                    st = _os.stat(fp)
                except Exception:
                    continue
                total_size += st.st_size
                files.append({"name": fn, "size": st.st_size,
                              "size_text": _fmt_size(st.st_size),
                              "mtime": int(st.st_mtime),
                              "mtime_text": datetime.fromtimestamp(st.st_mtime).strftime("%m-%d %H:%M")})
        # 关键摘要：引擎状态
        brief = {}
        try:
            p = _os.path.join(root, "engine_state.json")
            if _os.path.isfile(p):
                d = _json.load(open(p, encoding="utf-8"))
                recs = d.get("records") or []
                brief["engine_running"] = bool(d.get("engine_running"))
                brief["records"] = len(recs)
                brief["balance"] = d.get("balance")
                brief["baseBalance"] = d.get("baseBalance")
        except Exception:
            pass
        try:
            p = _os.path.join(root, "my_tg.session")
            brief["tg_bound"] = _os.path.isfile(p)
        except Exception:
            pass
        return jsonify({"code": 0, "data": {
            "username": name,
            "vip_expire": u.get("vip_expire"),
            "balance": u.get("balance", 0.0),
            "invite_code": u.get("invite_code"),
            "invite_by": u.get("invite_by"),
            "created_at": u.get("created_at"),
            "is_admin": api._is_admin(u),
            "banned": bool(u.get("banned")),
            "ban_reason": u.get("ban_reason") or "",
            "last_login": u.get("last_login"),
            "login_count": u.get("login_count") or 0,
            "login_logs": (u.get("login_logs") or [])[-20:][::-1],
            "data_dir": root,
            "data_exists": _os.path.isdir(root),
            "files": files,
            "files_total": len(files),
            "files_size": total_size,
            "files_size_text": _fmt_size(total_size),
            "brief": brief,
        }})

    _admin_routes = len([r for r in app.url_map.iter_rules() if str(r).startswith("/api/admin")])
    _A().log("[admin] 管理后台接口已挂载 (%d 个路由)" % _admin_routes, "info")
    return app