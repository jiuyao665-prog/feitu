# -*- coding: utf-8 -*-
"""ai_filter.py —— 群消息过滤器

2026-11-21 重写要点（F 系列修复的配套）：
  G1【严重】原 is_algo_record 用 `\b` 匹配中文边界，Python 的 \b 只认
            [A-Za-z0-9_]，中文字符之间根本没有 word boundary，
            所以 "杀大双" "防小单" 这类规则在中文串里实际匹配不到，
            只有紧跟英文/数字时才会命中 → 算法战绩大量漏进上下文。
            改用显式中文前后视断言。
  G2【严重】原 is_broadcast 只认「期播报」等固定词，业务群实际播报长这样：
            「🎲3509088期 开奖 2+2+0=4 小双」这类没有"期播报"字样的行。
            改为「期号 + 和值/组合」的结构化识别。
  G3【中】新增 is_recruit（拉客话术），原来靠 prompt 提醒，实际仍会污染上下文。
  G4【中】新增 is_real_chat 供 worker 判断"这条值不值得调 AI"，避免因为
            一条 "6" 就花钱请求一次大模型。
"""
import re


def is_broadcast(t):
    """开奖播报：期号 + 数字和值/组合的组合形态。"""
    s = t or ""
    if re.search(r"(期播报|开奖结果|下期开奖|投注成功|余额：|组合：|特征：|龙虎：|边数：)", s):
        return True
    # 结构化：3509088期 开 2+2+0=4 小双
    if re.search(r"\d{5,8}\s*期", s) and re.search(r"(\d\s*[+=]\s*){2,}|\d{1,2}\s*[大小单双]", s):
        return True
    # 纯和值+组合播报，例如 "2+2+0=4 小双 🎲"
    if re.search(r"\d\s*\+\s*\d\s*\+\s*\d\s*=\s*\d+", s):
        return True
    return False


def is_system(t):
    return bool(re.search(
        r"(签到成功|已封禁|已加积分|余额不足|当前剩余|完成验证|申请注单|"
        r"邀请\d+人|禁止发言|已加入群|撤回了一条消息)", t))


def is_algo_record(t):
    """算法战绩行。

    G1：不用 \\b（对中文无效），改用前后视断言。
    """
    s = t or ""

    # 「92期杀小双」「71期.小单小双」这类期号 + 组合
    if re.search(r"\d{1,4}\s*[.、。期]?\s*(杀|防|出|开)?\s*"
                 r"(大双|大单|小双|小单|大|小|单|双)", s):
        # 但必须含算法语境词，否则会把「这把开大」这种真人话误杀
        if re.search(r"(杀|防|组|期|算法|公式|规律|走势)", s):
            return True

    if re.search(r"(杀大双|杀大单|杀小双|杀小单|杀组|杀单|杀双)", s):
        return True
    if re.search(r"(防大双|防小单|防大单|防小双)", s):
        return True

    # 算法作者名开头
    if re.match(r"^(冷面杀手|龙王|计算机|双组高手|万金|何以解忧|蛋蛋|"
                r"奶噜彩|孤影|无情|杀手|师傅|导师|大佬|老李|阿星|小马)", s):
        if re.search(r"(\d|[大小单双]|期)", s):
            return True

    # 密集的连中战绩： 中中中中 / 连中6 / 6中6
    if re.search(r"(连中\s*\d+|中{3,}|\d+\s*中\s*\d+)", s):
        return True

    return False


def is_recruit(t):
    """G3：拉客/代打/收人。"""
    return bool(re.search(
        r"(带人|带老板|跟单|收人|招人|上车|分成|返水|日入|躺赚|"
        r"加我|私我|私聊|飞机|企鹅|扣扣|vx|wx|威信|薇信|v信|"
        r"进群|加群|内部群|计划群|包赔|包赢|稳赚|必赢|保底|"
        r"t\.me/|@[A-Za-z0-9_]{5,})", t or "", re.I))


def is_noise(t):
    s = (t or "").strip()
    if not s:
        return True
    if t.count("\n") >= 4:
        return True
    if len(s) >= 4 and len(set(s)) == 1:
        return True
    return False


def classify(text, is_service=False):
    if is_service:
        return "服务"
    t = (text or "")
    if is_noise(t):
        return "噪声"
    if is_broadcast(t):
        return "开奖播报"
    if is_system(t):
        return "系统提示"
    if is_algo_record(t):
        return "算法战绩"
    if is_recruit(t):
        return "拉客广告"
    return None


def is_usable(text, is_service=False):
    """能被送入上下文 / 能被 AI 回复候选。"""
    return classify(text, is_service) is None


def is_real_chat(text):
    """G4：够不够"值得让 AI 看一眼"。

    比 is_usable 更严一点：过短、纯数字、纯表情的放行但不值得调用 AI。
    返回 (usable, worth_ai)
    """
    if not is_usable(text):
        return False, False
    s = (text or "").strip()
    if len(s) <= 3:
        return True, False
    if re.fullmatch(r"[\d\s.。，,!！?？~～😀-🙏🀄🍉✅❌🔴]+", s):
        return True, False
    return True, True


def clean_messages(msgs, text_key="text", svc_key="svc"):
    return [m for m in (msgs or [])
            if is_usable(m.get(text_key, ""), bool(m.get(svc_key)))]