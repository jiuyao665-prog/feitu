# -*- coding: utf-8 -*-
"""伺机而动下注（多任务并存 + 全部算法位置支持）

需求口径（核心逻辑，不含额外规则）：
  1) 每个任务指定「一个算法 + 一个位置」进行监控；
  2) 该算法在该位置「连续失败」次数达到 N 次 → 开始下注；
  3) 下注过程中停止条件（任一即停，回到监听）：
       · 下注过程中只要再输一次 → 立即停止；
       · 下注过程中连续胜利次数达到 M 次 → 停止；
  4) 停止后清空连胜/连败计数，重新监听。

状态流转：
    监听中 ──连败达到 N──▶ 下注中 ──输 1 次 或 连胜达到 M──▶ 监听中（计数清零）

【多任务】
  配置里 plays 是任务列表，每个任务独立：位置 / 算法 / 金额 / N / M / 状态机。
  多条任务同时运行、各自独立结算，互不影响（参照 custom_play 的设计）。

【全位置支持】
  位置取自 random_kill 的权威定义，共 23 个：
    组杀 6 个   group_bs/oe/combo/combo2/lh/edge
    球位 15 个  a_kill_1..5 / b_kill_1..5 / c_kill_1..5
    组合 2 个   combo_kill_1/2
  杀号 → 下注 的转换统一走 random_kill.spec_for()，与算法大厅完全同口径。

【为什么必须锁定单一算法】
  连败数是「按当前算法回放历史」算出的。若允许「胜率最高」这类动态模式，
  算法会随回测不断换人，换人后历史连败会被追溯改写，触发条件就不成立。
  所以这里只接受具体算法 key（自动模式直接拒绝）。

存储：wait_config.json（按用户隔离）
"""
import json
import os
import time

# 分隔符统一出口（读用户的下注格式设置）
try:
    import betfmt
except Exception:
    betfmt = None

try:
    import refund_rules as _rr          # 【mk336】统一返本判定
except Exception:
    _rr = None

HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None

LABEL = "伺机而动"
BIG_AT = 14                              # 和值 >= 14 为大（PC28 标准）
MAX_N = 30                               # 触发连败 N 上限
MAX_M = 99                               # 最大连胜 M 上限
MAX_PLAYS = 30                           # 最多任务数

PHASE_LISTEN = "listening"
PHASE_BET = "betting"


# ---------------------------------------------------------------------------
# 位置目录：覆盖算法大厅全部位置（组杀 + 球位杀号 + 组合杀号）
# ---------------------------------------------------------------------------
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


def _rk():
    """惰性导入 random_kill（tgauto 根目录）。"""
    import sys as _s
    _root = os.path.dirname(HERE)
    if _root not in _s.path:
        _s.path.insert(0, _root)
    import random_kill as RK
    return RK


def _build_positions():
    """从 random_kill 的权威定义生成位置目录。"""
    out = []
    try:
        RK = _rk()
    except Exception:
        return out
    # 1) 组杀位置
    for row in getattr(RK, "GROUP_DEFS", []):
        pos, label, gkey, cands, kind = row
        out.append({
            "position": pos, "label": label, "series": gkey,
            "seriesLabel": getattr(RK, "SERIES_LABEL", {}).get(gkey, label),
            "group": True, "kind": kind,
            "cands": list(cands),
        })
    # 2) 球位 / 组合杀号位置
    for pos, label, series, count, balls in getattr(RK, "KILL_POSITIONS", []):
        if pos.startswith(("a_kill", "b_kill", "c_kill")):
            ball = pos[0].upper()
            cands = ["%s%s" % (ball, n) for n in "0123456789"]
        elif pos.startswith("combo_kill"):
            cands = ["%s%s" % (b, n) for b in "ABC" for n in "0123456789"]
        else:
            continue
        out.append({
            "position": pos, "label": label, "series": series,
            "seriesLabel": getattr(RK, "SERIES_LABEL", {}).get(series, label),
            "group": False, "kind": "ballnum",
            "cands": cands, "killN": count, "balls": list(balls),
        })
    return out


_POS = {}


def _positions():
    """位置目录（缓存）。"""
    if not _POS:
        _POS["list"] = _build_positions()
        _POS["map"] = {p["position"]: p for p in _POS["list"]}
    return _POS["list"]


def _pos_of(position):
    _positions()
    return (_POS.get("map") or {}).get(str(position or ""))


def _default_position():
    ps = _positions()
    for p in ps:
        if p["position"] == "group_combo":
            return "group_combo"
    for p in ps:
        if p.get("group"):
            return p["position"]
    return ps[0]["position"] if ps else "group_combo"


def _position_groups():
    """位置按系列分组（前端分组下拉用）。"""
    out = []
    seen = {}
    order = ["group_bs", "group_oe", "group_combo", "group_combo2",
             "group_lh", "group_edge", "a_kill", "b_kill", "c_kill",
             "combo_kill"]
    for p in _positions():
        sk = p["series"]
        if sk not in seen:
            seen[sk] = {"key": sk, "label": p.get("seriesLabel") or sk,
                        "positions": []}
            out.append(seen[sk])
        seen[sk]["positions"].append(
            {"key": p["position"], "label": p["label"], "group": p.get("group", False)})
    out.sort(key=lambda g: order.index(g["key"]) if g["key"] in order else 99)
    return out


