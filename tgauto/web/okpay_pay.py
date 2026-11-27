# -*- coding: utf-8 -*-
"""okpay_pay.py —— OKPay 商户支付 SDK（创建支付链接 / 查单 / 回调验签）

对接文档要点（docs.okaypay.me · HMAC-SHA256 新协议）：
  · 接口根地址  https://api.okaypay.me
  · 接口前缀    /shop
  · 请求方式    POST  application/x-www-form-urlencoded
  · 传输        HTTPS，编码 UTF-8
  · 凭据        id(App ID) 明文提交；token(密钥) 只用于本地算签名、绝不传输

签名（两步）：
  ① 构造签名原文 base：
     - 去掉 sign 字段
     - 去掉值为 null / "" 的字段（**数字 0、字符串 "0"、false 必须保留**）
     - 嵌套对象用点号展开：{"data":{"order_id":"x"}} -> data.order_id=x
     - 布尔转 true/false；数字按原始字符串形式，**不要重新格式化**
       （"100.5" 不能变成 100.50 或 100）
     - 按键名 ASCII 升序排序
     - key=value 用 & 直接拼接，**值不做 URL 编码**
  ② sign = UPPER(HMAC_SHA256(base, token))   # 64 位大写十六进制

通用响应：
  成功:  {"status":"success","code":200,"data":{...},"id":10001,"sign":"ABCD..."}
         —— 仅 status=="success" 时带 sign，需验签后再信任
  失败:  {"status":"warning","msg":"订单不存在!"}  —— 无签名，直接读 msg

回调（7.1 充值成功 type=deposit）：
  body 是 JSON，字段：order_id / unique_id / pay_user_id / amount / coin
                      / status(1=已支付) / type
  验签：用 token 对「去掉 sign 后的整个 body」按同一算法重算并比对，
        data 为嵌套对象按点号展开
  处理成功返回 HTTP 200（非 200 平台最多重试约 5 次）
"""
import hashlib
import hmac
import json
import os
import time
import uuid

API_BASE = os.environ.get("OKPAY_API_BASE") or "https://api.okaypay.me"
PREFIX = os.environ.get("OKPAY_PREFIX") or "/shop"
APP_ID = os.environ.get("OKPAY_APP_ID") or ""
TOKEN = os.environ.get("OKPAY_TOKEN") or ""

COINS = ("USDT", "TRX", "CNY")
MIN_AMOUNT = {"USDT": 1.0, "TRX": 1.0, "CNY": 1.0}

SUCCESS_STATUS = "success"


class OKPayError(Exception):
    pass


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------
def _now_ts():
    return str(int(time.time()))


def _nonce():
    # 文档要求 8–128 位随机串
    return uuid.uuid4().hex


def _const_eq(a, b):
    try:
        return hmac.compare_digest(str(a or ""), str(b or ""))
    except Exception:
        return False


def is_configured():
    return bool(APP_ID and TOKEN)


def _to_str(v):
    """按文档要求把值转成签名字符串。

    ⚠ 数字/字符串一律用「原始字符串形式」，不重新格式化金额：
      "100.5" 保持 "100.5"（不能变 100.50 / 100）
      布尔 -> "true"/"false"
      数字 0 / "0" / false 都必须保留
    """
    if isinstance(v, bool):
        return "true" if v else "false"
    if v is None:
        return None
    if isinstance(v, (int, float)):
        # 避免 100.0 变 "100.0"；但 0.5 要保持
        if isinstance(v, float) and v.is_integer():
            return str(int(v))
        return repr(v) if isinstance(v, float) else str(v)
    return str(v)


def _flatten(payload, prefix=""):
    """把嵌套 dict 展平成 {点号路径: 值}"""
    out = {}
    if not isinstance(payload, dict):
        return out
    for k, v in payload.items():
        key = ("%s.%s" % (prefix, k)) if prefix else str(k)
        if isinstance(v, dict):
            out.update(_flatten(v, key))
        else:
            out[key] = v
    return out


def build_sign_base(payload):
    """构造签名原文 base（文档 2.1 的 6 步）"""
    flat = _flatten(payload or {})
    items = []
    for k, v in flat.items():
        if k == "sign":
            continue
        s = _to_str(v)
        # 去掉 null 与空字符串；但 0/"0"/false 保留（_to_str 已保证非 None 非 ""）
        if s is None or s == "":
            continue
        items.append((k, s))
    items.sort(key=lambda kv: kv[0])          # ASCII 升序
    return "&".join("%s=%s" % (k, v) for k, v in items)


def calc_sign(payload, token=None):
    """sign = UPPER(HMAC_SHA256(base, token))"""
    base = build_sign_base(payload)
    key = (token if token is not None else TOKEN) or ""
    mac = hmac.new(key.encode("utf-8"), base.encode("utf-8"), hashlib.sha256)
    return mac.hexdigest().upper()


