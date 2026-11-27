# -*- coding: utf-8 -*-
"""自动报数（mk162）—— 把「算法大厅杀组」每期结果自动播报到指定 TG 群。

消息格式（按用户给定格式）：
    <自定义前缀，可选，独立一行>
    99.杀大单          预览/未开奖
    99.杀大单🀄        杀中（该期没有开出被杀的组）
    99.杀大单🍉        杀挂（该期正好开出被杀的组）

⚠️ 注意：期号后是「.」不是「期」；🀄 后面不跟和值（和值仅存进历史记录备查，不播报）。

对接：算法大厅 6 个杀组维度（杀大小 / 杀单双 / 杀组合 / 杀两组 / 杀龙虎 / 杀边中）
判定口径：与算法大厅 100% 一致（直接复用 random_kill._row_groups）
时序：本期开奖前算出「下一期杀组」存入 pending → 下一期开奖后播报结果
      这样「99.」这行播报的是 99 期的真杀组，不是事后倒推。

配置：每条规则独立 = 目标群 + 杀组维度 + 算法 + 自定义前缀，可多条并存
"""
import os
import json
import time
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import user_ctx as _uc
except Exception:                     # 兜底：无 user_ctx 时退回全局文件
    _uc = None

MAX_RULES = 6
# 【mk380】统一格式引擎（期号/中奖/挂/杀组 全部可自定义）
try:
    from report_fmt import (
        DEFAULT_FORMAT, FORMAT_PRESETS, PRESET_MAP as FMT_PRESET_MAP,
        DEFAULT_PRESET as FMT_PRESET_DEFAULT,
        TOKENS as FMT_TOKENS, merge_format,
        fmt_issue as fmt_issue_cfg, split_kills, pick_pred_pair,
        keep_shapes, kill_display,
        render_line as fmt_render_line,
        render_killpred as fmt_render_killpred,
        render_dual as fmt_render_dual,
        check_tokens as fmt_check_tokens,
    )
except Exception:
    DEFAULT_FORMAT = {"issue": {"mode": "tail2", "pre": "", "suf": ".", "pad": True},
                      "hit": "$issue$kill$mark$sum", "miss": "$issue$kill$mark$sum",
                      "pending": "$issue$kill", "markHit": "🀄", "markMiss": "🍉",
                      "markExact": "🈵", "killWord": "杀"}
    FORMAT_PRESETS = []
    FMT_PRESET_MAP = {}
    FMT_PRESET_DEFAULT = "dot_sum"
    FMT_TOKENS = ("$issue", "$kill", "$mark", "$sum")
    def merge_format(c): return dict(DEFAULT_FORMAT)
    def split_kills(k): return [x for x in str(k or "").split() if x]
    def pick_pred_pair(k, seed=None, allowed=None): return []
    def keep_shapes(k): return []
    def kill_display(k, cfg=None): return "".join(k or [])
    def fmt_check_tokens(t): return []

# 占位符说明（前端直接显示成帮助文本）
FORMAT_TOKEN_HELP = [
    {"t": "$issue", "d": "期号（按期号格式加工后）"},
    {"t": "$raw", "d": "原始完整期号"},
    {"t": "$seq", "d": "本轮第几期（01 02 03）"},
    {"t": "$kill", "d": "本次杀的组（自带「杀」字）"},
    {"t": "$kills", "d": "杀的所有组（空格分隔）"},
    {"t": "$kill_n", "d": "杀了几组"},
    {"t": "$keep", "d": "没杀的组"},
    {"t": "$s1 $s2", "d": "预测的两个形态"},
    {"t": "$p1 $p2", "d": "两个形态的预测和值"},
    {"t": "$pred", "d": "预测段落（形态+和值）"},
    {"t": "$mark", "d": "结果标记（中/挂/特码）"},
    {"t": "$sum", "d": "该期开奖和值"},
    {"t": "$draw", "d": "开奖形态"},
]

# 杀组维度目录（key 与 random_kill.GROUP_DEFS 的 position 一致）
DIMS = [
    ("group_bs",     "杀大小"),
    ("group_oe",     "杀单双"),
    ("group_combo",  "杀组合"),
    ("group_combo2", "杀两组"),
    ("group_lh",     "杀龙虎"),
    ("group_edge",   "杀边中"),
]
DIM_LABEL = dict(DIMS)

# ---------------------------------------------------------------------------
# 【mk382】自动报数的杀组维度**永久锁定为「杀组合」**
#
# 用户要求原话：「这个杀组维度让他永久只能选择杀组合，其他任何组合都不能让他选」
#
# 做法：只把「杀组合」下发给前端，并在保存时强制把所有规则的 dim 改回
#      group_combo。老配置里如果残留了别的维度，加载时也一并纠正。
# 保留 DIMS 全量列表是为了：后台/日志仍能翻译历史维度的中文名，
# 且以后要放开只需把 LOCKED_DIMS 换回 DIMS 即可。
# ---------------------------------------------------------------------------
LOCK_DIM = "group_combo"
LOCKED_DIMS = [(k, v) for k, v in DIMS if k == LOCK_DIM]

# 期号显示：full 完整期号 / tail3 后三位 / tail2 后两位
ISSUE_STYLES = [("full", "完整期号"), ("tail3", "尾 3 位"), ("tail2", "尾 2 位")]

# ---------------------------------------------------------------------------
# 【mk167】消息格式模板（页面可选，不用改代码）
#
# 在线格式（未开奖预览）与开奖后的结算格式分开定义，避免再出现「口径来回改」：
#   $issue  期号（按 issueStyle 截取）
#   $kill   本次杀的组（如「大单」）
#   $sum    该期开奖和值
#   $mark   🀄（杀中）/ 🍉（杀挂）
#
# 可选值：
#   dot_sum   99.杀大单🀄15   ← 点号 + 带和值（默认，用户最新要求）
#   dot       99.杀大单🀄
#   dot_nokill 99.大单🀄15    ← 不带「杀」字
#   qi_sum    62期杀大单🀄11
#   qi        62期杀大单🀄
# ---------------------------------------------------------------------------
FMT_ONLINE = "$issue.杀$kill"                       # 未开奖
FMT_RESULT = {
    "dot_sum":   "$issue.杀$kill$mark$sum",          # 99.杀大单🀄15
    "dot":       "$issue.杀$kill$mark$sum",              # 99.杀大单🀄
    "dot_nokill": "$issue.$kill$mark$sum",           # 99.大单🀄15
    "qi_sum":    "$issue期杀$kill$mark$sum",         # 62期杀大单🀄11
    "qi":        "$issue期杀$kill$mark$sum",             # 62期杀大单🀄
}
FMT_OPTIONS = [
    ("dot_sum", "点号分隔：{期号}.杀大单🀄18"),
    ("dot_nokill", "省略杀字：{期号}.大单🀄18"),
    ("qi_sum", "期字分隔：{期号}期杀大单🀄18"),
]
FMT_DEFAULT = "dot_sum"

# ---------------------------------------------------------------------------
# 【mk169】双组格式（仅在管理员特批用户可见）
#
# 用户给定样例：
#     15.大单小单15.13 🕰️13     ← 预测两组「大单→15」「小单→13」，开奖 13 命中
#     16.大双小双16.12 🍉8      ← 预测「大双→16」「小双→12」，开奖 8 两不中
#     17.大单小双15.12🈵12      ← 开奖和值 == 预测特码(12) → 🈵
#     15.杀大单🕰️13 / 16.杀小双🍉12   ← 杀组双值版（单形态 + 和值预测）
#
# 符号约定（按用户样例反推）：🕰️=命中；🍉=挂；🈵=开奖和值正好等于预测值
# ---------------------------------------------------------------------------
DIM_DUAL = "group_dual"          # 双组：一次报两个形态 + 两个和值预测
DIMS_ALL = DIMS + [(DIM_DUAL, "双组（带预测和值）")]

# 双组可选形态（与 combo/base 口径一致）
DUAL_SHAPES = ["大单", "大双", "小单", "小双"]
DUAL_KILL_SHAPES = ["杀大单", "杀大双", "杀小单", "杀小双"]

# 双组格式模板
FMT_DUAL = {
    # 在线（未开奖）：15.大单小单15.13   /  杀组 15.杀大单15
    "online":      "$seq.$shape1$shape2$p1.$p2",
    "online_kill": "$seq.$shape1$p1",
    # 结算：15.大单小单15.13 🕰️13 / 🍉8 / 🈵12
    "hit":   "$seq.$shape1$shape2$p1.$p2 🕰️$sum",
    "miss":  "$seq.$shape1$shape2$p1.$p2 🍉$sum",
    "exact": "$seq.$shape1$shape2$p1.$p2🈵$sum",
    "kill_hit":  "$seq.$shape1🕰️$sum",
    "kill_miss": "$seq.$shape1🍉$sum",
}
DUAL_MARKS = {"hit": "🕰️", "miss": "🍉", "exact": "🈵"}


def _online_tpl(fmt=None):
    """【mk169 修复】未开奖预览行必须与结算行**同风格**。

    用户报的 bug：
        01.杀大双              ← 未结算行走了 FMT_ONLINE（固定点号）
        02期杀大双🀄13         ← 已结算行走 FMT_RESULT=f"qi_sum"（带「期」）
    同一段消息两种样式混排，看起来就像「前两期格式错乱」。
    根因是 FMT_ONLINE 是**唯一固定**的，没跟着 fmtStyle 变。
    这里按当前 fmtStyle 派生对应的在线模板，两边风格强制一致。
    """
    key = fmt if fmt in FMT_RESULT else FMT_DEFAULT
    if str(key).startswith("qi"):
        return "$issue期杀$kill"
    if key == "dot_nokill":
        return "$issue.$kill"
    return "$issue.杀$kill"


def _fmt_render(tpl, issue, kill, mark="", s=None):
    """按模板拼一行。$sum 在 s 为 None 时渲染成空串。"""
    out = str(tpl or "")
    out = out.replace("$issue", str(issue if issue is not None else ""))
    out = out.replace("$kill", str(kill or ""))
    out = out.replace("$mark", str(mark or ""))
    out = out.replace("$sum", "" if s is None else str(int(s)))
    return out


# ---------------------------------------------------------------------------
# 存储
# ---------------------------------------------------------------------------
def _store():
    """当前用户的报数配置文件路径（多用户隔离）。"""
    if _uc is not None:
        try:
            return _uc.path_of("report_config.json")
        except Exception:
            pass
    return os.path.join(HERE, "report_config.json")