# ---------------------------------------------------------------------------
# 算法目录 / 校验
# ---------------------------------------------------------------------------
def _algo_list(rpos=None):
    """算法下拉：**只列该位置真正可用的具体算法**。

    不含「胜率最高 / 连胜最高」（会换人，见 _resolve_algo 说明），
    也按位置区分算法库（数字杀号 vs 组杀）。
    rpos 为空时给「组杀 ∪ 数字」的全集（前端首次加载兜底）。
    """
    try:
        RK = _rk()
    except Exception:
        return [{"key": "cold", "label": "冷组回杀", "group": "local"},
                {"key": "hot", "label": "热组追杀", "group": "local"}]
    keys = _algo_keys_for(rpos) if rpos else None
    names = {}
    for a in getattr(RK, "ALGORITHMS", []):
        names.setdefault(a[0], a[2])
    for a in getattr(RK, "GROUP_ALGOS", []):
        names.setdefault(a[0], a[1])
    if keys is None:
        keys = list(names.keys())
    return [{"key": k, "label": names.get(k, k), "group": "local"}
            for k in keys if k in names]


def _ui_modes():
    """只保留「指定算法」一种模式（无二级参数）。"""
    return [{"key": "algo", "label": "指定算法", "paramLabel": "",
             "params": [], "paramType": None}]


def _is_auto_mode(algo):
    """是否为「会自动换人」的自动模式。"""
    try:
        return bool(_rk().is_auto(str(algo or "").strip()))
    except Exception:
        return False


def _algo_name(algo):
    m = str(algo or "")
    if not m:
        return "—"
    try:
        for a in getattr(_rk(), "GROUP_ALGOS", []):
            if a[0] == m:
                return a[1]
    except Exception:
        pass
    return m


def _algo_keys_for(rpos):
    """该位置真正可用的算法 key 列表。

    算法库是**两套**，不能混用（混用会 KeyError）：
      · ALGORITHMS  (11) —— 数字杀号用（random/cold/hot/overdue/…）
      · GROUP_ALGOS (30) —— 组杀用（cold/hot/flip/streak/gap/balance/tg_*/xd_*/qdy_*）
    交集只有 random / cold / hot。

    规则：
      · 组杀位置（group_*）：从 GROUP_ALGOS 取；TG 类算法只给它自己声明的维度。
      · 数字/组合杀号（a_kill_*/b_kill_*/c_kill_*/combo_kill_*）：只能从
        ALGORITHMS 取 —— flip/gap/streak/balance/TG 等在数字位根本不实现。
    """
    try:
        RK = _rk()
    except Exception:
        return []
    is_group = bool(rpos) and str(rpos).startswith("group_")
    if is_group:
        tg = getattr(RK, "_TG_DIM", {}) or {}
        out = []
        for a in getattr(RK, "GROUP_ALGOS", []):
            dim = tg.get(a[0])
            if dim:
                if dim != rpos:
                    continue          # TG 算法只服务自己维度
            out.append(a[0])
        return out
    # 数字 / 组合杀号：只能用 ALGORITHMS 里真实实现了的算法
    return [a[0] for a in getattr(RK, "ALGORITHMS", [])]


def _resolve_algo(algo, rpos=None):
    """校验「监控算法 + 位置」组合是否可用；可用返回算法 key，否则 None。

    伺机而动必须绑定固定算法：自动模式会换人，换人后历史连败被追溯改写，
    触发条件就不成立（实测近 12 期 rate100 从 qdy_pi_3r 换到了 gap）。
    """
    m = str(algo or "").strip()
    if not m:
        return None
    if _is_auto_mode(m):
        return None
    # 两套算法库都要认：数字杀号用 ALGORITHMS，组杀用 GROUP_ALGOS。
    # （之前只查 GROUP_ALGOS，导致 odcold / markov 等数字杀号算法被误判为不存在）
    try:
        RK = _rk()
        known = set(a[0] for a in getattr(RK, "GROUP_ALGOS", []))
        known |= set(a[0] for a in getattr(RK, "ALGORITHMS", []))
        if m not in known:
            return None
    except Exception:
        return None
    if rpos:
        if m not in _algo_keys_for(rpos):
            return None   # 位置不匹配（如拿组杀算法去数字位）
    return m


def _first_algo(rpos):
    """该位置挑一个默认算法。"""
    keys = _algo_keys_for(rpos)
    for pre in ("cold", "hot", "flip", "streak", "gap", "balance", "random"):
        if pre in keys:
            return pre
    return keys[0] if keys else None


