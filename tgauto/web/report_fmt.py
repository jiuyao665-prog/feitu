# -*- coding: utf-8 -*-
"""report_fmt.py —— 自动报数的「全部格式自定义」引擎（mk380）

背景
----
原来格式是**写死在代码里**的几种（FMT_RESULT 那几个 key），
用户要改一个字都得改代码。现在改成：

    · 期号格式      → 可自定义（前缀/后缀/位数/是否补零）
    · 中奖格式      → 可自定义模板
    · 挂 格式       → 可自定义模板
    · 杀组格式      → 可自定义模板（单个杀组 / 杀组+预测两组）

模板占位符
----------
期号：
    $issue      期号（按期号格式加工后的结果）
    $raw        原始完整期号
    $seq        本轮第几期（01 02 03…）

杀组 / 形态：
    $kill       本次杀的组（如 杀大单）
    $kills      本次杀的所有组（空格连接，如「杀大单 杀小双」）
    $kill_n     本次杀了几组
    $keep       没杀的组（下注组，空格连接）

双组预测（杀组+预测两组）：
    $s1 $s2     预测的两个形态
    $p1 $p2     两个形态对应的预测和值
    $pred       预测段落

结果：
    $mark       结果标记（中/挂/特码）
    $sum        该期开奖和值
    $draw       开奖形态

杀组场景（用户明确要求）
------------------------
① 单杀              杀大单
② 单杀 + 预测两组   杀大单 大双小双
③ 双杀 + 预测两组   杀大单小双 小单大双

规则：预测的两组**绝不能包含任何一个被杀组**
    · 杀 1 组 → 剩余 3 组里挑 2 组
    · 杀 2 组 → 剩余 2 组全用
    · 杀 ≥3 组 → 剩余不足 2 组，退回单杀
"""

import re

# ---------------------------------------------------------------------------
# 默认格式（不改就是原来那样，向后兼容）
# ---------------------------------------------------------------------------
DEFAULT_FORMAT = {
    "issue": {
        "mode": "tail2",      # full 完整 / tail3 尾3 / tail2 尾2 / none 不显示
        "pre": "",            # 前缀，如 "第"
        "suf": ".",           # 后缀，如 "." 或 "期"
        "pad": True,          # tail 时补前导零
    },
    "hit": "$issue$kill$mark$sum",
    "miss": "$issue$kill$mark$sum",
    "exact": "$seq.$s1$s2$p1.$p2$mark$sum",
    "pending": "$issue$kill",
    "pendingDual": "$seq.$s1$s2$p1.$p2",
    "pendingKillPred": "$seq.$kill $s1$s2",
    "killPred": "$seq.$kill $s1$s2$mark$sum",
    "markHit": "🀄",
    "markMiss": "🍉",
    "markExact": "🈵",
    "killWord": "杀",
}

FORMAT_PRESETS = [
    {
        "key": "dot_sum",
        "label": "点号+和值：99.杀大单🀄15",
        "fmt": {
            "issue": {"mode": "tail2", "pre": "", "suf": ".", "pad": True},
            "hit": "$issue$kill$mark$sum",
            "miss": "$issue$kill$mark$sum",
            "pending": "$issue$kill",
        },
    },
    {
        "key": "dot",
        "label": "点号无和值：99.杀大单🀄",
        "fmt": {
            "issue": {"mode": "tail2", "pre": "", "suf": ".", "pad": True},
            "hit": "$issue$kill$mark",
            "miss": "$issue$kill$mark",
            "pending": "$issue$kill",
        },
    },
    {
        "key": "qi_sum",
        "label": "期字+和值：62期杀大单🀄11",
        "fmt": {
            "issue": {"mode": "tail2", "pre": "", "suf": "期", "pad": True},
            "hit": "$issue$kill$mark$sum",
            "miss": "$issue$kill$mark$sum",
            "pending": "$issue$kill",
        },
    },
    {
        "key": "nokill",
        "label": "省略杀字：99.大单🀄15",
        "fmt": {
            "issue": {"mode": "tail2", "pre": "", "suf": ".", "pad": True},
            "hit": "$issue$kill$mark$sum",
            "miss": "$issue$kill$mark$sum",
            "pending": "$issue$kill",
            "killWord": "",
        },
    },
    {
        "key": "full_issue",
        "label": "完整期号：第3503165期 杀大单🀄15",
        "fmt": {
            "issue": {"mode": "full", "pre": "第", "suf": "期 ", "pad": False},
            "hit": "$issue$kill$mark$sum",
            "miss": "$issue$kill$mark$sum",
            "pending": "$issue$kill",
        },
    },
    {
        "key": "killpred",
        "label": "杀+预测两组：15.杀大单 小双小单🀄13",
        "fmt": {
            "issue": {"mode": "none", "pre": "", "suf": "", "pad": False},
            # 【mk412】去掉预测和值 $p1.$p2（用户没要）
            "killPred": "$seq.$kill $s1$s2$mark$sum",
            "pendingKillPred": "$seq.$kill $s1$s2",
        },
    },
]

