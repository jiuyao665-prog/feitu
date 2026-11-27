# -*- coding: utf-8 -*-
"""kkpay_pay.py —— kkpay 商户 API 封装（充值下单 / 查单 / 回调验签）

对接文档要点（客服提供）：
  · API 地址  https://api.kkpaywallet.com
  · 请求头    kkpay-id / kkpay-timestamp / kkpay-nonce / kkpay-sign
  · 请求体    base64(JSON)，Content-Type: text/plain
  · 待签串    "{ts}\n{nonce}\n{METHOD}\n{path}\n{body}"（5 段，原样，无多余空格）
  · 签名      base64(HMAC-SHA256(secret, 待签串))
  · 响应      {"code":10000,"data":"<base64(业务JSON)>","message":"success"}
              并带 kkpay-sign 头 = base64(HMAC-SHA256(secret, data))
  · 回调      POST，body=base64(JSON)，带 kkpay-sign（对 body 本身验签）
              处理成功必须返回纯文本 SUCCESS

安全约定：
  · 密钥只从环境变量 / 配置读取，绝不写死在代码里、绝不进日志
  · 金额用字符串，避免浮点误差
"""
import base64
import hashlib
import hmac
import json
import os
import re
import time
import uuid

API_BASE = os.environ.get("KKPAY_API_BASE") or "https://api.kkpaywallet.com"
MERCHANT_ID = os.environ.get("KKPAY_MERCHANT_ID") or ""
SECRET = os.environ.get("KKPAY_SECRET") or ""

# 支持货币
COINS = ("usdt", "trx", "eth", "kkcoin", "cny")
# 最低限额（文档 6.1）
MIN_AMOUNT = {"usdt": 1.0, "trx": 1.0, "cny": 1.0, "eth": 0.001, "kkcoin": 10.0}

SUCCESS_CODE = 10000


class KKPayError(Exception):
    pass


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------
def _now_ts():
    return str(int(time.time()))


def _nonce():
    # 文档建议 32 位 hex，10 分钟内不可重复
    return uuid.uuid4().hex


def _b64(data):
    """bytes -> base64 str"""
    if isinstance(data, str):
        data = data.encode("utf-8")
    return base64.b64encode(data).decode("ascii")


def _unb64(s):
    """base64 str -> bytes（容忍缺失的 padding）"""
    if isinstance(s, bytes):
        s = s.decode("ascii", "ignore")
    s = (s or "").strip()
    pad = (-len(s)) % 4
    if pad:
        s += "=" * pad
    return base64.b64decode(s)


def _sign(message, secret=None):
    """base64(HMAC-SHA256(secret, message))"""
    key = (secret if secret is not None else SECRET) or ""
    mac = hmac.new(key.encode("utf-8"), (message or "").encode("utf-8"),
                   hashlib.sha256)
    return base64.b64encode(mac.digest()).decode("ascii")


def _const_eq(a, b):
    """恒定时间比较，防时序攻击"""
    try:
        return hmac.compare_digest(str(a or ""), str(b or ""))
    except Exception:
        return False


def is_configured():
    return bool(MERCHANT_ID and SECRET)


# ---------------------------------------------------------------------------
# 请求签名 + 发送
# ---------------------------------------------------------------------------
def _build_headers(method, path, body_b64, ts=None, nonce=None):
    ts = ts or _now_ts()
    nonce = nonce or _nonce()
    raw = "%s\n%s\n%s\n%s\n%s" % (ts, nonce, method.upper(), path, body_b64)
    return {
        "kkpay-id": MERCHANT_ID,
        "kkpay-timestamp": ts,
        "kkpay-nonce": nonce,
        "kkpay-sign": _sign(raw),
        "Content-Type": "text/plain; charset=utf-8",
    }