# ---------------------------------------------------------------------------
# 用户隔离 / 读写
# ---------------------------------------------------------------------------
def _store():
    if _uc is not None:
        try:
            return _uc.path_of("wait_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "wait_config.json")


def _blank_state():
    return {
        "phase": PHASE_LISTEN,     # listening / betting
        "failStreak": 0,           # 监听中：算法当前连续失败次数
        "winStreak": 0,            # 下注中：当前连续胜利次数
        "roundBets": 0,            # 本轮已下注次数（max_bets 模式用来判停）
        "resetAfterIssue": "",     # 计数清零点
        "status": "idle",
        "bets": 0,
        "hits": 0,
        "totalBet": 0.0,
        "profit": 0.0,
        "histProfit": 0.0,
        "lastBet": None,
        "lastResult": None,
        "startedAt": None,
        "lastTriggerIssue": None,
        "lastStopReason": None,
        "pendingSettle": [],
    }


_SEQ = [0]


def _new_id():
    """任务 id：毫秒时间戳 + 进程内自增（同毫秒连建也不撞）。"""
    _SEQ[0] = (_SEQ[0] + 1) % 100000
    return "wt%d%05d" % (int(time.time() * 1000), _SEQ[0])


def _blank_play(name=None):
    """单个任务。"""
    pos = _default_position()
    return {
        "id": _new_id(),
        "name": name or "伺机而动",
        "enabled": False,
        "position": pos,
        "algo": _first_algo(_pos_of(pos)["position"]) or "cold",
        "amount": 100,
        "triggerLose": 3,
        "maxBets": 5,       # 最大下注次数（max_bets 模式）
        "stopMode": "one_loss",   # one_loss=输一次就停 / max_bets=下满 N 注就停
        "state": _blank_state(),
        "createdAt": int(time.time()),
        "updatedAt": int(time.time()),
    }


def _blank():
    return {"enabled": False, "plays": []}


def _clamp_play(pl):
    """清洗单个任务。"""
    if not isinstance(pl, dict):
        pl = {}
    pl = dict(pl)
    if not pl.get("id"):
        pl["id"] = _new_id()
    pl["id"] = str(pl["id"])
    pl["name"] = str(pl.get("name") or "伺机而动")[:40]
    pl["enabled"] = bool(pl.get("enabled"))
    # 位置：非法则回落到默认
    pos = str(pl.get("position") or "").strip()
    if not _pos_of(pos):
        pos = _default_position()
    pl["position"] = pos
    # 算法：拒绝自动模式 / 不存在 / 维度不匹配
    algo = str(pl.get("algo") or "").strip()
    if _resolve_algo(algo, pos) is None:
        algo = _first_algo(pos) or "cold"
    pl["algo"] = algo
    try:
        pl["amount"] = round(max(0.0, float(pl.get("amount") or 0)), 2)
    except Exception:
        pl["amount"] = 100.0
    try:
        pl["triggerLose"] = max(1, min(MAX_N, int(float(pl.get("triggerLose") or 3))))
    except Exception:
        pl["triggerLose"] = 3
    # 兼容旧字段：老配置里叫 maxWin，读进来当 maxBets 用
    _mbraw = pl.get("maxBets", pl.get("maxWin"))
    try:
        pl["maxBets"] = max(1, min(MAX_M, int(float(_mbraw or 5))))
    except Exception:
        pl["maxBets"] = 5
    pl.pop("maxWin", None)
    _sm = str(pl.get("stopMode") or "one_loss").strip().lower()
    pl["stopMode"] = _sm if _sm in ("one_loss", "max_bets") else "one_loss"
    st = pl.get("state")
    if not isinstance(st, dict):
        st = _blank_state()
    base = _blank_state()
    for k, v in base.items():
        if k not in st:
            st[k] = v
    if st.get("phase") not in (PHASE_LISTEN, PHASE_BET):
        st["phase"] = PHASE_LISTEN
    for k in ("failStreak", "winStreak", "bets", "hits"):
        try:
            st[k] = max(0, int(st.get(k) or 0))
        except Exception:
            st[k] = 0
    if not isinstance(st.get("pendingSettle"), list):
        st["pendingSettle"] = []
    pl["state"] = st
    pl.setdefault("createdAt", int(time.time()))
    pl["updatedAt"] = int(time.time())
    return pl


def _clamp(d):
    d = dict(d or {})
    d["enabled"] = bool(d.get("enabled"))
    plays = d.get("plays")
    if not isinstance(plays, list):
        plays = []
    clean, seen = [], set()
    for pl in plays[:MAX_PLAYS]:
        c = _clamp_play(pl)
        if c["id"] in seen:
            c["id"] = _new_id()
        seen.add(c["id"])
        clean.append(c)
    d["plays"] = clean
    return d


def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            d["enabled"] = bool(raw.get("enabled"))
            d["plays"] = raw.get("plays") if isinstance(raw.get("plays"), list) else []
            # 兼容早期单任务配置（顶层 position/algo/amount/...）
            if not d["plays"] and (raw.get("position") or raw.get("algo")):
                old = {k: raw.get(k) for k in
                       ("position", "algo", "amount", "triggerLose", "maxBets", "maxWin", "state")}
                old["name"] = "伺机而动（旧配置）"
                old["enabled"] = bool(raw.get("enabled"))
                d["plays"] = [old]
    except Exception:
        pass
    return _clamp(d)


def save(d):
    d = _clamp(d)
    store = _store()
    tmp = store + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, store)
        return True
    except Exception as e:
        print("[wait] save failed:", repr(e), flush=True)
        return False


def all_active(d=None):
    """已开启的任务列表（引擎出单用）。"""
    d = d or load()
    if not d.get("enabled"):
        return [], d
    return [p for p in (d.get("plays") or []) if p.get("enabled")], d


def find(d, pid):
    for p in (d.get("plays") or []):
        if p.get("id") == pid:
            return p
    return None


# ---------------------------------------------------------------------------
# 开奖数据 / 命中判定
# ---------------------------------------------------------------------------
def _rows():
    """算法用的开奖数据集（旧→新），与算法大厅同一来源。"""
    try:
        return _rk()._load_rows() or []
    except Exception:
        return []


def _sum_of(r):
    """开奖记录的和值（兼容 sum / s / a+b+c）。"""
    for k in ("sum", "s", "he"):
        v = (r or {}).get(k)
        if v is not None and str(v).strip() != "":
            try:
                return int(v)
            except Exception:
                pass
    try:
        return int(r.get("a")) + int(r.get("b")) + int(r.get("c"))
    except Exception:
        return None


def _row_groups(r):
    """该期开奖所属形态组集合（组杀判定用）。"""
    try:
        return _rk()._row_groups(r)
    except Exception:
        pass
    s = _sum_of(r)
    if s is None:
        return set()
    big = "大" if s >= BIG_AT else "小"
    odd = "单" if (s % 2) else "双"
    g = {big, odd, big + odd, ("中" if 10 <= s <= 17 else "边")}
    try:
        a, c = int(r.get("a")), int(r.get("c"))
        g.add("龙" if a > c else ("虎" if a < c else "合"))
    except Exception:
        pass
    return g


