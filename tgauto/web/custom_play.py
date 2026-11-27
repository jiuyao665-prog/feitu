# -*- coding: utf-8 -*-
"""custom_play.py —— 自定义玩法执行器（用户自己定玩法 / 投注项 / 倍投）

与「自带策略」（engine_core_mart.py 马丁）并列，二者由引擎页的
「下注方式」二选一：  mode = "custom" | "builtin"

存储：custom_plays.json（与 engine_state.json 分离，互不干扰）
    { "mode": "builtin", "selected": "<id>",
      "plays": [ {id,name,enabled,kind,items,chase,state,lastBet,...} ] }

文案格式严格对齐平台 betRules：
    内容/金额  空格分隔     例：大/100 小/200  A0/1700 a大18
"""
import json
import os
import time

try:
    import betfmt                       # 【mk101】分隔符统一出口（读 betFormat）
except Exception:
    betfmt = None

# ---------------------------------------------------------------------------
# 【mk122】自动选算法口径辅助
# ---------------------------------------------------------------------------
_AUTO_MODES = {"rate20", "rate50", "rate100", "hitmax", "auto", "rate", "best", "hit", "custom", "rate100"}

def _rr_net(draw, content, amt, odds):
    """【mk336】按返本规则算净盈亏。返回 (profit, state, reason)
    state: lose / win / refund
    如果 refund_rules 不可用，退回原来的朴素算法。
    """
    if _rr is not None:
        try:
            return _rr.settle_item(draw, content, amt, odds)
        except Exception:
            pass
    # 兜底：原算法
    try:
        amt = float(amt or 0); odds = float(odds or 0)
    except Exception:
        return 0.0, "lose", ""
    if odds > 0:
        return round(amt * (odds - 1.0), 2), "win", ""
    return -amt, "lose", ""


def _is_auto_mode(v):
    return str(v or "").strip() in _AUTO_MODES

def _mode_from_filter(f):
    """【mk123】筛选方式 → 自动模式 key；custom 返回 None。
    rate → 胜率最高（默认 100 期）；hit → 连胜最高；也兼容直接传 rate20/50/100/hitmax。
    """
    f = str(f or "").strip()
    if f in ("rate20", "rate50", "rate100", "hitmax"):
        return f
    if f == "custom":
        return None
    if f == "hit":
        return "hitmax"
    if f == "rate":
        return "rate100"
    return "rate100"            # 旧值 best/auto/空 → 近 100 期胜率最高


try:
    import refund_rules as _rr          # 【mk336】统一返本判定
except Exception:
    _rr = None

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None


