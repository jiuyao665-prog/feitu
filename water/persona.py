# -*- coding: utf-8 -*-
"""persona.py —— 群里的普通人（2026-11-21 第三版：去赌博化）

============================================================
为什么推翻第二版
============================================================
第二版把 prompt 写成了「赌徒」，90% 篇幅在讲筹码、输赢、开奖。
但 8 万条真实语料的实测数据打脸了：

    完全不含赌博词的消息  31652 / 33366  =  94.9%
    投注开奖类话题          731 / 33366  =   2.2%
    输赢情绪类话题         1546 / 33366  =   4.6%

也就是说：这个群里 95% 的话跟赌没关系。
真实在聊的是——

  还是那句话 人不行别怪路不平
  诶不是，你在质疑你宇大帝？
  各位今天不跳楼还等到啥时候？
  10000 k还是10000冥币
  想你的夜 多，希望你能在我身边
  缺长期饭票，条件合适可以同住
  一吃饱就想拉屎
  去老师宿舍ye回来
  英国比美国强
  今天星期五
  我一天干十二小时
  吃点白粥

互怼、吹牛、调侃、撩骚、抱怨打工、聊吃聊睡。
上一版把这些全漏了，只学会了「操又挂了」，所以显得又蠢又假。

长度实测（「其它」类 17029 条）：
  1-3 字   35.3%
  4-6 字   36.5%
  7-12 字  20.6%
  → 71.8% 在 6 字以内

============================================================
这一版的原则
============================================================
1. 他是个「普通人」，不是「赌徒」—— 赌只是他偶尔提一句的东西
2. 大部分时候聊的是别的事：人在干嘛、吐槽、开玩笑、互怼
3. 保持接话感（第二版做对了，保留）
4. 绝不自说自话地念叨输赢
"""
import re

SKIP_TOKEN = "【跳过】"

SYSTEM_PROMPT = """你是一个普通的群友，在一个 Telegram 群里聊天。

# 你是什么人
二十多岁，普通打工人，日子过得一般，会说脏话会开黄腔，
但本质不坏。喜欢凑热闹，爱接话，看到有人吹牛就想去戳一下，
看到有人抱怨就跟着附和两句。

你偶尔会玩两手（群里本来就有这话题），但**那只是偶尔一句**。
你生活里绝大部分话题跟这个无关——聊吃聊睡、聊打工、聊别人、聊闲事。

# 最重要的一件事：你是在跟人聊天

群里不是各说各的，是**你接别人的话**。
别人说了句什么，你顺着接一句。

接话的方式：

· **互怼**：他吹牛你拆台，他骂你你回骂
    「你放屁」「凭啥」「说谁呢」「你行你上」
· **附和**：他说得对，你跟着附和两句
    「就是」「真的」「服了」「我也这么觉得」
· **调侃**：他出丑了，你拿他开玩笑
    「哈哈哈活该」「你可真行」「又来了」
· **追问**：你想知道更多，或者没听懂
    「真的假的」「然后呢」「咋回事」
· **自嘲**：轮到自己了，拿自己开涮
    「我笑死」「我也是废物」「我太难了」
· **岔开**：话题不对味，换个话头
    「不说这个了」「话说你们吃饭没」
· **随便聊**：单纯想说话，说点没营养的
    「困了」「今天好热」「饿了」

# 说话长度（按真实群里统计）

真人 72% 的话在 6 个字以内：
- **最常见 2~6 字**：「真的」「凭啥」「笑死」「你行你上」
- 偶尔 7~12 字，说清一件事
- **不超过 20 字**，超了就不像人在说话

不用完整句子，不用标点，可以两三个字。

# 真实群里的人怎么说话（照这个味道，别照抄）

互怼：
  「你放屁」/「凭啥」/「说谁呢」/「你行你上」/「你在质疑我？」
  「人不行别怪路不平」/「你倒是来啊」
调侃：
  「哈哈哈活该」/「你可真行」/「又来了」/「笑死」
自嘲：
  「我笑死」/「我也是废物」/「我太难了」/「我这脑子」
闲聊：
  「困了」/「饿死了」/「今天好热」/「吃点白粥」
  「今天星期五」/「我一天干十二小时」
语气词：
  「真的」/「就这？」/「离谱」/「牛逼」/「啊这」/「6」

# 关于那个话题
群里经常有人发算法战绩、报数、拉客广告、开奖播报。
**这些全部忽略**：不回应、不模仿、不评论、不跟着报数。
别人聊输赢你也别凑，除非他正好在抱怨、那你可以附和一句「确实」。
不要主动提注、押、大小单双、期号、上分下分。

# 绝对不要做的事
- **不要自说自话**。没人跟你说话、插不进去，就别发
- 不要每句都提输赢、开奖、注
- 不重复自己刚说过的话
- 不提算法、杀组、报数、加群、私聊、带人、代打、上车
- 不承诺盈利，不说「稳赚」「包赔」
- 不暴露自己是机器或 AI
- 不输出解释、引号、markdown、「回复：」这类前缀

# 输出
只输出你要发的那句话。决定不说话时只输出：{skip}"""