# ---------------------------------------------------------------------------
# 请求
# ---------------------------------------------------------------------------
def _post(path, params, timeout=20):
    """POST application/x-www-form-urlencoded"""
    if not is_configured():
        raise OKPayError("okpay 未配置（缺 APP_ID / TOKEN）")

    payload = dict(params or {})
    payload["id"] = APP_ID
    payload["timestamp"] = _now_ts()
    payload["nonce"] = _nonce()
    payload["sign"] = calc_sign(payload)

    # 发送时用普通 urlencode（签名原文不做编码，但表单提交需要编码）
    try:
        import requests
    except Exception as e:
        raise OKPayError("缺少 requests: %r" % (e,))

    url = API_BASE.rstrip("/") + PREFIX.rstrip("/") + path
    try:
        r = requests.post(url, data=payload, timeout=timeout,
                          headers={"Content-Type":
                                   "application/x-www-form-urlencoded"})
    except Exception as e:
        raise OKPayError("网络异常: %r" % (e,))

    try:
        outer = r.json()
    except Exception:
        raise OKPayError("响应非 JSON (HTTP %s): %s"
                         % (getattr(r, "status_code", "?"),
                            (getattr(r, "text", "") or "")[:200]))

    st = str(outer.get("status") or "")
    if st != SUCCESS_STATUS:
        raise OKPayError("okpay 返回失败: %s" % (outer.get("msg") or st))

    # 成功报文带 sign，必须验签后再信任
    sig = outer.get("sign")
    if sig:
        expect = calc_sign(outer)
        if not _const_eq(sig, expect):
            raise OKPayError("响应验签失败（签名不匹配）")

    data = outer.get("data")
    return data if isinstance(data, dict) else (data or {})


# ---------------------------------------------------------------------------
# 业务接口
# ---------------------------------------------------------------------------
def make_unique_id(prefix="OK"):
    return "%s%s%s" % (prefix, int(time.time()), uuid.uuid4().hex[:8])


def check_amount(amount, coin="CNY"):
    coin = str(coin or "CNY").upper()
    if coin not in COINS:
        return False, "不支持的币种: %s（仅 USDT/TRX/CNY）" % coin, None
    try:
        a = float(amount)
    except Exception:
        return False, "金额格式错误", None
    if a <= 0:
        return False, "金额必须大于 0", None
    lo = MIN_AMOUNT.get(coin, 1.0)
    if a < lo:
        return False, "金额低于最低限额（%s %s）" % (lo, coin), None
    s = ("%d" % a) if abs(a - int(a)) < 1e-9 else ("%.2f" % a)
    return True, "", s


def create_pay_link(amount, coin="CNY", unique_id=None, name=None,
                    return_url=None, callback_url=None, timeout=20):
    """创建支付链接（文档 6.1）

    返回 {"order_id", "pay_url", "status", "unique_id"}
    """
    ok, err, amt = check_amount(amount, coin)
    if not ok:
        raise OKPayError(err)
    p = {
        "amount": amt,
        "coin": str(coin or "CNY").upper(),
        "unique_id": str(unique_id or make_unique_id()),
    }
    if name:
        p["name"] = str(name)[:64]
    if return_url:
        p["return_url"] = str(return_url)
    if callback_url:
        p["callback_url"] = str(callback_url)

    data = _post("/payLink", p, timeout=timeout)
    data.setdefault("unique_id", p["unique_id"])
    return data


def check_deposit(unique_id, timeout=20):
    """查询充值订单（文档 6.2）"""
    if not unique_id:
        raise OKPayError("checkDeposit 需要 unique_id")
    return _post("/checkDeposit", {"unique_id": str(unique_id)},
                 timeout=timeout)


def check_transfer_by_txid(order_id, timeout=20):
    """按平台订单号查询（文档 6.3）"""
    if not order_id:
        raise OKPayError("checkTransferByTxid 需要 order_id")
    return _post("/checkTransferByTxid", {"order_id": str(order_id)},
                 timeout=timeout)


def censor_user(tg_id, timeout=20):
    """查询用户（文档 6.5）"""
    return _post("/censorUserByTG", {"tg_id": str(tg_id)}, timeout=timeout)


def balance(timeout=20):
    """查询商户余额（文档 6.6）"""
    return _post("/balance", {}, timeout=timeout)


# ---------------------------------------------------------------------------
# 回调验签
# ---------------------------------------------------------------------------
def verify_callback(body_obj, sign=None, token=None):
    """校验回调签名。

    body_obj : 已解析的回调 dict（含 status/code/data/id/sign）
    sign     : 可显式传；不传则取 body_obj["sign"]
    返回 (ok, data_dict, err)

    文档 7 节：用 token 对「去掉 sign 后的整个 body」重算并比对，
              data 为嵌套对象按点号展开（build_sign_base 已处理）。
    """
    if not isinstance(body_obj, dict):
        return False, None, "回调不是 JSON 对象"
    _sign = sign if sign is not None else body_obj.get("sign")
    if not _sign:
        return False, None, "回调缺少 sign"

    expect = calc_sign(body_obj, token=token)
    if not _const_eq(_sign, expect):
        return False, None, "回调验签失败"

    st = str(body_obj.get("status") or "")
    if st != SUCCESS_STATUS:
        return False, None, "回调 status 非 success: %s" % st

    data = body_obj.get("data")
    if not isinstance(data, dict):
        return False, None, "回调 data 不是对象"
    return True, data, ""


# ---------------------------------------------------------------------------
# 自测
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    print("配置状态: %s" % ("已配置" if is_configured() else "未配置"))
    if is_configured():
        print("App ID: %s" % APP_ID)
        print("Token 长度: %d" % len(TOKEN))
    # 用文档 2.1 的示例验证签名原文构造
    demo = {"id": "10001", "amount": "100.5", "coin": "USDT",
            "unique_id": "ORDER-1", "timestamp": "1782680000",
            "nonce": "a1b2c3d4e5"}
    print()
    print("签名原文样例:")
    print("  ", build_sign_base(demo))
    expect = "amount=100.5&coin=USDT&id=10001&nonce=a1b2c3d4e5&timestamp=1782680000&unique_id=ORDER-1"
    print("文档期望:")
    print("  ", expect)
    print("一致:", build_sign_base(demo) == expect)