def _blank_rule(idx=1):
    return {
        "id": int(idx),
        "enabled": True,
        "dim": "group_combo",     # 报哪个杀组维度（group_dual=双组）
        "dualMode": "",           # 【mk169】双组模式：''|'normal'|'kill'
        "dualShape1": "",         # 【mk169】页面指定的形态一（留空=随机）
        "dualShape2": "",         # 【mk169】页面指定的形态二
        "dualMark": "clock",      # 【mk169】命中标记：clock=🕰️ / cjk=🀄
        "dualVal": "sum",         # 【mk169】挂/命中后的数值：sum=开奖和值 / pred=预测特值
        "algo": "rate100",        # 对接算法大厅的哪个算法（含自动档）
        "prefix": "",             # 自定义前缀文本（可多行，留空则只发期号行）
        "target": "",             # 目标群：链接 / @username / 数字 id
        "name": "",               # 解析出来的群名
        "avatar": "",
        "tg_id": None,
        # 【mk163】自动重启
        "maxRounds": 0,           # 最大报数期数：0=不限
        # 【mk408】「输几局就重开」：用户自己填 0~20，0=关闭。
        #   原先是布尔开关 restartOnTwoLose（固定 2 局），现在改成可填数字。
        #   旧配置里的 restartOnTwoLose=True 在读取时自动迁移成 loseRestart=2，
        #   保证老用户行为不变。
        "loseRestart": 0,
        "restartOnTwoLose": False,  # 兼容字段（旧配置/TG 端），新逻辑优先看 loseRestart
        "round": 0,               # 本轮已报期数（重启后归零）
        "loseStreak": 0,          # 当前连挂数
        # 【mk489】连胜计数 + 邮件提醒阈值（0=不提醒）
        "winStreak": 0,           # 当前连胜期数（命中 +1，未中归零）
        "winAlertAt": 0,          # 连胜到几期发邮件
        "winAlertSent": 0,        # 本次连胜已提醒到第几期（防重复）
        "restarts": 0,            # 累计重启次数
        "roundStartAt": None,     # 本轮开始时间
        # 【mk169】重启延迟（0=立即重开）与下次开放时间
        "sendDelayMs": 0,
        "restartDelayMin": 0,     # 触发重开后，隔多少分钟才重开
        "nextOpenAt": None,       # 下次允许开报的时间戳（等待期用）
        # 【mk169】双组（dim=group_dual 时生效）
        "dual": None,             # {"shape1","shape2","p1","p2"} 本期预测
        # 【mk168】本轮累积战绩列表（用户最终确认的核心结构）
        #   每期一行，形如：
        #     01.杀大单          ← done=False，本期未开奖
        #     01.杀大单🀄15      ← done=True, hit=True, sum=15
        #     02.杀大双🍉11      ← done=True, hit=False, sum=11
        #   行首 seq 是「本轮第几期」，与开奖期号 issue 分开存。
        #   每开一期：旧行补结果 → 追加新行 → 把整段重发。
        #   自动重启时整体清空。
        "lines": [],
    }


# 【mk407】最大报数期数：改成用户自己填数字（0=不限），上限 40 期
MAX_ROUNDS_LIMIT = 40
MAX_ROUND_OPTIONS = [(0, "不限")]   # 保留给旧接口/兼容读取，前端不再用它渲染下拉

# 【mk408】「输几局就重开」上限（0=关闭）。留 20 够用，避免填出离谱数字。
LOSE_RESTART_LIMIT = 20

# 【mk461】连输计数方式：'cumulative' = 本轮累计输几次（新默认）/ 'streak' = 连续输
#
# 为什么改默认值：
#   用户反馈「我设了输两局重开，都输三局了还没重开」。
#   排查发现原实现是**连续**计数（命中就清零），而用户的理解是**本轮累计**。
#   实测 user_demo1 的本轮战绩：赢赢赢 输 赢赢赢 输 赢 输 赢
#     → 连续计数永远是 1，永远到不了 2，所以一次都不重开。
#   改成累计后，输到第 2 次就重开，与用户直觉一致。
LOSE_COUNT_MODE = (os.environ.get("N28_LOSE_COUNT_MODE") or "cumulative").lower()
LOSE_COUNT_MODES = ("cumulative", "streak")


def _bump_win(rule, hit):
    """【mk489】更新连胜计数，返回新值。

    命中 → +1；未命中 → 归零。
    与 _bump_lose 对称（那个统计「连挂」，这个统计「连胜」）。
    """
    try:
        cur = int((rule or {}).get("winStreak") or 0)
    except Exception:
        cur = 0
    return cur + 1 if hit else 0


def _maybe_alert_win(rule, log=None):
    """【mk489】连胜达到阈值时发邮件提醒。

    只在「刚好达到」时发一次（winAlertSent 记录已提醒到的期数），
    避免连胜持续期间每期都发。
    """
    try:
        threshold = int(rule.get("winAlertAt") or 0)
    except Exception:
        threshold = 0
    if threshold <= 0:
        return False
    try:
        cur = int(rule.get("winStreak") or 0)
    except Exception:
        cur = 0
    try:
        sent = int(rule.get("winAlertSent") or 0)
    except Exception:
        sent = 0
    if cur < threshold or sent >= cur:
        return False
    # 【mk491】用当前用户自己的收件邮箱
    try:
        _cfg = load()
        _to = str(_cfg.get("notifyEmail") or "").strip()
        _on = bool(_cfg.get("alertReport"))
    except Exception:
        _to, _on = "", False
    if not _on:
        return False          # 报数提醒开关没开
    if not _to:
        if log:
            try:
                log("报数连胜 %d 期，但未填写通知邮箱，跳过发信" % cur, "warn")
            except Exception:
                pass
        return False
    try:
        import mailer
        ok, msg = mailer.notify_streak(
            rule_name=rule.get("name") or rule.get("target") or "-",
            streak=cur,
            issue=str(rule.get("_lastIssue") or ""),
            target=str(rule.get("target") or ""),
            to=_to)
        rule["winAlertSent"] = cur
        if log:
            try:
                log("报数连胜 %d 期，邮件提醒%s"
                    % (cur, "已发送" if ok else "未发出（%s）" % msg), "info")
            except Exception:
                pass
        return ok
    except Exception as e:
        if log:
            try:
                log("连胜邮件提醒异常: %r" % (e,), "warn")
            except Exception:
                pass
        return False


def _bump_lose(rule, hit):
    """【mk461】更新「输了几局」计数，返回新值。

    两种口径（由 LOSE_COUNT_MODE 决定，默认累计）：
      · cumulative（默认）：本轮累计输的次数，命中也不清零，
                            直到本轮重开（round 归零）才清。
      · streak（旧行为）  ：连续输的次数，命中即清零。

    统一出口，避免两处判定各写一份（原代码就是复制粘贴的两份，
    所以「连续/累计」这个问题一改要改两处，容易漏）。
    """
    try:
        cur = int((rule or {}).get("loseStreak") or 0)
    except Exception:
        cur = 0
    if LOSE_COUNT_MODE == "streak":
        return 0 if hit else cur + 1
    # 累计：命中不减少，只统计「输了几次」
    return cur if hit else cur + 1


def _lose_restart_of(rule):
    """取这条规则的「输几局就重开」。

    统一出口，所有判定点都走这里，避免四处各写一份容易漏改：
      · 新字段 loseRestart（0~20，0=关闭）优先
      · 老配置只有 restartOnTwoLose=True → 视为 2（保持原行为）
    返回 0 表示不按连输重启。
    """
    try:
        n = int((rule or {}).get("loseRestart") or 0)
    except Exception:
        n = 0
    if n < 0:
        n = 0
    if n > LOSE_RESTART_LIMIT:
        n = LOSE_RESTART_LIMIT
    if n > 0:
        return n
    # 兼容老字段
    if bool((rule or {}).get("restartOnTwoLose")):
        return 2
    return 0


# 【mk169】重开间隔可选项（0=立即重开，原行为）
RESTART_DELAY_OPTIONS = [
    (0, "立即重开（默认）"),
    (5, "隔 5 分钟"),
    (10, "隔 10 分钟"),
    (20, "隔 20 分钟"),
    (30, "隔 30 分钟"),
    (60, "隔 60 分钟"),
]


def _blank_state():
    return {
        "pending": {},     # issue -> {"issue":.., "rules": {ruleId: {kill,dim,algo}}}
        "sent": [],        # 最近播报记录（倒序保留 200 条）
        "done": [],        # 【mk163】已播报过的期号（防重复播报，保留最近 100）
        "lastIssue": None,
        "count": 0,
        "restarts": 0,     # 【mk163】累计自动重启次数
        "restartLog": [],  # 【mk163】自动重启记录
    }


def _blank():
    return {
        "enabled": False,
        "issueStyle": "tail2",   # 尾 2 位（播报形如「99.杀大单🀄15」）
        "fmtStyle": FMT_DEFAULT,  # 【mk167】播报格式模板，页面可选
        # 【mk380】全部格式自定义（期号/中奖/挂/杀组）
        "format": merge_format(None),
        "rules": [_blank_rule(1)],
        "state": _blank_state(),
        # 【mk489/mk491】邮件提醒
        "notifyEmail": "",        # 用户自己的收件邮箱
        "alertReport": False,     # 报数连胜提醒开关
        "mentionAlert": False,    # @ 提醒开关
    }