def _store():
    """当前用户的自定义玩法文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("custom_plays.json")
        except Exception:
            pass
    return os.path.join(_HERE, "custom_plays.json")

# --------------------------------------------------------------------------
# 玩法大类（词表来自 play_default.json 的 betWords / enums）
# --------------------------------------------------------------------------
KINDS = {
    "base":     {"label": "大小单双", "odds": 1.998,
                 "words": ["大", "小", "单", "双"]},
    "combo":    {"label": "组合盘", "odds": 3.71,
                 "words": ["大单", "大双", "小单", "小双"]},
    "lh":       {"label": "龙虎合", "odds": 2.0,   # 龙/虎=2
                 "words": ["龙", "虎", "合"], "oddsMap": {"合": 0}},
    "edge":     {"label": "边中盘", "odds": 0,     # 赔率按平台浮动，未确认 -> 需自填
                 "words": ["边", "中"]},
    "special":  {"label": "特殊盘", "odds": 3.5,   # 对子=3.5
                 "words": ["对子", "豹子", "顺子", "半顺", "杂六"],
                 "oddsMap": {"豹子": 0, "顺子": 0, "半顺": 0, "杂六": 0}},
    "ballsize": {"label": "单球大小", "odds": 2.0,
                 "words": ["A大", "A小", "B大", "B小", "C大", "C小"]},
    "balloe":   {"label": "单球单双", "odds": 2.0,
                 "words": ["A单", "A双", "B单", "B双", "C单", "C双"]},
    "ballnum":  {"label": "单球数字", "odds": 9.98,
                 "words": ["A%d" % i for i in range(10)] +
                          ["B%d" % i for i in range(10)] +
                          ["C%d" % i for i in range(10)]},
    "sumnum":   {"label": "和值数字", "odds": 0,    # 0-27 赔率按号浮动（不均等），必须自填
                 "words": [str(i) for i in range(28)]},
    "custom":   {"label": "自由输入", "odds": 1.998, "words": []},
}

_CHASE_MODES = ("none", "double", "fixed", "custom")
_FORBID = ("押",)


def odds_of(kind, content, play=None, item=None):
    """该投注项赔率。优先级：
       item.odds（用户单条自填） > 盘口赔率表（引擎页「赔率」设置） > 大类默认 > 0
    返回 0 表示「赔率未定义」——结算时该项不计算盈亏（避免瞎算）。
    """
    if item and item.get("odds"):
        try:
            v = float(item["odds"])
            if v > 0:
                return v
        except Exception:
            pass
    # 盘口赔率表（用户可切换 7 套预设或逐项自定义）
    try:
        import odds_model
        v = odds_model.get(kind, content)
        if v > 0:
            return v
    except Exception:
        pass
    k = KINDS.get(kind) or KINDS["base"]
    om = (k.get("oddsMap") or {})
    if content in om:
        v = float(om[content] or 0)
        if v > 0:
            return v
    return float(k.get("odds") or 0)


# --------------------------------------------------------------------------
# 存取
# --------------------------------------------------------------------------
def _blank():
    # enabled = 自定义玩法总开关（多条策略同时运行的唯一开关）
    return {"mode": "builtin", "enabled": False, "selected": None, "plays": []}


def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            d.update(raw)
    except Exception:
        pass
    if not isinstance(d.get("plays"), list):
        d["plays"] = []
    if d.get("mode") not in ("custom", "builtin"):
        d["mode"] = "builtin"
    return d


def save(d):
    store = _store()
    tmp = store + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, store)
    except Exception as e:
        print("[custom] save failed:", repr(e), flush=True)


def find(d, pid):
    for p in d.get("plays") or []:
        if str(p.get("id")) == str(pid):
            return p
    return None


def current():
    """当前生效的自定义策略（mode=custom 且被选中），否则 (None, store)。"""
    d = load()
    if d.get("mode") != "custom":
        return None, d
    return find(d, d.get("selected")), d


def master_enabled(d=None):
    """自定义玩法总开关（多条策略共享的唯一开关）。"""
    d = d or load()
    return bool(d.get("enabled"))


def all_active():
    """总开关打开时返回全部自定义策略（多条同时运行）；否则空列表。
    返回 (plays, store)。"""
    d = load()
    if d.get("mode") != "custom" or not d.get("enabled"):
        return [], d
    return list(d.get("plays") or []), d


_SEQ = [0]


def _new_id():
    """唯一 id：毫秒时间戳 + 进程内自增序号（同一毫秒连建多条也不会撞）。"""
    _SEQ[0] = (_SEQ[0] + 1) % 100000
    return "cp%d%05d" % (int(time.time() * 1000), _SEQ[0])


def new_play(name=None, kind="base"):
    return {
        "id": _new_id(),
        "name": name or "我的策略",
        "amount": 100,
        "enabled": False,
        "kind": kind,
        "items": [{"content": "大", "amount": 100}, {"content": "小", "amount": 100}],
        "chase": {"enabled": False, "mode": "custom", "value": 2,
                  "levels": [], "maxLose": 5, "maxStake": 0, "triggerLose": 1},
        "source": None,
        "resolved": None,
        "state": {"lose": 0, "level": 0, "cum": 0.0},
        "lastBet": None,
        "createdAt": int(time.time()),
        "updatedAt": int(time.time()),
    }


# --------------------------------------------------------------------------
# 校验
# --------------------------------------------------------------------------
def resolve_source(play):
    """带数据源时，实时取当期杀号/计划并回填 kind/items。

    source.type:
      - "rkill" : 本机随机杀号引擎（自己算的，不依赖第三方）
      - "plan"  : 算法大厅第三方计划（保留兼容）
    """
    src = play.get("source") or {}
    if not (isinstance(src, dict) and src.get("position")):
        return play, None, None

    stype = src.get("type") or "rkill"
    row = None
    spec = None
    try:
        if stype == "plan":
            import plan_hall as ph
            row = ph.pick(src.get("position"), src.get("filter") or "rate", src.get("minRate"))
            if not row:
                play["resolved"] = {"ok": False, "note": "算法大厅里没有该玩法的计划"}
                return play, None, None
            spec = ph.to_play_spec(row)
        else:
            # 只算该 play 选定的一个位置（避免全量 170 位置回测拖慢切换/预览）
            import random_kill as rk
            # 【mk89】算法决定：不再默认随机。
            #   指定了 source.algo → 用指定算法（或 "auto" 表示自动）
            #   未指定 → 后端遍历该位置全部算法回测，取胜率最高者
            # 【mk122】支持多口径自动选算法：
            #   filter/algo 为 rate20/rate50/rate100/hitmax（或旧别名 auto/rate/best/空）
            #   → 按对应口径实时择优；custom → 用用户手选的算法
            src_algo = (src.get("algo") or "").strip()
            src_filter = (src.get("filter") or "").strip()
            # 自动模式：显式算法 > 筛选方式；两者都不是自动 → 用指定的具体算法
            _mode = ""
            if _is_auto_mode(src_algo):
                _mode = src_algo
            elif src_filter != "custom":
                _mode = _mode_from_filter(src_filter)
            algo_key = ""
            if _mode:
                _spec, _key = rk.auto_spec(_mode)
                algo_key, _best_rate = rk.best_algo(src.get("position"),
                                                    lookback=int(_spec["lookback"]),
                                                    metric=_spec["metric"])
            if not algo_key:
                algo_key = src_algo or "cold"
            row = rk.build_one(algo_key, src.get("position"))
            if not row:
                play["resolved"] = {"ok": False, "note": "随机杀号里没有该玩法"}
                return play, None, None
            spec = row.get("spec") or {}
            row = dict(row)
            row["curLg"] = row.get("curLg")
    except Exception as e:
        play["resolved"] = {"ok": False, "note": "数据源异常: %r" % (e,)}
        return play, None, None
    if spec.get("kind") and spec.get("items"):
        play["kind"] = spec["kind"]
        try:
            amount = float(play.get("amount") or 0)
        except Exception:
            amount = 0.0
        if amount <= 0:
            try:
                amount = float(((play.get("items") or [{}])[0] or {}).get("amount") or 0)
            except Exception:
                amount = 0.0
        if amount <= 0:
            amount = 100.0
        play["amount"] = amount
        play["items"] = [{"content": it["content"], "amount": amount} for it in spec["items"]]
    play["resolved"] = {
        "ok": bool(spec.get("items")),
        "planName": row.get("planName"), "prediction": row.get("prediction"),
        "awardRate": row.get("awardRate"), "curLg": row.get("curLg"),
        "curLz": row.get("curLz"), "histMaxLz": row.get("histMaxLz"),
        "label": row.get("label"), "series": row.get("series"),
        "position": row.get("position"), "filter": src.get("filter") or "rate",
        "note": spec.get("note"),
        "type": stype,
    }
    return play, spec, row


def normalize(play):
    """清洗用户输入，返回 (play, errors)。"""
    errs = []
    play, _spec, _row = resolve_source(play)
    k = str(play.get("kind") or "base")
    if k not in KINDS:
        errs.append("未知玩法大类: %s" % k)
        k = "base"
    play["kind"] = k

    # 金额：以顶层 amount 为准；缺省时回退旧数据首项金额
    try:
        _amt = float(play.get("amount") or 0)
    except Exception:
        _amt = 0.0
    if _amt <= 0:
        try:
            _amt = float(((play.get("items") or [{}])[0] or {}).get("amount") or 0)
        except Exception:
            _amt = 0.0
    play["amount"] = _amt if _amt > 0 else 100.0

    words = KINDS[k]["words"]
    items = []
    for it in (play.get("items") or []):
        c = str(it.get("content") or "").strip()
        if not c:
            continue
        if any(w in c for w in _FORBID):
            errs.append("投注内容不能含 %s：%s" % ("/".join(_FORBID), c))
            continue
        if words and c not in words:
            errs.append("「%s」不属于%s，已跳过" % (c, KINDS[k]["label"]))
            continue
        try:
            a = float(it.get("amount") or 0)
        except Exception:
            a = 0.0
        if a <= 0:
            errs.append("「%s」金额无效，已跳过" % c)
            continue
        _it = {"content": c, "amount": a}
        try:
            _o = float(it.get("odds") or 0)
            if _o > 0:
                _it["odds"] = _o          # 用户自填赔率（和值盘等必须填）
        except Exception:
            pass
        items.append(_it)
    if not items:
        _note = (play.get("resolved") or {}).get("note")
        errs.append(_note or "至少需要一个有效投注项")
    play["items"] = items

    ch = dict(play.get("chase") or {})
    if ch.get("mode") not in _CHASE_MODES:
        ch["mode"] = "double"
    try:
        ch["value"] = float(ch.get("value") or 2)
    except Exception:
        ch["value"] = 2.0
    try:
        ch["triggerLose"] = max(1, int(ch.get("triggerLose") or 1))
    except Exception:
        ch["triggerLose"] = 1

    # 阶梯：用户填的是「每期实际下注金额」，中文逗号/顿号/分号/空格一律容错
    raw_lv = ch.get("levels")
    if isinstance(raw_lv, str):
        for _sep in ("\uff0c", "\u3001", "\uff1b", ";", "\n", "\t", " "):
            raw_lv = raw_lv.replace(_sep, ",")
        raw_lv = raw_lv.split(",")
    if not isinstance(raw_lv, list):
        raw_lv = []
    ch["levels"] = [v for v in (_safe_f(x) for x in raw_lv) if v and v > 0]

    try:
        _ms = float(ch.get("maxStake") or 0)
    except Exception:
        _ms = 0.0
    ch["maxStake"] = round(_ms, 2) if _ms > 0 else 0

    if ch["mode"] == "custom" and ch["levels"]:
        # 首期金额 = 阶梯第一档；阶梯循环使用，不停投、不设单注封顶
        play["amount"] = ch["levels"][0]
        for it in (play.get("items") or []):
            it["amount"] = ch["levels"][0]
        ch["maxLose"] = LOOP_MAX
        ch["maxStake"] = 0
    else:
        try:
            ch["maxLose"] = max(1, int(ch.get("maxLose") or 5))
        except Exception:
            ch["maxLose"] = 5
    play["chase"] = ch
    play.setdefault("state", {"lose": 0, "level": 0, "cum": 0.0})
    play["updatedAt"] = int(time.time())
    if not play.get("id"):
        play["id"] = new_play()["id"]
    return play, errs


# --------------------------------------------------------------------------
# 倍投：阶梯 = 每期「实际下注金额」序列
#   例 1000,2000,3000,4000,5000 -> 首期下 1000，输一期进一档，以此类推
# --------------------------------------------------------------------------
def _safe_f(v):
    try:
        return float(v)
    except Exception:
        return None


def _levels(ch):
    out = []
    for x in (ch.get("levels") or []):
        try:
            v = float(x)
        except Exception:
            continue
        if v > 0:
            out.append(v)
    return out


LOOP_MAX = 999999          # 阶梯循环：视为不限连输


def _max_lose(ch):
    """允许的最大连输次数。阶梯模式为循环（走完回第一档），不因连输停投。"""
    lv = _levels(ch)
    if str(ch.get("mode") or "") == "custom" and lv:
        return LOOP_MAX
    try:
        return max(1, int(ch.get("maxLose") or 5))
    except Exception:
        return 5


def _max_stake(ch):
    """最大单注下注金额（封顶）。<=0 视为不限。"""
    try:
        v = float(ch.get("maxStake") or 0)
    except Exception:
        return 0.0
    return v if v > 0 else 0.0


def _stop_reason(play, lose=None):
    """该档是否应停投，返回原因字符串或 None（可投）。"""
    ch = play.get("chase") or {}
    if not ch.get("enabled"):
        return None
    if lose is None:
        lose = int((play.get("state") or {}).get("lose") or 0)
    if lose > _max_lose(ch):
        return "连输 %d 超上限 %d" % (lose, _max_lose(ch))
    cap = _max_stake(ch)
    if cap > 0 and _stake(play, lose) > cap:
        return "单注 %s 超上限 %s" % (_fmt_amt(_stake(play, lose)), _fmt_amt(cap))
    return None


def _stake(play, lose=None):
    """每个投注项的实际下注金额。lose=None 用当前连输；可传入预判下一档。
    阶梯（实际金额序列）仅「自定义阶梯」方式使用；翻倍/固定加成按首期金额 × 倍率。"""
    ch = play.get("chase") or {}
    st = play.get("state") or {}
    if lose is None:
        lose = int(st.get("lose") or 0)
    lose = max(0, lose)
    base = float(play.get("amount") or 0)
    lv = _levels(ch)
    is_lv = str(ch.get("mode") or "") == "custom" and bool(lv)
    if not ch.get("enabled"):
        return lv[0] if is_lv else base
    if is_lv:
        return lv[lose % len(lv)]      # 走完最后一档回到第一档（循环）
    return base * _mult(play, lose)    # 翻倍 / 固定加成


def _mult(play, lose=None):
    """相对首期的倍率。lose=None 用当前连输。"""
    ch = play.get("chase") or {}
    st = play.get("state") or {}
    if not ch.get("enabled"):
        return 1.0
    if lose is None:
        lose = int(st.get("lose") or 0)
    trg = int(ch.get("triggerLose") or 1)
    if lose < trg:
        return 1.0
    steps = lose - trg + 1
    m = str(ch.get("mode") or "double")
    if m == "fixed":
        return 1.0 + float(ch.get("value") or 1)
    if m == "custom":
        lv = _levels(ch)
        if not lv:
            return 1.0
        base = lv[0]
        cur = lv[(steps - 1) % len(lv)]
        return (cur / base) if base > 0 else 1.0
    return float(ch.get("value") or 2.0) ** steps       # double


def _fmt_amt(v):
    f = float(v)
    return str(int(round(f))) if abs(f - round(f)) < 1e-9 else ("%.2f" % f)


def is_active(play):
    return bool(play and play.get("enabled"))


def build(play):
    """生成 (text, amount, meta)。超过 maxLose 则返回 None（停投）。"""
    if not play:
        return None
    resolve_source(play)
    st = play.setdefault("state", {"lose": 0, "level": 0, "cum": 0.0})
    ch = play.get("chase") or {}
    _stop = _stop_reason(play)
    if _stop:
        return None                       # 阶梯走完 / 超连输上限 / 超单注金额封顶 -> 停投

    stake = _stake(play)                  # 本期每项实际下注金额
    mult = _mult(play)
    toks, total, rows = [], 0.0, []
    for it in play.get("items") or []:
        amt = round(stake if stake > 0 else float(it.get("amount") or 0), 2)
        # 【mk101】分隔符跟随「投注配置 → 下注格式」
        if betfmt is not None:
            toks.append(betfmt.pair(it.get("content"), amt, fmt_amt=_fmt_amt))
        else:
            toks.append("%s/%s" % (it.get("content"), _fmt_amt(amt)))
        total += amt
        rows.append({"content": it.get("content"), "amount": amt,
                     "odds": odds_of(play.get("kind"), it.get("content"), play, it)})
    if not toks:
        return None
    meta = {"rows": rows, "total": round(total, 2), "mult": mult,
            "stake": round(stake, 2), "kind": play.get("kind"), "name": play.get("name")}
    return " ".join(toks), round(total, 2), meta


def _persist(play):
    d = load()
    arr = d.get("plays") or []
    for i, p in enumerate(arr):
        if str(p.get("id")) == str(play.get("id")):
            arr[i] = play
            break
    else:
        arr.append(play)
    d["plays"] = arr
    save(d)


def mark_sent(play, issue, meta):
    play["lastBet"] = {"issue": str(issue), "ts": time.time(), "rows": meta.get("rows")}
    _persist(play)


# --------------------------------------------------------------------------
# 命中判定
# --------------------------------------------------------------------------
def _digits(draw):
    def _i(k):
        try:
            return int(str(draw.get(k)))
        except Exception:
            return None
    return _i("num1"), _i("num2"), _i("num3"), _i("sum")


def hit(kind, content, draw):
    """返回 True/False；无法判定返回 None（不计命中率）。"""
    n1, n2, n3, s = _digits(draw)
    c = str(content or "").strip()
    if kind == "base":
        if s is None:
            return None
        return {"大": s >= 14, "小": s <= 13,
                "单": s % 2 == 1, "双": s % 2 == 0}.get(c)
    if kind == "combo":
        if s is None:
            return None
        big, odd = s >= 14, s % 2 == 1
        return {"大单": big and odd, "大双": big and not odd,
                "小单": (not big) and odd, "小双": (not big) and not odd}.get(c)
    if kind == "lh":
        if n1 is None or n3 is None:
            return None
        return {"龙": n1 > n3, "虎": n1 < n3, "合": n1 == n3}.get(c)
    if kind == "edge":
        if s is None:
            return None
        mid = 10 <= s <= 17
        return {"中": mid, "边": not mid}.get(c)
    if kind == "special":
        if None in (n1, n2, n3):
            return None
        vs = (n1, n2, n3)
        pair = len(set(vs)) == 2
        bao = len(set(vs)) == 1
        sv = sorted(vs)
        straight = (sv[1] - sv[0] == 1 and sv[2] - sv[1] == 1)
        half = (sv[1] - sv[0] == 1 or sv[2] - sv[1] == 1)
        return {"对子": pair, "豹子": bao, "顺子": straight,
                "半顺": half and not straight,
                "杂六": (not pair) and (not bao) and (not straight) and (not half)}.get(c)
    if kind in ("ballsize", "balloe", "ballnum"):
        if not c:
            return None
        pos, val = c[:1].upper(), c[1:]
        if pos not in ("A", "B", "C"):
            return None
        d1 = {"A": n1, "B": n2, "C": n3}.get(pos)
        if d1 is None:
            return None
        if kind == "ballsize":
            return {"大": d1 >= 5, "小": d1 <= 4}.get(val)
        if kind == "balloe":
            return {"单": d1 % 2 == 1, "双": d1 % 2 == 0}.get(val)
        return (str(d1) == str(val)) if val else None
    if kind == "sumnum":
        if s is None:
            return None
        return str(s) == c
    return None          # custom：无法判定


def settle(play, hist_map, log=None):
    """结算上一期，推进倍投状态。返回 dict 或 None。"""
    lb = play.get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    draw = hist_map.get(issue)
    if not draw:
        return None
    # 【mk73】占位/未开奖数据跳过（防提前判输赢）
    try:
        import pc28_source as _ps
        if not _ps.is_settled(draw):
            return None
    except Exception:
        # 兜底：骰子面 0~9 → 和值 0~27；三数必须齐全且与 sum 自洽
        try:
            _ns = [int(draw.get(k)) for k in ("num1", "num2", "num3")]
            _s = int(draw.get("sum"))
            if any(x < 0 or x > 9 for x in _ns) or not (0 <= _s <= 27) or _s != sum(_ns):
                return None
        except Exception:
            return None

    kind = play.get("kind")
    profit, win_any, unknown, details = 0.0, False, 0, []
    for r in (lb.get("rows") or []):
        c = r.get("content")
        amt = float(r.get("amount") or 0)
        try:
            od = float(r.get("odds") or 0)
        except Exception:
            od = 0.0
        if od <= 0:
            od = odds_of(kind, c, play)
        if od <= 0:
            # 赔率未定义（如和值盘/边中盘未自填）-> 不计盈亏，避免瞎算
            unknown += 1
            details.append({"content": c, "amount": amt, "hit": None,
                            "odds": None, "note": "赔率未定义，未计入盈亏"})
            continue
        res = hit(kind, c, draw)
        if res is None:
            unknown += 1
            details.append({"content": c, "amount": amt, "hit": None})
            continue
        # 【mk360】改走返本规则（命中也可能只退本金，盈亏 0）
        _rn = _rr_net(draw, c, amt, od)
        _pp, _state, _why = _rn if isinstance(_rn, tuple) and len(_rn) == 3 else (0.0, "", "")
        if _state == "refund":
            win_any = True
            details.append({"content": c, "amount": amt, "hit": True,
                            "odds": od, "refund": _why})
            continue
        if res:
            # 【mk73 修正】赔率含本金 → 净赚 = 注额 × (赔率 − 1)
            profit += _pp if _state == "win" else amt * (od - 1.0)
            win_any = True
        else:
            profit -= amt
        details.append({"content": c, "amount": amt, "hit": res, "odds": od})

    st = play.setdefault("state", {"lose": 0, "level": 0, "cum": 0.0})
    if win_any:
        st["lose"] = 0
        st["level"] = 0
        st["cum"] = 0.0
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        st["level"] = int(st.get("level") or 0) + 1
        st["cum"] = round(float(st.get("cum") or 0) + abs(profit), 2)

    play["lastBet"] = None
    _persist(play)

    n1, n2, n3, s = _digits(draw)
    actual = None
    if s is not None:
        actual = ("大" if s >= 14 else "小") + ("单" if s % 2 else "双")
    ch = play.get("chase") or {}
    stopped = bool(_stop_reason(play, int(st["lose"])))

    if log:
        try:
            log("自定义策略「%s」结算 第%s期 %s：%s，盈亏 %.2f（连输 %s）" % (
                play.get("name"), issue, actual,
                "命中" if win_any else "打偏", profit, st["lose"]),
                "success" if win_any else "warn")
            for d in details:
                if d.get("note"):
                    log("  %s ×%s → %s" % (d["content"], d["amount"], d["note"]), "warn")
                    continue
                tag = "命中" if d["hit"] is True else ("打偏" if d["hit"] is False else "无法判定")
                log("  %s ×%s → %s" % (d["content"], d["amount"], tag), "info")
            if stopped:
                log("自定义策略「%s」%s，停止下注" % (
                    play.get("name"), _stop_reason(play, int(st["lose"])) or "已达停投条件"), "warn")
        except Exception:
            pass

    return {"profit": round(profit, 2), "win": win_any, "actual": actual,
            "sum": s, "details": details, "unknown": unknown,
            "loseStreak": st["lose"], "stopped": stopped}


def status(play):
    if not play:
        return None
    st = play.get("state") or {"lose": 0, "level": 0}
    ch = play.get("chase") or {}
    try:
        _p2 = json.loads(json.dumps(play))
        resolve_source(_p2)
        b = build(_p2)
        play["resolved"] = _p2.get("resolved")
        if _p2.get("kind"):
            play["kind"] = _p2["kind"]
    except Exception:
        b = None
    return {
        "id": play.get("id"), "name": play.get("name"),
        "kind": play.get("kind"),
        "source": play.get("source"),
        "resolved": play.get("resolved"),
        "kindLabel": (KINDS.get(play.get("kind")) or {}).get("label"),
        "amount": float(play.get("amount") or 100),
        "enabled": bool(play.get("enabled")),
        "items": play.get("items") or [],
        "itemCount": len(play.get("items") or []),
        "chase": ch,
        "lose": int(st.get("lose") or 0),
        "level": int(st.get("level") or 0),
        "cum": round(float(st.get("cum") or 0), 2),
        "mult": round(_mult(play), 4),
        "levels": _levels(ch),
        "stake": round(_stake(play), 2),
        "maxLose": _max_lose(ch),
        "maxStake": _max_stake(ch),
        "exhausted": bool(_stop_reason(play)),
        "perRound": round(float((b[1] if b else 0) or 0), 2),
        "preview": (b[0] if b else None),
    }


if __name__ == "__main__":
    d = load()
    print(json.dumps({"mode": d.get("mode"), "count": len(d.get("plays") or [])},
                     ensure_ascii=False))
    p, e = normalize(new_play("测试", "base"))
    print("errors:", e)
    print("build:", build(p)[:2] if build(p) else None)
    print("status:", json.dumps(status(p), ensure_ascii=False)[:400])