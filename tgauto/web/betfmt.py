# -*- coding: utf-8 -*-
"""【mk101】下注文案分隔符统一出口。

—— 为什么需要这个模块 ——
mk100 在「投注配置 → 下注格式」加了三种格式（slash/plain/ya），
但只改了 engine_core 的出口层（assemble_bet_content / _norm_bet_message）。
引擎真正发单时走的是各模块自己的 build()：

    bet_store.build()     普通下注      → 硬编码 "%s/%s"
    custom_play.build()   自定义玩法    → 硬编码 "%s/%s"
    pair_store.build()    特殊杀组      → 硬编码 "%s/%s"
    chase_store.bet_text() 自动追号     → 硬编码 "%s/%s"

这些地方完全没读 betFormat，所以用户选了「无分隔 / 押字连接」
发出的还是「大单/25 双/50」——表现为「选了但没用」。

—— 本模块做什么 ——
提供统一拼接口，分隔符从**当前用户**的 engine_settings.json 解析：
    slash → "/"      大单/100
    plain → ""       大单100
    ya    → "押"     大单押100
旧配置没有 betFormat 时回落到 sepBall；sepBall 为空串也尊重（= plain）。

用法：
    import betfmt
    text = betfmt.join_pairs([(it["content"], per) for it in items])
    text = betfmt.join_pairs(rows, fmt_amt=_fmt_amt)     # 自定义金额格式化
    one = betfmt.pair("大单", 100)
"""
import os
import json
import time

try:
    import settings_model as _sm
except Exception:                                    # 兜底：包缺失时自带映射
    _sm = None

try:
    import user_ctx as _uc
except Exception:
    _uc = None

# betFormat → 实际分隔符（与 settings_model.BET_FORMAT_SEP 保持同步）
BET_FORMAT_SEP = dict(getattr(_sm, "BET_FORMAT_SEP", None) or {
    "slash": "/",
    "plain": "",
    "ya": "\u62bc",
})

DEFAULT_SEP = "/"

# 落盘配置缓存：key = (path, mtime, size)
_CACHE = {"key": None, "cfg": None}


def _settings_path():
    """当前用户的 engine_settings.json 路径（不存在则返回 None）。"""
    if _uc is not None:
        try:
            return _uc.path_of("engine_settings.json", create=False)
        except Exception:
            pass
    return None


def load_settings():
    """读当前用户的引擎配置（带 mtime 缓存，读不到返回空 dict）。"""
    p = _settings_path()
    if not p:
        return {}
    try:
        st = os.stat(p)
        key = (p, st.st_mtime, st.st_size)
    except Exception:
        return {}
    if _CACHE["key"] == key and isinstance(_CACHE["cfg"], dict):
        return _CACHE["cfg"]
    cfg = {}
    try:
        with open(p, "r", encoding="utf-8") as f:
            raw = f.read()
        cfg = json.loads(raw) if raw.strip().startswith("{") else {}
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception:
        cfg = {}
    _CACHE["key"] = key
    _CACHE["cfg"] = cfg
    return cfg


def resolve_sep(cfg=None):
    """解析「内容↔金额」分隔符。

    注意：plain 格式的分隔符是**空串**，绝不能用 `or "/"` 兜底。
    """
    if cfg is None:
        cfg = load_settings()
    if not isinstance(cfg, dict):
        return DEFAULT_SEP
    fmt = cfg.get("betFormat")
    if fmt in BET_FORMAT_SEP:
        return BET_FORMAT_SEP[fmt]
    # 兼容旧配置：没有 betFormat 时按 sepBall；空串原样保留
    sp = cfg.get("sepBall", DEFAULT_SEP)
    if sp is None:
        return DEFAULT_SEP
    return sp


def _amt_text(amount, fmt_amt=None):
    """金额转文本；空 / 0 视为无金额（只输出内容）。"""
    if amount is None or amount == "" or amount == 0:
        return ""
    if fmt_amt is not None:
        try:
            return str(fmt_amt(amount))
        except Exception:
            pass
    try:
        fv = float(amount)
        return "%d" % int(fv) if fv == int(fv) else ("%g" % fv)
    except (TypeError, ValueError):
        return str(amount)


def pair(content, amount, sep=None, fmt_amt=None):
    """拼一组「内容+分隔符+金额」。无金额时只返回内容。"""
    c = (content or "").strip() if isinstance(content, str) else str(content or "")
    if not c:
        return ""
    if sep is None:
        sep = resolve_sep()
    a = _amt_text(amount, fmt_amt)
    if not a:
        return c
    return "%s%s%s" % (c, sep, a)


def join_pairs(items, sep=None, fmt_amt=None, content_key="content",
               amount_key="amount"):
    """把多组拼成最终文案（组间单个空格）。

    items 支持两种形态：
      - dict 列表：取 content_key / amount_key 字段
      - (content, amount) 元组列表
    """
    if sep is None:
        sep = resolve_sep()
    out = []
    for it in (items or []):
        try:
            if isinstance(it, dict):
                c = it.get(content_key)
                a = it.get(amount_key)
            else:
                c, a = it[0], it[1]
        except Exception:
            continue
        p = pair(c, a, sep=sep, fmt_amt=fmt_amt)
        if p:
            out.append(p)
    return " ".join(out)


def join_numbers(numbers, amount, sep=None, fmt_amt=None):
    """追号用：多个和值号码 + 统一单注额（0/500 1/500 → 0押500 1押500）。"""
    if sep is None:
        sep = resolve_sep()
    out = []
    for n in (numbers or []):
        p = pair(str(n), amount, sep=sep, fmt_amt=fmt_amt)
        if p:
            out.append(p)
    return " ".join(out)