def _ball_digits(draw):
    """开奖的三个点子 {A/B/C: 数字}；取不到返回 None。"""
    d = draw or {}
    out = {}
    for ball, keys in (("A", ("num1", "a")), ("B", ("num2", "b")), ("C", ("num3", "c"))):
        v = None
        for k in keys:
            if d.get(k) is not None and str(d.get(k)).strip() != "":
                v = d.get(k)
                break
        if v is None:
            return None
        try:
            vi = int(v)
        except Exception:
            return None
        if vi < 0 or vi > 9:
            return None
        out[ball] = vi
    return out


def _draw_valid(draw):
    """占位 / 未开奖数据不参与结算。"""
    if not isinstance(draw, dict):
        return False
    balls = _ball_digits(draw)
    if balls is None:
        return False
    s = _sum_of(draw)
    if s is None or s < 0 or s > 27:
        return False
    if s != sum(balls.values()):
        return False
    return True


def _hit_content(pos_def, content, draw):
    """某个下注内容在该期是否命中（与算法大厅同口径）。

    组杀形态：大/小/单/双/大单/.../龙/虎/边/中
    球位号码：A1 / B7 / C0 ...
    """
    c = str(content or "").strip()
    if not c:
        return False
    # --- 球位号码（A0..C9）---
    if len(c) == 2 and c[0] in "ABC" and c[1].isdigit():
        balls = _ball_digits(draw)
        if not balls:
            return False
        return balls.get(c[0]) == int(c[1])
    # --- 组杀形态 ---
    gs = _row_groups(draw)
    if not gs:
        return False
    if c in ("大单", "大双", "小单", "小双"):
        return c in gs
    if c in ("大", "小", "单", "双", "龙", "虎", "边", "中"):
        return c in gs
    return False


# ---------------------------------------------------------------------------
# 算法 → 杀值（历史回放 + 当期实取）
# ---------------------------------------------------------------------------
def _kill_hist(algo, pos_def, rows, gi, issue):
    """历史回放：用 rows[:gi] 为历史，算「预测第 gi 期」的杀值。

    组杀位置 → RK._killed_group / RK._tg_kill
    球位/组合杀号 → RK.kill_by_algo（与 evaluate() 同口径）
    """
    if not algo:
        return None
    try:
        RK = _rk()
    except Exception:
        return None
    rpos = pos_def["position"]
    try:
        if pos_def.get("group"):
            gkey = pos_def["series"]
            if algo in (getattr(RK, "_TG_DIM", {}) or {}):
                v, _d = RK._tg_kill(algo, rows, gi)
                return v
            v, _d = RK._killed_group(rows, algo, gi, gkey, issue, rpos)
            return v
        # 球位 / 组合杀号
        entry = next((x for x in getattr(RK, "KILL_POSITIONS", []) if x[0] == rpos), None)
        if not entry:
            return None
        _pos, _label, _series, count, balls = entry
        v, _d = RK.kill_by_algo(rows, algo, gi, balls[0], count)
        return v
    except Exception:
        return None


def _kill_live(play):
    """当期杀值（走算法大厅的 build_one，与 UI 看到的完全一致）。"""
    try:
        row = _rk().build_one(play.get("algo"), play.get("position"))
        if not row:
            return None, None
        return row.get("prediction"), row
    except Exception:
        return None, None


def _spec_bets(play, killed):
    """杀值 → 下注内容列表（复用 random_kill.spec_for，与大厅同口径）。"""
    if not killed:
        return [], "算法杀号取不到"
    try:
        spec = _rk().spec_for(play.get("position"), str(killed))
    except Exception as e:
        return [], "转换杀号失败: %r" % (e,)
    items = spec.get("items") or []
    bets = [str(it.get("content")) for it in items if it.get("content")]
    return bets, (spec.get("note") or "")


# 战绩缓存（同一期号内不重复回放）
_RES_CACHE = {}


def _recent_results(play, limit=60):
    """回放最近 limit 期 → [(issue, fail)]（旧→新）。

    fail=True 表示「算法失败」= 跟着它下注会输。
    """
    rows = _rows()
    if not rows:
        return []
    pos_def = _pos_of(play.get("position"))
    if not pos_def:
        return []
    key = (str(play.get("algo") or ""), pos_def["position"], len(rows),
           str(rows[-1].get("issue") if rows else ""))
    if _RES_CACHE.get("key") == key:
        return _RES_CACHE.get("val") or []

    out = []
    n = len(rows)
    start = max(3, n - max(10, int(limit)))
    for i in range(start, n):
        issue = str(rows[i].get("issue") or "")
        killed = _kill_hist(play.get("algo"), pos_def, rows, i, issue)
        if killed is None:
            continue
        bets, _note = _spec_bets(play, killed)
        if not bets:
            continue
        hit = any(_hit_content(pos_def, c, rows[i]) for c in bets)
        out.append((issue, not hit))
    # 缓存只留一份（数据变化自动失效）
    _RES_CACHE.clear()
    _RES_CACHE["key"] = key
    _RES_CACHE["val"] = out
    return out


