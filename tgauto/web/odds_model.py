# -*- coding: utf-8 -*-
"""odds_model.py —— 盘口赔率表（7 套预设 + 当前生效配置，可逐项自定义）

存储：odds_config.json
    { "preset": "wangpan", "odds": { kind: { content: 赔率 } } }

赔率键与 custom_play.KINDS 对齐：
    base 大小单双 / combo 组合盘 / lh 龙虎合 / edge 边中 / special 特殊盘
    ballsize 单球大小 / ballooe 单球单双 / ballnum 单球数字 / sumnum 和值数字
    ballcombo 单球组合（abc 小单大双等，词表暂未开放，仅存值）
0 表示该盘口未定义此项赔率。
"""
import copy
import json
import os

_HERE = os.path.dirname(os.path.abspath(__file__))

try:
    import user_ctx as _uc
except Exception:
    _uc = None


def _file():
    """当前用户的赔率配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("odds_config.json")
        except Exception:
            pass
    return os.path.join(_HERE, "odds_config.json")

DIGITS = [str(i) for i in range(10)]
SUMS = [str(i) for i in range(28)]


def _flat(vals, keys):
    return {k: v for k, v in zip(keys, vals)}


def _ball_combo(sd, xiao, da):
    """单球组合盘：小单/大双 = xiao，大单/小双 = da"""
    out = {}
    for b in "ABC":
        out[b + "小单"] = xiao
        out[b + "大双"] = xiao
        out[b + "大单"] = da
        out[b + "小双"] = da
    return out


def _ball_flat(v):
    out = {}
    for b in "ABC":
        for w in ("大", "小", "单", "双"):
            out[b + w] = v
    return out


def _ballnum(v):
    out = {}
    for b in "ABC":
        for d in DIGITS:
            out[b + d] = v
    return out


def _sum_from_pairs(pairs):
    """pairs: [(和值对, 赔率)] 如 ("0/27", 1000) -> 展开 0..27"""
    out = {}
    for key, v in pairs:
        for part in key.split("/"):
            out[str(int(part))] = v
    return out


def _mk(key, label, base, combo_a, combo_b, dz, sz, bz, jz,
        lh, he, bian, zhong, bb, abc_flat, abc_combo_a, abc_combo_b, abc_num,
        sumpairs, rule=""):
    """组装一套盘口"""
    return {
        "key": key, "label": label, "rule": rule,
        "odds": {
            "base":    _flat([base] * 4, ["大", "小", "单", "双"]),
            "combo":   {"小单": combo_a, "大双": combo_a, "大单": combo_b, "小双": combo_b},
            "lh":      {"龙": lh, "虎": lh, "合": he},
            "edge":    {"边": bian, "中": zhong, "大边": bb, "小边": bb},
            "special": {"对子": dz, "顺子": sz, "豹子": bz, "极值": jz,
                        "半顺": 0, "杂六": 0},
            "ballsize": _ball_flat(abc_flat),
            "balloe":   _ball_flat(abc_flat),
            "ballnum":  _ballnum(abc_num),
            "ballcombo": _ball_combo(None, abc_combo_a, abc_combo_b),
            "sumnum":   _sum_from_pairs(sumpairs),
        },
    }


# --------------------------------------------------------------------------
# 7 套盘口预设（数据来自用户提供的「jnd倍率.txt」）
# --------------------------------------------------------------------------
_S1 = [("0/27", 888), ("1/26", 280), ("2/25", 128), ("3/24", 58), ("4/23", 48),
       ("5/22", 32), ("6/21", 25), ("7/20", 20), ("8/19", 17), ("9/18", 15),
       ("10/17", 14), ("11/16", 13), ("12/15", 12), ("13/14", 12)]
_S2 = [("0/27", 1000), ("1/26", 320), ("2/25", 160), ("3/24", 95), ("4/23", 62),
       ("5/22", 42), ("6/21", 35), ("7/20", 27), ("8/19", 22), ("9/18", 18),
       ("10/17", 15.7), ("11/16", 14.4), ("12/15", 13.3), ("13/14", 13.1)]
_S3 = [("0/27", 900), ("1/26", 280), ("2/25", 138), ("3/24", 58), ("4/23", 48),
       ("5/22", 32), ("6/21", 25), ("7/20", 20), ("8/19", 17), ("9/18", 15),
       ("10/17", 14), ("11/16", 13), ("12/15", 12), ("13/14", 12)]
_S4 = [("0/27", 1000), ("1/26", 320), ("2/25", 160), ("3/24", 95), ("4/23", 62),
       ("5/22", 42), ("6/21", 35), ("7/20", 27), ("8/19", 22), ("9/18", 18),
       ("10/17", 15.7), ("11/16", 14.4), ("12/15", 13.1), ("13/14", 13.1)]
_S5 = [("0/27", 928), ("1/26", 288), ("2/25", 138), ("3/24", 58), ("4/23", 48),
       ("5/22", 32), ("6/21", 25), ("7/20", 20), ("8/19", 17), ("9/18", 15),
       ("10/17", 14), ("11/16", 13), ("12/15", 12), ("13/14", 12)]
_S6 = [("0/27", 1000), ("1/26", 308), ("2/25", 156), ("3/24", 92), ("4/23", 61),
       ("5/22", 43), ("6/21", 31), ("7/20", 22), ("8/19", 18), ("9/18", 15),
       ("10/17", 14.5), ("11/16", 14), ("12/15", 13.2), ("13/14", 13.1)]
_S7 = [("0/27", 888), ("1/26", 280), ("2/25", 138), ("3/24", 58), ("4/23", 48),
       ("5/22", 32), ("6/21", 25), ("7/20", 20), ("8/19", 17), ("9/18", 15),
       ("10/17", 14), ("11/16", 13), ("12/15", 12), ("13/14", 12)]

PRESETS = [
    _mk("wp197", "正常 1.97", 1.97, 3.6, 4.2, 3.5, 15, 88, 17, 2, 9, 2.1, 1.7, 4.4,
        1.98, 4.8, 3.1, 9.8, _S1,
        "无 13/14 限制，出 13/14 正常赔付"),
    _mk("wangpan", "网盘（默认）", 1.998, 3.71, 4.32, 3.5, 17, 98, 17, 2, 9.97, 2.25, 1.75, 4.4,
        1.98, 4.95, 3.32, 9.98, _S2,
        "无 13/14 限制，出 13/14 正常赔付"),
    _mk("n20", "正常 2.0", 2, 4.6, 4.2, 3.4, 18, 88, 15, 2, 9, 2.1, 1.7, 4.4,
        1.98, 4.8, 3.1, 9.8, _S3,
        "遇 13/14：大小单双中奖 250 以下返 1.6 倍，250 及以上返本金；组合中奖返本金"),
    _mk("m20", "满赔 2.0", 2.17, 4.72, 4.32, 3.5, 18, 98, 17.5, 2.2, 9.99, 2.27, 1.78, 4.4,
        1.99, 4.95, 3.32, 9.99, _S4,
        "遇 13/14：大小单双、组合中奖返本金"),
    _mk("n28", "正常 2.8", 2.8, 6, 6, 3.1, 15, 70, 15, 2, 9, 2.1, 1.7, 4.4,
        1.98, 4.8, 3.1, 9.8, _S5,
        "遇 13/14、对子、顺子、豹子中奖回本金（890/190 等三个数字均为顺子）"),
    _mk("m28", "满赔 2.8", 2.84, 6.77, 6.31, 3.66, 16.6, 98, 15, 2.15, 9.92, 2.1, 1.7, 4.4,
        1.98, 4.8, 3.1, 9.9, _S6,
        "遇 13/14、对子、顺子、豹子中奖回本金（890/190 等三个数字均为顺子）"),
    _mk("n32", "正常 3.2", 3.2, 7, 6.5, 3.1, 15, 70, 15, 2, 9, 2.1, 1.7, 4.4,
        1.98, 4.8, 3.1, 9.8, _S7,
        "押大小单双或四组合，遇 13/14 或 abc 出现 0/9 时中奖回本金"),
]

PRESET_MAP = {p["key"]: p for p in PRESETS}
DEFAULT_PRESET = "wangpan"

# 前端分组展示顺序与中文名
GROUPS = [
    ("base",     "大小单双"),
    ("combo",    "组合盘"),
    ("special",  "特殊盘"),
    ("lh",       "龙虎合"),
    ("edge",     "边中盘"),
    ("ballsize", "单球大小"),
    ("balloe",   "单球单双"),
    ("ballnum",  "单球数字"),
    ("ballcombo", "单球组合"),
    ("sumnum",   "和值数字"),
]


def _blank_table():
    return copy.deepcopy(PRESET_MAP[DEFAULT_PRESET]["odds"])


def load():
    d = {"preset": DEFAULT_PRESET, "odds": _blank_table()}
    try:
        with open(_file(), encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict):
            if raw.get("preset") in PRESET_MAP:
                d["preset"] = raw["preset"]
            od = raw.get("odds")
            if isinstance(od, dict):
                # 以预设结构为骨架合并，缺项补 0，避免旧数据缺字段
                base = _blank_table()
                for g, item in od.items():
                    if g not in base or not isinstance(item, dict):
                        continue
                    for k, v in item.items():
                        try:
                            fv = float(v)
                        except Exception:
                            continue
                        if fv >= 0:
                            base[g][k] = fv
                d["odds"] = base
    except Exception:
        pass
    return d


def save(d):
    fp = _file()
    tmp = fp + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        os.replace(tmp, fp)
        return True
    except Exception as e:
        print("[odds] save failed:", repr(e), flush=True)
        return False


def apply_preset(key):
    """套用整套盘口预设并落盘，返回新配置"""
    p = PRESET_MAP.get(key)
    if not p:
        return None
    d = {"preset": key, "odds": copy.deepcopy(p["odds"])}
    save(d)
    return d


def get(kind, content):
    """取某投注项赔率；未定义返回 0"""
    d = load()
    g = d["odds"].get(kind) or {}
    try:
        v = float(g.get(str(content), 0) or 0)
    except Exception:
        return 0.0
    return v if v > 0 else 0.0


def presets_view():
    out = []
    for p in PRESETS:
        o = p["odds"]
        out.append({
            "key": p["key"], "label": p["label"], "rule": p["rule"],
            "base": o["base"].get("大", 0),
            "ballnum": o["ballnum"].get("A0", 0),
        })
    return out


def view():
    d = load()
    return {
        "preset": d["preset"],
        "presetLabel": (PRESET_MAP.get(d["preset"]) or {}).get("label", d["preset"]),
        "rule": (PRESET_MAP.get(d["preset"]) or {}).get("rule", ""),
        "odds": d["odds"],
        "groups": [{"key": k, "label": lb} for k, lb in GROUPS],
        "presets": presets_view(),
        "customized": d["odds"] != (PRESET_MAP.get(d["preset"]) or {}).get("odds"),
    }


def merge(body_odds):
    """把前端提交的（可能部分）赔率表合并进当前表，返回新表"""
    d = load()
    cur = d["odds"]
    if not isinstance(body_odds, dict):
        return cur
    for g, item in body_odds.items():
        if g not in cur or not isinstance(item, dict):
            continue
        for k, v in item.items():
            try:
                fv = float(v)
            except Exception:
                continue
            if fv < 0:
                continue
            cur[g][k] = round(fv, 4)
    return cur


if __name__ == "__main__":
    v = view()
    print("当前盘口:", v["presetLabel"], "| 已自定义:", v["customized"])
    print("盘口列表:", [p["key"] for p in v["presets"]])
    print("base 大 =", get("base", "大"), "| ballnum A0 =", get("ballnum", "A0"),
          "| sumnum 13 =", get("sumnum", "13"))