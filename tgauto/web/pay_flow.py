# -*- coding: utf-8 -*-
"""pay_flow.py —— kkpay 付费卡密业务流（下单 / 回调发卡 / 查单兜底）

流程：
    /buy  → create_order()  → 调 payLink 拿 pay_url  → 返回给用户
    用户支付 → kkpay 回调 → handle_callback() → 验签 → 发卡 → 返回 SUCCESS
    兜底    → poll_pending() → 主动 checkDeposit 查单

关键安全点：
  · 回调必须验签，验签失败一律拒绝
  · 幂等：同一 txid / userOrder 只发一次卡（order.status=paid 且已有 code 就跳过）
  · 发卡用 card_store，与站内卡密同一套（可直接在主站兑换）
  · 金额校验：回调金额必须 ≥ 订单金额，否则不发卡
"""
import os
import time

import card_store as CS
import pay_order
import kkpay_pay as KK

# 价格与时长（8.8 CNY = 24 小时）
PLAN_AMOUNT = float(os.environ.get("N28_PAY_AMOUNT") or 8.8)
PLAN_COIN = (os.environ.get("N28_PAY_COIN") or "cny").lower()
PLAN_DAYS = int(os.environ.get("N28_PAY_DAYS") or 1)      # 1 天 = 24 小时
PLAN_NAME = os.environ.get("N28_PAY_NAME") or "419FT 24小时卡密"
CALLBACK_URL = (os.environ.get("N28_PAY_CALLBACK")
                or "https://419ft.com/api/pay/kkpay").strip()


class PayError(Exception):
    pass


# ---------------------------------------------------------------------------
# 下单
# ---------------------------------------------------------------------------
def create_order(tg_id=None, username=None, amount=None, coin=None,
                 days=None, name=None, plan=None):
    """创建充值订单，返回 {ok, userOrder, txid, pay_url, amount, coin, days}"""
    if not KK.is_configured():
        return {"ok": False, "error": "支付未配置（缺少商户ID/密钥）"}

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
    _coin = (coin or PLAN_COIN).lower()
    _days = PLAN_DAYS if days is None else int(days)
    _name = name or PLAN_NAME

    user_order = KK.make_user_order()
    try:
        r = KK.create_pay_link(
            amount=amt, coin=_coin, user_order=user_order,
            name=_name, callback_url=CALLBACK_URL)
    except KK.KKPayError as e:
        return {"ok": False, "error": str(e)}

    txid = str(r.get("txid") or "")
    pay_url = str(r.get("pay_url") or "")
    if not txid or not pay_url:
        return {"ok": False, "error": "下单返回缺少 txid / pay_url"}

    pay_order.create(user_order=user_order, txid=txid,
                     amount=r.get("amount") or amt, coin=_coin,
                     name=_name, tg_id=tg_id, username=username,
                     days=_days, pay_url=pay_url)
    # 【mk474】补记渠道，bot 巡检要按渠道分派查单接口
    try:
        pay_order.set_source(user_order, "kkpay")
    except Exception:
        pass
    return {"ok": True, "userOrder": user_order, "txid": txid,
            "pay_url": pay_url, "amount": str(r.get("amount") or amt),
            "coin": _coin, "days": _days, "name": _name,
            "plan": _pid}


# ---------------------------------------------------------------------------
# 发卡（幂等）
# ---------------------------------------------------------------------------
def _issue_card(o):
    """给订单发卡。已发过就原样返回，绝不重复发。

    返回 (ok, code_or_err, reused)
    """
    ou = str(o.get("userOrder") or "")
    old_code = str(o.get("code") or "")
    if old_code:
        return True, old_code, True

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
    memo = "kkpay付费 %s @%s" % (ou, o.get("username") or o.get("tg_id") or "-")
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