PRESET_MAP = {p["key"]: p for p in FORMAT_PRESETS}
DEFAULT_PRESET = "dot_sum"

TOKENS = (
    "$issue", "$raw", "$seq",
    "$kill", "$kills", "$kill_n", "$keep",
    "$s1", "$s2", "$p1", "$p2", "$pred",
    "$mark", "$sum", "$draw",
)

COMBO_ALL = ("大单", "大双", "小单", "小双")
_OTHER_SHAPES = ("大", "小", "单", "双", "龙", "虎", "边", "中", "合")


# ---------------------------------------------------------------------------
# 期号
# ---------------------------------------------------------------------------
def fmt_issue(raw_issue, cfg=None):
    c = dict(DEFAULT_FORMAT["issue"])
    if isinstance(cfg, dict):
        c.update({k: v for k, v in cfg.items() if k in ("mode", "pre", "suf", "pad")})
    raw = str(raw_issue or "")
    mode = str(c.get("mode") or "tail2")
    if mode == "none":
        body = ""
    elif mode == "full":
        body = raw
    elif mode == "tail3":
        body = raw[-3:] if len(raw) >= 3 else raw
    else:
        body = raw[-2:] if len(raw) >= 2 else raw
    # pad：只有「原期号不足该位数」时才补零（3503165 尾2 = 65，本来就是 2 位，不补）
    if body and c.get("pad") and mode in ("tail3", "tail2"):
        want = 3 if mode == "tail3" else 2
        if len(raw) < want:
            body = body.zfill(want)
    return "%s%s%s" % (str(c.get("pre") or ""), body, str(c.get("suf") or ""))


# ---------------------------------------------------------------------------
# 杀组解析
# ---------------------------------------------------------------------------
def split_kills(kill):
    """把「大单」/「大单 小双」/「大单小双」统一拆成组列表。

    难点：「大单小双」= 大单 + 小双（4 字 2 组），不能拆成「大单小」+「双」。
    做法：按 2 字贪婪切分，且每段都必须是合法组合词。
    """
    s = str(kill or "").strip()
    if not s:
        return []
    parts = [x for x in re.split(r"[\s,，、+＋/]+", s) if x]
    out = []
    for p in parts:
        out.extend(_split_one(p))
    seen = set()
    res = []
    for x in out:
        if x not in seen:
            seen.add(x)
            res.append(x)
    return res


def _split_one(p):
    p = str(p or "").strip()
    if not p:
        return []
    if p in COMBO_ALL:
        return [p]
    if p in _OTHER_SHAPES:
        return [p]
    if len(p) % 2 == 0:
        chunks = [p[i:i + 2] for i in range(0, len(p), 2)]
        if all(c in COMBO_ALL for c in chunks):
            return chunks
    return [p]


