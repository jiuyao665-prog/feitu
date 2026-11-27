# -*- coding: utf-8 -*-
"""dragon_patterns.py —— 长龙捕手的「形态识别」引擎（mk417）

背景
----
原来 dragon_store 只会认一种形态：同内容连续开出（AAAA）。
真实牌路上还有两类高频结构抓不到：
    · 交替：  A B A B A B
    · ABB：   A B B A B B A B B
这两类在长龙断掉后的震荡段里非常常见，漏掉等于漏一半机会。

本模块把「最近 N 期是什么结构」抽象成 4 种形态，每种独立开关 + 独立阈值：

  loop  循环连出   A A A A A          阈值 = 连续期数
  alt   交替连出   A B A B A（A≠B）   阈值 = 交替期数
  abb   ABB 循环   A B B A B B        阈值 = 3 的倍数期数（按组算更直观）
  odds  赔率循环   A B C D A B C D    阈值 = 循环期数
        「多 token 大循环」我的理解：近期出现过的不同内容按首次出现顺序
        排成一个环，新开奖沿着这个环一轮一轮往下走。例如最近是
        大 → 小 → 单 → 双 → 大 → 小 → 单 → 双 ……
        环的长度 >= 2 才算成立（长度 1 就退化成 loop 了）。
        这一档我做成保守判定：只有环长 >= 3 且已经走完至少一整圈才认，
        避免把随机噪声误判成循环。

设计原则
--------
1. **纯函数**：不读写文件、不碰全局状态，方便单测。
2. **宁可漏判，不可误判**：长龙捕手直接决定出注，判错是真金白银。
   所以每个形态都要求「结构完整」才返回命中，缺一期就返回 None。
3. **阈值语义统一**：都表示「至少要看到的连续期数」，
   调用方拿到的是 `got`（实际连续期数）和 `need`（阈值），自己比较。
"""
from collections import OrderedDict


# 形态 key ↔ 中文名（前端展示用）
PATTERNS = [
    ("loop", "循环连出", "同内容连续 N 期开出"),
    ("alt", "交替连出", "A B A B 循环"),
    ("abb", "ABB 循环", "A B B A B B 循环"),
    ("odds", "赔率循环", "多 token 大循环"),
]
PATTERN_KEYS = [k for k, _n, _d in PATTERNS]
PATTERN_NAME = {k: n for k, n, _d in PATTERNS}
PATTERN_DESC = {k: d for k, _n, d in PATTERNS}

# 每种形态的默认阈值（期数）
DEFAULT_NEED = {
    "loop": 2,
    "alt": 3,
    "abb": 6,     # 6 = 2 组 ABB
    "odds": 6,
}

MIN_NEED = 2
MAX_NEED = 30


