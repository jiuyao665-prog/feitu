# -*- coding: utf-8 -*-
"""plans.py —— 【mk492】卡密套餐定义

四个套餐：
  daily    日卡    8.8 元  / 1 天
  weekly   周卡   34.9 元  / 7 天
  monthly  月卡    108 元  / 30 天
  monthly_promo  月卡特价 99 元 / 30 天（前 10 名）

前 10 名规则：
  统计"已经支付成功的月卡订单数"（含特价单），
  少于 PROMO_LIMIT(10) 就还能用特价。
"""
import os

PROMO_LIMIT = int(os.environ.get("N28_MONTHLY_PROMO_LIMIT") or 10)

# id -> 套餐定义
PLANS = {
    "daily": {
        "id": "daily",
        "label": "日卡",
        "name": "419FT 日卡 24小时",
        "amount": float(os.environ.get("N28_PRICE_DAILY") or 8.8),
        "days": 1,
        "desc": "24 小时 · 兑换起算",
    },
    "weekly": {
        "id": "weekly",
        "label": "周卡",
        "name": "419FT 周卡 7天",
        "amount": float(os.environ.get("N28_PRICE_WEEKLY") or 34.9),
        "days": 7,
        "desc": "7 天 · 平均 4.99 元/天",
    },
    "monthly": {
        "id": "monthly",
        "label": "月卡",
        "name": "419FT 月卡 30天",
        "amount": float(os.environ.get("N28_PRICE_MONTHLY") or 108),
        "days": 30,
        "desc": "30 天 · 平均 3.60 元/天",
    },
}

# 月卡特价（前 N 名）
PROMO = {
    "id": "monthly_promo",
    "label": "月卡·特价",
    "name": "419FT 月卡30天 前10名特价",
    "amount": float(os.environ.get("N28_PRICE_MONTHLY_PROMO") or 99),
    "days": 30,
    "desc": "30 天 · 前 %d 名专享" % PROMO_LIMIT,
}


def get(plan_id, promo_left=None):
    """取套餐定义。promo_left>0 时月卡返回特价。"""
    pid = str(plan_id or "daily").strip().lower()
    if pid in ("monthly_promo", "promo", "monthly_discount"):
        return dict(PROMO)
    if pid == "monthly" and promo_left and promo_left > 0:
        return dict(PROMO)
    if pid in PLANS:
        return dict(PLANS[pid])
    return dict(PLANS["daily"])


def all_plans(promo_left=None):
    """给前端/机器人用的套餐列表。"""
    out = []
    for k in ("daily", "weekly", "monthly"):
        p = dict(PLANS[k])
        if k == "monthly" and promo_left and promo_left > 0:
            p["promo_left"] = promo_left
            p["promo_amount"] = PROMO["amount"]
            p["amount"] = PROMO["amount"]
            p["label"] = PROMO["label"]
        out.append(p)
    return out


def promo_used_count():
    """已支付成功的月卡订单数（含特价）。"""
    try:
        import pay_order as PO
        n = 0
        for o in (PO._read().get("orders") or {}).values():
            if str(o.get("status") or "") != "paid":
                continue
            _p = str(o.get("plan") or "")
            if _p in ("monthly", "monthly_promo"):
                n += 1
        return n
    except Exception:
        return 0


def promo_left():
    """还能用特价的名额（0 表示特价已用完）。"""
    left = PROMO_LIMIT - promo_used_count()
    return max(0, left)