def kill_display(kills, cfg=None):
    """按「杀组措辞」渲染：杀大单 / 大单 / 杀大单小双"""
    c = cfg if isinstance(cfg, dict) else {}
    word = c.get("killWord", DEFAULT_FORMAT["killWord"])
    if word is None:
        word = DEFAULT_FORMAT["killWord"]
    return "%s%s" % (str(word or ""), "".join(kills or []))


def keep_shapes(kills):
    ks = set(kills or [])
    return [c for c in COMBO_ALL if c not in ks]


def pick_pred_pair(kills, seed=None, allowed=None):
    """从「没被杀的组」里挑 2 个预测形态（绝不能包含被杀组）。"""
    import random as _rnd
    pool = keep_shapes(kills)
    if allowed:
        pool = [x for x in pool if x in allowed]
    if len(pool) < 2:
        return []
    if len(pool) == 2:
        return list(pool)
    r = _rnd.Random(seed) if seed is not None else _rnd.Random()
    pair = r.sample(pool, 2)
    return sorted(pair, key=lambda x: COMBO_ALL.index(x) if x in COMBO_ALL else 99)


# ---------------------------------------------------------------------------
# 渲染
# ---------------------------------------------------------------------------
FORMAT_KEYS = (
    "hit", "miss", "exact", "pending", "pendingDual",
    "pendingKillPred", "killPred",
    "markHit", "markMiss", "markExact", "killWord",
)


def merge_format(custom=None):
    """把用户自定义格式合并进默认。

    【mk380 修复】原来只认 DEFAULT_FORMAT 里已有的 key，用户传了
    DEFAULT_FORMAT 里没有的（如只写 hit 不写 miss）就会把 miss 漏成空，
    渲染出来是空行。现在按 FORMAT_KEYS 白名单接收，缺的补默认。
    """
    out = dict(DEFAULT_FORMAT)
    if isinstance(custom, dict):
        for k in FORMAT_KEYS:
            if k in custom and custom[k] is not None:
                out[k] = custom[k]
        if isinstance(custom.get("issue"), dict):
            d = dict(DEFAULT_FORMAT["issue"])
            d.update({kk: vv for kk, vv in custom["issue"].items() if kk in d})
            out["issue"] = d
    return out


def render(tpl, **kw):
    s = str(tpl or "")
    for t in sorted(TOKENS, key=len, reverse=True):
        s = s.replace(t, "" if kw.get(t[1:]) is None else str(kw.get(t[1:])))
    return s


def check_tokens(tpl):
    """返回模板里出现但不在白名单内的 $xxx。"""
    bad = []
    for m in re.finditer(r"\$[A-Za-z_][A-Za-z0-9_]*", str(tpl or "")):
        if m.group(0) not in TOKENS:
            bad.append(m.group(0))
    return sorted(set(bad))


def build_ctx(issue=None, seq=None, kills=None, sumv=None, draw=None,
              s1=None, s2=None, p1=None, p2=None, mark=None, killWord=None,
              rawIssue=None):
    ks = list(kills or [])
    word = DEFAULT_FORMAT["killWord"] if killWord is None else killWord
    return {
        "issue": issue if issue is not None else "",
        # 【mk380】$raw 必须是**原始完整期号**，不能用加工后的 $issue
        "raw": (rawIssue if rawIssue is not None else issue) or "",
        "seq": seq if seq is not None else "",
        # $kill 自带「杀」字（受 killWord 控制）；模板里不要再手写「杀」
        "kill": ("%s%s" % (word or "", "".join(ks))) if ks else "",
        "kills": " ".join("%s%s" % (word or "", k) for k in ks),
        "kill_n": len(ks),
        # 【mk411】$keep 改成**不加空格**连写（如 大双小单小双）。
        #   用户明确示例就是连写；带空格会变成「大双 小单 小双」，与预期不符。
        "keep": "".join(keep_shapes(ks)),
        "s1": s1 if s1 is not None else "",
        "s2": s2 if s2 is not None else "",
        "p1": p1 if p1 is not None else "",
        "p2": p2 if p2 is not None else "",
        "pred": "%s%s%s.%s" % (s1 or "", s2 or "",
                               "" if p1 is None else p1,
                               "" if p2 is None else p2),
        "mark": mark if mark is not None else "",
        "sum": "" if sumv is None else int(sumv),
        "draw": draw if draw is not None else "",
    }


