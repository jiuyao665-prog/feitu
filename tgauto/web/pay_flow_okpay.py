# -*- coding: utf-8 -*-
"""pay_flow_okpay.py — OKPay 付费卡密业务流（下单/回调发卡/查单兜底）"""
import os

import card_store as CS
import pay_order
import okpay_pay as OK

PLAN_AMOUNT = float(os.environ.get("N28_PAY_AMOUNT") or 8.8)
PLAN_COIN = (os.environ.get("N28_PAY_COIN") or "CNY").upper()
PLAN_DAYS = int(os.environ.get("N28_PAY_DAYS") or 1)
PLAN_NAME = os.environ.get("N28_PAY_NAME") or "419FT 24小时卡密"
CALLBACK_URL = (os.environ.get("N28_PAY_CALLBACK_OK")
                or "https://419ft.com/api/pay/okpay").strip()
SOURCE = "okpay"


def create_order(tg_id=None, username=None, amount=None, coin=None,
                 days=None, name=None, plan=None):
    if not OK.is_configured():
        return {"ok": False, "error": "OKPay 未配置（缺 App ID / 密钥）"}
    # 【mk492】按套餐取价格与天数（plan 为空 → 旧行为）
    _pid = "daily"
    if plan:
        try:
            import plans as _PL
            _pid = str(plan).strip().lower()
            _pinfo = _PL.get(_pid, _PL.promo_left())
            if _pinfo.get("id") == "monthly_promo":
                _pid = "monthly_promo"
            if amount is None:
                amount = _pinfo.get("amount")
            if days is None:
                days = _pinfo.get("days")
            if not name:
                name = _pinfo.get("name")
        except Exception:
            pass
    amt = PLAN_AMOUNT if amount is None else float(amount)
    _coin = (coin or PLAN_COIN).upper()
    _days = PLAN_DAYS if days is None else int(days)
    _name = name or PLAN_NAME
    unique_id = OK.make_unique_id()
    try:
        r = OK.create_pay_link(amount=amt, coin=_coin, unique_id=unique_id,
                               name=_name, callback_url=CALLBACK_URL)
    except OK.OKPayError as e:
        return {"ok": False, "error": str(e)}
    order_id = str(r.get("order_id") or "")
    pay_url = str(r.get("pay_url") or "")
    if not order_id or not pay_url:
        return {"ok": False, "error": "下单返回缺少 order_id / pay_url"}
    pay_order.create(user_order=unique_id, txid=order_id,
                     amount=r.get("amount") or amt, coin=_coin.lower(),
                     name=_name, tg_id=tg_id, username=username, days=_days,
                     pay_url=pay_url, plan=_pid)
    try:
        pay_order.set_source(unique_id, SOURCE)
    except Exception:
        pass
    return {"ok": True, "unique_id": unique_id, "order_id": order_id,
            "pay_url": pay_url, "amount": str(r.get("amount") or amt),
            "coin": _coin, "days": _days, "name": _name, "source": SOURCE,
            "plan": _pid}


def _issue_card(o):
    ou = str(o.get("userOrder") or "")
    old = str(o.get("code") or "")
    if old:
        return True, old, True
    # 【mk474】跨进程占位：api 回调与 bot 巡检同时到达时只允许一个发卡
    try:
        if not pay_order.claim_issue(ou):
            o2 = pay_order.get(user_order=ou) or {}
            c2 = str(o2.get("code") or "")
            if c2:
                return True, c2, True
            return False, "另一进程正在发卡，稍后重试", False
    except Exception:
        pass
    days = int(o.get("days") or PLAN_DAYS)
    memo = "okpay付费 %s @%s" % (ou, o.get("username") or o.get("tg_id") or "-")
    try:
        r = CS.create_batch(kind="vip", days=days, count=1, memo=memo,
                            prefix="", batch="PAY-%s" % ou)
    except Exception as e:
        return False, "生成卡密异常: %r" % (e,), False
    if not r.get("ok") or not r.get("codes"):
        return False, "生成卡密失败: %s" % (r.get("msg") or ""), False
    code = str(r["codes"][0])
    pay_order.set_card(ou, code)
    return True, code, False