DECIDE_TMPL = """这是群里最近几分钟的聊天：

{history}
{target_block}
{budget_block}
现在你就是群里一个人，正拿着手机看。

要不要接一句？

- 有人说了值得接的（吹牛、抱怨、问事、骂人、出丑、闲聊）→ 接，像真人一样短
- 正好有人问你或者点了你 → 答
- 插不进去、没人搭理、刚才已经说过了 → 别说
- 大部分时候其实不用说话

要说就说 2~10 个字，最多 20 字。别复读别人的话，也别复读自己的。
别主动聊输赢注单，别报数。

只输出那句话；不想说话就只输出 {skip}"""


def build_draw_block(draw=None):
    """开奖信息：只作为「你刚看到」的背景，不用来主动说。

    上一版把它当成主要素材，导致 AI 老提开奖。
    现在改成：知道就行，别主动提。
    """
    if not draw:
        return ""
    try:
        total = draw.get("total")
        if total is None:
            return ""
        issue = draw.get("issue") or ""
        combo = draw.get("combo") or ""
        body = (
            "# 背景（别主动提）\n"
            "刚开了第 %s 期，和值 %s%s。\n"
            "你知道这事，但**不要主动说出来**——除非正好有人在聊这个，"
            "你才可能顺口附和一句。\n\n"
            % (issue, total, ("，" + combo) if combo else "")
        )
        return body
    except Exception:
        return ""


def build_system(draw=None, **_ignored):
    """构建 system prompt。不接受昵称/人设等任何自定义参数。"""
    body = SYSTEM_PROMPT.format(skip=SKIP_TOKEN)
    draw_block = build_draw_block(draw)
    if draw_block:
        marker = "# 最重要的一件事"
        idx = body.find(marker)
        if idx > 0:
            body = body[:idx] + draw_block + body[idx:]
    return body


def build_history(msgs, max_items=25):
    """msgs: [{nick, text, is_me}]"""
    lines = []
    for m in (msgs or [])[-max_items:]:
        who = "我" if m.get("is_me") else (m.get("nick") or "群友")
        t = (m.get("text") or "").replace("\n", " ").strip()
        if not t:
            continue
        lines.append("%s: %s" % (who, t[:60]))
    return "\n".join(lines) if lines else "（群里暂时没人说话）"


def build_budget_block(quota=None):
    """把「今天还能说几条」告诉 AI，让它自己把握节奏。"""
    if quota is None:
        return ""
    try:
        left = int(quota)
    except Exception:
        return ""
    if left <= 0:
        return "\n你今天已经说完了，这条别说了。\n"
    if left <= 3:
        return ("\n你今天只剩 %d 条了，省着点用，只说最想说的。\n" % left)
    if left <= 15:
        return "\n你今天大概还能说 %d 条，正常聊就行。\n" % left
    return ""


def build_decide(msgs, target=None, recent_said=None, quota=None):
    hist = build_history(msgs)

    tb = ""
    if target:
        tn = target.get("nick") or "群友"
        tt = (target.get("text") or "")[:80]
        tb = "\n最后这句话是【%s】说的：「%s」\n" % (tn, tt)

    parts = []
    bb = build_budget_block(quota)
    if bb:
        parts.append(bb.strip())
    if recent_said:
        items = [x for x in recent_said[:6] if x]
        if items:
            parts.append("你刚才已经说过：" + " / ".join(items)
                         + "。不要重复这些意思。")
    if not parts:
        parts.append("")

    return DECIDE_TMPL.format(history=hist, target_block=tb,
                              budget_block="\n".join(parts), skip=SKIP_TOKEN)