# ---------------------------------------------------------------------------
# 状态机：监听中 ⇄ 下注中
# ---------------------------------------------------------------------------
def _advance(play, rows=None, log=None):
    """按最新开奖更新单个任务的状态机（幂等）。

    只做需求规定的事：
      · 监听中：统计算法当前连续失败次数，达到 N → 进入下注中；
      · 下注中：不做任何判定（停止只由结算结果触发）。
    """
    st = play["state"]
    if st.get("phase") == PHASE_BET:
        return st
    res = _recent_results(play)
    if not res:
        return st
    # 计数清零点之后的期才参与连败累计
    reset = str(st.get("resetAfterIssue") or "")
    seq = res
    if reset:
        idx = None
        for i, (iss, _f) in enumerate(res):
            if str(iss) == reset:
                idx = i
                break
        if idx is not None:
            seq = res[idx + 1:]
    fail = 0
    for _iss, f in reversed(seq):
        if f:
            fail += 1
        else:
            break
    st["failStreak"] = fail
    need = max(1, int(play.get("triggerLose") or 1))
    if fail >= need:
        st["phase"] = PHASE_BET
        st["winStreak"] = 0
        st["roundBets"] = 0     # 新一轮开始，已下注次数归零
        st["lastTriggerIssue"] = (seq[-1][0] if seq else None)
        st["status"] = "running"
        if st.get("startedAt") is None:
            st["startedAt"] = int(time.time())
        if log:
            try:
                log("%s「%s」：算法「%s」在 %s 连续失败 %d 次（达到 %d），开始下注" % (
                    LABEL, play.get("name"), _algo_name(play.get("algo")),
                    (_pos_of(play.get("position")) or {}).get("label", ""), fail, need), "info")
            except Exception:
                pass
    return st


# ---------------------------------------------------------------------------
# 出单
# ---------------------------------------------------------------------------
def _fmt_amt(v):
    try:
        v = float(v or 0)
    except Exception:
        return "0"
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


def odds_of(kind, content):
    try:
        import odds_model
        return float(odds_model.get(kind, content) or 0)
    except Exception:
        return 0.0


def _play_odds_kind(pos_def):
    """位置 → 赔率盘口键。"""
    if not pos_def:
        return "base"
    if pos_def.get("group"):
        return pos_def.get("kind") or "base"
    # 球位号码用 ballnum 盘
    return "ballnum"


def build_play(play):
    """单任务出单；非下注中 / 无内容 → None。"""
    if not play.get("enabled"):
        return None
    _advance(play)
    st = play["state"]
    if st.get("phase") != PHASE_BET:
        return None
    per = round(float(play.get("amount") or 0), 2)
    if per <= 0:
        return None
    killed, row = _kill_live(play)
    bets, note = _spec_bets(play, killed)
    if not bets:
        return None
    pos_def = _pos_of(play.get("position")) or {}
    kind = _play_odds_kind(pos_def)
    items = [{"content": c, "kind": kind,
              "odds": round(odds_of(kind, c), 2), "amount": per} for c in bets]
    total = round(per * len(items), 2)
    if total <= 0:
        return None
    text = (betfmt.join_pairs(items, fmt_amt=_fmt_amt) if betfmt is not None
            else " ".join("%s/%s" % (it["content"], _fmt_amt(it["amount"]))
                          for it in items))
    meta = {
        "playId": play.get("id"),
        "playName": play.get("name"),
        "items": items,
        "amount": total,
        "perAmount": per,
        "killed": killed,
        "position": play.get("position"),
        "algo": play.get("algo"),
        "phase": st.get("phase"),
        "winStreak": int(st.get("winStreak") or 0),
        "roundBets": int(st.get("roundBets") or 0),
        "note": note,
    }
    return text, total, meta


def build(d=None):
    """合并全部已开启任务的出单文案（多任务并存）。

    返回 (text, amount, meta) 或 None。
    meta.parts = [{id,name,text,amount}]，engine_dispatch 靠它逐条 mark_sent。
    """
    d = d or load()
    plays, d = all_active(d)
    if not plays:
        return None
    parts, segs, total = [], [], 0.0
    for p in plays:
        try:
            r = build_play(p)
        except Exception as e:
            print("[wait] build_play failed %s: %r" % (p.get("id"), e), flush=True)
            continue
        if not r:
            continue
        txt, amt, meta = r
        segs.append(txt)
        total += amt
        parts.append({"id": p.get("id"), "name": p.get("name"),
                      "text": txt, "amount": amt, "meta": meta})
    if not parts:
        return None
    text = " ".join(segs)
    save(d)
    return text, round(total, 2), {"parts": parts, "amount": round(total, 2)}


def mark_sent(issue, meta, d=None):
    """记录本期已投（支持多任务）。"""
    own = d is None
    d = d or load()
    parts = (meta or {}).get("parts") or []
    for part in parts:
        pid = part.get("id")
        p = find(d, pid)
        if not p:
            continue
        st = p["state"]
        m = part.get("meta") or {}
        # 上一注未结算 → 挂起，避免被覆盖丢单
        lb0 = st.get("lastBet")
        if isinstance(lb0, dict) and lb0.get("issue"):
            li0 = str(lb0.get("issue") or "")
            lr0 = st.get("lastResult") or {}
            if li0 and str(lr0.get("issue") or "") != li0:
                q = st.get("pendingSettle")
                if not isinstance(q, list):
                    q = []
                if not any(str(x.get("issue") or "") == li0 for x in q if isinstance(x, dict)):
                    q.append(lb0)
                st["pendingSettle"] = q[-20:]
        st["lastBet"] = {
            "issue": str(issue),
            "ts": int(time.time()),
            "position": p.get("position"),
            "algo": p.get("algo"),
            "items": [{"content": x.get("content"), "kind": x.get("kind"),
                       "amount": float(x.get("amount") or 0),
                       "odds": float(x.get("odds") or 0)}
                      for x in (m.get("items") or [])],
            "killed": m.get("killed"),
            "amount": float(m.get("amount") or 0),
        }
        st["bets"] = int(st.get("bets") or 0) + 1
        st["roundBets"] = int(st.get("roundBets") or 0) + 1   # 本轮已下注次数
        st["totalBet"] = round(float(st.get("totalBet") or 0)
                               + float(m.get("amount") or 0), 2)
        st["status"] = "running"
        if st.get("startedAt") is None:
            st["startedAt"] = int(time.time())
    save(d)
    return True