def handle_callback(body_obj):
    ok, data, err = OK.verify_callback(body_obj)
    if not ok:
        return 400, {"error": "验签失败: %s" % err}
    typ = str(data.get("type") or "")
    if typ != "deposit":
        return 200, {"skip": "非充值回调: %s" % typ}
    try:
        st = int(data.get("status"))
    except Exception:
        st = -999
    if st != 1:
        return 200, {"skip": "状态非已支付: %s" % data.get("status")}
    unique_id = str(data.get("unique_id") or "").strip()
    order_id = str(data.get("order_id") or "").strip()
    if not unique_id and not order_id:
        return 400, {"error": "回调缺 unique_id 与 order_id"}
    o = pay_order.get(user_order=unique_id, txid=order_id)
    if not o:
        return 400, {"error": "订单不存在: %s" % (unique_id or order_id)}
    try:
        paid = float(data.get("amount") or 0)
        need = float(o.get("amount") or 0)
    except Exception:
        paid, need = 0.0, -1.0
    if need > 0 and paid + 1e-9 < need:
        return 400, {"error": "金额不足: 实付 %s < 应付 %s" % (paid, need)}
    o2, already = pay_order.mark_paid(user_order=unique_id,
                                      txid=order_id, raw=data)
    if not o2:
        return 400, {"error": "标记支付失败"}
    okc, code_or_err, reused = _issue_card(o2)
    if not okc:
        return 400, {"error": code_or_err}
    return 200, {"unique_id": o2.get("userOrder"), "order_id": o2.get("txid"),
                 "code": code_or_err, "reused": reused, "already": already,
                 "days": o2.get("days"), "amount": o2.get("amount"),
                 "source": SOURCE}


def poll_pending(max_age_sec=1800, log=None):
    if not OK.is_configured():
        return 0
    n = 0
    for o in pay_order.pending_list(max_age_sec=max_age_sec):
        if str(o.get("source") or "") != SOURCE:
            continue
        uid = str(o.get("userOrder") or "")
        if not uid:
            continue
        try:
            r = OK.check_deposit(uid)
        except Exception as e:
            if log:
                try:
                    log("okpay 查单失败 %s: %r" % (uid, e), "warn")
                except Exception:
                    pass
            continue
        try:
            st = int(r.get("status"))
        except Exception:
            st = -999
        if st != 1:
            continue
        o2, _ = pay_order.mark_paid(user_order=uid, txid=r.get("order_id"), raw=r)
        if not o2:
            continue
        okc, code_or_err, reused = _issue_card(o2)
        n += 1
        if log:
            try:
                if okc:
                    log("okpay 查单补发卡 %s → %s%s" % (
                        uid, code_or_err, "（原卡）" if reused else ""), "success")
                else:
                    log("okpay 查单补发卡失败 %s: %s" % (uid, code_or_err), "warn")
            except Exception:
                pass
    return n


# ---------------------------------------------------------------------------
# 【mk474】给 bot 巡检用的统一接口
# ---------------------------------------------------------------------------
def find_order(user_order=None, txid=None):
    return pay_order.get(user_order=user_order, txid=txid)


def check_and_issue(user_order=None, txid=None):
    """主动查单 + 必要时补发卡。bot 定时巡检与用户点「查询订单」都走这里。

    返回 dict:
      {ok, status, code, paid, reused, err, order}
      status: paid / pending / expired / failed / missing / error
    """
    o = pay_order.get(user_order=user_order, txid=txid)
    if not o:
        return {"ok": False, "status": "missing", "err": "订单不存在"}

    ou = str(o.get("userOrder") or "")
    # 已经有卡 → 直接返回（幂等）
    code = str(o.get("code") or "")
    if code:
        return {"ok": True, "status": "paid", "code": code, "paid": True,
                "reused": True, "order": o}

    if str(o.get("status") or "") in ("failed", "expired"):
        return {"ok": False, "status": str(o.get("status")),
                "err": o.get("fail_reason") or "", "order": o}

    if not OK.is_configured():
        return {"ok": False, "status": "error", "err": "OKPay 未配置",
                "order": o}

    try:
        r = OK.check_deposit(ou)
    except Exception as e:
        return {"ok": False, "status": "error",
                "err": "查单失败: %r" % (e,), "order": o}

    try:
        st = int(r.get("status"))
    except Exception:
        st = -999
    if st != 1:
        return {"ok": True, "status": "pending", "paid": False, "order": o}

    # 已支付 → 走和回调完全相同的幂等路径
    o2, _already = pay_order.mark_paid(user_order=ou,
                                       txid=r.get("order_id"), raw=r)
    if not o2:
        return {"ok": False, "status": "error", "err": "标记支付失败",
                "order": o}
    okc, code_or_err, reused = _issue_card(o2)
    if not okc:
        return {"ok": False, "status": "error", "err": code_or_err,
                "order": o2}
    o3 = pay_order.get(user_order=ou) or o2
    return {"ok": True, "status": "paid", "code": code_or_err, "paid": True,
            "reused": reused, "order": o3}