def load():
    d = _blank()
    try:
        with open(_store(), encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return d
    if not isinstance(raw, dict):
        return d
    if "enabled" in raw:
        d["enabled"] = bool(raw["enabled"])
    # 【mk489/mk491】邮件提醒相关
    if "mentionAlert" in raw:
        d["mentionAlert"] = bool(raw["mentionAlert"])
    if "alertReport" in raw:
        d["alertReport"] = bool(raw["alertReport"])
    if "notifyEmail" in raw:
        d["notifyEmail"] = str(raw["notifyEmail"] or "").strip()[:120]
    if raw.get("issueStyle") in ("full", "tail3", "tail2"):
        d["issueStyle"] = raw["issueStyle"]
    # 【mk167】播报格式模板
    if raw.get("fmtStyle") in FMT_RESULT:
        d["fmtStyle"] = raw["fmtStyle"]
    # 【mk380】全部格式自定义
    if isinstance(raw.get("format"), dict):
        d["format"] = merge_format(raw["format"])
    rs = raw.get("rules")
    if isinstance(rs, list):
        out = []
        for i, r in enumerate(rs[:MAX_RULES]):
            if not isinstance(r, dict):
                continue
            b = _blank_rule(i + 1)
            for k in ("enabled", "dim", "algo", "prefix", "target", "name", "avatar", "tg_id",
                      "maxRounds", "loseRestart", "restartOnTwoLose", "round", "loseStreak",
                      "winStreak", "winAlertAt", "winAlertSent",
                      "restarts", "roundStartAt", "lines", "archivedRounds",
                      # 【mk169】双组：模式 / 两个形态 / 标记 / 取值口径 / 重开间隔
                      "sendDelayMs", "sendSchedule", "restartDelayMin", "nextOpenAt", "dual",
                      "dualMode", "dualShape1", "dualShape2", "dualMark", "dualVal"):
                if k in r:
                    b[k] = r[k]
            # 维度必须是已知的，否则回落默认
            if b["dim"] not in DIM_LABEL and b["dim"] != DIM_DUAL:
                b["dim"] = LOCK_DIM
            # 【mk382】杀组维度永久锁定为「杀组合」：老配置里残留的
            #   其他维度（杀大小/杀单双/杀两组/杀龙虎/杀边中/双组）一并纠正。
            if b["dim"] != LOCK_DIM:
                b["dim"] = LOCK_DIM
            # 【mk163】数值收敛，防手改配置注入异常值
            try:
                b["maxRounds"] = max(0, min(MAX_ROUNDS_LIMIT, int(r.get("maxRounds") or 0)))
            except Exception:
                b["maxRounds"] = 0
            b["restartOnTwoLose"] = bool(r.get("restartOnTwoLose"))
            # 【mk408】连输几局重开：数值收敛 + 老配置迁移
            try:
                _lr = int(r.get("loseRestart") or 0)
            except Exception:
                _lr = 0
            _lr = max(0, min(LOSE_RESTART_LIMIT, _lr))
            # 老配置只有布尔开关（True=固定 2 局），迁移成数字，行为不变
            if _lr == 0 and b["restartOnTwoLose"]:
                _lr = 2
            b["loseRestart"] = _lr
            # 【mk490】连胜邮件提醒阈值（0~20）
            try:
                _wa = int(r.get("winAlertAt") or 0)
            except Exception:
                _wa = 0
            b["winAlertAt"] = max(0, min(20, _wa))
            b["restartOnTwoLose"] = _lr > 0   # 回写布尔，兼容仍读它的老代码/TG 端
            for _k in ("round", "loseStreak", "restarts"):
                try:
                    b[_k] = max(0, int(r.get(_k) or 0))
                except Exception:
                    b[_k] = 0
            try:
                b["id"] = int(r.get("id") or (i + 1))
            except Exception:
                b["id"] = i + 1
            out.append(b)
        if out:
            d["rules"] = out
    st = raw.get("state")
    if isinstance(st, dict):
        d["state"] = st if isinstance(st.get("pending"), dict) else _blank_state()
        for k, v in _blank_state().items():
            d["state"].setdefault(k, v)
    return d


def save(d):
    # 【mk431 修复 · 原子写】
    #   原实现直接 open(..., "w") 覆写：报数是**每期都在写**的热路径，
    #   一旦写到一半被中断，配置文件就成截断 JSON，load() 静默回落默认值
    #   → 用户的规则/轮次/历史全部「凭空消失」。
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
    except Exception:
        try:
            _t = _store() + ".tmp"
            if os.path.exists(_t):
                os.remove(_t)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 杀组取值 / 命中判定（与算法大厅同口径）
# ---------------------------------------------------------------------------
def kill_of(algo, dim, detail=None):
    """取某算法在某维度的当期杀值（复用 bet_store 的实现，含自动档）。"""
    try:
        import bet_store as bs
        return bs.kill_of(algo, dim, detail)
    except Exception:
        return None


def _row_groups(draw):
    """该期开奖所属的形态组集合 —— 采用**下注/结算权威口径**。

    ⚠️ 为什么不用 random_kill._row_groups：
       实测（mk162 核查脚本）发现算法大厅的 _row_groups 把「边/中」定义反了：
           算法大厅 : 边 = 10~17（占 57.2%）  中 = 0~9 / 18~27
           全站其他 : 中 = 10~17（占 57.2%）  边 = 0~9 / 18~27   ← 权威
       涉及 bet_store / dragon_store / ev_store / custom_play / play_model /
       dragon_predict 共 6 处，口径一致且符合 PC28 标准。
       报数要跟「用户实际下注的输赢」对得上，所以这里采用权威口径。
       为兼容两种数据的取值路径，这里直接按权威口径重算，不依赖 RK。
    """
    try:
        import bet_store as bs
    except Exception:
        bs = None
    gs = set()
    try:
        s = int(draw.get("sum"))
    except Exception:
        try:
            s = int(draw.get("num1")) + int(draw.get("num2")) + int(draw.get("num3"))
        except Exception:
            return gs
    if bs is not None:
        d, o, combo = bs.groups_of_sum(s)
        gs.update([d, o, combo])
        e = bs.edge_of(s)
        if e:
            gs.add(e)
        lh = bs.lh_of(draw.get("num1"), draw.get("num3"))
        if lh:
            gs.add(lh)
        return gs
    # 无 bet_store 时的等价兜底（与上述口径一致：中 = 10~17）
    d = "大" if s >= 14 else "小"
    o = "单" if (s % 2) else "双"
    gs.update([d, o, d + o, ("中" if 10 <= s <= 17 else "边")])
    try:
        n1, n3 = int(draw.get("num1")), int(draw.get("num3"))
        gs.add("龙" if n1 > n3 else ("虎" if n1 < n3 else "合"))
    except Exception:
        pass
    return gs


def judge(killed, draw):
    """判定杀中/杀挂。返回 (hit, sum)；hit=True 表示杀中；无法判定返回 (None, s)。"""
    try:
        s = int(draw.get("sum"))
    except Exception:
        return None, None
    ks = [x for x in str(killed or "").split("+") if x]
    if not ks:
        return None, s
    gs = _row_groups(draw)
    if not gs:
        return None, s
    # 杀的组里只要有一个真的开出来 → 杀挂（没中）
    hung = any(k in gs for k in ks)
    return (not hung), s


def fmt_issue(issue, style="full"):
    q = str(issue or "")
    if style == "tail3":
        return q[-3:] if len(q) > 3 else q
    if style == "tail2":
        return q[-2:] if len(q) > 2 else q
    return q


def fmt_seq(seq):
    """本轮序号：01 / 02 / 03 ……（两位，从 01 开始）。"""
    try:
        n = int(seq)
    except Exception:
        n = 1
    return "%02d" % max(1, n)


def fmt_line_row(seq, killed, done, hit=None, s=None, fmt=None):
    """累积列表里的**一行**（用户最终确认的格式）：

        01.杀大单            ← done=False，本期还没开奖
        01.杀大单🀄15        ← done=True 且杀中（15 = 该期开奖和值）
        01.杀大单🍉11        ← done=True 且杀挂（11 = 该期开奖和值）

    注意：行首「01.」是**本轮第几期**，不是开奖期号。
    """
    key = fmt if fmt in FMT_RESULT else FMT_DEFAULT
    if not done:
        # 未开奖：只出版本 + 杀值，不带任何标记
        # 【mk169 修复】用 _online_tpl(key) 而不是固定 FMT_ONLINE，避免同段混排
        return _fmt_render(_online_tpl(key), fmt_seq(seq), str(killed or ""))
    tpl = FMT_RESULT[key]
    mark = "🀄" if hit else "🍉"
    use_sum = "$sum" in tpl
    return _fmt_render(tpl, fmt_seq(seq), str(killed or ""), mark,
                       s if use_sum else None)


def render_lines(rule, fmt=None, issue_style=None, custom_format=None):
    """把一条规则本轮累积的战绩渲染成整段文本（每期一行）。

    【mk380】新增 custom_format：用户自定义的全部格式（期号/中奖/挂/杀组）。
      传了就走新引擎，不传则保持老逻辑（向后兼容）。
    """
    cf = custom_format if isinstance(custom_format, dict) else None
    out = []
    rows = sorted([x for x in (rule.get("lines") or []) if isinstance(x, dict)],
                  key=lambda x: int(x.get("issue")) if str(x.get("issue") or "").isdigit() else 0)
    # Retain all evidence on disk, but never publish multiple unresolved predictions.
    first_unsettled = next((i for i,x in enumerate(rows) if not x.get("done")), None)
    if first_unsettled is not None:
        rows = rows[:first_unsettled + 1]
    for row in rows:
        if not isinstance(row, dict):
            continue
        # 【mk169】双组行
        if row.get("dual"):
            if cf:
                out.append(fmt_render_dual(
                    cf, seq=row.get("seq"), issue_raw=row.get("issue"),
                    s1=row.get("shape1"), s2=row.get("shape2"),
                    p1=row.get("p1"), p2=row.get("p2"),
                    done=bool(row.get("done")), hit=row.get("hit"),
                    exact=row.get("exact"), sumv=row.get("sum")))
            else:
                out.append(fmt_dual_row(
                    row.get("seq"), row.get("shape1"), row.get("shape2"),
                    row.get("p1"), row.get("p2"),
                    done=bool(row.get("done")), hit=row.get("hit"),
                    exact=row.get("exact"), s=row.get("sum"),
                    kill_mode=bool(row.get("kill_mode")),
                    mark=rule.get("dualMark"), val=rule.get("dualVal")))
            continue
        # 【mk380】杀组 + 预测两组（row 里有 s1/s2 才是这种）
        if cf and row.get("s1") and row.get("s2"):
            out.append(fmt_render_killpred(
                cf, seq=row.get("seq"), issue_raw=row.get("issue"),
                kills=split_kills(row.get("kill")),
                s1=row.get("s1"), s2=row.get("s2"),
                p1=row.get("p1"), p2=row.get("p2"),
                done=bool(row.get("done")), hit=row.get("hit"),
                # 【mk411】exact=True 表示「中的是预测的两个组合」，标记用 🈵
                exact=row.get("exact"),
                sumv=row.get("sum")))
            continue
        # 【mk380】普通杀组行
        if cf:
            done = bool(row.get("done"))
            kind = "pending"
            if done:
                kind = "hit" if row.get("hit") else "miss"
                if row.get("exact"):
                    kind = "exact"
            out.append(fmt_render_line(
                cf, kind, issue_raw=row.get("issue"), seq=row.get("seq"),
                kills=split_kills(row.get("kill")), sumv=row.get("sum"),
                draw=row.get("draw"), s1=row.get("s1"), s2=row.get("s2"),
                p1=row.get("p1"), p2=row.get("p2")))
            continue
        out.append(fmt_line_row(row.get("seq"), row.get("kill"),
                                bool(row.get("done")), row.get("hit"),
                                row.get("sum"), fmt))
    # Display genuine draw identifiers; sequence remains an internal round counter.
    if issue_style and not cf:
        import re
        for index, row in enumerate(rows):
            if row.get("issue") and index < len(out):
                prefix = fmt_issue(row["issue"], issue_style)
                out[index] = re.sub(r"^\d+(?=[.期])", lambda m: prefix, out[index], count=1)
    return "\n".join(out)


def fmt_msg(prefix, line):
    """前缀（可多行、可留空）+ 战绩内容（这里 line 可能是多行整段列表）。"""
    p = str(prefix or "").rstrip("\n")
    return (p + "\n" + line) if p.strip() else line


# ---------------------------------------------------------------------------
# 【mk169】双组渲染
# ---------------------------------------------------------------------------
def _tpl_dual(tpl, seq, shape1, shape2=None, p1="", p2="", mark="", s=None):
    out = str(tpl or "")
    out = out.replace("$seq", fmt_seq(seq))
    out = out.replace("$shape1", str(shape1 or ""))
    out = out.replace("$shape2", str(shape2 or ""))
    out = out.replace("$p1", "" if p1 is None else str(p1))
    out = out.replace("$p2", "" if p2 is None else str(p2))
    out = out.replace("$mark", str(mark or ""))
    out = out.replace("$sum", "" if s is None else str(int(s)))
    return out


def fmt_dual_row(seq, shape1, shape2, p1, p2, done=False,
                 hit=None, exact=None, s=None, kill_mode=False,
                 mark=None, val=None):
    """双组的一行。支持两种命中标记 + 两种数值口径：

        命中(🕰️) : 15.大单小单15.13 🕰️13     ← mark=clock
        命中(🀄) : 15.大单小单15.13 🀄13      ← mark=cjk
        挂       : 16.大双小双16.12 🍉12      ← val=pred 显示预测特值
                   16.大双小双16.12 🍉8       ← val=sum 显示开奖和值
        特码命中  : 17.大单小双15.12🈵12
        杀组命中  : 15.杀大单🕰️13 / 15.杀大单🀄13
        杀组挂    : 16.杀小双🍉12
    """
    _mk = "🀄" if str(mark or "").lower() in ("cjk", "zhong", "hong") else "🕰️"
    _val = s  # User contract: every result marker is followed by the actual draw sum.
    head = "%s.%s" % (fmt_seq(seq), str(shape1 or ""))
    if not done:
        if kill_mode:
            return "%s%s" % (head, "" if p1 is None else str(p1))
        return "%s%s%s.%s" % (head, str(shape2 or ""),
                              "" if p1 is None else str(p1),
                              "" if p2 is None else str(p2))
    if kill_mode:
        return "%s%s%s" % (head, _mk if hit else "🍉",
                           "" if _val is None else str(int(_val)))
    body = "%s%s%s.%s" % (head, str(shape2 or ""),
                          "" if p1 is None else str(p1),
                          "" if p2 is None else str(p2))
    if exact:
        return "%s🈵%s" % (body, "" if s is None else str(int(s)))
    return "%s %s%s" % (body, _mk if hit else "🍉",
                        "" if _val is None else str(int(_val)))


def gen_dual_pred(seed=None, algo=None, dim=None, shape1=None, shape2=None):
    """生成两个不重复的形态 + 各自绑定的预测和值。

    规则（按用户样例）：
      · 两个形态从「大单/大双/小单/小双」里取（默认口径）；
        若调用方用 shape1/shape2 指定了（页面下拉选的），就用指定的
      · 每个形态对应的和值落在该形态**合法区间内**（大单/大双 14~27 奇数/偶数 ...
        → 见 _shape_sum_pool），保证「预测值与该形态自洽」
      · 两个和值互不相同
    用 seed（如期号）保证同一期多次调用结果稳定，不会每次刷新都变。
    """
    import random as _rnd
    _r = _rnd.Random(seed) if seed is not None else _rnd.Random()
    pool = _SHAPE_SUM_POOL or {"大单": [15, 17, 19], "大双": [16, 18, 20],
                               "小单": [7, 9, 11], "小双": [6, 8, 10]}
    keys = [k for k in ("大单", "大双", "小单", "小双") if k in pool]
    if len(keys) < 2:
        keys = ["大单", "小双"]
    _s1 = str(shape1 or "").strip()
    _s2 = str(shape2 or "").strip()
    k1 = _s1 if _s1 in keys else _r.choice([k for k in keys if k != _s2] or keys)
    k2 = _s2 if _s2 in keys and _s2 != k1 else _r.choice([k for k in keys if k != k1])
    p1 = _r.choice(pool.get(k1) or [15])
    cand2 = [v for v in (pool.get(k2) or [12]) if v != p1]
    p2 = _r.choice(cand2) if cand2 else _r.choice(pool.get(k2) or [12])
    return k1, k2, p1, p2


def judge_dual(shape1, shape2, p1, p2, draw):
    """普通中按形态；任一预测特码精确命中出满；图标后始终用开奖和值。"""
    try:
        s = int(draw.get("sum"))
        if not 0 <= s <= 27:
            return None, None, None
    except Exception:
        return None, None, None
    import bet_store as bs
    actual = bs.groups_of_sum(s)[2]
    exact = any(str(s) == str(p) for p in (p1, p2) if p is not None)
    return actual in (shape1, shape2) or exact, exact, s
# 形态 -> 合法和值池（懒加载，来自 bet_store 权威口径）
_SHAPE_SUM_POOL = {}


def _load_shape_pool():
    global _SHAPE_SUM_POOL
    if _SHAPE_SUM_POOL:
        return _SHAPE_SUM_POOL
    try:
        import bet_store as bs
        pool = {}
        for s in range(0, 28):
            try:
                d, o, combo = bs.groups_of_sum(s)
            except Exception:
                continue
            for k in (combo, d, o):
                if k:
                    pool.setdefault(k, []).append(s)
        _SHAPE_SUM_POOL = pool or _SHAPE_SUM_POOL
    except Exception:
        pass
    return _SHAPE_SUM_POOL


try:
    _load_shape_pool()
except Exception:
    pass


def _SHAPE_SUM_POOL_INIT():
    """形态 -> 该形态合法和值列表（大单 14~27 里的奇数等）。"""
    try:
        _load_shape_pool()
    except Exception:
        pass
    return _SHAPE_SUM_POOL


def _gen_sum_for(shape, seed=None):
    """给某个形态生成一个自洽的预测和值（落在该形态合法区间内）。"""
    import random as _rnd
    pool = _SHAPE_SUM_POOL_INIT()
    cand = pool.get(str(shape)) or []
    if not cand:
        return 15
    r = _rnd.Random(seed) if seed is not None else _rnd.Random()
    return r.choice(list(cand))


def _cfg_lines(rule=None):
    """【mk380】读「杀组+预测」开关：规则级 killPred > 全局 format。

    返回 {"killPred": bool}，用 format 里 killPred 模板是否非空来判断。
    """
    out = {"killPred": False}
    try:
        d = load()
        f = merge_format(d.get("format"))
        tpl = str(f.get("killPred") or "")
        # 模板里必须真的用到 $s1/$s2 才算「开了杀组+预测」
        if "$s1" in tpl or "$s2" in tpl:
            out["killPred"] = True
        # 规则级开关（页面勾上「杀组+预测两组」优先）
        if isinstance(rule, dict) and rule.get("killPred") is not None:
            out["killPred"] = bool(rule.get("killPred"))
    except Exception:
        pass
    return out


def fmt_line(issue, killed, hit, s, style="full", fmt=None):
    """拼一行结算战绩（按页面选定的格式模板）。

    默认 dot_sum：99.杀大单🀄15 / 99.杀大单🍉18
    可用 fmt 切换为其他口径（见 FMT_RESULT），无需改代码。
    """
    key = fmt if fmt in FMT_RESULT else FMT_DEFAULT
    tpl = FMT_RESULT[key]
    mark = "🀄" if hit else "🍉"
    # 模板里没用到 $sum 的（dot/qi）就不传和值
    use_sum = "$sum" in tpl
    return _fmt_render(tpl, fmt_issue(issue, style), str(killed or ""), mark,
                       s if use_sum else None)


def fmt_pending_line(issue, killed, style="full", fmt=None):
    """预览行（尚未开奖）：99.杀大单 —— 不带任何标记与和值。

    【mk169】新增 fmt 参数：预览行也要跟随当前 fmtStyle，否则页面预览
    与实际播报风格不一致（同段混排 bug 的另一半）。
    """
    return _fmt_render(_online_tpl(fmt), fmt_issue(issue, style), str(killed or ""))


def fmt_msg(prefix, line):
    """前缀（可多行、可留空）+ 战绩行。"""
    p = str(prefix or "").rstrip("\n")
    return (p + "\n" + line) if p.strip() else line


# ---------------------------------------------------------------------------
# 发送
# ---------------------------------------------------------------------------
def _send(tg, target, text, timeout=25):
    """同步发一条消息；返回 (ok, err)。tg 传 TGWorker（或它的代理）。
    send_message 的返回约定：{"ok": True, "msg_id":..} / {"ok": False, "msg": ".."}
    """
    if tg is None:
        return False, "TG 模块不可用"
    if not str(target or "").strip():
        return False, "未填写目标群"
    if not str(text or "").strip():
        return False, "内容为空"
    try:
        r = tg.send_message(target, text, timeout=timeout)
    except Exception as e:
        return False, "发送异常: %s" % e
    if isinstance(r, dict):
        if r.get("ok"):
            return True, ""
        return False, str(r.get("msg") or r.get("error") or "发送失败")
    return True, ""


def test_send(rule):
    """页面「发送测试」：把当前预览发到该规则的目标群。"""
    try:
        import tg_api as _tg
        w = getattr(_tg, "WORKER", None)
    except Exception:
        w = None
    d = load()
    r = _find_rule(d, rule.get("id")) or rule or {}
    _fmtk = d.get("fmtStyle") if d.get("fmtStyle") in FMT_RESULT else FMT_DEFAULT
    # 【mk168】测试消息 = 当前真实累积列表 + 一行「待开奖」演示，便于核对格式
    _txt = render_lines(r, _fmtk, None, d.get("format"))
    if not _txt.strip() and r.get("dim") == DIM_DUAL:
        _pred = gen_dual_pred(_peek_issue(), r.get("algo"), r.get("dim"), shape1=r.get("dualShape1"), shape2=r.get("dualShape2"))
        _txt = fmt_dual_row(1, *_pred)
    if not _txt.strip():
        _k0 = kill_of(r.get("algo"), r.get("dim")) or "大单"
        _txt = fmt_line_row(1, _k0, False, None, None, _fmtk)
    text = fmt_msg(r.get("prefix"), _txt)
    ok, err = _send(w, r.get("target"), text)
    return ok, err


def _find_rule(d, rid):
    for r in (d.get("rules") or []):
        if str(r.get("id")) == str(rid):
            return r
    return None


# ---------------------------------------------------------------------------
# 每期调度（由 api._poll_loop 调用）
# ---------------------------------------------------------------------------
# 【性能】_poll_loop 每 5 秒 × 每个用户跑一次 tick。
#   开奖数据是全局共享的，同一进程内没必要每个用户都去拉一次上游。
#   这里做进程级节流：默认 4 秒内不重复拉取。
_TICK_LOCK = threading.RLock()
_LAST_FETCH = {"ts": 0.0, "nxt": None, "hist": None}


def _fetch_cached(pc28, GAME_TYPE, need=None, done=None):
    """带节流地取「下一期期号」与「近 30 期开奖」。

    【mk163】need 传入「正在等结算的期号集合」：
      若缓存的历史里已经包含这些期号，就说明缓存够用、不必再拉；
      只有缓存缺了这些期号（说明刚开奖、缓存是开奖前的旧数据）才重新拉。
    这样既压住多用户 tick 的重复请求，又不会延迟播报。

    【mk169 修复·Bug A】新增 done 参数（已播报期号集合）：
      缓存的 nxt 若**已经播报过**，说明它是跨期瞬间的陈旧值。
      原实现会把旧 nxt 原样返回 → pending 用错期号 → 结算是永远匹配不上，
      表现就是「开奖期号不准确 / 前两期格式错乱」。这里强制重新拉取。
    """
    now = time.time()
    need = set(str(x) for x in (need or ()))
    done = set(str(x) for x in (done or ()))
    with _TICK_LOCK:
        fresh = (now - float(_LAST_FETCH.get("ts") or 0)) < 4.0
        if fresh:
            _cached = _LAST_FETCH.get("hist") or []
            _have = set()
            for x in _cached:
                try:
                    _have.add(str(x.get("qishu")))
                except Exception:
                    pass
            _cnxt = _LAST_FETCH.get("nxt")
            _stale = bool(_cnxt) and str(_cnxt) in done
            if (not _stale) and (not need or need.issubset(_have)):
                return _LAST_FETCH.get("nxt"), _LAST_FETCH.get("hist")
        nxt = None
        try:
            nxt, _left = pc28.get_next_issue_info(GAME_TYPE)
        except Exception:
            nxt = None
        hist = None
        try:
            hist = pc28.get_history(GAME_TYPE, 100) or []
        except Exception:
            hist = None
        _LAST_FETCH["source"] = "primary"
        _LAST_FETCH["ts"] = time.time()
        _LAST_FETCH["nxt"] = nxt
        _LAST_FETCH["hist"] = hist
        return nxt, hist


def tick(pc28, tgworker, log=None, GAME_TYPE="jnd28"):
    # Serialize clear with an in-flight round so old state cannot be written back.
    with _TICK_LOCK:
        return _tick_report(pc28, tgworker, log, GAME_TYPE)

def _tick_report(pc28, tgworker, log=None, GAME_TYPE="jnd28"):
    """每 5 秒被调用一次。做两件事：
       ① 为「下一期」预计算各规则的杀组，存进 pending
       ② 已开奖的 pending 期 → 判定 → 播报 → 移入 sent
    """
    d = load()
    if not d.get("enabled"):
        return
    rules = [r for r in (d.get("rules") or [])
             if r.get("enabled") and str(r.get("target") or "").strip()]
    if not rules:
        return
    # 【mk169】按当前用户特批情况过滤新功能（未特批 → 自动降级为老行为）
    try:
        import user_ctx as _ucp
        _u_now = None
        try:
            _u_now = _ucp.get_current()
        except Exception:
            _u_now = None
        _allow = perm_features_of(_u_now)
    except Exception:
        _allow = []
    if "report_dual" not in _allow or "report_restart_delay" not in _allow:
        rules = [_rule_perm_ok(r, _allow) for r in rules]
    st = d.setdefault("state", _blank_state())
    pending = st.setdefault("pending", {})

    # 【mk169】重开等待期过滤：已触发重开但还没到 nextOpenAt 的规则，本期不报。
    _now_ts = int(time.time())
    _act = []
    for _r in rules:
        _noa = _r.get("nextOpenAt")
        try:
            _noa = int(_noa) if _noa else 0
        except Exception:
            _noa = 0
        if _noa and _now_ts < _noa:
            continue                      # 仍在等待期，跳过该规则
        if _noa and _now_ts >= _noa:
            _r["nextOpenAt"] = None       # 等待结束，恢复正常报数
        _act.append(_r)
    rules = _act
    if not rules:
        return

    # 【mk163 修正】把「待结算期号」告诉缓存层：
    #   缓存里若还没有这些期号 → 说明刚开奖，必须重新拉（否则播报被节流延迟）
    nxt, hist = _fetch_cached(pc28, GAME_TYPE, need=set(pending.keys()),
                              done=set(st.get("done") or []))

    # ---- ② 结算已开奖的 pending ----
    hist_map = {}
    for x in (hist or []):
        try:
            hist_map[str(x.get("qishu"))] = x
        except Exception:
            pass
    if not hist_map:
        return
    # A missing draw outside the rolling 100-row feed must be queried by full issue.
    # Fetch at most two old issues per tick; API TTL caches confirmed history.
    _latest_draw = max((int(q) for q in hist_map if str(q).isdigit()), default=0)
    _missing = sorted({str(x.get("issue")) for rule in rules
                       for x in (rule.get("lines") or []) if isinstance(x, dict)
                       and not x.get("done") and str(x.get("issue") or "").isdigit()
                       and int(x["issue"]) <= _latest_draw and str(x["issue"]) not in hist_map}, key=int)
    if _missing:
        # 缺的开奖比滚动 100 期还老：一次性多拉一段历史补齐（只补缺的那几期）
        try:
            _wide = pc28.get_history(GAME_TYPE, 300) or []
            for _it in _wide:
                _q = str(_it.get("qishu") or "")
                if _q in _missing and _draw_valid(_it):
                    hist_map[_q] = _it
        except Exception as _exc:
            if log:
                log("报数补查开奖失败：%s" % (_exc,), "warn")

    publications = {}
    changed = False
    style = d.get("issueStyle") or "full"
    fmtk = d.get("fmtStyle") if d.get("fmtStyle") in FMT_RESULT else FMT_DEFAULT
    _cfmt = d.get("format") if isinstance(d.get("format"), dict) else None
    for issue in sorted(list(pending.keys())):
        info = pending.get(issue) or {}
        draw = hist_map.get(str(issue))
        if not draw:
            continue
        # 未开奖的占位数据跳过
        if not _draw_valid(draw):
            continue
        rs = info.get("rules") or {}
        if not rs:
            pending.pop(issue, None)
            changed = True
            continue
        for r in rules:
            rid = str(r.get("id"))
            item = rs.get(rid)
            if not item:
                continue
            killed = item.get("kill")
            # 【mk169】双组行的结算走独立判定（预测和值命中 / 特码 🈵）
            if item.get("dual"):
                _du = item.get("dual") or (r.get("dual") or {})
                lines = r.get("lines")
                if not isinstance(lines, list):
                    lines = []
                    r["lines"] = lines
                row = None
                for x in lines:
                    if isinstance(x, dict) and str(x.get("issue")) == str(issue):
                        row = x
                        break
                if row is None:
                    row = {"seq": len(lines) + 1, "issue": str(issue), "dual": True,
                           "kill_mode": False,
                           "shape1": _du.get("shape1"), "shape2": _du.get("shape2"),
                           "p1": _du.get("p1"), "p2": _du.get("p2"),
                           "done": False, "hit": None, "exact": None, "sum": None}
                    lines.append(row)
                    for i, x in enumerate(lines):
                        try:
                            x["seq"] = i + 1
                        except Exception:
                            pass
                _h2, _ex2, _s2 = judge_dual(row.get("shape1"), row.get("shape2"),
                                            row.get("p1"), row.get("p2"), draw)
                if _h2 is None:
                    continue
                row["done"] = True
                row["hit"] = bool(_h2)
                row["exact"] = bool(_ex2)
                row["sum"] = _s2
                hit = bool(_h2)
                s = _s2
                line = render_lines(dict(r, lines=[x for x in (r.get("lines") or []) if x.get("done")]), fmtk, style, _cfmt)
                text = fmt_msg(r.get("prefix"), line)
                publications[str(r.get("id"))] = (r, text)
                _ok, _err = False, "等待本轮预测合并后发送"
                # 轮次/连挂/重开（与单组共用同一段逻辑）
                try:
                    _done_n = sum(1 for x in lines if isinstance(x, dict) and x.get("done"))
                    r["round"] = _done_n
                    if not r.get("roundStartAt"):
                        r["roundStartAt"] = int(time.time())
                    # 【mk461】计数口径统一走 _bump_lose（默认本轮累计，不再是命中即清零）
                    r["loseStreak"] = _bump_lose(r, hit)
                    # 【mk489】连胜计数（命中+1，未中归零）
                    r["winStreak"] = _bump_win(r, hit)
                    r["_lastIssue"] = str(issue)
                    _maybe_alert_win(r, log)
                    _why = None
                    _mr = int(r.get("maxRounds") or 0)
                    if _mr > 0 and int(r["round"]) >= _mr:
                        _why = "报满 %d 期" % _mr
                    else:
                        # 【mk408】输 N 局就重开（N 由用户自己填，0=关闭）
                        _lr = _lose_restart_of(r)
                        if _lr > 0 and int(r["loseStreak"]) >= _lr:
                            _why = "输 %d 局" % _lr
                    if _why:
                        _delay = 0
                        try:
                            _delay = max(0, min(1440, int(r.get("restartDelayMin") or 0)))
                        except Exception:
                            _delay = 0
                        _old = int(r["round"])
                        r["restarts"] = int(r.get("restarts") or 0) + 1
                        _note = "已重启第 %d 次（%s：本轮 %d 期 / 连挂 %d）" % (
                            int(r["restarts"]), _why, _old, int(r.get("loseStreak") or 0))
                        if _delay:
                            r["nextOpenAt"] = int(time.time()) + _delay * 60
                            _note += "，%d 分钟后重开" % _delay
                        if log:
                            try:
                                log("自动报数·自动重启 「%s」%s" % (
                                    r.get("name") or r.get("target"), _note), "warn")
                            except Exception:
                                pass
                        st["restarts"] = int(st.get("restarts") or 0) + 1
                        st["restartLog"] = ([{"ts": int(time.time()), "issue": str(issue),
                                              "ruleId": str(r.get("id")), "why": _why,
                                              "round": _old, "delayMin": _delay,
                                              "loseStreak": int(r.get("loseStreak") or 0)}]
                                            + list(st.get("restartLog") or []))[:100]
                        r["round"] = 0
                        r["loseStreak"] = 0
                        r["roundStartAt"] = None
                        r["lines"] = []
                        r["dual"] = None
                except Exception as _e:
                    if log:
                        try:
                            log("自动报数轮次计数异常: %r" % (_e,), "warn")
                        except Exception:
                            pass
                st["count"] = int(st.get("count") or 0) + 1
                st["lastIssue"] = str(issue)
                continue
            hit, s = judge(killed, draw)
            if hit is None:
                continue

            # ---- 【mk168】累积列表结算 ----
            # 每开一期：把该期那行补上结果（🀄/🍉 + 和值），再把整段列表重发。
            # 行首 seq 用「本轮第几期」，重启后从 01 重来。
            lines = r.get("lines")
            if not isinstance(lines, list):
                lines = []
                r["lines"] = lines
            # 找到 issue 对应的行；找不到就补一行（兼容旧数据/漏档）
            row = None
            for x in lines:
                if isinstance(x, dict) and str(x.get("issue")) == str(issue):
                    row = x
                    break
            if row is None:
                seq = int(r.get("round") or 0) + 1
                row = {"seq": seq, "issue": str(issue), "kill": killed,
                       "done": False, "hit": None, "sum": None}
                # 【mk380】杀组+预测两组：给这一期补上两个预测形态 + 和值
                #   规则：预测的两组不能包含任何被杀组
                try:
                    _ln = _cfg_lines(r)
                    if _ln.get("killPred"):
                        _ks = split_kills(killed)
                        _pair = pick_pred_pair(_ks, seed=str(issue) + str(r.get("id")))
                        if len(_pair) >= 2:
                            _p1, _p2 = _gen_sum_for(_pair[0], str(issue) + "a"), \
                                       _gen_sum_for(_pair[1], str(issue) + "b")
                            if _p2 == _p1:
                                _p2 = _p2 + 1 if _p2 < 27 else _p2 - 1
                            row["s1"], row["s2"] = _pair[0], _pair[1]
                            row["p1"], row["p2"] = _p1, _p2
                except Exception:
                    pass
                lines.append(row)
                # 序号重排，保证 01/02/03 连续
                for i, x in enumerate(lines):
                    try:
                        x["seq"] = i + 1
                    except Exception:
                        pass
            row["kill"] = killed                      # 以结算时的实际杀值为准
            row["done"] = True
            row["hit"] = bool(hit)
            row["sum"] = s

            line = render_lines(dict(r, lines=[x for x in (r.get("lines") or []) if x.get("done")]), fmtk, style, _cfmt)
            text = fmt_msg(r.get("prefix"), line)
            # 首次播报时补齐群名/头像（供页面显示）
            if not str(r.get("name") or "").strip():
                try:
                    _info = tgworker.submit(tgworker.resolve_target_info(r.get("target")), timeout=25) or {}
                    if _info.get("name"):
                        r["name"] = _info["name"]
                    if _info.get("avatar"):
                        r["avatar"] = _info["avatar"]
                except Exception:
                    pass
            publications[str(r.get("id"))] = (r, text)
            _ok, _err = False, "等待本轮预测合并后发送"

            # ---- 【mk163】轮次计数 + 自动重启 ----
            try:
                # 【mk168】round 以「列表里已结算的行数」为准（自愈）：
                #   不再单纯自增，否则预置/漏档数据会让 round 与列表长度不一致，
                #   导致「报满 N 期」永远不触发。
                _done_n = 0
                for x in lines:
                    if isinstance(x, dict) and x.get("done"):
                        _done_n += 1
                r["round"] = _done_n
                if not r.get("roundStartAt"):
                    r["roundStartAt"] = int(time.time())
                # 【mk461】计数口径统一走 _bump_lose（默认本轮累计）
                r["loseStreak"] = _bump_lose(r, hit)
                # 【mk489】连胜计数（命中+1，未中归零）
                r["winStreak"] = _bump_win(r, hit)
                r["_lastIssue"] = str(issue)
                _maybe_alert_win(r, log)
                _why = None
                _mr = int(r.get("maxRounds") or 0)
                if _mr > 0 and int(r["round"]) >= _mr:
                    _why = "报满 %d 期" % _mr
                else:
                    # 【mk408】输 N 局就重开（N 由用户自己填，0=关闭）
                    _lr = _lose_restart_of(r)
                    if _lr > 0 and int(r["loseStreak"]) >= _lr:
                        _why = "输 %d 局" % _lr
                # 【mk169】重开延迟（0=立即重开，保持原行为）
                _delay = 0
                try:
                    _delay = max(0, min(1440, int(r.get("restartDelayMin") or 0)))
                except Exception:
                    _delay = 0
                if _why:
                    _old = int(r["round"])
                    r["restarts"] = int(r.get("restarts") or 0) + 1
                    _restart_note = "已重启第 %d 次（%s：本轮 %d 期 / 连挂 %d）" % (
                        int(r["restarts"]), _why, _old, int(r.get("loseStreak") or 0))
                    if _delay:
                        r["nextOpenAt"] = int(time.time()) + _delay * 60
                        _restart_note += "，%d 分钟后重开" % _delay
                    if log:
                        try:
                            log("自动报数·自动重启 「%s」%s" % (
                                r.get("name") or r.get("target"), _restart_note), "warn")
                        except Exception:
                            pass
                    st["restarts"] = int(st.get("restarts") or 0) + 1
                    st.setdefault("restartLog", [])
                    st["restartLog"] = ([{"ts": int(time.time()), "issue": str(issue),
                                          "ruleId": rid, "why": _why, "round": _old,
                                          "delayMin": _delay,
                                          "loseStreak": int(r.get("loseStreak") or 0)}]
                                        + list(st.get("restartLog") or []))[:100]
                    # 清零本轮状态（下一期作为新一轮第 1 期）
                    r["round"] = 0
                    r["loseStreak"] = 0
                    r["roundStartAt"] = None
                    r["lines"] = []          # 【mk168】重启 = 列表清空，序号从 01 重来
            except Exception as _e:
                if log:
                    try:
                        log("自动报数轮次计数异常: %r" % (_e,), "warn")
                    except Exception:
                        pass

            st["count"] = int(st.get("count") or 0) + 1
            st["lastIssue"] = str(issue)
        pending.pop(issue, None)
        changed = True
        # 【mk163】登记已播报期号，防止节流缓存把同一期再次带回 pending
        try:
            _dn = st.setdefault("done", [])
            _s = str(issue)
            if _s not in _dn:
                _dn.append(_s)
            del _dn[:-100]
        except Exception:
            pass
    # 【mk169 修复·Bug A】自愈「永远结算不了的脏行」。
    #   历史 bug：跨期时用错期号写进 lines → 该行的 issue 永远不在开奖历史里
    #   → done 永远 False → 永远渲染成「未开奖」样式，表现为「前两期格式错乱」。
    #   这里用「历史里实际存在的期号」回填行号；确实无法匹配的旧行直接丢弃，
    #   保证列表里不会残留永久未结算的行。
    try:
        if hist_map:
            _sv = sorted(int(x) for x in hist_map.keys() if str(x).isdigit())
            _min_known = _sv[0] if _sv else None
            _healed = False
            for r in rules:
                lines = r.get("lines")
                if not isinstance(lines, list) or not lines:
                    continue
                _keep = []
                for x in lines:
                    if not isinstance(x, dict):
                        continue
                    if x.get("done"):
                        _keep.append(x)
                        continue
                    _iss = str(x.get("issue") or "")
                    _draw = hist_map.get(_iss)
                    if _draw and _draw_valid(_draw):
                        _k = x.get("kill")
                        if x.get("dual"):
                            _h, _ex, _s2 = judge_dual(x.get("shape1"), x.get("shape2"), x.get("p1"), x.get("p2"), _draw)
                            x["exact"] = _ex
                        else:
                            _h, _s2 = judge(_k, _draw)
                        if _h is not None:
                            x["done"] = True
                            x["hit"] = bool(_h)
                            x["sum"] = _s2
                            _healed = True
                            _keep.append(x)
                            continue
                    # 期号比已知最早开奖还小 → 永远不可能再结算，丢弃
                    if _min_known is not None and _iss.isdigit() and int(_iss) < _min_known:
                        x["settlementError"] = "超出可用开奖历史，等待按完整期号核对"
                        _healed = True
                    _keep.append(x)
                if _healed:
                    for i, x in enumerate(_keep):
                        try:
                            x["seq"] = i + 1
                        except Exception:
                            pass
                    r["lines"] = _keep
                    # round 以已结算行数自愈修正
                    try:
                        r["round"] = sum(1 for x in _keep if x.get("done"))
                    except Exception:
                        pass
                    changed = True
    except Exception:
        pass

    # ---- ① 预计算下一期 ----
    if nxt:
        nxt = str(nxt)
        # 【mk163】已播报过的期号不再回填 pending（否则会因节流缓存重复播报）
        _done = st.get("done")
        if not isinstance(_done, list):
            _done = []
            st["done"] = _done
        if nxt in _done:
            pass
        else:
            snap = dict((pending.get(nxt) or {}).get("rules") or {})
            # 【mk168】为「下一期」追加一行（未开奖，不带标记）。
            #   ① 先把上一期在列表里的行标成已结算（渲染时用 done 区分）
            #   ② 再 append 一行新的未开奖行，序号 = 当前行数 + 1
            for r in rules:
                if str(r.get("id")) in snap:
                    continue
                if float(r.get("nextOpenAt") or 0) > time.time():
                    continue
                unresolved = [x for x in (r.get("lines") or []) if isinstance(x, dict) and not x.get("done")]
                if any(str(x.get("issue")) != str(nxt) for x in unresolved):
                    # Wait for the exact draw; never append a second pending line.
                    r["predictionError"] = "等待上一期完整开奖结果，暂不追加下期预测"
                    continue
                # 【mk169】双组维度：生成「两个形态 + 两个预测和值」
                if str(r.get("dim")) == DIM_DUAL:
                    try:
                        _dp = gen_dual_pred(str(nxt), r.get("algo"), r.get("dim"),
                                            shape1=r.get("dualShape1"), shape2=r.get("dualShape2"))
                        r.pop("predictionError", None)
                    except ValueError as exc:
                        r["predictionError"] = str(exc)
                        continue
                    _k = "%s%s" % (_dp[0], _dp[1])
                    r["dual"] = {"shape1": _dp[0], "shape2": _dp[1],
                                 "p1": _dp[2], "p2": _dp[3]}
                    snap[str(r.get("id"))] = {"kill": _k, "dim": r.get("dim"),
                                              "algo": r.get("algo"),
                                              "dual": dict(r["dual"]),
                                              "dualMark": r.get("dualMark") or "clock",
                                              "dualVal": r.get("dualVal") or "sum"}
                    lines = r.get("lines")
                    if not isinstance(lines, list):
                        lines = []
                        r["lines"] = lines
                    _exist = False
                    for x in lines:
                        if isinstance(x, dict) and str(x.get("issue")) == str(nxt):
                            _exist = True
                            break
                    if not _exist:
                        lines.append({
                            "seq": len(lines) + 1, "issue": str(nxt),
                            "dual": True, "kill_mode": False,
                            "shape1": _dp[0], "shape2": _dp[1],
                            "p1": _dp[2], "p2": _dp[3],
                            "done": False, "hit": None, "exact": None, "sum": None})
                        if len(lines) > 30:
                            del lines[:-30]
                        for i, x in enumerate(lines):
                            try:
                                x["seq"] = i + 1
                            except Exception:
                                pass
                    continue
                k = kill_of(r.get("algo"), r.get("dim"))
                if k:
                    snap[str(r.get("id"))] = {"kill": k, "dim": r.get("dim"),
                                              "algo": r.get("algo")}
                    lines = r.get("lines")
                    if not isinstance(lines, list):
                        lines = []
                        r["lines"] = lines
                    # 该期是否已在列表里（防重复追加）
                    _exist = False
                    for x in lines:
                        if isinstance(x, dict) and str(x.get("issue")) == str(nxt):
                            _exist = True
                            break
                    if not _exist:
                        lines.append({"seq": len(lines) + 1, "issue": str(nxt),
                                      "kill": k, "done": False, "hit": None, "sum": None})
                        # 只保留最近 30 行，防无限增长
                        if len(lines) > 30:
                            del lines[:-30]
                        for i, x in enumerate(lines):
                            try:
                                x["seq"] = i + 1
                            except Exception:
                                pass
            # 即使一个都没取到也记空档，避免每 5 秒重算
            pending[nxt] = {"issue": nxt, "rules": snap, "ts": int(time.time())}
            # 过期档位清理：只保留最近 5 期，防配置无限增长
            for _k in sorted(pending.keys(), key=lambda v: int(v) if str(v).isdigit() else 0)[:-200]:
                pending.pop(_k, None)
            save(d)


    import hashlib
    delivery = st.setdefault("delivery", {})
    forecast = (pending.get(str(nxt)) or {}).get("rules") or {}
    for rule in rules:
        rid = str(rule.get("id"))
        if rid in forecast and float(rule.get("nextOpenAt") or 0) <= time.time():
            text = fmt_msg(rule.get("prefix"), render_lines(rule, fmtk, style, _cfmt))
            publications[rid] = (rule, text)
    for rid, (rule, text) in publications.items():
        digest = hashlib.sha256((str(rule.get("target"))+"\n"+text).encode()).hexdigest()
        previous = delivery.get(rid) or {}
        if previous.get("digest") == digest and previous.get("ok"):
            continue
        if previous.get("digest") == digest and time.time()-float(previous.get("ts") or 0)<30:
            continue
        # Non-blocking delay: persisted due time is stable across polling/restarts.
        delay_ms = int(rule.get("sendDelayMs") or 0)
        schedule = rule.get("sendSchedule") or {}
        if delay_ms > 0:
            if schedule.get("digest") != digest:
                schedule = {"digest":digest, "due":time.time()+delay_ms/1000.0}
                rule["sendSchedule"] = schedule
                changed = True
            if time.time() < float(schedule["due"]):
                continue
        ok, err = _send(tgworker, rule.get("target"), text)
        if ok:
            rule.pop("sendSchedule", None)
        delivery[rid] = {"digest":digest,"ok":bool(ok),"err":err,"ts":time.time()}
        st["sent"] = ([{"issue":str(nxt or st.get("lastIssue") or ""),"ruleId":rid,
                        "text":text,"line":text,"ok":bool(ok),"err":err,"ts":int(time.time())}]
                      + list(st.get("sent") or []))[:200]
        if log:
            log("自动报数合并消息 %s" % ("已发送" if ok else "发送失败："+str(err)), "info" if ok else "warn")
        changed = True
    if changed:
        save(d)


def _draw_valid(draw):
    """占位/未开奖记录不参与判定。"""
    try:
        import bet_store as bs
        return bool(bs._draw_valid(draw))
    except Exception:
        pass
    try:
        nums = [int(draw.get(k)) for k in ("num1", "num2", "num3")]
        s = int(draw.get("sum"))
    except Exception:
        return False
    return all(0 <= x <= 9 for x in nums) and s == sum(nums)


# ---------------------------------------------------------------------------
# 视图 / 提交
# ---------------------------------------------------------------------------
def _algo_options():
    """算法下拉（复用 bet_store：自动档 + 自定义算法，分区块）。"""
    try:
        import bet_store as bs
        return bs._algo_list()
    except Exception:
        return [{"key": "rate100", "label": "近 100 期胜率最高", "group": "auto"},
                {"key": "hitmax", "label": "连胜最高", "group": "auto"},
                {"key": "cold", "label": "冷组回杀", "group": "custom"}]


def _algo_label(key):
    for a in _algo_options():
        if str(a.get("key")) == str(key):
            return a.get("label") or key
    return key


def perm_allowed(username, feature):
    """【mk169】功能特批校验。导入失败时**一律 False**（安全默认）。"""
    try:
        import feature_perm as FP
        return bool(FP.is_allowed(username, feature))
    except Exception:
        return False


def perm_features_of(username):
    try:
        import feature_perm as FP
        return FP.allowed_features(username)
    except Exception:
        return []


def _rule_perm_ok(r, allowed):
    """【mk169】该规则是否被允许使用新功能。

    allowed = 该用户被特批的功能集合
      · dim=group_dual（双组）→ 需要 report_dual
      · restartDelayMin>0（重开间隔）→ 需要 report_restart_delay
    未特批时：**自动降级到老行为**，而不是报错，保证「其他用户保持不变」。
    """
    if str(r.get("dim")) == DIM_DUAL and "report_dual" not in allowed:
        r["dim"] = "group_combo"
        r["dual"] = None
        r["dualMode"] = ""
    try:
        _d = int(r.get("restartDelayMin") or 0)
    except Exception:
        _d = 0
    if _d > 0 and "report_restart_delay" not in allowed:
        r["restartDelayMin"] = 0
        r["nextOpenAt"] = None
    return r


def view(with_preview=True, perms=None):
    """组装报数页数据。

    【mk169 权限】perms = 当前用户被特批的功能集合（None/[] = 什么都没特批）。
      - 未特批 → **不下发**双组/重开间隔相关的选项与字段，前端自然看不到入口
      - 已特批 → 正常下发
    注意：这只影响「新功能的入口」，Bug 修复（期号、前两期样式）对**所有用户**生效，
    不受这里影响。
    """
    _allow = list(perms or [])
    _p_dual = "report_dual" in _allow
    _p_delay = "report_restart_delay" in _allow
    d = load()
    st = d.get("state") or _blank_state()
    style = d.get("issueStyle") or "full"
    # 【mk167】播报格式模板
    fmtk = d.get("fmtStyle") if d.get("fmtStyle") in FMT_RESULT else FMT_DEFAULT
    _cfmt = d.get("format") if isinstance(d.get("format"), dict) else None
    fmt_sample = ""
    try:
        _r0 = (d.get("rules") or [{}])[0]
        _demo = {"lines": [
            {"seq": 1, "kill": "大单", "done": True, "hit": True, "sum": 15},
            {"seq": 2, "kill": "大双", "done": True, "hit": False, "sum": 11},
            {"seq": 3, "kill": "小双", "done": False, "hit": None, "sum": None},
        ]}
        if _r0.get("dim") == DIM_DUAL and _p_dual:
            _demo = {"dualMark": _r0.get("dualMark"), "lines": [
                {"seq":15,"dual":True,"shape1":"大单","shape2":"小单","p1":15,"p2":13,"done":True,"hit":True,"sum":11},
                {"seq":16,"dual":True,"shape1":"大双","shape2":"小双","p1":16,"p2":12,"done":True,"hit":False,"sum":8},
                {"seq":17,"dual":True,"shape1":"大单","shape2":"小双","p1":15,"p2":12,"done":True,"hit":True,"exact":True,"sum":12}]}
        fmt_sample = render_lines(_demo, fmtk, None, d.get("format"))
    except Exception:
        pass
    # 【mk164】预览期号只取一次。
    #   原来在 for 循环里对每条规则都调一次 _peek_issue()，每条都是一次真实上游
    #   请求（timeout=5）。规则一多、上游一慢，GET /api/report 就会慢到前端超时
    #   → 页面显示不出来 / 保存后回显失败。
    nxt_issue = _peek_issue() if with_preview else "--"
    rows = []
    for r in (d.get("rules") or []):
        k = None
        detail = {}
        dual_preview = ""
        if str(r.get("dim")) == DIM_DUAL and _p_dual:
            try:
                dp = gen_dual_pred(str(nxt_issue), r.get("algo"), r.get("dim"),
                                   shape1=r.get("dualShape1"), shape2=r.get("dualShape2"))
                dual_preview = fmt_dual_row(int(r.get("round") or 0) + 1, *dp)
            except ValueError as exc:
                dual_preview = str(exc)
        if with_preview and str(r.get("dim")) != DIM_DUAL:
            k = kill_of(r.get("algo"), r.get("dim"), detail)
        # 【mk164】展示用轮次：重启已把 round 归零，但下一期其实就是新一轮第 1 期，
        #   直接显示 0 会让人以为「没生效」。这里给出展示值（不落盘）。
        _mr = int(r.get("maxRounds") or 0)
        _rd = int(r.get("round") or 0)
        rows.append({
            "id": r.get("id"),
            "enabled": bool(r.get("enabled")),
            "dim": r.get("dim"),
            "dimLabel": DIM_LABEL.get(r.get("dim"), r.get("dim")),
            "algo": r.get("algo"),
            "algoLabel": _algo_label(r.get("algo")),
            "prefix": r.get("prefix") or "",
            "target": r.get("target") or "",
            "name": r.get("name") or "",
            "avatar": r.get("avatar") or "",
            "killed": k,
            "willReport": dual_preview or (fmt_pending_line(nxt_issue, k, style, fmtk) if k else ""),
            "picked": detail or None,
            # 【mk168】本轮累积战绩（整段文本 + 结构化行，页面直接显示）
            "linesText": render_lines(r, fmtk, style, d.get("format")),
            "sendDelayMs": int(r.get("sendDelayMs") or 0),
            "sendDueAt": (r.get("sendSchedule") or {}).get("due"),
            "deliveryError": ((st.get("delivery") or {}).get(str(r.get("id"))) or {}).get("err") or r.get("predictionError") or "",

            "lines": [dict(x) for x in (r.get("lines") or []) if isinstance(x, dict)],
            # 【mk163】自动重启状态
            "maxRounds": _mr,
            "restartOnTwoLose": bool(r.get("restartOnTwoLose")),
            # 【mk408】连输几局就重开（0=关闭），前端用它渲染数字输入框
            "loseRestart": _lose_restart_of(r),
            "round": _rd,
            "nextRound": 1 if (_mr > 0 and _rd == 0) else _rd + 1,
            "loseStreak": int(r.get("loseStreak") or 0),
            # 【mk490】连胜计数 + 邮件提醒阈值
            "winStreak": int(r.get("winStreak") or 0),
            "winAlertAt": int(r.get("winAlertAt") or 0),
            "winAlertSent": int(r.get("winAlertSent") or 0),
            "restarts": int(r.get("restarts") or 0),
            "roundStartAt": r.get("roundStartAt"),
            # 【mk169】双组 + 重开间隔（**仅特批用户下发**）
            #   未特批时给空值，前端不会渲染出这两块控件；
            #   后端 tick() 里也会按权限二次降级，双保险。
            "dualMode": (r.get("dualMode") or "") if _p_dual else "",
            "dualShape1": (r.get("dualShape1") or "") if _p_dual else "",
            "dualShape2": (r.get("dualShape2") or "") if _p_dual else "",
            "dualMark": (r.get("dualMark") or "clock") if _p_dual else "",
            "dualVal": (r.get("dualVal") or "sum") if _p_dual else "",
            "restartDelayMin": (int(r.get("restartDelayMin") or 0) if _p_delay else 0),
            "nextOpenAt": (r.get("nextOpenAt") if _p_delay else None),
            "nextOpenIn": ((max(0, int(r.get("nextOpenAt")) - int(time.time()))
                            if r.get("nextOpenAt") else 0) if _p_delay else 0),
            # 该规则是不是「双组」形态（前端显示预览用）
            "isDual": str(r.get("dim")) == DIM_DUAL and _p_dual,
            "dualPreview": dual_preview,
        })
    pend = []
    for k, v in (st.get("pending") or {}).items():
        pend.append({"issue": k, "ts": (v or {}).get("ts"),
                     "rules": [dict(rid=rid, **(val or {}))
                               for rid, val in ((v or {}).get("rules") or {}).items()]})
    return {
        "enabled": bool(d.get("enabled")),
        "issueStyle": style,
        "fmtStyle": fmtk,
        "fmtSample": fmt_sample,
        "fmtOptions": [{"key": a, "label": b} for a, b in FMT_OPTIONS],
        # 【mk380】格式自定义：全部格式 + 预设 + 占位符说明
        "customFormat": merge_format(d.get("format")),
        "formatPresets": [
            {"key": p["key"], "label": p["label"], "fmt": p["fmt"]}
            for p in FORMAT_PRESETS
        ],
        "formatTokens": list(FMT_TOKENS),
        "formatTokenHelp": FORMAT_TOKEN_HELP,
        "upstream": _upstream_state(),
        "rules": rows,
        # 【mk382】杀组维度永久锁定为「杀组合」：只下发这一项，
        #   前端下拉里因此只有「杀组合」可选（不是 disabled，而是根本没有别的项）。
        "dims": [{"key": a, "label": b} for a, b in LOCKED_DIMS],
        "dimLocked": True,
        "dimLockedLabel": DIM_LABEL.get(LOCK_DIM, LOCK_DIM),
        "issueStyles": [{"key": a, "label": b} for a, b in ISSUE_STYLES],
        "maxRoundOptions": [{"key": a, "label": b} for a, b in MAX_ROUND_OPTIONS],
        # 【mk407】最大报数改成用户填数字，这里把上限一起下发，前端据此做输入校验
        "maxRoundsLimit": MAX_ROUNDS_LIMIT,
        # 【mk169】以下四项只对特批用户下发
        "restartDelayOptions": ([{"key": a, "label": b} for a, b in RESTART_DELAY_OPTIONS]
                                if _p_delay else []),
        "dualDims": ([{"key": DIM_DUAL, "label": "双组（带预测和值）"}] if _p_dual else []),
        "dualShapes": (DUAL_SHAPES if _p_dual else []),
        "dualMarks": ([{"key": "clock", "label": "🕰️（钟）"}, {"key": "cjk", "label": "🀄（红中）"}]
                      if _p_dual else []),
        "dualVals": ([{"key": "sum", "label": "实际开奖和值"}]
                     if _p_dual else []),
        # 【mk169】明确把「本用户有没有这两个功能」告诉前端，前端据此决定显不显示
        # 【mk490/491】邮件提醒（每用户独立）
        "mentionAlert": bool(d.get("mentionAlert")),
        "alertReport": bool(d.get("alertReport")),
        "notifyEmail": str(d.get("notifyEmail") or ""),
        "perms": {"report_dual": _p_dual, "report_restart_delay": _p_delay},
        "permList": _allow,
        "algos": _algo_options(),
        "state": {
            "count": int(st.get("count") or 0),
            "restarts": int(st.get("restarts") or 0),
            "lastIssue": st.get("lastIssue"),
            "pending": pend,
            "history": list(st.get("sent") or [])[:40],
            "restartLog": list(st.get("restartLog") or [])[:20],
        },
    }


_PEEK_CACHE = {"ts": 0.0, "issue": None}


def _upstream_state():
    """【mk167】把开奖源熔断状态透给页面，让用户知道「在等上游」而不是卡死。"""
    try:
        import sys as _s
        _root = os.path.dirname(HERE)
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import pc28_source as _ps
        state = _ps.fail_state()
        return state
    except Exception:
        return {}


def _peek_issue():
    """预览用的下一期期号（取 pc28，失败返回 '--'）。

    【mk164】加进程级缓存（8 秒）。
    原因：view() 在「每次读取、每次保存」都会调用本函数，而它内部是一次
    真实上游请求（timeout=5）。上游一慢，POST /api/report 就会拖到 5 秒以上，
    前端 backendTimeout=12 秒一旦被撞上就提示「保存失败」——这就是
    「保存配置时常保存不了」的后端成因之一。
    预览期号允许有几秒误差，缓存不影响播报正确性（播报走 tick，不用本函数）。
    """
    now = time.time()
    try:
        # 【mk351】缓存从 8 秒放宽到 30 秒。
        #   预览期号只是「下一期几号」，30 秒内不会变（一期 210 秒），
        #   而每次未命中都要打一次上游（上游建连偶发 5~8 秒），
        #   这就是「自动报数页一打开要转好几秒」的原因。
        if _PEEK_CACHE.get("issue") and (now - float(_PEEK_CACHE.get("ts") or 0)) < 30.0:
            return _PEEK_CACHE["issue"]
    except Exception:
        pass
    got = None
    _root = os.path.dirname(HERE)
    try:
        import sys as _s
        if _root not in _s.path:
            _s.path.insert(0, _root)
        import pc28_source as _ps

        # 【mk351】优先用「本地快照外推」，完全不联网。
        #   任何一次成功取到开奖（tick / 报数 / 采集线程都会取）都会刷新快照，
        #   快照按 210 秒周期外推就能得到下一期期号，精度足够（误差 < 1 期）。
        #   这样页面刷新不再等上游，常态 0 延迟。
        try:
            _ei, _el = _ps._extrapolate()
            if _ei:
                got = str(_ei)
        except Exception:
            got = None

        # 快照不可用（进程刚起、从未成功取过）才真的打一次上游
        if not got:
            _nxt, _left = _ps.get_next_issue_info("jnd28", timeout=4)
            if _nxt:
                got = str(_nxt)
    except Exception:
        got = None
    if got:
        _PEEK_CACHE["ts"] = now
        _PEEK_CACHE["issue"] = got
        return got
    if _LAST_FETCH.get("nxt") and time.time()-float(_LAST_FETCH.get("ts") or 0) < 15:
        return str(_LAST_FETCH["nxt"])
    return "--"


def _apply_body_impl(body, perms=None):
    """页面提交：覆盖 enabled / issueStyle / rules。返回 (ok, msg, view)。

    【mk169 权限】perms = 当前用户被特批的功能集合。
      未特批时对每条规则做**静默降级**（double 保险，api.py 侧已先过滤一次）：
        · dim=group_dual → group_combo（否则会报「未知杀组维度」，那是报错不是降级）
        · restartDelayMin → 0
      老功能（6 个杀组维度、期号样式、消息格式、最多期数、两连挂重启）不受影响。
    """
    _allow = list(perms or [])
    if not isinstance(body, dict):
        return False, "参数错误", view(perms=_allow)
    d = load()
    if "enabled" in body:
        d["enabled"] = bool(body["enabled"])
    if body.get("issueStyle") in ("full", "tail3", "tail2"):
        d["issueStyle"] = body["issueStyle"]
    # 【mk490/491】邮件提醒：三个顶层字段（每用户独立）
    if "mentionAlert" in body:
        d["mentionAlert"] = bool(body["mentionAlert"])
    if "alertReport" in body:
        d["alertReport"] = bool(body["alertReport"])
    if "notifyEmail" in body:
        _em = str(body["notifyEmail"] or "").strip()[:120]
        # 简单邮箱格式校验，明显不对就不存（避免用户填错还以为是系统问题）
        if _em and ("@" not in _em or "." not in _em.split("@")[-1]):
            return False, "邮箱格式不对：%s" % _em, view(perms=_allow)
        d["notifyEmail"] = _em
    # 【mk167】播报格式模板
    if body.get("fmtStyle") in FMT_RESULT:
        d["fmtStyle"] = body["fmtStyle"]
    # 【mk380】全部格式自定义（期号/中奖/挂/杀组）
    if isinstance(body.get("format"), dict):
        _newfmt = merge_format(body["format"])
        # 校验模板占位符，写错了要明确告知，不要静默失效
        _bad = []
        for _k in ("hit", "miss", "exact", "pending", "pendingDual",
                   "pendingKillPred", "killPred"):
            _bad.extend(fmt_check_tokens(_newfmt.get(_k)))
        if _bad:
            return False, "格式里有未知占位符：%s" % ", ".join(sorted(set(_bad))), view(perms=_allow)
        d["format"] = _newfmt
        # 期号格式同步到老字段，保证兼容
        _im = str((_newfmt.get("issue") or {}).get("mode") or "tail2")
        if _im in ("full", "tail3", "tail2"):
            d["issueStyle"] = _im
    rs = body.get("rules")
    if isinstance(rs, list):
        if len(rs) > MAX_RULES:
            return False, "最多 %d 条报数规则" % MAX_RULES, view(perms=_allow)
        out = []
        for i, r in enumerate(rs):
            if not isinstance(r, dict):
                continue
            # 【mk169 权限】未特批 → 新功能字段先清掉，走老逻辑（静默降级）
            _p_dual = "report_dual" in _allow
            _p_delay = "report_restart_delay" in _allow
            if not _p_dual:
                r = dict(r)
                r["dim"] = "group_combo" if str(r.get("dim")) == DIM_DUAL else r.get("dim")
                r.pop("dualMode", None)
                r.pop("dualMark", None)
                r.pop("dualVal", None)
            if not _p_delay:
                r = dict(r)
                r["restartDelayMin"] = 0
            b = _blank_rule(i + 1)
            try:
                b["id"] = int(r.get("id") or (i + 1))
            except Exception:
                b["id"] = i + 1
            b["enabled"] = bool(r.get("enabled", True))
            dim = str(r.get("dim") or LOCK_DIM)
            if dim not in DIM_LABEL and not (_p_dual and dim == DIM_DUAL):
                return False, "第 %d 条：未知杀组维度「%s」" % (i + 1, dim), view(perms=_allow)
            # 【mk382】杀组维度永久锁定：无论前端传什么，一律改回「杀组合」
            b["dim"] = LOCK_DIM
            b["algo"] = str(r.get("algo") or "rate100")
            b["prefix"] = str(r.get("prefix") or "")[:500]
            b["target"] = str(r.get("target") or "").strip()
            b["name"] = str(r.get("name") or "")
            b["avatar"] = str(r.get("avatar") or "")
            b["tg_id"] = r.get("tg_id")
            # 【mk163】自动重启配置（保留服务器侧计数，避免前端覆盖丢状态）
            try:
                b["maxRounds"] = max(0, min(MAX_ROUNDS_LIMIT, int(r.get("maxRounds") or 0)))
            except Exception:
                b["maxRounds"] = 0
            b["restartOnTwoLose"] = bool(r.get("restartOnTwoLose"))
            # 【mk408】连输几局重开：前端传数字就存数字；传老布尔就迁移成 2
            try:
                _lr = int(r.get("loseRestart") or 0)
            except Exception:
                _lr = 0
            _lr = max(0, min(LOSE_RESTART_LIMIT, _lr))
            if _lr == 0 and b["restartOnTwoLose"]:
                _lr = 2
            b["loseRestart"] = _lr
            # 【mk490】连胜邮件提醒阈值（0~20）
            try:
                _wa = int(r.get("winAlertAt") or 0)
            except Exception:
                _wa = 0
            b["winAlertAt"] = max(0, min(20, _wa))
            b["restartOnTwoLose"] = _lr > 0
            # 【mk169】双组 + 重开延迟字段
            try:
                b["sendDelayMs"] = max(0, min(120000, int(r.get("sendDelayMs") or 0)))
            except (TypeError, ValueError):
                return False, "发送延迟必须是0～120000的整数毫秒", view(perms=_allow)
            b["dualMode"] = str(r.get("dualMode") or "")
            # 【mk169】页面可选的两个形态（留空=随机，同一期稳定）
            b["dualShape1"] = str(r.get("dualShape1") or "")[:8]
            b["dualShape2"] = str(r.get("dualShape2") or "")[:8]
            b["dualMark"] = "cjk" if str(r.get("dualMark") or "") == "cjk" else "clock"
            b["dualVal"] = "sum"
            try:
                b["restartDelayMin"] = max(0, min(1440, int(r.get("restartDelayMin") or 0)))
            except Exception:
                b["restartDelayMin"] = 0
            b["nextOpenAt"] = None
            b["dual"] = None
            _old = _find_rule(d, b["id"])
            for _k in ("round", "loseStreak", "restarts", "roundStartAt", "lines", "archivedRounds",
                       "nextOpenAt", "sendSchedule"):
                if _old is not None and _k in _old:
                    b[_k] = _old.get(_k)
                elif _k in r:
                    b[_k] = r.get(_k)
            if _old is not None and ((_old.get("dim") == DIM_DUAL) != (dim == DIM_DUAL)):
                b["archivedRounds"] = list(_old.get("archivedRounds") or [])
                if _old.get("lines"):
                    b["archivedRounds"].append({"dim": _old.get("dim"), "lines": _old.get("lines"), "ts": time.time()})
                b["lines"] = []
                b["round"] = 0
                b["loseStreak"] = 0
                for pending in (d.get("state", {}).get("pending") or {}).values():
                    (pending.get("rules") or {}).pop(str(b["id"]), None)
            elif _old is not None and _old.get("archivedRounds"):
                b["archivedRounds"] = _old["archivedRounds"]
            if not b["target"]:
                return False, "第 %d 条：请填写目标群" % (i + 1), view(perms=_allow)
            out.append(b)
        if out:
            d["rules"] = out
    save(d)
    return True, "已保存", view(perms=_allow)


def apply_body(body, perms=None):
    """页面保存入口（加锁版）。

    【2026-11-21 修】原实现没有加锁，会和每 5 秒一次的 tick() 抢写：
        tick 先 load() 拿到旧快照 → 用户保存 → tick 再 save(旧快照)
        → 用户填的 notifyEmail / alertReport / mentionAlert 被覆盖回空。

    实测现象：邮箱填好、点保存、提示成功，一刷新就变回空的。

    这里用 _TICK_LOCK 把整段 load→改→save 保护起来，
    和 tick() / clear_round() 互斥。RLock 可重入，不会死锁。
    """
    with _TICK_LOCK:
        return _apply_body_impl(body, perms=perms)


def clear_round(rule_id):
    """Clear only the authenticated user's chosen rule, preserving its configuration."""
    with _TICK_LOCK:
        d = load()
        rule = _find_rule(d, rule_id)
        if rule is None:
            return False, "规则不存在"
        rid = str(rule_id)
        for key,value in {"lines":[],"round":0,"loseStreak":0,"roundStartAt":None,
                          "nextOpenAt":None,"dual":None}.items():
            rule[key] = value
        rule.pop("predictionError", None)
        rule.pop("sendSchedule", None)
        state = d.setdefault("state", _blank_state())
        for issue,item in list((state.get("pending") or {}).items()):
            (item.get("rules") or {}).pop(rid, None)
            if not item.get("rules"):
                state["pending"].pop(issue, None)
        (state.get("delivery") or {}).pop(rid, None)
        save(d)
    return True, "本轮战绩已清除，从真实下一期重新开始"

def reset():
    d = load()
    st = _blank_state()
    d["state"] = st
    save(d)
    # 【mk163】清掉进程级开奖缓存，避免刚重置就用上旧期数据
    try:
        _LAST_FETCH["ts"] = 0.0
        _LAST_FETCH["nxt"] = None
        _LAST_FETCH["hist"] = None
    except Exception:
        pass
    return d