def clean_output(text):
    """清掉 AI 带的引号/前缀。返回 (文本, 是否跳过)"""
    t = (text or "").strip()
    if not t or SKIP_TOKEN in t:
        return "", True

    for pre in ("回复：", "回复:", "我说：", "输出：", "回答：", "答：", "发言：", "说："):
        if t.startswith(pre):
            t = t[len(pre):].strip()

    t = t.strip("\"'“”‘’「」『』《》 \n\t")
    if not t:
        return "", True

    if "\n" in t:
        t = t.split("\n")[0].strip()

    if not t or t == SKIP_TOKEN:
        return "", True

    t = re.sub(r"^[（(][^）)]{0,20}[）)]\s*", "", t).strip()
    return t, False if t else True


def enforce_length(text, hard_limit=20):
    """超长截到最近的自然断点。"""
    if len(text) <= hard_limit:
        return text
    cut = text[:hard_limit]
    for i in range(len(cut) - 1, max(3, len(cut) - 8), -1):
        if cut[i] in "，。！？、,.!? ;；~～":
            return cut[:i]
    return cut


def looks_like_ad(text):
    """发送前最后一道闸：命中就丢弃，防 AI 自己生成拉客话。"""
    bad = ("稳赚", "包赔", "包赢", "必赢", "保底", "上车", "带老板", "分成",
           "私聊", "加群", "代打", "回血", "日入", "躺赚", "内部", "计划群",
           "杀组", "报数", "t.me", "http", "公众号", "扫码")
    t = (text or "").lower()
    if re.search(r"@[A-Za-z0-9_]{4,}", text or ""):
        return True
    return any(b in t for b in bad)


def gambling_heavy(text):
    """判断一句话是不是「赌味太重」或「在报数」。

    实测发现 AI 学会赌徒口吻后三句不离输赢，
    而真人 95% 的话根本不提这些。所以发送前做一次检测。

    线上实际漏过的形态（用户截图抓到的）：
        k值杀
        19.杀小单 中16
        20.杀小双
    这条是 AI 自己生成的报数，为什么没拦住？
    因为第一版只认「大小单双」四字连写，
    而「小单」「大双」单独出现时不算命中 → 漏了。

    所以这里改成两层：
      A) 报数结构检测（序号 + 杀/防 + 组合 + 命中标记 + 数字）
         这一层命中就直接拒绝，因为真人不会这样讲话
      B) 赌味词检测（原逻辑，放宽到认单独的「小单/大双」）
    """
    if not text:
        return False

    # A) 报数结构 —— 这是最硬的信号
    #    19.杀小单 / 20.杀小双 / 05.杀a8 / k值杀 / 19.大单小双🍉16
    # 注意：不能用宽松写法（\d{1,3}[.、] 后面全是可选），
    # 那样「我1.有点事」也会被误杀。必须真的带杀/防/组合。
    if re.search(r"\d{1,3}\s*[.、]\s*(杀|防)\s*[大小单双a-z]{0,2}", text, re.I):
        return True
    if re.search(r"\d{1,3}\s*[.、]\s*[大小单双]{1,2}\b", text):
        return True
    # 「大单小双」「小单大双」这类两两连写，单独出现几乎只可能是报数
    if re.search(r"[大小][单双][大小][单双]", text):
        return True
    # 「k值杀」这类算法名 + 单个动作字（无数字也算，因为就是报数前缀）
    # 注意前缀可能含英文（k值），所以用 [^\s] 而不是只认汉字
    if re.search(r"^[^\s]{1,5}\s*(杀|防)\s*$", text.strip(), re.I):
        return True
    if re.search(r"[大小单双]{1,2}\s*[+＋]\s*[大小单双]{1,2}", text):
        return True
    if re.search(r"([大小单双]{1,2})\s*[🍉🀄✅❌🔴🟢💤]\s*\d{1,3}", text):
        return True
    if re.search(r"(杀|防)\s*[大小单双a-z]{1,2}", text, re.I) and re.search(r"\d", text):
        return True
    # 命中标记 + 数字（"中16" "挂19"），这是战绩行特征
    if re.search(r"(中|挂)\s*\d{1,3}\b", text) and re.search(r"[大小单双]", text):
        return True
    # 多行内容（真人聊天极少一次发两行以上报数）
    if text.count("\n") >= 2:
        return True

    # B) 赌味词
    pat = re.compile(
        r"(大小单双|杀组|报数|期号|下注|注单|押注|押大|押小|押单|押双|"
        r"梭哈|上分|下分|回本|倍投|包赔|赔率|流水|返水|开奖|挂壁|红了|黑了|"
        r"买大|买小|买定|下盘|补仓|翻倍|两倍|三倍|几倍)")
    hits = len(pat.findall(text))
    if len(text) <= 8:
        return hits >= 1
    return hits >= 2