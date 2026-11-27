# -*- coding: utf-8 -*-
"""pay_order.py —— 付费卡密订单存储（kkpay 充值自动发卡）

设计要点：
  · 每个订单一条记录，按 userOrder / txid 双索引
  · 幂等：同一 txid 只发一次卡（kkpay 会重试回调）
  · 落盘用临时文件 + os.replace 原子替换
  · 跨进程加锁（api.py / tgbot.py 可能同时读写）
  · 记录里**绝不存密钥**

订单状态：
    pending   已下单，等支付
    paid      已支付，已发卡
    expired   超时未支付
    failed    失败
"""
import json
import os
import threading
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
_LOCK = threading.RLock()
_FILE_LOCK = None
try:
    import fcntl
except Exception:
    fcntl = None

# 订单保留天数（过期清理）
KEEP_DAYS = 30


def _file():
    return os.path.join(_HERE, "pay_orders.json")


def _lk_path():
    return _file() + ".lock"


class _FileLock(object):
    """跨进程独占锁（可重入）"""

    _tls = threading.local()

    def __enter__(self):
        if fcntl is None:
            return self
        held = getattr(_FileLock._tls, "held", None)
        if held is None:
            held = {}
            _FileLock._tls.held = held
        p = _lk_path()
        if p in held:
            held[p] += 1
            return self
        try:
            fh = open(p, "a+")
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            held[p] = 1
            held["__fh__" + p] = fh
        except Exception:
            pass
        return self

    def __exit__(self, *a):
        if fcntl is None:
            return False
        held = getattr(_FileLock._tls, "held", None) or {}
        p = _lk_path()
        if p in held:
            held[p] -= 1
            if held[p] <= 0:
                held.pop(p, None)
                fh = held.pop("__fh__" + p, None)
                try:
                    if fh:
                        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
                        fh.close()
                except Exception:
                    pass
        return False


def _read():
    try:
        with open(_file(), "r", encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("orders"), dict):
            return d
    except FileNotFoundError:
        pass
    except Exception as e:
        try:
            print("[pay] 读取订单失败: %r" % (e,), flush=True)
        except Exception:
            pass
    return {"orders": {}, "seq": 0}


def _write(d):
    try:
        p = _file()
        tmp = p + ".tmp"
        os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        try:
            os.chmod(p, 0o600)
        except Exception:
            pass
        return True
    except Exception as e:
        try:
            print("[pay] 写订单失败: %r" % (e,), flush=True)
        except Exception:
            pass
        return False


# ---------------------------------------------------------------------------
# 对外接口
# ---------------------------------------------------------------------------
def create(user_order, txid, amount, coin, name, tg_id=None,
           username=None, days=1, source="", pay_url="", plan=""):
    """登记一笔新订单（下单成功后立即调用）"""
    with _LOCK, _FileLock():
        d = _read()
        orders = d.setdefault("orders", {})
        orders[str(user_order)] = {
            "userOrder": str(user_order),
            "txid": str(txid or ""),
            "amount": str(amount),
            "coin": str(coin or "cny").lower(),
            "name": str(name or ""),
            "days": int(days or 1),
            "tg_id": str(tg_id or ""),
            "username": str(username or ""),
            "source": str(source or ""),
            "pay_url": str(pay_url or ""),
            "plan": str(plan or ""),      # 【mk492】套餐 id
            "status": "pending",
            "code": "",            # 发出的卡密
            "created_at": int(time.time()),
            "paid_at": 0,
            "card_at": 0,
            "raw": {},
        }
        _write(d)
        return orders[str(user_order)]


def get(user_order=None, txid=None):
    with _LOCK:
        d = _read()
        orders = d.get("orders") or {}
        if user_order and str(user_order) in orders:
            return orders[str(user_order)]
        if txid:
            for o in orders.values():
                if str(o.get("txid") or "") == str(txid):
                    return o
        return None


def mark_paid(user_order=None, txid=None, raw=None):
    """标记已支付（回调进来时先做，再发卡）。

    返回 (order, already) —— already=True 表示之前就已标记过（幂等）
    """
    with _LOCK, _FileLock():
        d = _read()
        orders = d.setdefault("orders", {})
        key = None
        if user_order and str(user_order) in orders:
            key = str(user_order)
        elif txid:
            for k, o in orders.items():
                if str(o.get("txid") or "") == str(txid):
                    key = k
                    break
        if key is None:
            return None, False
        o = orders[key]
        already = (o.get("status") == "paid")
        if not already:
            o["status"] = "paid"
            o["paid_at"] = int(time.time())
            if raw:
                o["raw"] = raw
            if txid and not o.get("txid"):
                o["txid"] = str(txid)
        _write(d)
        return o, already


def set_source(user_order, source):
    """标记订单渠道（kkpay / okpay）"""
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return None
        o["source"] = str(source or "")
        _write(d)
        return o