# ---------------------------------------------------------------------------
# 结算（停止条件只在这里触发）
# ---------------------------------------------------------------------------
def _settle_play(play, hist_map, log=None):
    """单任务结算；返回结果 dict 或 None。"""
    st = play["state"]
    lb = st.get("lastBet")
    if not isinstance(lb, dict) or not lb.get("issue"):
        return None
    issue = str(lb.get("issue") or "")
    lr = st.get("lastResult") or {}
    if str(lr.get("issue") or "") == issue:      # 幂等闸
        st["lastBet"] = None
        return None
    draw = (hist_map or {}).get(issue)
    if not draw or not _draw_valid(draw):
        return None
    pos_def = _pos_of(play.get("position")) or {}
    s = _sum_of(draw)
    profit, hits, stake = 0.0, [], 0.0
    refund_n = 0
    for it in (lb.get("items") or []):
        c = it.get("content")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        stake += amt
        # 【mk360】改走返本规则：命中也可能只退本金（盈亏 0），
        #   原来无脑按 (赔率-1)×注额 算，2.0/2.8/3.2 盘口会算多。
        _p, _state, _why = _rr_net(draw, c, amt, od)
        if _state == "win":
            hits.append(c)
            profit += _p
        elif _state == "refund":
            hits.append(c)          # 命中，但净收益 0
            refund_n += 1
        else:
            profit += _p
    profit = round(profit, 2)
    win = bool(hits)

    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        st["winStreak"] = int(st.get("winStreak") or 0) + 1
    else:
        st["winStreak"] = 0

    # ---- 停止条件（严格按需求两条）----
    # ---- 停止条件（两种模式，由 stopMode 决定）----
    #   one_loss : 下注期间只要再输一次就停（默认）
    #   max_bets : 不管输赢，本轮下满 N 注就停
    max_bets = max(1, int(play.get("maxBets") or 1))
    stop_mode = str(play.get("stopMode") or "one_loss").strip().lower()
    if stop_mode not in ("one_loss", "max_bets"):
        stop_mode = "one_loss"
    round_bets = int(st.get("roundBets") or 0)
    stop_reason = None
    if stop_mode == "one_loss":
        if not win:
            stop_reason = "下注中输了 1 次 → 停止下注"
    else:
        # 本轮已下注次数达到上限（这一注本身也算，所以 >= max_bets）
        if round_bets >= max_bets:
            stop_reason = "本轮已下满 %d 注 → 停止下注" % max_bets
    if stop_reason:
        st["phase"] = PHASE_LISTEN
        st["failStreak"] = 0
        st["winStreak"] = 0
        st["roundBets"] = 0
        st["resetAfterIssue"] = issue
        st["lastStopReason"] = stop_reason

    bet_text = (betfmt.join_pairs(lb.get("items") or [], fmt_amt=_fmt_amt)
                if betfmt is not None
                else " ".join("%s/%s" % (x.get("content"), _fmt_amt(x.get("amount")))
                              for x in (lb.get("items") or [])))
    st["lastResult"] = {
        "issue": issue, "sum": s, "win": win, "hit": hits,
        "profit": profit, "ts": int(time.time()),
        "stop": bool(stop_reason), "reason": stop_reason,
        "phase": st.get("phase"), "betText": bet_text,
        "amount": float(lb.get("amount") or 0),
        "stake": round(stake, 2),
    }
    st["lastBet"] = None

    if log:
        try:
            log("%s「%s」第%s期 开%s → %s，盈亏 %+.2f%s" % (
                LABEL, play.get("name"), issue, (s if s is not None else "-"),
                "赢" if win else "输", profit,
                ("；" + stop_reason) if stop_reason else ""),
                "success" if win else "warn")
        except Exception:
            pass
    return {
        "playId": play.get("id"), "playName": play.get("name"),
        "issue": issue, "sum": s, "win": win, "hit": hits,
        "profit": profit, "amount": float(lb.get("amount") or 0),
        "betText": bet_text, "stake": round(stake, 2),
        "stop": bool(stop_reason), "reason": stop_reason,
        "phase": st.get("phase"),
    }


def settle(hist_map, log=None):
    """结算全部任务（含挂起队列）；返回结果列表。"""
    d = load()
    results = []
    changed = False
    for p in (d.get("plays") or []):
        st = p.get("state") or {}
        # 1) 先补结算挂起单
        q = st.get("pendingSettle")
        if isinstance(q, list) and q:
            rest = []
            for it in q:
                if not isinstance(it, dict) or not it.get("issue"):
                    continue
                keep = st.get("lastBet")
                st["lastBet"] = it
                _r = _settle_play(p, hist_map, log)
                if not _r:
                    st["lastBet"] = keep
                    rest.append(it)
                else:
                    results.append(_r)
                    if keep:
                        st["lastBet"] = keep
            st["pendingSettle"] = rest[-20:]
            changed = True
        # 2) 当前注单
        r = _settle_play(p, hist_map, log)
        if r:
            results.append(r)
            changed = True
    if changed:
        save(d)
    return results


# ---------------------------------------------------------------------------
# 复位 / 视图 / 配置接口
# ---------------------------------------------------------------------------
def reset_play(play):
    """复位单个任务：回监听并清空计数（保留历史盈亏）。"""
    st = play["state"]
    st["phase"] = PHASE_LISTEN
    st["failStreak"] = 0
    st["winStreak"] = 0
    st["resetAfterIssue"] = ""
    st["lastBet"] = None
    st["lastResult"] = None
    st["lastStopReason"] = None
    st["roundBets"] = 0
    st["bets"] = 0
    st["totalBet"] = 0.0
    st["profit"] = 0.0
    st["hits"] = 0
    st["startedAt"] = None
    st["status"] = "running" if play.get("enabled") else "idle"
    return st


