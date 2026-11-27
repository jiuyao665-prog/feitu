# -*- coding: utf-8 -*-
"""长龙捕手 · 独立模块（与「跟投模式」并列，位于其下方一张卡片）

思路（与历史页「长龙预测」同源，复用 dragon_predict 的口径）：
  1. 把开奖按维度切形态：大小 bs / 单双 oe / 组合 combo / 龙虎 lh / 边中 edge
  2. 数「同一形态连续开出」的期数 = 当前龙长
  3. 连开期数 >= minLen（最低追几龙）→ 判定「有龙」，本期出手（顺势跟龙）

与其它模块的关系：
  - 与「普通下注 / 特殊杀组 / 自动追号」完全独立，各自独立开关、独立金额
  - 与「跟投模式」并列但互不影响：跟投是复制别人的注，本卡是自己按龙势出注
  - 「跟投开了就不发」的互斥只针对 chase（跟投），本卡不受影响

配置：dragon_config.json
"""
import json
import os
import time

try:
    import betfmt                       # 【mk101】分隔符统一出口（读 betFormat）
except Exception:
    betfmt = None

try:
    import refund_rules as _rr          # 【mk336】统一返本判定
except Exception:
    _rr = None
# 【mk417】形态识别引擎（loop / alt / abb / odds 四种）
try:
    import dragon_patterns as _dp
except Exception:
    _dp = None

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import user_ctx as _uc
except Exception:
    _uc = None

BIG_AT = 14
LABEL = "长龙捕手"
MAX_LEVEL = 20

KIND_SHAPE = "shape"      # 形态注（大/小/单/双/龙/虎/边/中）
KIND_COMBO = "combo"      # 组合注（大单/大双/小单/小双）

# 维度 → odds_model 盘口键（赔率表按盘口分区存放）
ODDS_KEY = {
    "bs": "base",           # 大小 → 大小单双盘
    "oe": "base",           # 单双 → 大小单双盘
    "combo": "combo",       # 组合盘
    "lh": "lh",             # 龙虎合盘
    "edge": "edge",         # 边中盘
    KIND_SHAPE: "base",     # 兜底
    KIND_COMBO: "combo",    # 兜底
}

# 维度定义：(key, 中文名, 候选值列表, 出注单类)
DIMS = [
    ("bs", "大小", ["大", "小"], KIND_SHAPE),
    ("oe", "单双", ["单", "双"], KIND_SHAPE),
    ("combo", "组合", ["小双", "小单", "大双", "大单"], KIND_COMBO),
    ("lh", "龙虎", ["龙", "虎"], KIND_SHAPE),
    ("edge", "边中", ["边", "中"], KIND_SHAPE),
]
DIM_KEYS = [d[0] for d in DIMS]
DIM_NAME = {d[0]: d[1] for d in DIMS}
DIM_CANDS = {d[0]: d[2] for d in DIMS}
DIM_KIND = {d[0]: d[3] for d in DIMS}

# 龙形
SHAPES = [("long", "长龙"), ("jump", "跳龙"), ("any", "任意龙")]
SHAPE_KEYS = [s[0] for s in SHAPES]

# 停龙策略
STOP_MODES = [
    ("none", "不设上限"),
    ("periods", "追满 N 期停"),
    ("onbreak", "龙断即停"),
]


# ---------------------------------------------------------------------------
# 用户隔离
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