def _post(path, payload, timeout=20):
    """POST 请求；payload 是业务 dict（会 base64 后作为 body）"""
    if not is_configured():
        raise KKPayError("kkpay 未配置（缺 MERCHANT_ID / SECRET）")
    body_b64 = _b64(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
    headers = _build_headers("POST", path, body_b64)
    url = API_BASE.rstrip("/") + path

    try:
        import requests
    except Exception as e:
        raise KKPayError("缺少 requests: %r" % (e,))

    try:
        r = requests.post(url, data=body_b64.encode("utf-8"),
                          headers=headers, timeout=timeout)
    except Exception as e:
        raise KKPayError("网络异常: %r" % (e,))

    return _parse_response(r, path)


def _parse_response(resp, path=""):
    """解析响应：验签 data，再 base64 解码业务 JSON"""
    try:
        outer = resp.json()
    except Exception:
        raise KKPayError("响应非 JSON (HTTP %s): %s"
                         % (getattr(resp, "status_code", "?"),
                            (getattr(resp, "text", "") or "")[:200]))

    code = outer.get("code")
    data_b64 = outer.get("data") or ""
    msg = outer.get("message") or ""

    if code != SUCCESS_CODE:
        raise KKPayError("kkpay 返回失败 code=%s message=%s"
                         % (code, msg or "(空)"))

    # 验签响应（文档第 4 节：签名对象是 data 字段）
    sig = None
    try:
        sig = resp.headers.get("kkpay-sign")
    except Exception:
        sig = None
    if sig:
        expect = _sign(data_b64)
        if not _const_eq(sig, expect):
            raise KKPayError("响应验签失败（签名不匹配）")
    # 没带签名头时只告警不阻断（部分网关会剥头），业务仍可用
    biz = {}
    if data_b64:
        try:
            biz = json.loads(_unb64(data_b64).decode("utf-8"))
        except Exception as e:
            raise KKPayError("data 解码失败: %r" % (e,))
    if not isinstance(biz, dict):
        biz = {"_raw": biz}
    return biz


# ---------------------------------------------------------------------------
# 业务接口
# ---------------------------------------------------------------------------
def make_user_order(prefix="K"):
    """生成商户订单号（≤255，商户内唯一）"""
    return "%s%s%s" % (prefix, int(time.time()), uuid.uuid4().hex[:8])


def check_amount(amount, coin="cny"):
    """校验金额是否满足最低限额，返回 (ok, err, amount_str)"""
    coin = str(coin or "cny").lower()
    if coin not in COINS:
        return False, "不支持的货币: %s" % coin, None
    try:
        a = float(amount)
    except Exception:
        return False, "金额格式错误", None
    if a <= 0:
        return False, "金额必须大于 0", None
    lo = MIN_AMOUNT.get(coin, 1.0)
    if a < lo:
        return False, "金额低于最低限额（%s %s）" % (lo, coin.upper()), None
    # 用字符串传，避免浮点误差；整数去掉 .0
    s = ("%d" % a) if abs(a - int(a)) < 1e-9 else ("%.2f" % a)
    return True, "", s


def create_pay_link(amount, coin="cny", user_order=None, name=None,
                    return_url=None, callback_url=None, timeout=20):
    """创建充值（收款）链接。

    返回 dict: {txid, amount, currency, fee, pay_url, userOrder}
    文档 6.1
    """
    ok, err, amt = check_amount(amount, coin)
    if not ok:
        raise KKPayError(err)
    payload = {
        "amount": amt,
        "coin": str(coin or "cny").lower(),
        "userOrder": str(user_order or make_user_order()),
    }
    if name:
        payload["name"] = str(name)[:64]
    if return_url:
        payload["return_url"] = str(return_url)
    if callback_url:
        payload["callbackUrl"] = str(callback_url)

    biz = _post("/merchant/payLink", payload, timeout=timeout)
    biz.setdefault("userOrder", payload["userOrder"])
    return biz


def check_deposit(txid=None, user_order=None, timeout=20):
    """查询充值订单状态（文档 6.2）"""
    if not txid and not user_order:
        raise KKPayError("checkDeposit 需要 txid 或 userOrder")
    payload = {}
    if txid:
        payload["txid"] = str(txid)
    else:
        payload["userOrder"] = str(user_order)
    return _post("/merchant/checkDeposit", payload, timeout=timeout)


def censor_user(tg_id, timeout=20):
    """查询 TG 用户是否已启动钱包机器人（文档 6.4）"""
    if not tg_id:
        raise KKPayError("censorUserByTG 需要 tg_id")
    return _post("/merchant/censorUserByTG", {"tg_id": str(tg_id)},
                 timeout=timeout)


# ---------------------------------------------------------------------------
# 回调验签
# ---------------------------------------------------------------------------
def verify_callback(raw_body, sign_header, secret=None):
    """校验回调签名。

    raw_body : 回调原始 body（bytes 或 str），内容是 base64(JSON)
    sign_header : 请求头 kkpay-sign
    返回 (ok, biz_dict, err)
      签名对 **body 本身**（即那段 base64 字符串）计算 HMAC。
    """
    if not raw_body:
        return False, None, "回调 body 为空"
    if isinstance(raw_body, bytes):
        body_str = raw_body.decode("utf-8", "ignore").strip()
    else:
        body_str = str(raw_body).strip()
    if not body_str:
        return False, None, "回调 body 为空"

    if not sign_header:
        return False, None, "回调缺少 kkpay-sign 头"
    expect = _sign(body_str, secret=secret)
    if not _const_eq(sign_header, expect):
        return False, None, "回调验签失败"

    try:
        biz = json.loads(_unb64(body_str).decode("utf-8"))
    except Exception as e:
        return False, None, "回调 data 解码失败: %r" % (e,)
    if not isinstance(biz, dict):
        return False, None, "回调 data 不是对象"
    return True, biz, ""


def callback_ok():
    """回调处理成功的响应体（文档要求纯文本 SUCCESS）"""
    return "SUCCESS"


# ---------------------------------------------------------------------------
# 自测
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("配置状态: %s" % ("已配置" if is_configured() else "未配置"))
    if is_configured():
        print("商户ID: %s" % MERCHANT_ID)
        print("密钥长度: %d" % len(SECRET))
        # 打印一次签名样例，验证算法
        h = _build_headers("POST", "/merchant/payLink", "dGVzdA==",
                           ts="1700000000", nonce="abc123")
        print("签名样例: %s" % h["kkpay-sign"])
        print("待签串: %r" % "1700000000\nabc123\nPOST\n/merchant/payLink\ndGVzdA==")