def _play_view(p, preview=True):
    """单任务视图（前端渲染一张卡）。"""
    pos_def = _pos_of(p.get("position")) or {}
    st = p["state"]
    _advance(p)

    killed, row = (None, None)
    bets, note = [], ""
    if preview:
        killed, row = _kill_live(p)
        bets, note = _spec_bets(p, killed)
    per = round(float(p.get("amount") or 0), 2)
    kind = _play_odds_kind(pos_def)

    # 该位置的全部可下注内容（chips 用）
    cands = pos_def.get("cands") or []
    items = [{"content": c, "odds": round(odds_of(kind, c), 2)} for c in cands]

    # 近期战绩点
    recent = []
    try:
        recent = [{"issue": iss, "fail": bool(f)}
                  for iss, f in _recent_results(p)][-20:]
    except Exception:
        recent = []

    usable = _resolve_algo(p.get("algo"), p.get("position")) is not None
    return {
        "id": p.get("id"),
        "name": p.get("name"),
        "enabled": bool(p.get("enabled")),
        "position": p.get("position"),
        "positionLabel": pos_def.get("label") or p.get("position"),
        "series": pos_def.get("series"),
        "seriesLabel": pos_def.get("seriesLabel"),
        "isGroup": bool(pos_def.get("group")),
        "algo": p.get("algo"),
        "algoName": _algo_name(p.get("algo")),
        "algoUsable": usable,
        "algoOptions": _algo_list(p.get("position")),   # 该位置专属算法（两套库不混用）
        "amount": per,
        "triggerLose": int(p.get("triggerLose") or 1),
        "maxBets": int(p.get("maxBets") or 1),
        "stopMode": str(p.get("stopMode") or "one_loss"),
        "killed": killed,
        "willBet": bets,
        "amountTotal": round(per * len(bets), 2),
        "betCount": len(bets),
        "note": note,
        "items": items,
        "recent": recent,
        "monitor": {
            "phase": st.get("phase"),
            "failStreak": int(st.get("failStreak") or 0),
            "winStreak": int(st.get("winStreak") or 0),
            "roundBets": int(st.get("roundBets") or 0),
            "needFail": int(p.get("triggerLose") or 1),
            "maxBets": int(p.get("maxBets") or 1),
            "needMore": max(0, int(p.get("triggerLose") or 1) - int(st.get("failStreak") or 0)),
            "lastTriggerIssue": st.get("lastTriggerIssue"),
            "lastStopReason": st.get("lastStopReason"),
        },
        "state": {
            "phase": st.get("phase"),
            "status": st.get("status") or "idle",
            "failStreak": int(st.get("failStreak") or 0),
            "winStreak": int(st.get("winStreak") or 0),
            "roundBets": int(st.get("roundBets") or 0),
            "bets": int(st.get("bets") or 0),
            "hits": int(st.get("hits") or 0),
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "lastBet": st.get("lastBet"),
            "lastResult": st.get("lastResult"),
            "lastStopReason": st.get("lastStopReason"),
            "startedAt": st.get("startedAt"),
        },
    }


def view(d=None, with_preview=True):
    """整体视图：总开关 + 任务列表 + 下拉数据源。"""
    d = _clamp(d or load())
    plays = d.get("plays") or []
    # 先跑一遍状态机并落盘（有变化才存）
    before = json.dumps([{k: (p.get("state") or {}).get(k) for k in
                          ("phase", "failStreak", "winStreak")} for p in plays],
                         sort_keys=True)
    ads = []
    for p in plays:
        try:
            _advance(p)
        except Exception:
            pass
        ads.append(_play_view(p, with_preview))
    after = json.dumps([{k: (p.get("state") or {}).get(k) for k in
                         ("phase", "failStreak", "winStreak")} for p in plays],
                        sort_keys=True)
    if before != after:
        save(d)
    return {
        "enabled": bool(d.get("enabled")),
        "plays": ads,
        "count": len(ads),
        "activeCount": len([x for x in ads if x.get("enabled")]),
        "maxPlays": MAX_PLAYS,
        "positions": _positions(),
        "positionGroups": _position_groups(),
        "algoOptions": _algo_list(),
        "uiModes": _ui_modes(),
    }