def _store():
    """当前用户的长龙捕手配置文件路径。"""
    if _uc is not None:
        try:
            return _uc.path_of("dragon_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "dragon_config.json")


def _datasets():
    """开奖数据集路径候选（web 同级 / web 上级）。"""
    out = []
    for p in (os.path.join(HERE, "..", "pc28_dataset.json"),
              os.path.join(HERE, "pc28_dataset.json")):
        out.append(os.path.abspath(p))
    return out


# ---------------------------------------------------------------------------
# 形态判定（与 dragon_predict / mk40_play 同口径）
# ---------------------------------------------------------------------------
def _sum_of(r):
    try:
        v = r.get("sum")
        if v is not None:
            return int(v)
    except Exception:
        pass
    try:
        v = r.get("s")
        if v is not None:
            return int(v)
    except Exception:
        pass
    try:
        return int(r.get("a")) + int(r.get("b")) + int(r.get("c"))
    except Exception:
        return None


def shape_of(dim, r):
    """取某条开奖在某维度上的形态；取不到返回 None。"""
    s = _sum_of(r)
    if dim == "lh":
        try:
            a = int(r.get("a") if r.get("a") is not None else r.get("num1"))
            c = int(r.get("c") if r.get("c") is not None else r.get("num3"))
        except Exception:
            return None
        return "龙" if a > c else ("虎" if a < c else "合")
    if s is None:
        return None
    if dim == "bs":
        return "大" if s >= BIG_AT else "小"
    if dim == "oe":
        return "单" if (s % 2) else "双"
    if dim == "combo":
        return ("大" if s >= BIG_AT else "小") + ("单" if (s % 2) else "双")
    if dim == "edge":
        # 与 custom_play.hit 权威口径一致：中 = 10~17（占比 56%），边 = 两端（占比 44%）
        return "中" if 10 <= s <= 17 else "边"
    return None


def _hist_rows():
    """读历史开奖（旧→新）。优先用 api 已缓存的数据集。"""
    for p in _datasets():
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
            rows = d if isinstance(d, list) else (d.get("rows") or d.get("list") or [])
            if rows:
                return rows
        except Exception:
            continue
    return []


def _seq(rows, dim):
    """该维度的形态序列（旧→新），剔除取不到值的。"""
    out = []
    for r in rows:
        v = shape_of(dim, r)
        if v:
            out.append(v)
    return out


def _cur_run(seq, shape):
    """当前从最新往回数的连开长度。

    long : 同形态连续期数（龙越长越长）
    jump : 交替跳龙长度（连续一正一反的期数）
    any  : 同 long
    返回 (命中与否所需的最长长度, 当前押的形态)
    """
    if not seq:
        return 0, None
    cur = seq[-1]
    if shape == "jump":
        alt = 1
        for i in range(len(seq) - 1, 0, -1):
            if seq[i] != seq[i - 1]:
                alt += 1
            else:
                break
        return alt, cur
    run = 1
    for i in range(len(seq) - 2, -1, -1):
        if seq[i] == cur:
            run += 1
        else:
            break
    return run, cur


def _runs_of(seq, value):
    """某形态的历史连开长度列表（旧→新）。"""
    runs = []
    cur = 0
    for v in seq:
        if v == value:
            cur += 1
        else:
            if cur:
                runs.append(cur)
            cur = 0
    if cur:
        runs.append(cur)
    return runs


# ---------------------------------------------------------------------------
# 龙势分析（供卡片预览）
# ---------------------------------------------------------------------------
def scan(rows=None, dims=None, min_len=3):
    """扫描各维度当前龙势。返回 list（按龙长降序）。"""
    rows = rows if rows is not None else _hist_rows()
    dims = dims or DIM_KEYS
    out = []
    for dim in dims:
        if dim not in DIM_CANDS:
            continue
        seq = _seq(rows, dim)
        if len(seq) < 2:
            continue
        run, cur = _cur_run(seq, "long")
        alt, _c2 = _cur_run(seq, "jump")
        runs = _runs_of(seq, cur)
        hist = runs[:-1] if (runs and runs[-1] == run) else runs[:]
        max_ever = max(hist) if hist else 0
        # 续龙率：历史上「连到 run 期后」继续 vs 断
        stay = brk = 0
        n = 0
        for i, v in enumerate(seq):
            if v == cur:
                n += 1
                if n == run and i + 1 < len(seq):
                    if seq[i + 1] == cur:
                        stay += 1
                    else:
                        brk += 1
            else:
                n = 0
        denom = stay + brk
        follow = round(stay * 100.0 / denom, 1) if denom else 0.0
        if run >= 8:
            level, level_txt = "extreme", "超长龙"
        elif run >= 6:
            level, level_txt = "long", "长龙"
        elif run >= 4:
            level, level_txt = "mid", "中龙"
        else:
            level, level_txt = "short", "短龙"
        out.append({
            "dim": dim, "dimName": DIM_NAME[dim],
            "value": cur, "len": run, "alt": alt,
            "maxEver": max_ever, "samples": denom,
            "stayCnt": stay, "breakCnt": brk,
            "followRate": follow,
            "breakRate": round(100.0 - follow, 1) if denom else 0.0,
            "level": level, "levelText": level_txt,
            "hit": run >= int(min_len),
            "recent": seq[-20:],
        })
    out.sort(key=lambda x: (-x["len"], x["dim"]))
    return out


# ---------------------------------------------------------------------------
# 配置结构
# ---------------------------------------------------------------------------
# 【mk148】配置版本号：用于「旧配置一次性迁移」
#   v1 → v2：全维度扫龙 + 最小龙长 2 + 龙断即停
#   v2 → v3：大简化（任何龙都追、只填金额、反倍投）
CFG_VERSION = 3

# 【mk148】内置常量（用户不再需要选）
ANY_MIN_LEN = 2          # 任何龙：连开 2 期即视为成龙
REVERSE_MODE = "reverse" # 反倍投标识


def _migrate(d):
    """【mk147】把旧配置升级到「全维度扫龙 + 龙断即停」语义。

    只在 cfgVersion < CFG_VERSION 时执行一次；迁移后写回版本号，
    用户之后手改的配置不会被反复覆盖。
    返回 (d, 是否有变更)
    """
    try:
        ver = int(d.get("cfgVersion") or 0)
    except Exception:
        ver = 0
    if ver >= CFG_VERSION:
        return d, False
    changed = []
    # ① 多维度扫龙：任何维度的龙都能抓到
    if not d.get("multiDims"):
        d["multiDims"] = True
        changed.append("多维度扫龙")
    # ② 最小龙长降到 2（更灵敏；用户已设更小则保留）
    try:
        _ml = int(d.get("minLen") or 3)
    except Exception:
        _ml = 3
    if _ml > 2:
        d["minLen"] = 2
        changed.append("最小龙长→2")
    # ③ 龙断即停
    if (d.get("stopMode") or "none") == "none":
        d["stopMode"] = "onbreak"
        changed.append("停龙→龙断即停")
    # 【mk148】这里只完成到 v2，交给 _migrate_v3 继续（否则 v3 会被跳过）
    d["cfgVersion"] = 2
    return d, bool(changed)


def _migrate_v3(d):
    """【mk148】v2 → v3：大简化（任何龙都追 + 反倍投）。

    只在 cfgVersion < 3 时执行一次。
    """
    try:
        ver = int(d.get("cfgVersion") or 0)
    except Exception:
        ver = 0
    if ver >= 3:
        return d, False
    changed = []
    # ① 任何龙都追：全维度 + 任何龙形
    if not d.get("multiDims"):
        d["multiDims"] = True
        changed.append("全维度")
    d["dims"] = []
    d["shape"] = "any"
    # 【mk149】minLen 保留用户值；没有才给默认
    try:
        _ml = int(d.get("minLen") or 3)
    except Exception:
        _ml = 3
    d["minLen"] = 2 if _ml > 2 else _ml
    d["stopMode"] = "onbreak"
    # ② 倍投模型默认反倍投
    ch = d.get("chase")
    if not isinstance(ch, dict):
        ch = {}
    if ch.get("model") not in ("martin", "reverse"):
        ch["model"] = "reverse"
        changed.append("倍投→反倍投")
    d["chase"] = ch
    d["cfgVersion"] = 3
    return d, True


def _blank_chase():
    """【mk148】倍投配置。
    model: 'martin'（马丁：输了加倍）/ 'reverse'（反倍投：赢了加倍）
    """
    return {"enabled": False, "factor": 2.0, "maxLevel": 5,
            "maxStake": 0.0, "resetOnHit": True,
            "model": "reverse"}


def _blank_state():
    return {
        "status": "idle", "level": 0, "bets": 0, "lose": 0,
        "totalBet": 0.0, "profit": 0.0, "histProfit": 0.0, "hits": 0,
        "lastBet": None, "lastResult": None, "startedAt": None,
        "followPeriods": 0,      # 已连续跟了这条龙几期
        "lastDragon": None,      # 上次跟的形态
        # 【mk148】任何龙都追：不再只守一条，改记录各维度当前跟踪态
        "dragonKey": None,       # 兼容字段（保留）
        "dragonDim": None,       # 兼容字段（保留）
        "dragonShape": None,     # 兼容字段（保留）
        "waitingNew": False,     # 兼容字段（保留）
        # 【mk148】反倍投：连胜计数（赢一次 +1，输一次归零）
        "winStreak": 0,
    # mk261: 未结算注单挂起队列（防被下期 mark_sent 覆盖丢失）
    "pendingSettle": [],
    }


def _blank():
    """【mk148】大简化：任何龙都追 + 只填金额 + 反倍投。

    用户只需填：
      · betAmount    金额
      · chase.enabled / factor  反倍投开关与倍数
    其余内置固定（任何龙 / 连开 2 期 / 全维度 / 龙断即停）。
    """
    return {
        "enabled": False,
        "betAmount": 100,         # 金额（用户唯一必填项）
        "betCombo": 50,           # 组合维度金额（组合赔率高，自动取 50%）
        "chase": _blank_chase(),  # 反倍投设置
        "state": _blank_state(),
        # 【mk417】四种形态各自开关 + 阈值（期数）
        #   loop 循环连出 / alt 交替连出 / abb ABB循环 / odds 赔率循环
        #   默认只开 loop，与老行为完全一致（老用户不受影响）
        "patterns": _blank_patterns(),
        # ---- 兼容字段（前端/旧数据用，decide 内部不再依赖）----
        "dim": "bs",
        "shape": "any",           # 【mk148】固定任何龙
        "minLen": ANY_MIN_LEN,    # 【mk148】固定 2
        "multiDims": True,
        # 【mk419】「追什么龙」默认全选五个维度，和升级前行为一致
        "dims": ["bs", "oe", "combo", "lh", "edge"],
        "stopMode": "onbreak",
        "maxPeriods": 5,
    }


def _blank_patterns():
    """【mk417】四种形态的默认配置：只开 loop，阈值沿用老的 minLen 语义（2）。"""
    return {
        "loop": {"on": True, "need": 2},
        "alt": {"on": False, "need": 3},
        "abb": {"on": False, "need": 6},
        "odds": {"on": False, "need": 6},
    }


def _norm_patterns(raw):
    """把配置里的 patterns 收敛成合法结构，防脏数据。"""
    out = _blank_patterns()
    if not isinstance(raw, dict):
        return out
    for k in out:
        item = raw.get(k)
        if isinstance(item, dict):
            out[k]["on"] = bool(item.get("on"))
            need = item.get("need", out[k]["need"])
            if _dp is not None:
                out[k]["need"] = _dp.clamp_need(need, k)
            else:
                try:
                    out[k]["need"] = max(2, min(30, int(float(need))))
                except Exception:
                    pass
        elif isinstance(item, bool):
            # 兼容只传布尔的简写
            out[k]["on"] = item
    # 全关等于不出手，允许（用户可能临时关掉全部）
    return out


def _clamp(d):
    """夹紧字段，防脏数据。"""
    # 【mk417】形态配置收敛
    d["patterns"] = _norm_patterns(d.get("patterns"))
    if d.get("dim") not in DIM_KEYS:
        d["dim"] = "bs"
    if d.get("shape") not in SHAPE_KEYS:
        d["shape"] = "long"
    if d.get("stopMode") not in [s[0] for s in STOP_MODES]:
        d["stopMode"] = "none"
    try:
        d["minLen"] = max(2, min(30, int(float(d.get("minLen") or ANY_MIN_LEN))))
    except Exception:
        d["minLen"] = ANY_MIN_LEN
    try:
        d["betAmount"] = max(0.0, round(float(d.get("betAmount") or 0), 2))
    except Exception:
        d["betAmount"] = 100.0
    try:
        d["betCombo"] = max(0.0, round(float(d.get("betCombo") or 0), 2))
    except Exception:
        d["betCombo"] = 50.0
    try:
        d["maxPeriods"] = max(1, min(99, int(float(d.get("maxPeriods") or 5))))
    except Exception:
        d["maxPeriods"] = 5
    ds = d.get("dims")
    if not isinstance(ds, (list, tuple)):
        ds = []
    d["dims"] = [x for x in ds if x in DIM_KEYS]
    d["multiDims"] = bool(d.get("multiDims"))
    d["enabled"] = bool(d.get("enabled"))
    ch = d.get("chase")
    if not isinstance(ch, dict):
        ch = _blank_chase()
    try:
        ch["factor"] = max(1.0, min(100.0, round(float(ch.get("factor") or 2.0), 3)))
    except Exception:
        ch["factor"] = 2.0
    try:
        ch["maxLevel"] = max(0, min(50, int(float(ch.get("maxLevel") or 0))))
    except Exception:
        ch["maxLevel"] = 5
    try:
        ch["maxStake"] = max(0.0, round(float(ch.get("maxStake") or 0), 2))
    except Exception:
        ch["maxStake"] = 0.0
    ch["enabled"] = bool(ch.get("enabled"))
    ch["resetOnHit"] = bool(ch.get("resetOnHit", True))
    # 【mk148】倍投模型：martin（输了加倍）/ reverse（反倍投：赢了加倍）
    if ch.get("model") not in ("martin", "reverse"):
        ch["model"] = "reverse"
    d["chase"] = ch
    st = d.get("state")
    if not isinstance(st, dict):
        st = _blank_state()
    # 【mk147】龙跟踪字段兜底（旧数据没有这些键）
    for _k, _dv in (("dragonKey", None), ("dragonDim", None),
                    ("dragonShape", None), ("waitingNew", False),
                    ("winStreak", 0)):
        if _k not in st:
            st[_k] = _dv
    d["state"] = st
    return d


def load(_save_migrated=True):
    """读取配置。首次读取旧配置时会自动做一次 mk147 迁移。

    注意：cfgVersion 必须从「磁盘原始数据」取，不能用 _blank() 的默认值，
    否则每次 load 都会被默认值掩盖，迁移永远不会触发。
    """
    d = _blank()
    raw = None
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        raw = None
    # 【mk147】先取磁盘上的真实版本号（未写过的旧配置 = 0）
    _disk_ver = 0
    if isinstance(raw, dict):
        try:
            _disk_ver = int(raw.get("cfgVersion") or 0)
        except Exception:
            _disk_ver = 0
        for k in d:
            if k in raw:
                d[k] = raw[k]
    d = _clamp(d)
    d["cfgVersion"] = _disk_ver   # 用磁盘真实版本参与迁移判断

    # 【mk147】旧配置一次性迁移到「全维度扫龙 + 龙断即停」
    _mig = False
    try:
        d, _mig = _migrate(d)
    except Exception:
        _mig = False
    # 【mk148】v2 → v3：大简化（任何龙都追 + 反倍投）
    try:
        d, _mig3 = _migrate_v3(d)
        _mig = _mig or _mig3
    except Exception:
        pass
    if _mig:
        try:
            d = _clamp(d)
        except Exception:
            pass
        if _save_migrated:
            try:
                save(d)
            except Exception:
                pass
    return d


def save(d):
    d = _clamp(d)
    # 【mk431 修复 · 原子写】原因同 report_store.save
    try:
        p = _store()
        tmp = p + ".tmp"
        try:
            _d = os.path.dirname(tmp)
            if _d:
                os.makedirs(_d, exist_ok=True)
        except Exception:
            pass
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
            f.flush()
            try:
                os.fsync(f.fileno())
            except Exception:
                pass
        os.replace(tmp, p)
        return True
    except Exception:
        try:
            _t = _store() + ".tmp"
            if os.path.exists(_t):
                os.remove(_t)
        except Exception:
            pass
        return False


# ---------------------------------------------------------------------------
# 金额 / 赔率
# ---------------------------------------------------------------------------
def odds_of(kind, content):
    """赔率查询。kind 用内部单类（shape/combo），映射到 odds_model 的盘口键：
       大小/单双 → base    组合 → combo    龙虎 → lh    边中 → edge
    """
    om_key = ODDS_KEY.get(str(kind))
    if not om_key:
        c = str(content or "")
        if c in ("大单", "大双", "小单", "小双"):
            om_key = "combo"
        elif c in ("龙", "虎", "合"):
            om_key = "lh"
        elif c in ("边", "中"):
            om_key = "edge"
        else:
            om_key = "base"
    try:
        import odds_model
        return float(odds_model.get(om_key, content) or 0)
    except Exception:
        return 0.0


def _fmt_amt(v):
    try:
        v = float(v)
    except Exception:
        return "0"
    return str(int(v)) if abs(v - int(v)) < 1e-9 else ("%.2f" % v)


def _chase_mul(d, level):
    """倍投倍率。

    【mk148】level 的语义按 model 区分：
      · martin（马丁）：level = 连挂数 → 输了加倍，factor ** level
      · reverse（反倍投）：level = 连胜数 → 赢了加倍，factor ** level
    """
    ch = d.get("chase") or {}
    if not ch.get("enabled"):
        return 1.0
    try:
        f = float(ch.get("factor") or 2.0)
    except Exception:
        f = 2.0
    lv = max(0, int(level or 0))
    return f ** lv


def _base_amount(d, kind):
    if kind == KIND_COMBO:
        return float(d.get("betCombo") or 0)
    return float(d.get("betAmount") or 0)


def _amount_for(d, kind, level=None):
    """计算注额。

    【mk148】反倍投：level = 连胜数（赢了几次），赢越多注额越大。
    """
    st = d.get("state") or {}
    ch = d.get("chase") or {}
    if level is None:
        if (ch.get("model") or "reverse") == "reverse":
            level = int(st.get("winStreak") or 0)
        else:
            level = int(st.get("level") or 0)
    amt = _base_amount(d, kind) * _chase_mul(d, level)
    ms = float(ch.get("maxStake") or 0)
    if ms > 0:
        amt = min(amt, ms)
    return round(amt, 2)


# ---------------------------------------------------------------------------
# 本期判定
# ---------------------------------------------------------------------------
def _active_dims(d):
    """【mk419】返回本次要扫的维度。

    ⚠ 语义变更：原来 dims 为空 = 扫描全部维度，这样「一个都不选」和
      「全选」效果一模一样，用户没法表达「这些都不追」。
      现在改成：
        · 明确列了 dims → 只扫这些
        · dims 为空      → **不扫任何维度**（等于本期不出手）
      前端「追什么龙」默认全选，所以正常使用不受影响；
      只有用户主动全部取消勾选时才会停止出手，这符合直觉。
    """
    ds = [x for x in (d.get("dims") or []) if x in DIM_KEYS]
    if ds:
        return ds
    # 完全没配置过（老数据）时仍给全维度，避免老用户升级后突然不出手
    if "dims" not in d:
        return [x for x in DIM_KEYS if x in DIM_CANDS] or [d.get("dim") or "bs"]
    return []


def decide(d=None, rows=None):
    """【mk417】本期判定：按四种形态分别扫描各维度。

    相比 mk148 的「只认同形态连开」，现在多了三种结构：
      loop 循环连出 / alt 交替连出 / abb ABB循环 / odds 赔率循环
    每种形态独立开关 + 独立阈值，互不影响。

    同一个维度可能同时命中多种形态（比如 A B B A B B 既像 abb 也可能
    被判成 alt 的片段），这里**只取命中里期数最长的那一个**，
    避免同一维度重复下注。

    返回 (items, notes)
    """
    d = d or load()
    notes = []
    rows = rows if rows is not None else _hist_rows()
    if not rows:
        return [], ["无开奖数据，无法判定龙势"]

    pats = _norm_patterns(d.get("patterns"))
    enabled = {k: bool(v.get("on")) for k, v in pats.items()}
    needs = {k: v.get("need") for k, v in pats.items()}
    if not any(enabled.values()):
        notes.append("四种形态都关着，本期不出手")
        return [], notes

    items = []
    dims = _active_dims(d)
    for dim in dims:
        seq = _seq(rows, dim)
        if not seq:
            continue
        kind = DIM_KIND.get(dim, KIND_SHAPE)
        amt = _amount_for(d, kind)
        if amt <= 0:
            notes.append("%s：金额为 0，跳过" % DIM_NAME.get(dim, dim))
            continue

        if _dp is not None:
            hits = _dp.scan_all(seq, enabled=enabled, needs=needs)
        else:
            # 引擎缺失时退回老逻辑
            run, cur = _cur_run(seq, "any")
            ml = int(d.get("minLen") or ANY_MIN_LEN)
            hits = [("loop", run, ml, cur)] if cur and run >= ml else []

        if not hits:
            continue
        # 同一维度只取期数最长的一条
        pat, got, need, target = max(hits, key=lambda x: x[1])
        if not target:
            continue
        pname = _dp.PATTERN_NAME.get(pat, pat) if _dp is not None else pat
        items.append({
            "content": target, "kind": kind,
            "odds": round(odds_of(dim if dim in ODDS_KEY else kind, target), 2),
            "amount": amt, "dim": dim, "len": got,
            "pattern": pat, "patternName": pname, "need": need,
        })
        notes.append("%s：%s %d 期 → 追「%s」" % (
            DIM_NAME.get(dim, dim), pname, got, target))

    # 期数降序（长的排前面）
    items.sort(key=lambda x: (-int(x.get("len") or 0), x.get("dim") or ""))
    if not items:
        on = [(_dp.PATTERN_NAME.get(k, k) if _dp else k) for k, v in enabled.items() if v]
        notes.append("当前没有成型的%s，本期不出手" % "／".join(on or ["形态"]))
    return items, notes


def build(d=None):
    """引擎出单：返回 (text, amount, meta) 或 None。"""
    d = d or load()
    if not d.get("enabled"):
        return None
    items, notes = decide(d)
    if not items:
        return None
    amt = round(sum(float(it["amount"]) for it in items), 2)
    if amt <= 0:
        return None
    pairs = [{"content": it["content"], "amount": it["amount"]} for it in items]
    if betfmt is not None:
        text = betfmt.join_pairs(pairs, fmt_amt=_fmt_amt)
    else:
        text = " ".join("%s/%s" % (p["content"], _fmt_amt(p["amount"])) for p in pairs)
    st = d.get("state") or {}
    meta = {
        "items": items,
        "amount": amt,
        "level": int(st.get("level") or 0),
        "round": int(st.get("bets") or 0) + 1,
        "dims": [it["dim"] for it in items],
        "contents": [it["content"] for it in items],
        "notes": notes,
    }
    return text, amt, meta


def mark_sent(issue, meta, d=None):
    """记录已发注单，供下期结算。"""
    own = d is None
    d = d or load()
    st = d["state"]
    # mk261 防丢单：上一注还没结算就挂起，不能直接被覆盖
    #   根因：开奖源熔断时 settle() 取不到开奖直接 return None，lastBet 悬挂；
    #   下期 mark_sent 直接覆盖 lastBet，未结算的输单永久丢失，档位不升。
    _lb0 = st.get("lastBet")
    if isinstance(_lb0, dict) and _lb0.get("issue"):
        _li0 = str(_lb0.get("issue") or "")
        _lr0 = st.get("lastResult") or {}
        if _li0 and str(_lr0.get("issue") or "") != _li0:
            _q = st.get("pendingSettle")
            if not isinstance(_q, list):
                _q = []
            if not any(str(x.get("issue") or "") == _li0
                       for x in _q if isinstance(x, dict)):
                _q.append(_lb0)
            st["pendingSettle"] = _q[-20:]
    st["lastBet"] = {
        "issue": str(issue),
        "items": meta.get("items") or [],
        "amount": float(meta.get("amount") or 0),
        "level": int(meta.get("level") or 0),
        "ts": time.time(),
    }
    st["bets"] = int(st.get("bets") or 0) + 1
    st["status"] = "running"
    st["followPeriods"] = int(st.get("followPeriods") or 0) + 1
    st["lastDragon"] = (meta.get("contents") or [None])[0]
    # 【mk147】记录正在跟的这条龙（维度 + 形态），下期判定是否断龙
    _mdims = meta.get("dims") or []
    _mcont = meta.get("contents") or []
    if _mdims and _mcont:
        st["dragonDim"] = _mdims[0]
        st["dragonShape"] = _mcont[0]
        st["dragonKey"] = "%s:%s" % (_mdims[0], _mcont[0])
        st["waitingNew"] = False
    if st.get("startedAt") is None:
        st["startedAt"] = time.time()
    if own:
        save(d)
    return st["lastBet"]


def _draw_valid(draw):
    """开奖是否有效（防占位数据）。

    【mk360】原来写的是 `s <= 0` 就判无效 —— 但骰子面是 0~9，
    「0+0+0 = 0」是**合法开奖**（占位数据一般是 sum 缺失或三数不齐，
    不会出现三数齐全且自洽的 0）。用 0 直接挡掉会把这一期的
    长龙结算永久跳过，注单一直挂在 lastBet 里不结。
    正确判据：和值域 0~27，且若三数齐全必须与 sum 自洽。
    """
    if not isinstance(draw, dict):
        return False
    try:
        s = _sum_of(draw)
        if s is None or s < 0 or s > 27:
            return False
    except Exception:
        return False
    for k in ("a", "b", "c", "num1", "num2", "num3"):
        if k in draw and draw.get(k) in (None, "", "-"):
            return False
    # 三数齐全时校验自洽（防上游半更新：sum 变了但点数还是旧的）
    try:
        _d = []
        for k in ("num1", "num2", "num3"):
            v = draw.get(k)
            if v is None or str(v) == "":
                v = draw.get({"num1": "a", "num2": "b", "num3": "c"}[k])
            if v is not None and str(v) != "":
                _d.append(int(v))
        if len(_d) == 3 and sum(_d) != s:
            return False
    except Exception:
        pass
    return True


def groups_of_sum(s):
    s = int(s)
    big = "大" if s >= BIG_AT else "小"
    odd = "单" if (s % 2) else "双"
    return big, odd, big + odd


def _settle_core(hist_map, log=None, _d=None):
    """mk261: 结算核心（原 settle 主体），支持外部传入 d。"""
    d = _d or load()
    lb = d["state"].get("lastBet")
    if not isinstance(lb, dict):
        return None
    issue = str(lb.get("issue") or "")
    draw = (hist_map or {}).get(issue)
    if not draw or not _draw_valid(draw):
        return None
    s = _sum_of(draw)
    if s is None:
        return None
    big, odd, combo = groups_of_sum(s)
    items0 = list(lb.get("items") or [])
    if betfmt is not None:
        bet_text = betfmt.join_pairs(
            [{"content": x.get("content"), "amount": x.get("amount")} for x in items0
             if x.get("content")], fmt_amt=_fmt_amt)
    else:
        bet_text = " ".join("%s/%s" % (x.get("content"), _fmt_amt(x.get("amount")))
                            for x in items0 if x.get("content"))
    d["state"]["lastBet"] = None
    st = d["state"]

    def _is_hit(content, kind):
        c = str(content or "")
        if kind == KIND_COMBO or c in ("大单", "大双", "小单", "小双"):
            return combo == c
        if c in ("单", "双"):
            return odd == c
        if c in ("大", "小"):
            return big == c
        if c in ("龙", "虎"):
            try:
                a = int(draw.get("a") if draw.get("a") is not None else draw.get("num1"))
                c3 = int(draw.get("c") if draw.get("c") is not None else draw.get("num3"))
            except Exception:
                return False
            if a == c3:
                return False
            return ("龙" if a > c3 else "虎") == c
        if c in ("边", "中"):
            # 与 custom_play.hit 权威口径一致
            return ("中" if 10 <= s <= 17 else "边") == c
        return False

    profit = 0.0
    hits = []
    stake = 0.0
    payout = 0.0
    for it in items0:
        c = str(it.get("content") or "")
        kind = str(it.get("kind") or "")
        amt = float(it.get("amount") or 0)
        od = float(it.get("odds") or 0)
        stake += amt
        if _is_hit(c, kind):
            hits.append(c)
            if od > 0:
                payout += amt * od
                profit += amt * (od - 1.0)
        else:
            profit += -amt
    profit = round(profit, 2)
    win = (profit > 0)
    st["profit"] = round(float(st.get("profit") or 0) + profit, 2)
    st["histProfit"] = round(float(st.get("histProfit") or 0) + profit, 2)
    st["totalBet"] = round(float(st.get("totalBet") or 0) + stake, 2)

    ch = d.get("chase") or {}
    model = (ch.get("model") or "reverse")
    maxlv = int(ch.get("maxLevel") or 0) or 99
    if win:
        st["hits"] = int(st.get("hits") or 0) + 1
        if model == "reverse":
            # 【mk148】反倍投：命中就乘胜追击（连胜 +1 → 下期注额 × 倍数）
            st["winStreak"] = min(int(st.get("winStreak") or 0) + 1, maxlv)
            st["level"] = 0
        else:
            # 马丁：命中归零
            st["level"] = 0
            st["winStreak"] = 0
        st["waitingNew"] = False
    else:
        st["lose"] = int(st.get("lose") or 0) + 1
        if model == "reverse":
            # 【mk148】反倍投：未命中回到基础注（认亏重置，不做马丁硬扛）
            st["winStreak"] = 0
        else:
            if ch.get("enabled"):
                st["level"] = min(int(st.get("level") or 0) + 1, maxlv)
            st["winStreak"] = 0
        # 龙断：清空跟踪（「任何龙都追」下 decide 会自动停止下注）
        st["dragonKey"] = None
        st["dragonDim"] = None
        st["dragonShape"] = None
        st["followPeriods"] = 0
    if not ch.get("enabled"):
        st["level"] = 0
        st["winStreak"] = 0
    st["lastResult"] = {
        "issue": issue, "sum": s, "combo": combo,
        "hit": hits, "win": win, "profit": profit,
        "stake": round(stake, 2), "payout": round(payout, 2),
        "betText": bet_text, "level": int(lb.get("level") or 0),
    }
    st["status"] = "running" if d.get("enabled") else "idle"
    save(d)
    if log:
        try:
            log("[长龙] 第%s期 和值%s → %s｜下注：%s｜盈亏 %s（档位%s）" % (
                issue, s, "命中 " + "/".join(hits) if hits else "未中",
                bet_text, profit, lb.get("level")), "info" if win else "warn")
        except Exception:
            pass
    return {
        "issue": issue, "number": s, "combo": combo,
        "hit": hits, "win": win, "profit": profit,
        "stake": round(stake, 2), "payout": round(payout, 2),
        "betText": bet_text,
    }


def settle(hist_map, log=None):
    """mk261: 先补结算 pendingSettle 挂起队列，再结算 lastBet。

    为什么需要这个：
      开奖源熔断时 _settle_core 取不到开奖直接 return None，lastBet 悬挂；
      下期 mark_sent 会覆盖 lastBet，那笔未结算的输单就永久丢失，档位不升，
      表现为「第二局输了第三局金额没翻倍」。
      现在 mark_sent 覆盖前会把悬挂单塞进 pendingSettle，这里每轮先补结算。
    """
    d = load()
    st = d["state"]
    _q = st.get("pendingSettle")
    _ret = None
    if isinstance(_q, list) and _q:
        _rest = []
        for _it in _q:
            if not isinstance(_it, dict) or not _it.get("issue"):
                continue
            _ii = str(_it.get("issue") or "")
            _dr = hist_map.get(_ii)
            if not _dr or not _draw_valid(_dr):
                _rest.append(_it)
                continue
            _d2 = load()
            _lr2 = _d2["state"].get("lastResult") or {}
            if str(_lr2.get("issue") or "") == _ii:
                continue
            # mk261 修复：补结算会临时占用 lastBet，结算完必须还原当前注单
            _keep_lb = _d2["state"].get("lastBet")
            _d2["state"]["lastBet"] = _it
            _r = _settle_core(hist_map, log, _d2)
            try:
                _d3 = load()
                if _keep_lb and str((_keep_lb or {}).get("issue") or "") != _ii:
                    _d3["state"]["lastBet"] = _keep_lb
                    save(_d3)
            except Exception:
                pass
            if _r:
                _ret = _r
                if log:
                    try:
                        log("%s 补结算挂起单 第%s期 → %s，盈亏 %+.2f（档位%d）" % (
                            LABEL, _ii, "中" if _r.get("win") else "输",
                            float(_r.get("profit") or 0),
                            int(_r.get("level") or 0)),
                            "success" if _r.get("win") else "warn")
                    except Exception:
                        pass
        d = load()
        d["state"]["pendingSettle"] = _rest[-20:]
        save(d)
    _r2 = _settle_core(hist_map, log)
    return _r2 or _ret


def reset_round(d=None):
    """清空倍投档位与连挂计数（不动累计盈亏）。"""
    own = d is None
    d = d or load()
    st = d["state"]
    st["level"] = 0
    st["lose"] = 0
    st["followPeriods"] = 0
    st["lastBet"] = None
    st["status"] = "idle"
    if own:
        save(d)
    return st


# ---------------------------------------------------------------------------
# 视图
# ---------------------------------------------------------------------------
def view(d=None, with_preview=True):
    d = _clamp(d or load())
    st = d.get("state") or {}
    dim = d.get("dim") or "bs"
    shape = d.get("shape") or "long"
    items = []
    notes = []
    scan_out = []
    if with_preview:
        try:
            scan_out = scan(min_len=int(d.get("minLen") or ANY_MIN_LEN))
        except Exception:
            scan_out = []
        if d.get("enabled"):
            try:
                items, notes = decide(d)
            except Exception as e:
                notes = ["判定异常: %r" % (e,)]
        else:
            # 未开启也给预览：按当前配置算一遍会押什么
            try:
                _tmp = dict(d)
                _tmp["enabled"] = True
                items, notes = decide(_tmp)
            except Exception as e:
                notes = ["预览异常: %r" % (e,)]
    amt_total = round(sum(float(it["amount"]) for it in items), 2) if items else 0.0
    pairs = [{"content": it["content"], "amount": it["amount"]} for it in items]
    if betfmt is not None and pairs:
        bet_text = betfmt.join_pairs(pairs, fmt_amt=_fmt_amt)
    else:
        bet_text = " ".join("%s/%s" % (p["content"], _fmt_amt(p["amount"])) for p in pairs)
    lvl = int(st.get("level") or 0)
    return {
        "enabled": bool(d.get("enabled")),
        "dim": dim, "dimName": DIM_NAME.get(dim, dim),
        "dims": _active_dims(d), "multiDims": bool(d.get("multiDims")),
        "shape": shape,
        "shapeName": dict(SHAPES).get(shape, shape),
        "minLen": int(d.get("minLen") or ANY_MIN_LEN),
        # 【mk417】四种形态配置下发给前端
        "patterns": _norm_patterns(d.get("patterns")),
        "patternList": ([{"key": k, "name": n, "desc": ds} for k, n, ds in _dp.PATTERNS]
                        if _dp is not None else []),
        "betAmount": float(d.get("betAmount") or 0),
        "betCombo": float(d.get("betCombo") or 0),
        "amountNow": _amount_for(d, KIND_SHAPE, lvl),
        "amountComboNow": _amount_for(d, KIND_COMBO, lvl),
        "stopMode": d.get("stopMode") or "none",
        "maxPeriods": int(d.get("maxPeriods") or 5),
        "chase": dict(d.get("chase") or {}),
        "willBet": [it["content"] for it in items],
        "items": items,
        "betText": bet_text,
        "amountTotal": amt_total,
        "betCount": len(items),
        "notes": notes,
        "dragons": scan_out,
        "dimsAll": DIM_CANDS,
        "shapeOptions": [{"v": k, "label": lb} for k, lb in SHAPES],
        "dimOptions": [{"v": k, "label": DIM_NAME[k]} for k in DIM_KEYS],
        "stopOptions": [{"v": k, "label": lb} for k, lb in STOP_MODES],
        "state": {
            "status": st.get("status") or "idle",
            "level": lvl,
            "bets": int(st.get("bets") or 0),
            "lose": int(st.get("lose") or 0),
            "hits": int(st.get("hits") or 0),
            "totalBet": round(float(st.get("totalBet") or 0), 2),
            "profit": round(float(st.get("profit") or 0), 2),
            "histProfit": round(float(st.get("histProfit") or 0), 2),
            "followPeriods": int(st.get("followPeriods") or 0),
            "lastDragon": st.get("lastDragon"),
            "lastResult": st.get("lastResult"),
            "startedAt": st.get("startedAt"),
        },
        "hints": [
            "长龙捕手 = 找出「同一形态连续开出」的龙，龙长达到阈值就顺势押这条龙",
            "与「跟投模式」并列但完全独立：跟投是复制别人的注，本卡是按龙势自己出注",
            "龙形说明：长龙=同形态连开；跳龙=连续交替；任意龙=连开即算",
            "组合维度赔率最高（一般 3.8 倍），单双/大小赔率约 2 倍",
            "龙断即停：开出的形态与本卡押的方向相反时，这条龙就算结束",
        ],
    }


# ---------------------------------------------------------------------------
# POST 处理
# ---------------------------------------------------------------------------
def apply_body(body, log=None):
    """POST /api/dragon 的处理。返回 (ok, msg, data)。"""
    body = body or {}
    d = load()
    changed = []

    for k in ("enabled", "multiDims"):
        if k in body:
            d[k] = bool(body.get(k))
            if k == "enabled":
                changed.append("开关→%s" % ("开" if d[k] else "关"))
                if d[k]:
                    d["state"]["startedAt"] = time.time()
                    d["state"]["status"] = "running"
                else:
                    d["state"]["status"] = "idle"

    if "dim" in body:
        v = str(body.get("dim") or "")
        if v not in DIM_KEYS:
            return False, "未知维度 %s" % v, None
        d["dim"] = v
        changed.append("维度→%s" % DIM_NAME[v])

    if "dims" in body:
        raw = body.get("dims")
        if isinstance(raw, str):
            raw = [x.strip() for x in raw.replace("，", ",").split(",") if x.strip()]
        if not isinstance(raw, (list, tuple)):
            return False, "dims 需要是数组", None
        bad = [x for x in raw if x not in DIM_KEYS]
        if bad:
            return False, "未知维度 %s" % "/".join(map(str, bad)), None
        d["dims"] = list(raw)
        changed.append("启用维度→%s" % ("/".join(DIM_NAME[x] for x in raw) or "空"))

    if "shape" in body:
        v = str(body.get("shape") or "")
        if v not in SHAPE_KEYS:
            return False, "未知龙形 %s" % v, None
        d["shape"] = v
        changed.append("龙形→%s" % dict(SHAPES)[v])

    # 【mk149】minLen = 最低追几龙（连开几期才出手）
    num_fields = (("minLen", 2, 30, "最低追几龙", int),
                  ("maxPeriods", 1, 99, "追满期数", int))
    for fn, lo, hi, label, cast in num_fields:
        if fn in body:
            try:
                v = cast(float(body.get(fn)))
            except Exception:
                return False, "%s无效" % label, None
            v = max(lo, min(hi, v))
            d[fn] = v
            changed.append("%s→%s" % (label, v))

    for fn, label in (("betAmount", "形态注金额"), ("betCombo", "组合注金额")):
        if fn in body:
            try:
                v = round(float(body.get(fn)), 2)
            except Exception:
                return False, "%s无效" % label, None
            if v < 0:
                return False, "%s不能为负" % label, None
            d[fn] = v
            changed.append("%s→%s" % (label, _fmt_amt(v)))

    if "applySuggest" in body and body.get("applySuggest"):
        d["betCombo"] = round(float(d.get("betAmount") or 0) * 0.5, 2)
        changed.append("组合注按建议→%s（形态注的 50%%）" % _fmt_amt(d["betCombo"]))
    # 【mk417】四种形态：分表单改 或 整体传 patterns
    if isinstance(body.get("patterns"), dict):
        d["patterns"] = _norm_patterns(body["patterns"])
        ons = [(_dp.PATTERN_NAME.get(k, k) if _dp else k)
               for k, v in d["patterns"].items() if v.get("on")]
        changed.append("启用形态→%s" % ("／".join(ons) or "全关"))
    elif isinstance(body.get("pattern"), dict):
        pk = str(body["pattern"].get("key") or "")
        if pk and pk in d.get("patterns", {}):
            item = d["patterns"][pk]
            if "on" in body["pattern"]:
                item["on"] = bool(body["pattern"]["on"])
            if "need" in body["pattern"]:
                item["need"] = (_dp.clamp_need(body["pattern"]["need"], pk)
                                if _dp else item["need"])
            d["patterns"] = _norm_patterns(d["patterns"])
            changed.append("形态 %s→%s/%s期" % (
                (_dp.PATTERN_NAME.get(pk, pk) if _dp else pk),
                "开" if item["on"] else "关", item["need"]))

    if "stopMode" in body:
        v = str(body.get("stopMode") or "")
        if v not in [s[0] for s in STOP_MODES]:
            return False, "未知停龙策略 %s" % v, None
        d["stopMode"] = v
        changed.append("停龙→%s" % dict(STOP_MODES)[v])

    chp = body.get("chase")
    if isinstance(chp, dict):
        ch = d["chase"]
        if "enabled" in chp:
            ch["enabled"] = bool(chp["enabled"])
            changed.append("倍投→%s" % ("开" if ch["enabled"] else "关"))
            d["state"]["level"] = 0
            d["state"]["lose"] = 0
        if "factor" in chp:
            try:
                f = float(chp["factor"])
            except Exception:
                return False, "倍数无效", None
            if f < 1:
                return False, "倍数不能小于 1", None
            ch["factor"] = round(min(f, 100.0), 3)
            changed.append("倍数→%s" % ch["factor"])
        if "maxLevel" in chp:
            try:
                v = int(float(chp["maxLevel"] or 0))
            except Exception:
                return False, "最大档位无效", None
            ch["maxLevel"] = max(0, min(50, v))
            changed.append("最大档位→%s" % ch["maxLevel"])
        if "maxStake" in chp:
            try:
                v = round(float(chp["maxStake"] or 0), 2)
            except Exception:
                return False, "单注上限无效", None
            ch["maxStake"] = max(0.0, v)
            changed.append("单注上限→%s" % _fmt_amt(ch["maxStake"]))
        if "resetOnHit" in chp:
            ch["resetOnHit"] = bool(chp["resetOnHit"])
            changed.append("命中归零→%s" % ("开" if ch["resetOnHit"] else "关"))

    if body.get("reset") or body.get("resetLevel"):
        st = reset_round(d)
        changed.append("已重置档位/连挂")

    save(d)
    if log and changed:
        try:
            log("[长龙] 配置更新：%s" % "；".join(changed), "info")
        except Exception:
            pass
    return True, ("已保存：" + "；".join(changed)) if changed else "无变更", view(d)


# ---------------------------------------------------------------------------
# 引擎调度接口（被 engine_dispatch 调用）
# ---------------------------------------------------------------------------
def settle_and_save(hist_map, log=None):
    return settle(hist_map, log) if hist_map else None