def render_line(fmt, kind, issue_raw=None, seq=None, kills=None, sumv=None,
                draw=None, s1=None, s2=None, p1=None, p2=None):
    """渲染一行播报。kind: pending / hit / miss / exact / killPred"""
    f = merge_format(fmt)
    ist = fmt_issue(issue_raw, f.get("issue"))
    ctx = build_ctx(issue=ist, seq=seq, kills=kills, sumv=sumv, draw=draw,
                    s1=s1, s2=s2, p1=p1, p2=p2, killWord=f.get("killWord"),
                    rawIssue=issue_raw)
    if kind == "hit":
        ctx["mark"] = f.get("markHit") or "🀄"
        tpl = f.get("hit")
    elif kind == "exact":
        ctx["mark"] = f.get("markExact") or "🈵"
        tpl = f.get("exact")
    elif kind == "miss":
        ctx["mark"] = f.get("markMiss") or "🍉"
        tpl = f.get("miss")
    elif kind == "killPred":
        tpl = f.get("killPred")
    elif kind == "pendingKillPred":
        tpl = f.get("pendingKillPred")
    elif kind == "pendingDual":
        tpl = f.get("pendingDual")
    else:
        tpl = f.get("pending")
    return render(tpl, **ctx)


def render_killpred(fmt, seq=None, issue_raw=None, kills=None,
                    s1=None, s2=None, p1=None, p2=None,
                    done=False, hit=None, sumv=None, exact=None):
    """杀组 + 预测两组：未开奖 / 结算两种模板。

    【mk411】结算标记现在有**三种**状态（用户明确要求）：
      · 被杀组命中      → 🀄（markHit）
      · 预测的两个组命中 → 🈵（markExact）
      · 都没中          → 🍉（markMiss）
    以前这里只有 hit / miss 两分支，导致「预测组合命中」被错标成 🀄。
    exact 传 None 时（老调用方）退回原行为，不会莫名其妙变成 🈵。
    """
    f = merge_format(fmt)
    ist = fmt_issue(issue_raw, f.get("issue"))
    ctx = build_ctx(issue=ist, seq=seq, kills=kills, sumv=sumv,
                    s1=s1, s2=s2, p1=p1, p2=p2, killWord=f.get("killWord"),
                    rawIssue=issue_raw)
    if not done:
        return render(f.get("pendingKillPred"), **ctx)
    if exact:
        ctx["mark"] = f.get("markExact") or "🈵"
    elif hit:
        ctx["mark"] = f.get("markHit") or "🀄"
    else:
        ctx["mark"] = f.get("markMiss") or "🍉"
    if sumv is None:
        ctx["sum"] = ""
    return render(f.get("killPred"), **ctx)


def render_dual(fmt, seq=None, issue_raw=None, s1=None, s2=None, p1=None, p2=None,
                done=False, hit=None, exact=None, sumv=None):
    """双组（无杀）专用。"""
    f = merge_format(fmt)
    ist = fmt_issue(issue_raw, f.get("issue"))
    ctx = build_ctx(issue=ist, seq=seq, sumv=sumv, s1=s1, s2=s2, p1=p1, p2=p2,
                    rawIssue=issue_raw)
    if not done:
        return render(f.get("pendingDual"), **ctx)
    if exact:
        ctx["mark"] = f.get("markExact") or "🈵"
        return render(f.get("exact"), **ctx)
    ctx["mark"] = f.get("markHit") if hit else (f.get("markMiss") or "🍉")
    return render(f.get("hit") if hit else f.get("miss"), **ctx)