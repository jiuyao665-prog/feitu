# -*- coding: utf-8 -*-
"""mailer.py —— 邮件通知（SMTP）

用途：
  1) 自动报数连胜到 N 期 → 发邮件提醒
  2) 有人在 TG 群里 @ 你 → 发邮件提醒

配置（优先级：环境变量 > mail_config.json > 默认）：
  SMTP_HOST     smtp.qq.com
  SMTP_PORT     465（SSL）或 587（STARTTLS）
  SMTP_USER     发信邮箱
  SMTP_PASS     授权码（不是登录密码！QQ 邮箱需在设置里开 SMTP 拿授权码）
  MAIL_TO       收件人，默认 3841522417@qq.com

  也可写 mail_config.json：
    {"host":"smtp.qq.com","port":465,"user":"xx@qq.com",
     "pass":"授权码","to":"3841522417@qq.com","ssl":true,"enabled":true}

设计要点：
  · 全异步发送（后台线程），绝不阻塞报数主流程
  · 失败只记日志，不抛异常
  · 同一主题有冷却时间，避免刷屏
"""
import json
import os
import smtplib
import threading
import time
from email.header import Header
from email.mime.text import MIMEText
from email.utils import formataddr

_HERE = os.path.dirname(os.path.abspath(__file__))
CFG_FILE = os.path.join(_HERE, "mail_config.json")

_DEFAULT_TO = "3841522417@qq.com"
_lock = threading.Lock()
_last_sent = {}          # {key: ts} 冷却用
_send_lock = threading.Lock()


def _log(msg, level="info"):
    try:
        print("[%s][mail] %s" % (level, msg), flush=True)
    except Exception:
        pass


def _load_cfg():
    """读配置：环境变量优先，其次 mail_config.json。"""
    cfg = {
        "host": os.environ.get("SMTP_HOST") or "smtp.qq.com",
        "port": int(os.environ.get("SMTP_PORT") or 465),
        "user": os.environ.get("SMTP_USER") or "",
        "pass": os.environ.get("SMTP_PASS") or "",
        "to": os.environ.get("MAIL_TO") or _DEFAULT_TO,
        "ssl": True,
        "enabled": True,
    }
    try:
        with open(CFG_FILE, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict):
            for k in ("host", "port", "user", "pass", "to"):
                if d.get(k):
                    cfg[k] = d[k]
            if "port" in d:
                try:
                    cfg["port"] = int(d["port"])
                except Exception:
                    pass
            if "ssl" in d:
                cfg["ssl"] = bool(d["ssl"])
            if "enabled" in d:
                cfg["enabled"] = bool(d["enabled"])
    except FileNotFoundError:
        pass
    except Exception as e:
        _log("读配置失败: %r" % (e,), "warn")
    return cfg


def is_configured():
    """是否配好了发信账号。"""
    c = _load_cfg()
    return bool(c.get("user") and c.get("pass") and c.get("to"))


def save_cfg(d):
    """保存配置到 mail_config.json。"""
    try:
        cur = {}
        try:
            with open(CFG_FILE, encoding="utf-8") as f:
                cur = json.load(f) or {}
        except Exception:
            cur = {}
        if not isinstance(cur, dict):
            cur = {}
        cur.update(d or {})
        tmp = CFG_FILE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(cur, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CFG_FILE)
        try:
            os.chmod(CFG_FILE, 0o600)
        except Exception:
            pass
        return True
    except Exception as e:
        _log("保存配置失败: %r" % (e,), "error")
        return False


def _do_send(cfg, subject, body):
    """真正发信（同步，调用方放在线程里）。"""
    try:
        msg = MIMEText(body, "plain", "utf-8")
        msg["Subject"] = Header(subject, "utf-8")
        msg["From"] = formataddr(("419FT 通知", cfg["user"]))
        msg["To"] = cfg["to"]

        if cfg.get("ssl", True):
            srv = smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=20)
        else:
            srv = smtplib.SMTP(cfg["host"], cfg["port"], timeout=20)
            srv.starttls()
        try:
            srv.login(cfg["user"], cfg["pass"])
            srv.sendmail(cfg["user"], [cfg["to"]], msg.as_string())
        finally:
            try:
                srv.quit()
            except Exception:
                pass
        _log("已发送: %s → %s" % (subject, cfg["to"]))
        return True, ""
    except smtplib.SMTPAuthenticationError as e:
        _log("认证失败（检查授权码）: %r" % (e,), "error")
        return False, "SMTP 认证失败，请检查授权码（不是登录密码）"
    except Exception as e:
        _log("发送失败: %r" % (e,), "error")
        return False, str(e)