# ---------------------------------------------------------------------------
# 回调处理
# ---------------------------------------------------------------------------
def handle_callback(raw_body, sign_header):
    """处理 kkpay 充值回调（文档 9.1）。

    返回 (ok, resp_text, detail)
      ok=True  → 调用方应返回纯文本 "SUCCESS"
      ok=False → 返回错误文本（kkpay 会重试）
    """
    ok, biz, err = KK.verify_callback(raw_body, sign_header)
    if not ok:
        return False, "FAIL", {"error": "验签失败: %s" % err}

    bt = str(biz.get("businessType") or "")
    if bt != "deposit":
        # 出款类回调本项目不用，直接确认收到，避免反复重试
        return True, KK.callback_ok(), {"skip": "非充值回调: %s" % bt}

    status = biz.get("status")
    try:
        st = int(status)
    except Exception:
        st = -999
    if st != 1:
        # 未支付/失败/取消：不发卡，但要确认收到（否则一直重试）
        return True, KK.callback_ok(), {"skip": "状态非已支付: %s" % status}

    user_order = str(biz.get("userOrder") or "").strip()
    txid = str(biz.get("txid") or "").strip()
    if not user_order and not txid:
        return False, "FAIL", {"error": "回调缺 userOrder 与 txid"}

    # 金额校验（防篡改/少付）
    o = pay_order.get(user_order=user_order, txid=txid)
    if not o:
        # 订单不存在：可能是别处下单的，不瞎发卡
        return False, "FAIL", {"error": "订单不存在: %s" % (user_order or txid)}

    try:
        paid_amt = float(biz.get("amount") or 0)
        need_amt = float(o.get("amount") or 0)
    except Exception:
        paid_amt, need_amt = 0.0, -1.0
    if need_amt > 0 and paid_amt + 1e-9 < need_amt:
        return False, "FAIL", {
            "error": "金额不足: 实付 %s < 应付 %s" % (paid_amt, need_amt)}

    # 标记已支付（幂等）
    o2, already = pay_order.mark_paid(user_order=user_order, txid=txid, raw=biz)
    if not o2:
        return False, "FAIL", {"error": "标记支付失败"}

    # 发卡（幂等）
    okc, code_or_err, reused = _issue_card(o2)
    if not okc:
        return False, "FAIL", {"error": code_or_err}

    return True, KK.callback_ok(), {
        "userOrder": o2.get("userOrder"), "txid": o2.get("txid"),
        "code": code_or_err, "reused": reused, "already": already,
        "days": o2.get("days"), "amount": o2.get("amount")}


# ---------------------------------------------------------------------------
# 主动查单兜底（回调可能丢，这里补）
# ---------------------------------------------------------------------------
def poll_pending(max_age_sec=1800, log=None):
    """遍历待支付订单，主动查单；已支付的补发卡。

    返回本次处理的订单数
    """
    if not KK.is_configured():
        return 0
    n = 0
    for o in pay_order.pending_list(max_age_sec=max_age_sec):
        ou = str(o.get("userOrder") or "")
        try:
            r = KK.check_deposit(txid=o.get("txid") or None,
                                 user_order=ou or None)
        except Exception as e:
            if log:
                try:
                    log("查单失败 %s: %r" % (ou, e), "warn")
                except Exception:
                    pass
            continue
        txt = str(r.get("statusText") or "")
        if txt != "paid":
            continue
        # 已支付 → 补发卡（走同一套幂等逻辑）
        o2, _already = pay_order.mark_paid(user_order=ou,
                                           txid=r.get("txid"), raw=r)
        if not o2:
            continue
        okc, code_or_err, reused = _issue_card(o2)
        n += 1
        if log:
            try:
                if okc:
                    log("查单补发卡 %s → %s%s" % (
                        ou, code_or_err, "（原卡）" if reused else ""), "success")
                else:
                    log("查单补发卡失败 %s: %s" % (ou, code_or_err), "warn")
            except Exception:
                pass
    return n


def readme_text(base_url=None):
    """给用户看的说明"""
    return ("购买 24 小时卡密\n"
            "金额：%s %s\n"
            "时长：%d 天（24 小时）\n"
            "支付后自动发卡，无需等待审核。"
            % (("%g" % PLAN_AMOUNT), PLAN_COIN.upper(), PLAN_DAYS))


# ---------------------------------------------------------------------------
# 【mk474】给 bot 巡检用的统一接口
# ---------------------------------------------------------------------------
def find_order(user_order=None, txid=None):
    return pay_order.get(user_order=user_order, txid=txid)


def _kk_status_text(r):
    """kkpay checkDeposit 的 status 可能是文本 paid 也可能是数字 1"""
    t = str(r.get("statusText") or "").strip().lower()
    if t:
        return t
    try:
        return "paid" if int(r.get("status")) == 1 else "pending"
    except Exception:
        return "pending"


def check_and_issue(user_order=None, txid=None):
    """主动查单 + 必要时补发卡。

    返回 dict:
      {ok, status, code, paid, reused, err, order}
    """
    o = pay_order.get(user_order=user_order, txid=txid)
    if not o:
        return {"ok": False, "status": "missing", "err": "订单不存在"}

    ou = str(o.get("userOrder") or "")
    code = str(o.get("code") or "")
    if code:
        return {"ok": True, "status": "paid", "code": code, "paid": True,
                "reused": True, "order": o}

    if str(o.get("status") or "") in ("failed", "expired"):
        return {"ok": False, "status": str(o.get("status")),
                "err": o.get("fail_reason") or "", "order": o}

    if not KK.is_configured():
        return {"ok": False, "status": "error", "err": "kkpay 未配置",
                "order": o}

    try:
        r = KK.check_deposit(txid=o.get("txid") or None, user_order=ou or None)
    except Exception as e:
        return {"ok": False, "status": "error",
                "err": "查单失败: %r" % (e,), "order": o}

    if _kk_status_text(r) != "paid":
        return {"ok": True, "status": "pending", "paid": False, "order": o}

    o2, _already = pay_order.mark_paid(user_order=ou,
                                       txid=r.get("txid"), raw=r)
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
