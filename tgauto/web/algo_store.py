# -*- coding: utf-8 -*-
"""
算法广场：用户算法库 + 真实回测统计
------------------------------------
存储：algos_store.json
统计口径（对齐 ft-28 算法广场截图）：
  - rate20  : 近 20 期命中率
  - rate100 : 近 100 期命中率
  - cur_hit : 当前连中（从最新期往回连续命中数）
  - cur_miss: 当前连挂（从最新期往回连续未中数）
  - hit100  : 近 100 期内的最长连中
  - miss100 : 近 100 期内的最长连挂
  - max_hit : 该算法全部可回测样本内的历史最大连中
  - max_miss: 历史最大连挂
判定规则复用 pc28_ai.judge（dx/ds 同类=对；sz 不同类=对）

公式安全：仅允许白名单字符 + 有限长度，用受限 eval（无 __builtins__）
"""
import json
import os
import re
import time
import threading

import pc28_ai

try:
    import markov_jnd28
except Exception:                       # 马尔可夫模块缺失时降级为纯公式库
    markov_jnd28 = None

_DIR = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None


def _store_path():
    """当前用户的算法库文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("algos_store.json")
        except Exception:
            pass
    return os.path.join(_DIR, "algos_store.json")
_LOCK = threading.Lock()

# 公式白名单：只允许这些字符出现
_FORMULA_OK = re.compile(r"^[0-9a-dA-D\+\-\*/%\(\)\s\.]{1,200}$")
# 变量名白名单
_ALLOWED_VARS = ("a1", "b1", "c1", "d1", "a2", "b2", "c2", "d2",
                 "a3", "b3", "c3", "d3")

CATS = ("dx", "ds", "sz", "dz", "q4")   # 大小 / 单双 / 杀组 / 双组对角 / 四组单组
CAT_NAME = {"dx": "大小算法", "ds": "单双算法", "sz": "杀组算法",
            "dz": "双组算法", "q4": "单组算法"}


def _now():
    return int(time.time())


def _formula_ok(formula):
    """【mk431 安全修复】公式白名单校验。

    原实现只有一条正则：
        _FORMULA_OK = r"^[0-9a-dA-D\\+\\-\\*/%\\(\\)\\s\\.]{1,200}$"
    它允许 `*`，而 `*` 连续出现就是 Python 的幂运算 `**`。实测：

        9**9**9**9     -> 通过白名单（eval 会算一个天文数字，CPU 打满几十秒）
        7**(10**8)     -> 通过白名单

    而 `algo_store.compute_stats()` 还要在 500 期历史上**循环 500 次**
    调用 predict_value → 单次请求就能把 worker 卡死。
    且 `/api/algorithms/create` 命中 FREE_API_PREFIX 的 `/api/algo` 前缀，
    **免费版用户也能打**（`/api/n28/backtest` 更是匿名可用）。

    修法：在原有字符白名单之上再加三条结构限制：
      ① 禁止 `**`（幂运算）——本项目公式从不需要幂
      ② 禁止连续运算符（`++` `+-` `*/` 等），它们只可能是构造出来的怪异表达式
      ③ 长度/嵌套括号层数限制，防深度递归
    """
    f = str(formula or "")
    if not f:
        return False, "公式为空"
    if not _FORMULA_OK.match(f):
        return False, "公式含非法字符（只允许数字、a1~d3、+ - * / % ( )）"
    if "**" in f:
        return False, "公式不允许使用幂运算（**）"
    if "//" in f:
        return False, "公式不允许使用整除（//）"
    # 连续运算符（跳过括号和空格）
    if re.search(r"[+\-*/%][+\-*/%]", f.replace(" ", "")):
        return False, "公式存在连续运算符"
    # 括号深度（防解析/求值过深）
    depth = 0
    for ch in f:
        if ch == "(":
            depth += 1
            if depth > 12:
                return False, "公式嵌套过深"
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False, "公式括号不匹配"
    if depth != 0:
        return False, "公式括号不匹配"
    return True, ""


def _safe_eval(formula, idx, data):
    """
    受限求值：把 a1/d2 等变量替换为具体数字后 eval。
    只允许四则运算与取模，禁函数调用/属性访问/下划线。
    """
    _ok, _why = _formula_ok(formula)
    if not _ok:
        raise ValueError(_why)
    if "__" in formula:
        raise ValueError("公式含非法字符")
    f = str(formula)
    for name, off, field in pc28_ai._VARS:
        if name in f:
            vi = idx + off
            if vi >= len(data):
                raise ValueError("数据不足，无法取 %s" % name)
            val = int(data[vi].get(field, 0) or 0)
            f = re.sub(r"\b%s\b" % name, str(val), f)
    # 变量没被完全替换（如 a9）=> 非法
    # 【mk431】这里也要复查一次：变量替换后可能凑出 `**`
    #   （例如 `a1*a1` 本身没问题，但 `a1**a1` 替换前就会被 _formula_ok 拦下）
    if re.search(r"[a-zA-Z_]", f):
        raise ValueError("公式含未知变量")
    if "**" in f:
        raise ValueError("公式不允许使用幂运算（**）")
    return eval(f, {"__builtins__": {}}, {})   # noqa: S307 已做白名单校验


def compute_stats(formula, cat, data):
    """对单条算法做全量回测，返回完整统计 dict。"""
    ti = pc28_ai.TYPE_MAP.get(cat, 0)
    n = len(data)
    # 每条判定从 idx=0（最新期的下一期由 idx=0 公式给出，实际比对 data[0]... ）
    # 对齐 backtest 的口径：用 idx 推导 pred，与 data[idx-1] 相比对不可比，
    # 这里采用与 pc28_ai.backtest 完全一致的口径：pred(idx) vs actual(idx-1)
    seq = []          # True=命中，按时间从新到旧
    for i in range(1, n):
        try:
            p = pc28_ai.predict_value(formula, i, data)
        except Exception:
            break
        act = int(data[i - 1].get("he", 0) or 0)
        seq.append(pc28_ai.judge(ti, p, act) == "对")
    if not seq:
        return None
    total = len(seq)

    def _rate(k):
        sub = seq[:k]
        return round(sum(1 for x in sub if x) / len(sub) * 100, 1) if sub else 0.0

    def _cur(flag):
        c = 0
        for x in seq:
            if x is flag:
                c += 1
            else:
                break
        return c

    def _longest(k, flag):
        best = cur = 0
        for x in seq[:k]:
            if x is flag:
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        return best

    return {
        "rate20": _rate(20),
        "rate100": _rate(100),
        "rate_all": _rate(total),
        "samples": total,
        "cur_hit": _cur(True),
        "cur_miss": _cur(False),
        "hit100": _longest(100, True),
        "miss100": _longest(100, False),
        "max_hit": _longest(total, True),
        "max_miss": _longest(total, False),
    }


def compute_predict(formula, cat, data):
    """算出该算法对"下一期"的预测。返回 (predict_value:int, predict_text:str) 或 None。
    口径与 compute_stats 一致：idx=0 代表下一期。"""
    if not data:
        return None
    ti = pc28_ai.TYPE_MAP.get(cat, 0)
    try:
        pv = pc28_ai.predict_value(formula, 0, data)
    except Exception:
        return None
    try:
        txt = pc28_ai.describe(ti, pv)
    except Exception:
        txt = ""
    return (int(pv), txt)

# 内置算法的作者标记（这些不可删除）
BUILTIN_AUTHORS = ("系统", "数据推导", "自研模型")

# 自研模型算法的 kind 标记（formula 字段存的是声明式参数，不是 a1~d3 公式）
KIND_MARKOV = "markov"


def _markov_params_of(item):
    """从条目里解出马尔可夫参数。formula 形如 'type=dx;order=2'"""
    if (item or {}).get("kind") != KIND_MARKOV:
        return None
    raw = item.get("formula") or ""
    kv = {}
    for seg in raw.split(";"):
        if "=" in seg:
            k, v = seg.split("=", 1)
            kv[k.strip()] = v.strip()
    t = kv.get("type", "")
    if t not in ("dx", "ds", "sz", "dz", "q4"):
        return None
    try:
        o = int(kv.get("order", 2))
    except Exception:
        o = 2
    if o not in (1, 2):
        o = 2
    return t, o


def _markov_predict_one(item, data):
    """马尔可夫对下一期的预测 (value, text)，口径与 compute_predict 对齐"""
    pm = _markov_params_of(item)
    if not pm or markov_jnd28 is None or not data:
        return None
    t, o = pm
    try:
        r = markov_jnd28.markov_predict(data, type=t, order=o, with_matrix=False)
    except Exception:
        return None
    if not r.get("ok"):
        return None
    txt = r.get("predict_text") or ""
    val = {
        "大": 1, "小": 0, "单": 1, "双": 0,
    }.get(txt, 0)
    if t == "sz":
        # 杀组：value 用被杀的组号（0小双 1小单 2大双 3大单）
        name = txt.replace("杀", "")
        val = {"小双": 0, "小单": 1, "大双": 2, "大单": 3}.get(name, 0)
    return (int(val), txt)


def _markov_stats(item, data):
    """马尔可夫条目统计：滚动无泄漏回测，输出与 compute_stats 同构的字段"""
    pm = _markov_params_of(item)
    if not pm or markov_jnd28 is None or not data:
        return None
    t, o = pm
    rounds = max(20, min(300, len(data) - 3))
    try:
        bt = markov_jnd28.markov_backtest(data, type=t, rounds=rounds,
                                          min_train=50, order=o)
    except Exception:
        return None
    if not bt.get("ok"):
        # 样本不足时退回少量样本的粗统计
        try:
            bt = markov_jnd28.markov_backtest(data, type=t,
                                              rounds=min(50, max(1, len(data) - 3)),
                                              min_train=10, order=o)
        except Exception:
            return None
        if not bt.get("ok"):
            return None
    recent = bt.get("recent") or []          # 最新在前

    def _rate(k):
        sub = recent[:k]
        return round(sum(1 for x in sub if x.get("hit")) / len(sub) * 100, 1) if sub else 0.0

    def _cur(flag):
        c = 0
        for x in recent:
            if bool(x.get("hit")) is flag:
                c += 1
            else:
                break
        return c

    def _longest(k, flag):
        best = cur = 0
        for x in recent[:k]:
            if bool(x.get("hit")) is flag:
                cur += 1
                best = max(best, cur)
            else:
                cur = 0
        return best

    total = len(recent)
    return {
        "rate20": _rate(20),
        "rate100": _rate(100),
        "rate_all": round(bt.get("rate", 0) * 100, 1),
        "samples": total,
        "cur_hit": _cur(True),
        "cur_miss": _cur(False),
        "hit100": _longest(100, True),
        "miss100": _longest(100, False),
        "max_hit": _longest(total, True),
        "max_miss": _longest(total, False),
        # 马尔可夫专属：基线 / 超额 / 置信
        "rounds": total,
        "baseline": bt.get("baseline_pct", 0),
        "edge": bt.get("edge_pct", 0),
        "order": o,
    }



def is_builtin(item):
    """是否为内置算法（不可删除）"""
    return (item.get("author") or "") in BUILTIN_AUTHORS


# ---------------- 存储层 ----------------

def _load():
    fp = _store_path()
    if not os.path.exists(fp):
        return {"seq": 0, "items": []}
    try:
        with open(fp, "r", encoding="utf-8") as f:
            d = json.load(f)
        if not isinstance(d, dict):
            return {"seq": 0, "items": []}
        d.setdefault("seq", 0)
        d.setdefault("items", [])
        return d
    except Exception:
        return {"seq": 0, "items": []}


def list_mine(username):
    """List user-uploaded algorithms for the current account only.

    Builtins are excluded — builtins belong to the platform, not the user.
    """
    if not username:
        return []
    with _LOCK:
        items = list(_load().get("items", []))
    out = [x for x in items if not is_builtin(x)
           and (x.get("author") or "") == str(username)]
    out.sort(key=lambda x: x.get("created", 0), reverse=True)
    return out


def _save(d):
    fp = _store_path()
    tmp = fp + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, fp)


def add_algo(name, cat, formula, author="匿名", desc=""):
    """上传算法。成功返回 item dict，失败抛 ValueError（api 层直接透传 msg）"""
    name = (name or "").strip()
    author = (author or "匿名").strip() or "匿名"
    desc = (desc or "").strip()
    if not name:
        raise ValueError("请填写算法名称")
    if len(name) > 30:
        raise ValueError("算法名称过长（≤30 字）")
    cat = (cat or "").lower()
    if cat not in CATS:
        raise ValueError("类型必须是 dx / ds / sz")
    formula = (formula or "").strip()
    if not formula:
        raise ValueError("请填写公式")
    if len(formula) > 200:
        raise ValueError("公式过长（≤200 字符）")
    # 【mk431】改用结构化校验（原 _FORMULA_OK 允许 `**`，可被用来打满 CPU）
    _ok, _why = _formula_ok(formula)
    if not _ok:
        raise ValueError(_why)
    data = pc28_ai.get_history(500)
    if len(data) < 5:
        raise ValueError("开奖数据不足，无法校验公式")
    try:
        _safe_eval(formula, 0, data)
    except Exception as e:
        raise ValueError("公式无法求值：%s" % e)
    st = compute_stats(formula, cat, data)
    if not st:
        raise ValueError("公式无法回测（样本不足）")

    with _LOCK:
        d = _load()
        d["seq"] = int(d.get("seq", 0)) + 1
        item = {
            "id": d["seq"],
            "name": name,
            "cat": cat,
            "cat_name": CAT_NAME[cat],
            "formula": formula,
            "author": author,
            "desc": desc,
            "created": _now(),
            "fav": False,
            "uses": 0,
            "stats": st,
            "stat_at": _now(),
        }
        d["items"].insert(0, item)
        _save(d)
    return item


def list_algos(cat=None, author=None, keyword=None, sort="rate20",
               order="desc", only_fav=False, limit=100):
    """列表查询：筛选 + 排序。sort 支持 rate20/rate100/cur_hit/max_hit/cur_miss/max_miss/hit100/new"""
    with _LOCK:
        d = _load()
    items = list(d.get("items", []))
    if cat and cat in CATS:
        items = [x for x in items if x.get("cat") == cat]
    if author:
        items = [x for x in items if author in (x.get("author") or "")]
    if keyword:
        k = keyword.strip()
        items = [x for x in items
                 if k in (x.get("name") or "") or k in (x.get("author") or "")
                 or k == str(x.get("id"))]
    if only_fav:
        items = [x for x in items if x.get("fav")]

    def _key(x):
        s = x.get("stats") or {}
        if sort == "new":
            return x.get("created", 0)
        if sort in ("rate20", "rate100", "cur_hit", "max_hit",
                    "cur_miss", "hit100", "max_miss", "samples"):
            return s.get(sort, 0)
        return s.get("rate20", 0)

    items.sort(key=_key, reverse=(order != "asc"))
    if limit and limit > 0:
        items = items[:limit]
    # 附加 builtin 标记 + 本期预测（预测用实时开奖数据算一遍）
    data = None
    need_save = False
    for x in items:
        x["builtin"] = is_builtin(x)
        if x.get("predict") is None or not x.get("predict_text") or not (x.get("stats") or {}).get("samples"):
            if data is None:
                try:
                    data = pc28_ai.get_history(500)
                except Exception:
                    data = []
            pr = None
            if x.get("kind") == KIND_MARKOV:
                pr = _markov_predict_one(x, data)
            else:
                pr = compute_predict(x.get("formula", ""), x.get("cat", "dx"), data)
            if pr:
                x["predict"], x["predict_text"] = pr
        # stats 缺失（如播种时白名单未生效）时补算一次并落盘，避免每次列表重跑回测
        if not (x.get("stats") or {}).get("samples") and x.get("kind") == KIND_MARKOV:
            if data is None:
                try:
                    data = pc28_ai.get_history(500)
                except Exception:
                    data = []
            st = _markov_stats(x, data)
            if st:
                x["stats"] = st
                x["stat_at"] = _now()
                need_save = True
    if need_save:
        try:
            with _LOCK:
                d0 = _load()
                byid = {it.get("id"): it for it in d0.get("items", [])}
                for x in items:
                    if x.get("id") in byid and x.get("stat_at") and byid[x["id"]].get("stat_at") != x.get("stat_at"):
                        byid[x["id"]]["stats"] = x["stats"]
                        byid[x["id"]]["stat_at"] = x["stat_at"]
                _save(d0)
        except Exception:
            pass
    return items


def toggle_fav(aid, on=True):
    """收藏 / 取消收藏。返回 {'id':.., 'fav':bool, 'fav_count':int}"""
    with _LOCK:
        d = _load()
        items = d.get("items", [])
        target = None
        for it in items:
            if int(it.get("id", 0)) == int(aid):
                target = it
                break
        if target is None:
            return None
        target["fav"] = bool(on)
        fav_count = sum(1 for x in items if x.get("fav"))
        _save(d)
        return {"id": target["id"], "fav": target["fav"], "fav_count": fav_count}


def refresh_all():
    """重算全部算法统计（开奖更新后调用）"""
    data = pc28_ai.get_history(500)
    if len(data) < 5:
        return 0
    with _LOCK:
        d = _load()
        n = 0
        for it in d.get("items", []):
            if it.get("kind") == KIND_MARKOV:
                st = _markov_stats(it, data)
            else:
                st = compute_stats(it.get("formula", ""), it.get("cat", "dx"), data)
            if st:
                it["stats"] = st
                it["stat_at"] = _now()
                n += 1
        _save(d)
    return n


def get_algo(aid):
    with _LOCK:
        d = _load()
    for it in d.get("items", []):
        if int(it.get("id", 0)) == int(aid):
            return it
    return None


def delete_algo(aid, author=None):
    """删除算法。返回 (ok:bool, reason:str)。
    - 内置算法（author in BUILTIN_AUTHORS）一律不可删
    - 非内置算法：必须带上正确的 author（上传者）才可删"""
    with _LOCK:
        d = _load()
        items = d.get("items", [])
        for i, it in enumerate(items):
            if int(it.get("id", 0)) == int(aid):
                if is_builtin(it):
                    return (False, "内置算法不可删除")
                if not author:
                    return (False, "缺少作者校验，禁止删除")
                if author != (it.get("author") or ""):
                    return (False, "只能删除自己上传的算法")
                items.pop(i)
                _save(d)
                return (True, "已删除")
    return (False, "算法不存在")


def seed_builtin():
    """把内置 PC28 公式导入广场（只在库空时执行一次）"""
    with _LOCK:
        d = _load()
        if d.get("items"):
            return 0
    data = pc28_ai.get_history(500)
    if len(data) < 5:
        return 0
    added = 0
    for cat, cat_name in (("dx", "大小算法"), ("ds", "单双算法"), ("sz", "杀组算法")):
        for f in pc28_ai.BUILTIN_FORMULAS.get(cat, []):
            formula = f.get("formula", "")
            if not formula:
                continue
            # 【mk431】内置公式也走同一套结构化校验
            _ok, _why = _formula_ok(formula)
            if not _ok:
                continue
            st = compute_stats(formula, cat, data)
            if not st:
                continue
            with _LOCK:
                dd = _load()
                dd["seq"] = int(dd.get("seq", 0)) + 1
                dd["items"].append({
                    "id": dd["seq"],
                    "name": f.get("sfname") or "内置算法",
                    "cat": cat, "cat_name": cat_name,
                    "formula": formula,
                    "author": f.get("username") or "系统",
                    "desc": "内置公式", "created": _now(),
                    "fav": False, "uses": 0,
                    "stats": st, "stat_at": _now(),
                })
                _save(dd)
            added += 1
    return added


# ---------------- 自研模型：马尔可夫 ----------------

# 要播种进算法大厅的马尔可夫条目（type, order, 中文名, 说明）
MARKOV_SEEDS = (
    ("dx", 2, "马尔可夫·大小（二阶）",
     "自研分层马尔可夫：和值粗状态(小双/小单/大双/大单)二阶转移，拉普拉斯平滑，预测大小方向"),
    ("ds", 1, "马尔可夫·单双（一阶）",
     "自研分层马尔可夫：一阶转移预测单双方向（弱信号，仅作参考）"),
    ("sz", 2, "马尔可夫·杀组（二阶）",
     "自研分层马尔可夫：取概率最低的粗状态作为杀组，四组杀一"),
    ("dz", 2, "马尔可夫·双组对角（二阶）",
     "自研双组盘：把小双↔大单、小单↔大双按对角线配成两组，取组内概率更稳的一条，预测该对中占优的一侧"),
    ("dz", 1, "马尔可夫·双组对角（一阶）",
     "自研双组盘（一阶）：对角线互补对中选更稳一条锁定一端"),
    ("q4", 2, "马尔可夫·四组单组（二阶）",
     "自研单组盘：四形态取概率最高的一个（小双/小单/大双/大单），锁定单组"),
    ("q4", 1, "马尔可夫·四组单组（一阶）",
     "自研单组盘（一阶）：取概率最高粗状态锁定单组"),
)


def _markov_seed_item(seq, t, o, name, desc, cat_name, st):
    return {
        "id": seq,
        "name": name,
        "cat": t,
        "cat_name": cat_name,
        "kind": KIND_MARKOV,
        "formula": "type=%s;order=%d" % (t, o),
        "author": "自研模型",
        "desc": desc,
        "created": _now(),
        "fav": False,
        "uses": 0,
        "stats": st or {},
        "stat_at": _now(),
    }


def seed_markov(force=False):
    """把自研马尔可夫播种进算法大厅（幂等：已存在同 kind+cat+order 则跳过）。
    force=True 时重算已存在条目的统计。
    返回新增条数。"""
    if markov_jnd28 is None:
        return 0
    try:
        data = pc28_ai.get_history(500)
    except Exception:
        return 0
    if len(data) < 20:
        return 0
    added = 0
    for t, o, name, desc in MARKOV_SEEDS:
        cat_name = CAT_NAME.get(t, t)
        with _LOCK:
            d = _load()
            exists = None
            for it in d.get("items", []):
                if it.get("kind") == KIND_MARKOV and it.get("cat") == t \
                        and _markov_params_of(it) == (t, o):
                    exists = it
                    break
        if exists is not None and not force:
            continue
        st = _markov_stats({"kind": KIND_MARKOV,
                            "formula": "type=%s;order=%d" % (t, o)}, data)
        if not st:
            continue
        with _LOCK:
            d = _load()
            if exists is not None:
                for it in d.get("items", []):
                    if it.get("kind") == KIND_MARKOV and it.get("cat") == t \
                            and _markov_params_of(it) == (t, o):
                        it["stats"] = st
                        it["stat_at"] = _now()
                _save(d)
                continue
            d["seq"] = int(d.get("seq", 0)) + 1
            d["items"].append(_markov_seed_item(
                d["seq"], t, o, name, desc, cat_name, st))
            _save(d)
        added += 1
    return added


def ensure_markov():
    """启动 / 列表调用时的兜底播种：库里没有马尔可夫就补上。返回新增条数。"""
    return seed_markov(force=False)
    return added