def _resolve_to(to=None, cfg=None):
    """【mk491】决定这封信发给谁。

    优先级：
      1) 调用方显式传的 to（= 用户自己填的邮箱）
      2) 全局配置里的 to（兜底，只有管理员会用到）
    """
    t = str(to or "").strip()
    if t:
        return t
    c = cfg or _load_cfg()
    return str(c.get("to") or "").strip()


def send(subject, body, cooldown=0, key=None, to=None):
    """异步发邮件。

    to      : 【mk491】收件人。用户自己的邮箱，不传则用全局默认
    cooldown: 同一 key 多少秒内不重复发（防刷屏）
    key     : 冷却用的标识，默认用 subject
    返回 (ok, msg) —— ok 表示「已排队/已发送」，不代表一定送达
    """
    cfg = _load_cfg()
    if not cfg.get("enabled"):
        return False, "邮件通知已关闭"
    if not cfg.get("user") or not cfg.get("pass"):
        return False, "未配置发信邮箱（SMTP_USER / SMTP_PASS）"

    _to = _resolve_to(to, cfg)
    if not _to:
        return False, "收件人为空（请先在设置里填写你的邮箱）"
    cfg = dict(cfg)
    cfg["to"] = _to

    k = key or subject
    if cooldown > 0:
        with _lock:
            last = _last_sent.get(k, 0)
            if time.time() - last < cooldown:
                return False, "冷却中（%d 秒内不重复）" % cooldown
            _last_sent[k] = time.time()

    def _worker():
        with _send_lock:
            _do_send(cfg, subject, body)

    try:
        threading.Thread(target=_worker, daemon=True,
                         name="mail-send").start()
        return True, "已排队发送"
    except Exception as e:
        _log("起线程失败: %r" % (e,), "error")
        return False, str(e)


def send_sync(subject, body, to=None):
    """同步发信（测试用，便于立即拿到结果）。"""
    cfg = _load_cfg()
    if not cfg.get("user") or not cfg.get("pass"):
        return False, "未配置发信邮箱（SMTP_USER / SMTP_PASS）"
    _to = _resolve_to(to, cfg)
    if not _to:
        return False, "收件人为空"
    cfg = dict(cfg)
    cfg["to"] = _to
    return _do_send(cfg, subject, body)


def notify_streak(rule_name, streak, issue="", target="", to=None):
    """报数连胜提醒。"""
    subject = "【419FT】报数连胜 %d 期 — %s" % (streak, rule_name or "-")
    body = "\n".join([
        "自动报数连胜提醒",
        "",
        "报数规则：%s" % (rule_name or "-"),
        "连胜期数：%d" % streak,
        "当前期号：%s" % (issue or "-"),
        "播报目标：%s" % (target or "-"),
        "时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"),
        "",
        "—— 419FT 自动通知",
    ])
    return send(subject, body, cooldown=300,
                key="streak:%s" % (to or ""), to=to)


def notify_mention(who, group, text, issue="", to=None):
    """有人 @ 我 的提醒。"""
    subject = "【419FT】有人在群里 @ 你 — %s" % (who or "-")
    body = "\n".join([
        "有人 @ 你",
        "",
        "来自：%s" % (who or "-"),
        "群组：%s" % (group or "-"),
        "内容：%s" % (text or "-"),
        "期号：%s" % (issue or "-"),
        "时间：%s" % time.strftime("%Y-%m-%d %H:%M:%S"),
        "",
        "—— 419FT 自动通知",
    ])
    return send(subject, body, cooldown=60,
                key="mention:%s:%s" % (to or "", who or ""), to=to)


if __name__ == "__main__":
    c = _load_cfg()
    print("配置:")
    print("  host:", c["host"], "port:", c["port"], "ssl:", c["ssl"])
    print("  user:", c["user"] or "(未配置)")
    print("  pass:", ("***" if c["pass"] else "(未配置)"))
    print("  to  :", c["to"])
    print("  已配置:", is_configured())