def set_card(user_order, code):
    """记录已发出的卡密"""
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return None
        o["code"] = str(code or "")
        o["card_at"] = int(time.time())
        o["issuing_at"] = 0
        _write(d)
        return o


def mark_failed(user_order, reason=""):
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return None
        if o.get("status") != "paid":
            o["status"] = "failed"
            o["fail_reason"] = str(reason or "")
        _write(d)
        return o


def set_pay_url(user_order, pay_url):
    """【mk474】记下支付链接，供「我的订单」重新展示"""
    if not pay_url:
        return None
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return None
        o["pay_url"] = str(pay_url)
        _write(d)
        return o


def claim_issue(user_order):
    """【mk474】跨进程原子领取「我来发卡」的权利。

    api 回调与 bot 巡检可能同时看到「已支付且还没卡」，
    如果都去 create_batch 就会发两张卡。
    这里在同一个文件锁里打一个 issuing_at 时间戳：
      · 已有 code        → False（已经发过了）
      · 别的进程刚领过   → False（60 秒内视为在发）
      · 否则             → 打时间戳并返回 True
    """
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return False
        if str(o.get("code") or ""):
            return False
        if not str(o.get("userOrder") or ""):
            return False
        try:
            claiming = float(o.get("issuing_at") or 0)
        except Exception:
            claiming = 0.0
        if claiming and (time.time() - claiming) < 60:
            return False
        o["issuing_at"] = int(time.time())
        _write(d)
        return True


def by_tg(tg_id, limit=10):
    """【mk474】某 TG 用户最近的订单（新→旧），给「我的订单」用"""
    tid = str(tg_id or "")
    if not tid:
        return []
    out = []
    with _LOCK:
        d = _read()
        for o in (d.get("orders") or {}).values():
            if str(o.get("tg_id") or "") == tid:
                out.append(o)
    out.sort(key=lambda o: float(o.get("created_at") or 0), reverse=True)
    try:
        limit = int(limit)
    except Exception:
        limit = 10
    return out[:max(1, limit)]


def paid_orders(max_age_sec=172800):
    """【mk474】最近已支付的订单（给 bot 巡检补通知卡密用）"""
    now = time.time()
    out = []
    with _LOCK:
        d = _read()
        for o in (d.get("orders") or {}).values():
            if str(o.get("status") or "") != "paid":
                continue
            try:
                pa = float(o.get("paid_at") or 0)
            except Exception:
                pa = 0.0
            if pa and (now - pa) > float(max_age_sec):
                continue
            out.append(o)
    out.sort(key=lambda o: float(o.get("paid_at") or 0), reverse=True)
    return out


def pending_list(max_age_sec=1800):
    """列出待支付且未超龄的订单（用于主动查单兜底）"""
    now = time.time()
    out = []
    with _LOCK:
        d = _read()
        for o in (d.get("orders") or {}).values():
            if o.get("status") != "pending":
                continue
            if now - float(o.get("created_at") or 0) > max_age_sec:
                continue
            out.append(o)
    return out


def mark_notified(user_order):
    """【mk474】记下「已经把这个订单的卡密告诉用户了」"""
    with _LOCK, _FileLock():
        d = _read()
        o = (d.get("orders") or {}).get(str(user_order))
        if not o:
            return None
        o["notified_at"] = int(time.time())
        _write(d)
        return o


def pending_notify(max_age_sec=172800):
    """【mk474】已支付、已发卡、但还没通知用户的订单。

    api 回调发卡时 bot 并不知道，靠这个把卡密补送到用户手里。
    """
    now = time.time()
    out = []
    with _LOCK:
        d = _read()
        for o in (d.get("orders") or {}).values():
            if str(o.get("status") or "") != "paid":
                continue
            if not str(o.get("code") or ""):
                continue
            if int(o.get("notified_at") or 0):
                continue
            try:
                pa = float(o.get("paid_at") or 0)
            except Exception:
                pa = 0.0
            if pa and (now - pa) > float(max_age_sec):
                continue
            out.append(o)
    out.sort(key=lambda o: float(o.get("paid_at") or 0))
    return out


def cleanup(keep_days=KEEP_DAYS):
    """清理太旧的订单记录，返回删除条数"""
    cut = time.time() - keep_days * 86400
    with _LOCK, _FileLock():
        d = _read()
        orders = d.get("orders") or {}
        n0 = len(orders)
        for k in [k for k, o in orders.items()
                  if float(o.get("created_at") or 0) < cut]:
            orders.pop(k, None)
        if len(orders) != n0:
            _write(d)
        return n0 - len(orders)


def stats():
    with _LOCK:
        d = _read()
        orders = d.get("orders") or {}
        s = {"total": len(orders)}
        for o in orders.values():
            k = str(o.get("status") or "unknown")
            s[k] = s.get(k, 0) + 1
        return s