def apply_body(body, log=None):
    """POST /api/wait 处理。返回 (ok, msg, data)。

    支持的动作（body.action 或按字段推断）：
      add      新增任务（可带 name/position/algo/amount/triggerLose/maxBets/stopMode）
      del      删除任务 {id}
      update   修改任务 {id, ...字段}
      reset    复位任务 {id}；不带 id 则复位全部
      enabled  总开关 {enabled}
    """
    body = body or {}
    d = load()
    changed = []
    action = str(body.get("action") or "").strip().lower()

    # ---- 总开关 ----
    if "enabled" in body and action in ("", "enabled"):
        d["enabled"] = bool(body.get("enabled"))
        changed.append("总开关→%s" % ("开" if d["enabled"] else "关"))

    # ---- 新增 ----
    if action == "add" or body.get("add"):
        if len(d.get("plays") or []) >= MAX_PLAYS:
            return False, "最多 %d 个任务" % MAX_PLAYS, None
        pl = _blank_play(body.get("name"))
        for k in ("position", "algo", "amount", "triggerLose", "maxBets", "maxWin", "stopMode"):
            if k in body and body.get(k) not in (None, ""):
                pl[k] = body.get(k)
        pl["enabled"] = bool(body.get("enabled", True))
        pl = _clamp_play(pl)
        d["plays"] = (d.get("plays") or []) + [pl]
        changed.append("新增任务「%s」" % pl["name"])
        save(d)
        if log:
            try:
                log("[%s] 新增任务「%s」（%s · %s）" % (
                    LABEL, pl["name"], _algo_name(pl["algo"]),
                    (_pos_of(pl["position"]) or {}).get("label", "")), "info")
            except Exception:
                pass
        return True, "；".join(changed), view(d)

    # ---- 删除 ----
    if action == "del" or body.get("del"):
        pid = str(body.get("id") or body.get("del") or "")
        keep = [p for p in (d.get("plays") or []) if p.get("id") != pid]
        if len(keep) == len(d.get("plays") or []):
            return False, "任务不存在: %s" % pid, None
        d["plays"] = keep
        save(d)
        if log:
            try:
                log("[%s] 已删除任务 %s" % (LABEL, pid), "info")
            except Exception:
                pass
        return True, "已删除", view(d)

    # ---- 复位 ----
    if action == "reset" or body.get("reset"):
        pid = str(body.get("id") or body.get("reset") or "") if not isinstance(body.get("reset"), bool) else str(body.get("id") or "")
        if pid and pid not in ("all", "1", "true", "True"):
            p = find(d, pid)
            if not p:
                return False, "任务不存在: %s" % pid, None
            reset_play(p)
            changed.append("复位「%s」" % p.get("name"))
        else:
            for p in (d.get("plays") or []):
                reset_play(p)
            changed.append("复位全部任务")
        save(d)
        return True, "；".join(changed) or "已复位", view(d)

    # ---- 修改 ----
    pid = str(body.get("id") or "")
    if pid:
        p = find(d, pid)
        if not p:
            return False, "任务不存在: %s" % pid, None
        if "name" in body:
            p["name"] = str(body.get("name") or p.get("name"))[:40]
            changed.append("名称→%s" % p["name"])
        if "enabled" in body:
            p["enabled"] = bool(body.get("enabled"))
            p["state"]["status"] = "running" if p["enabled"] else "idle"
            changed.append("任务开关→%s" % ("开" if p["enabled"] else "关"))
        if "position" in body:
            v = str(body.get("position") or "").strip()
            if not _pos_of(v):
                return False, "位置无效: %s" % v, None
            p["position"] = v
            # 位置变了 → 算法库也跟着换（组杀 ↔ 数字杀号是两套算法，不能沿用）
            if _resolve_algo(p.get("algo"), v) is None:
                p["algo"] = _first_algo(v) or "cold"
                # 换算法 = 旧战绩属于旧算法，连败重新起算
                p["state"]["resetAfterIssue"] = ""
                p["state"]["failStreak"] = 0
            changed.append("位置→%s" % (_pos_of(v) or {}).get("label", v))
        if "algo" in body or "algoMode" in body or "algoParam" in body:
            if "algoMode" in body and str(body.get("algoMode") or "") not in ("algo", "custom", ""):
                return False, ("伺机而动只能用「具体算法」，不能用「胜率最高/连胜最高」这类"
                               "会自动换人的模式：连败数是按当前算法回放算的，一换算法"
                               "历史连败就会被改写，触发条件就假了"), None
            want = str(body.get("algo") or body.get("algoParam") or "").strip()
            if not want:
                return False, "请指定一个具体算法", None
            if _is_auto_mode(want):
                return False, ("伺机而动只能用「具体算法」，不能用「胜率最高/连胜最高」这类"
                               "会自动换人的模式：连败数是按当前算法回放算的，一换算法"
                               "历史连败就会被改写，触发条件就假了"), None
            if _resolve_algo(want, p.get("position")) is None:
                return False, "算法「%s」不可用（不存在，或与位置 %s 不匹配）" % (
                    want, (_pos_of(p.get("position")) or {}).get("label", p.get("position"))), None
            if want != p.get("algo"):
                p["algo"] = want
                # 换算法 → 连败要重新起算（旧战绩属于旧算法）
                p["state"]["resetAfterIssue"] = ""
                p["state"]["failStreak"] = 0
                changed.append("算法→%s" % _algo_name(want))
        if "amount" in body:
            try:
                v = round(float(body.get("amount")), 2)
            except Exception:
                return False, "每注金额无效", None
            if v < 0:
                return False, "每注金额不能为负", None
            p["amount"] = v
            changed.append("每注→%s" % _fmt_amt(v))
        if "triggerLose" in body:
            try:
                v = int(float(body.get("triggerLose")))
            except Exception:
                return False, "触发连败 N 无效", None
            if v < 1:
                return False, "触发连败 N 至少为 1", None
            p["triggerLose"] = max(1, min(MAX_N, v))
            changed.append("N→%d" % p["triggerLose"])
        if "maxBets" in body or "maxWin" in body:
            _mv = body.get("maxBets", body.get("maxWin"))
            try:
                v = int(float(_mv))
            except Exception:
                return False, "最大下注次数无效", None
            if v < 1:
                return False, "最大下注次数至少为 1", None
            p["maxBets"] = max(1, min(MAX_M, v))
            changed.append("最大下注→%d 注" % p["maxBets"])
        if "stopMode" in body:
            _smv = str(body.get("stopMode") or "").strip().lower()
            if _smv not in ("one_loss", "max_bets"):
                return False, "停止方式无效（one_loss / max_bets）", None
            if _smv != p.get("stopMode"):
                p["stopMode"] = _smv
                changed.append("停止方式→%s" % ("输一次就停" if _smv == "one_loss" else "下满 N 注就停"))
        p["updatedAt"] = int(time.time())
        save(d)
        if log and changed:
            try:
                log("[%s]「%s」%s" % (LABEL, p.get("name"), "；".join(changed)), "info")
            except Exception:
                pass
        return True, "已保存：" + "；".join(changed) if changed else "无变更", view(d)

    save(d)
    if log and changed:
        try:
            log("[%s] %s" % (LABEL, "；".join(changed)), "info")
        except Exception:
            pass
    return True, ("已保存：" + "；".join(changed)) if changed else "无变更", view(d)
