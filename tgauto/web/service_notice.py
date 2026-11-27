"""service_notice.py — 接收 Telegram 官方服务通知（777000），按用户隔离保存。

仅管理员在后台“功能特批 → 服务通知”指定的用户可读取/开启。
"""
import json, os, re, threading, time

try:
    import user_ctx as _uc
except Exception:
    _uc = None

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()
_HANDLERS = {}
_ATTACHED = set()
MAX_ROWS = 300
SERVICE_ID = 777000


def _path_for(username):
    if _uc is not None:
        try:
            return _uc.path_of("service_notice.json", username)
        except Exception:
            pass
    return os.path.join(_HERE, "service_notice.json")


def _blank():
    return {"enabled": False, "messages": [], "last_at": 0, "last_error": ""}


def load(username):
    p = _path_for(username)
    d = _blank()
    try:
        with open(p, encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            d["enabled"] = bool(raw.get("enabled"))
            d["last_at"] = int(raw.get("last_at") or 0)
            d["last_error"] = str(raw.get("last_error") or "")
            msgs = raw.get("messages")
            if isinstance(msgs, list):
                d["messages"] = [m for m in msgs if isinstance(m, dict)][-MAX_ROWS:]
    except Exception:
        pass
    return d


def save(username, d):
    p = _path_for(username)
    tmp = p + ".tmp"
    with _LOCK:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
    return True


def _extract(text):
    """提取验证码/登录链接等关键信息，原文仍需完整保存。"""
    out = {}
    t = str(text or "")
    m = re.search(r"\b(\d{4,7})\b", t)
    if m:
        out["code"] = m.group(1)
    links = re.findall(r"https?://[^\s]+|tg://[^\s]+", t)
    if links:
        out["links"] = links[:5]
    return out


def _add(username, text, msg_id, ts):
    d = load(username)
    row = {"id": msg_id, "ts": int(ts), "text": str(text)[:4000],
           "extract": _extract(text)}
    if not any(x.get("id") == msg_id for x in d["messages"]):
        d["messages"].append(row)
        d["messages"] = d["messages"][-MAX_ROWS:]
        d["last_at"] = int(time.time())
        save(username, d)
        return row
    return None


def _worker_for(tg, username, slot=0):
    try:
        return tg.get_worker(username, slot)
    except Exception:
        return None


def attach(tg_module, username, slot=0):
    """为指定用户挂一个只收 777000 的监听，重复调用安全。"""
    key = (username, int(slot or 0))
    if key in _ATTACHED and _HANDLERS.get(key) is not None:
        return True
    worker = _worker_for(tg_module, username, slot)
    if worker is None or not getattr(worker, "loop", None):
        return False
    client = getattr(worker, "client", None)
    if client is None:
        return False

    async def _attach():
        from telethon import events

        old = _HANDLERS.get(key)
        if old is not None:
            try:
                client.remove_event_handler(old)
            except Exception:
                pass

        @client.on(events.NewMessage(incoming=True, from_users=SERVICE_ID))
        async def _on_service(event):
            try:
                if _uc is not None:
                    try:
                        _uc.set_current(username)
                    except Exception:
                        pass
                txt = event.raw_text or ""
                if txt.strip():
                    _add(username, txt, getattr(event.message, "id", 0), time.time())
            except Exception:
                pass
            finally:
                if _uc is not None:
                    try:
                        _uc.clear_current()
                    except Exception:
                        pass

        _HANDLERS[key] = _on_service
        return True

    try:
        ok = worker.submit(_attach(), timeout=30)
    except Exception:
        ok = False
    if ok is True:
        _ATTACHED.add(key)
    return ok is True


def detach(username, slot=0, tg_module=None):
    key = (username, int(slot or 0))
    worker = _worker_for(tg_module, username, slot) if tg_module is not None else None
    handler = _HANDLERS.get(key)
    client = getattr(worker, "client", None) if worker is not None else None
    if client is not None and handler is not None:
        async def _remove():
            try:
                client.remove_event_handler(handler)
            except Exception:
                pass
            return True

        try:
            worker.submit(_remove(), timeout=15)
        except Exception:
            pass
    _HANDLERS.pop(key, None)
    _ATTACHED.discard(key)
    return True


def view(username):
    d = load(username)
    return {"enabled": d["enabled"], "messages": list(reversed(d["messages"][-100:])),
            "lastAt": d["last_at"], "lastError": d["last_error"]}


def set_enabled(tg_module, username, enabled, slot=0):
    d = load(username)
    d["enabled"] = bool(enabled)
    save(username, d)
    if enabled:
        ok = attach(tg_module, username, slot)
        if not ok:
            d["last_error"] = "TG 未就绪或未登录，无法挂载监听"
            save(username, d)
            return False, d["last_error"]
        d["last_error"] = ""
        save(username, d)
    else:
        detach(username, slot, tg_module)
    return True, ""


def clear(username):
    d = load(username)
    d["messages"] = []
    save(username, d)
    return True