def clamp_need(v, pattern="loop"):
    """阈值夹紧。abb 必须是 3 的倍数（不足则向上取）。"""
    try:
        n = int(float(v))
    except Exception:
        n = DEFAULT_NEED.get(pattern, 2)
    if n < MIN_NEED:
        n = MIN_NEED
    if n > MAX_NEED:
        n = MAX_NEED
    if pattern == "abb":
        # ABB 以 3 为一组，阈值取整组
        n = max(3, (n + 2) // 3 * 3)
    return n


# ---------------------------------------------------------------------------
# 四种形态的「当前连开长度」计算
# ---------------------------------------------------------------------------

def run_loop(seq):
    """循环连出：从最新往回数，同内容连续几期。

    A A A A → 4
    A A B   → 1（最新是 B，只有 1 期）
    """
    if not seq:
        return 0, None
    cur = seq[-1]
    n = 1
    for i in range(len(seq) - 2, -1, -1):
        if seq[i] == cur:
            n += 1
        else:
            break
    return n, cur


def run_alt(seq):
    """交替连出：从最新往回数，严格一正一反几期。

    A B A B → 4
    A B A A → 1（最后两个都是 A，断了）
    A A B   → 2（B A 是交替的）

    【mk431 修复 · 押注方向反了】
      原实现 `return n, seq[-1]` 返回「最后一项本身」——那是从 run_loop
      照抄来的一行。交替形态要延续，下一期必须与最后一项**相反**，
      所以 target 必须取 seq[-2]（倒数第二项）。

      改造前实测：ABAB → got=4 target='B'（应为 'A'），
                  ABABA → got=5 target='A'（应为 'B'）
      即：交替龙每次都在押「刚开过的那个」，等于反向信号。
    """
    if len(seq) < 2:
        # 只有 1 期（或为空）谈不上交替，也不能给出合理的 target
        return 0, None
    n = 1
    for i in range(len(seq) - 2, -1, -1):
        if seq[i] != seq[i + 1]:
            n += 1
        else:
            break
    # 要延续交替 → 下一期 = 与最后一项相反 = 倒数第二项本身
    target = seq[-2]
    # 交替长度 <2 时（即最后两期相同），target 会等于 seq[-1]，
    # 那不是交替信号，一律不认。
    if n < 2 or target == seq[-1]:
        return 0, None
    return n, target


def run_abb(seq):
    """ABB 循环：X Y Y 重复。

    ⚠ 这个函数写过 3 版，两版错在「从末尾按 3 期倒切」——
      末尾那段未必正好对齐组边界（比如 A B B A 倒切出 B B A 就失败了）。

    【mk431 修复 · 严重误判】
      第 3 版（v4）虽然改成了「正向找周期」，但尾巴期数**完全没验证**：

          tail = n - p
          got  = groups * 3 + tail      # ← 尾巴不校验就算进 got
          if tail == 2:
              target = seq[p + 1]       # ← 直接取历史里的值，也不校验

      实测后果（4 符号）：
          ABBC   -> (4, 'B')   ABB 后面跟的是 C，模式已断，仍报 got=4
          ABBCDE -> (6, 'D')   后半段跟 ABB 毫无关系，仍报 got=6 并押 D
          ABBDE  -> (5, 'E')   押 E
      在 2 符号维度（大小 bs / 单双 oe）上更糟：**任何随机序列都是 ABB**，
      5000 次采样 got 均值 58/60，命中率 100%，且因 got 最大，
      decide() 里的 max() **永远选中 abb**，把 loop 信号直接盖掉。

      同时在纯随机数据上追 abb 的 target，真实命中率 25.3%——等于抛硬币。

    【本版做法】
      1. 尾巴必须**逐项验证**，不能验证的一律不算进 got
      2. target 由「周期推断」得出，不从历史里随手取
      3. 结构不完整就返回 got=0（宁可漏判，不可误判）

      组是 X Y Y（X≠Y）。进行到第 k 期（组内 0-based）应依次是 X、Y、Y：

        A B B | A          tail=1（刚开了 X）        → 押 Y
        A B B | A B        tail=2（已开 X Y）        → 押 Y
        A B B | A B B      tail=0（正好整组结束）    → 押 Y（下一组第二项）

      注意 tail=0 时押的是 **Y**，不是 X！
        旧注释写「押新组首项 A」是错的——新组第一期应开 X，
        而 X 恰好等于上一组的 X，也就是 seq[s]；押 A 只在
        「A B B A B B 之后」才成立，属于把两组间的巧合当成了规律。
    """
    n = len(seq)
    if n < 3:
        return 0, None

    # 【mk431 第 2 次修复 · 改为「从末尾锚定」】
    #   v4/v5 的思路都是「枚举每个起点 s，找覆盖最长的 ABB 段」，
    #   本质是**在序列里搜索最像 ABB 的窗口**。这在 60 期历史上必然会
    #   搜出一段很长的片段（等于给随机噪声做拟合），实测：
    #       4 符号随机序列 got>=6 命中率 47.9%
    #       2 符号随机序列 got>=6 命中率 89.8%
    #   而长龙捕手要的是「**此刻正在走的** ABB 循环」，必须锚定末尾。
    #
    #   正确做法：ABB 的周期是 [X, Y, Y]（X≠Y）。不知道当前处在周期的
    #   第几位，所以枚举「最后一项是周期第 ph 位」（ph = 0/1/2），
    #   然后**只往回连续验证**，一旦不符立即停。
    #   取三种假设里连续最长、且 X≠Y、且 X/Y 都已知的那个。
    best = None      # (got, ph, X, Y)
    for ph in (0, 1, 2):
        assign = {}      # "X" / "Y" → 符号
        cnt = 0
        for k in range(0, n):
            i = n - 1 - k
            pos = (ph - k) % 3
            key = "X" if pos == 0 else "Y"
            v = seq[i]
            if key in assign:
                if assign[key] != v:
                    break
            else:
                assign[key] = v
            cnt += 1
        # 必须同时知道 X 和 Y，且 X != Y（否则退化成 loop / 不是 ABB）
        if "X" not in assign or "Y" not in assign:
            continue
        if assign["X"] == assign["Y"]:
            continue
        if cnt < 3:
            continue
        if best is None or cnt > best[0]:
            best = (cnt, ph, assign["X"], assign["Y"])

    if best is None:
        return 0, None
    got, ph, bx, by = best

    # ---- target 由周期推断（不取历史里的偶然值）----
    # 下一期处在周期第 (ph + 1) % 3 位：0 → X，1/2 → Y
    target = bx if (ph + 1) % 3 == 0 else by
    if not target:
        return 0, None
    return got, target


def run_odds(seq):
    """赔率循环：多 token 大循环。

    我的理解：近期出现过的不同内容，按「首次出现顺序」排成一个环，
    新开奖沿这个环一轮一轮往下走。

        历史: A B C D A B C D A B ……
        环  : [A, B, C, D]

    判定：
      1. 按首次出现顺序建环
      2. 环长 < 3 → 不认（长度 1 是 loop，长度 2 是 alt，没有独立意义）
      3. 从最新往回，逐期验证是否严格沿环逆序推进
      4. 连续符合的期数 = got
      5. **必须走完整圈**（got >= 环长）才认，否则是随机噪声

    【mk431 修复】
      原实现用 `window = seq[-12:]` 建环，问题是：
        · 环长 > 12 时，前面出现过的符号在窗口里看不到 →
          环被截断成错误的形状，got 算出来也不对
        · 环长 <= 12 时窗口够用，但「表面正确、实际脆弱」，
          只要上游序列变长就悄悄出错
      改成用**全序列**建环（不截断）。后续的 `got >= m` 校验会自然
      限制住「环太大就必然不成立」，不需要靠窗口来兜底。
    """
    if len(seq) < 6:
        return 0, None
    # 按首次出现顺序建环（用完整序列，不再截断窗口）
    ring = list(OrderedDict.fromkeys(seq))
    if len(ring) < 3:
        return 0, None
    idx = {v: i for i, v in enumerate(ring)}
    m = len(ring)
    # 从最新往回，要求每往前一期正好是环里前一个
    got = 0
    for i in range(len(seq) - 1, 0, -1):
        if idx.get(seq[i - 1]) is None or idx.get(seq[i]) is None:
            break
        if (idx[seq[i]] - idx[seq[i - 1]]) % m == 1:
            got += 1
        else:
            break
    got += 1                      # 最新那一期本身算 1
    if got < m:
        # 一圈都没走完，不认
        return 0, None
    nxt = ring[(idx[seq[-1]] + 1) % m]
    if not nxt or nxt == seq[-1]:
        return 0, None
    return got, nxt


# 分发表
RUNNERS = {
    "loop": run_loop,
    "alt": run_alt,
    "abb": run_abb,
    "odds": run_odds,
}


def detect(seq, pattern):
    """统一入口：返回 (got, target)。got=0 表示结构不成立。"""
    fn = RUNNERS.get(pattern)
    if fn is None:
        return 0, None
    try:
        return fn(seq)
    except Exception:
        return 0, None


def scan_all(seq, enabled=None, needs=None):
    """一次扫所有已启用形态，返回命中列表。

    enabled: {"loop": True, ...}，缺省按全开
    needs:   {"loop": 2, ...}，缺省用 DEFAULT_NEED
    返回 [(pattern, got, need, target), ...]，按 got 降序
    """
    enabled = enabled or {k: True for k in PATTERN_KEYS}
    needs = needs or {}
    out = []
    for k in PATTERN_KEYS:
        if not enabled.get(k):
            continue
        need = clamp_need(needs.get(k, DEFAULT_NEED.get(k, 2)), k)
        got, target = detect(seq, k)
        if got <= 0 or not target:
            continue
        if got < need:
            continue
        out.append((k, got, need, target))
    out.sort(key=lambda x: (-x[1], x[0]))
    return out