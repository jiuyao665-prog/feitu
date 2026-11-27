# -*- coding: utf-8 -*-
"""test_dragon_patterns.py —— 长龙形态引擎回归测试（mk431）

为什么要有这个文件
------------------
mk417 的「28 项测试全过」只覆盖了**合法结构**（ABB / ABBA / ABBAB / ABBABB），
一个「模式断裂」的用例都没测，结果 run_abb 在随机数据上 100% 误判、
run_alt 押注方向反了，两项都真实上线过。

本文件的核心是 **反向用例（negative case）**：
  · 结构断裂 → 必须返回 got=0
  · 随机序列 → 命中率必须接近理论值，不能显著偏高
  · 每个形态给对 target 时，回测命中率不能低于理论基线太多

跑法：
    cd tgauto/web && python -m pytest test_dragon_patterns.py -v
或  python test_dragon_patterns.py
"""
import random
import sys

sys.path.insert(0, ".")

import dragon_patterns as P


# ---------------------------------------------------------------- 工具
def _check(name, cond, detail=""):
    if cond:
        print("  [OK]   %s %s" % (name, detail))
        return 0
    print("  [FAIL] %s %s" % (name, detail))
    return 1


# ---------------------------------------------------------------- loop
def test_loop():
    print("\n== loop 循环连出 ==")
    bad = 0
    cases = [
        (["A", "A", "A", "A"], 4, "A"),
        (["A", "A", "B"], 1, "B"),          # 最新是 B
        (["A", "B", "B", "B"], 3, "B"),
        (["A"], 1, "A"),
        ([], 0, None),
    ]
    for seq, want_n, want_t in cases:
        got, t = P.run_loop(seq)
        bad += _check("".join(seq) or "(空)", got == want_n and t == want_t,
                      "-> (%s,%r) 期望 (%s,%r)" % (got, t, want_n, want_t))
    return bad


# ---------------------------------------------------------------- alt
def test_alt():
    print("\n== alt 交替连出（mk431 修复：押注方向）==")
    bad = 0
    # 关键：target 必须与最后一项相反
    cases = [
        (["A", "B", "A", "B"], 4, "A"),
        (["A", "B", "A", "B", "A"], 5, "B"),
        (["小", "大", "小", "大"], 4, "小"),
        (["A", "B", "A"], 3, "B"),
        (["A", "A", "B"], 2, "A"),          # AA B → 末两位 B A，target 取 A
    ]
    for seq, want_n, want_t in cases:
        got, t = P.run_alt(seq)
        ok = got == want_n and t == want_t
        bad += _check("".join(seq), ok,
                      "-> (%s,%r) 期望 (%s,%r)" % (got, t, want_n, want_t))

    # 断裂：最后两项相同 → 不认
    for seq in (["A", "B", "B"], ["A", "A"], ["A", "B", "A", "A"]):
        got, t = P.run_alt(seq)
        if seq[-1] == seq[-2]:
            bad += _check("断裂 " + "".join(seq), got == 0,
                          "-> (%s,%r) 期望不认" % (got, t))

    # 回归断言：target 永远不能等于最后一项
    for seq in (["A", "B"] * 10, ["大", "小"] * 7):
        got, t = P.run_alt(seq)
        bad += _check("target!=last " + "".join(seq[-4:]),
                      t is not None and t != seq[-1],
                      "-> target=%r last=%r" % (t, seq[-1]))
    return bad


# ---------------------------------------------------------------- abb
def test_abb():
    print("\n== abb ABB 循环（mk431 修复：尾巴校验 + target 推断）==")
    bad = 0

    # ---- 合法结构：必须命中，且 target 正确 ----
    # 组 = [X, Y, Y]，X≠Y。last 所处位置 ph：0→X，1/2→Y
    #   tail=0（整组刚结束）→ 下一期第 0 位 = X
    #   tail=1（已开 X）    → 下一期第 1 位 = Y
    #   tail=2（已开 X Y）  → 下一期第 2 位 = Y
    good = [
        (["A", "B", "B"], 3, "A"),                       # X=A,Y=B ph=2 → 下一位 X=A
        (["A", "B", "B", "A"], 4, "B"),                  # ph=0(X=A) → 下一位 Y=B
        (["A", "B", "B", "A", "B"], 5, "B"),             # ph=1(Y=B) → 下一位 Y=B
        (["A", "B", "B", "A", "B", "B"], 6, "A"),        # ph=2 → 下一位 X=A
        (["A", "B", "B"] * 2, 6, "A"),
        (["A", "B", "B"] * 3, 9, "A"),
        # X=B, Y=A 的镜像（A A B 属于 BAA 周期）
        (["A", "A", "B"], 3, "A"),
    ]
    for seq, want_n, want_t in good:
        got, t = P.run_abb(seq)
        ok = got == want_n and t == want_t
        bad += _check("".join(seq), ok,
                      "-> (%s,%r) 期望 (%s,%r)" % (got, t, want_n, want_t))

    # ---- 结构断裂：连续长度必须停在断裂处（这是本次修复的核心）----
    # 注意：短尾巴「恰好」与某个 ABB 周期一致是**合法**的，
    # 所以断言的是「不能把断裂后的部分算进来」，而不是「必须 got=0」。
    #   例：A A B B C C 的末 3 期是 B C C = (X=B, Y=C) 的完整一组，
    #       报 got=3 是正确的，但绝不能报 6。
    broken = [
        (["A", "B", "B", "C"], 3),                 # C 不符合 → 只算 ABB 三个
        (["A", "B", "B", "D", "E"], 0),            # 无 3 期结构
        (["A", "B", "B", "A", "A"], 3),            # 新组第二期应为 B
        (["A", "B", "C"], 0),
        (["A", "A", "B", "B", "C", "C"], 3),       # 末 3 期 BCC 恰好成立，但不得报 6
        (["A", "B", "B", "A", "B", "A"], 3),
    ]
    for seq, want_max in broken:
        got, t = P.run_abb(seq)
        bad += _check("断裂 " + "".join(seq), got <= want_max,
                      "-> got=%s 应 ≤%s" % (got, want_max))

    # ---- 关键：不能靠「在历史里搜窗口」凑出长结构 ----
    # ABABAB 最多只能给出 3（最后 3 期恰好符合 BAA/ABB 之一），绝不能是 6
    got, _t = P.run_abb(list("ABABAB"))
    bad += _check("ABABAB 不得报 6", got <= 3, "-> got=%s" % got)

    # AAAAAA 是 loop，不是 ABB（X==Y 被拒）
    got, _t = P.run_abb(list("AAAAAA"))
    bad += _check("不该命中abb AAAAAA", got == 0, "-> got=%s" % got)
    return bad


# ---------------------------------------------------------------- odds
def test_odds():
    print("\n== odds 赔率循环 ==")
    bad = 0
    cases = [
        (list("ABCDABCD"), 8, "A"),
        (list("ABCABC"), 6, "A"),
        (list("ABCDABCDABCD"), 12, "A"),
    ]
    for seq, want_n, want_t in cases:
        got, t = P.run_odds(seq)
        ok = got == want_n and t == want_t
        bad += _check("".join(seq), ok,
                      "-> (%s,%r) 期望 (%s,%r)" % (got, t, want_n, want_t))

    # 环长 2 → 交给 alt；环长 1 → 交给 loop；都不该被 odds 认领
    for seq, why in ((list("ABABAB"), "环长2"), (list("AAAAAA"), "环长1")):
        got, t = P.run_odds(seq)
        bad += _check("不该认 %s(%s)" % ("".join(seq), why), got == 0,
                      "-> got=%s" % got)
    return bad


# ---------------------------------------------------------------- 随机数据（最关键）
def test_random_noise():
    """随机数据上，各形态的命中率不能显著高于理论值。

    这是防「装上就每期都出手」的最后一道闸门：
      · abb 修复前在 4 符号随机序列上 **命中率 100%**
      · 修复后应降到与结构概率相符的水平
    """
    print("\n== 随机噪声测试（核心回归）==")
    bad = 0
    random.seed(20261106)
    N = 8000
    sym4 = ["大单", "大双", "小单", "小双"]
    sym2 = ["大", "小"]
    hit = {k: 0 for k in P.PATTERN_KEYS}
    for _ in range(N):
        seq = [random.choice(sym4) for _ in range(60)]
        for k in P.PATTERN_KEYS:
            got, t = P.detect(seq, k)
            if got >= P.DEFAULT_NEED[k] and t:
                hit[k] += 1
    print("  4 符号 / 60 期随机序列，命中率：")
    for k in P.PATTERN_KEYS:
        rate = 100.0 * hit[k] / N
        # 上限说明（都是实测出来的，不是拍脑袋）：
        #   loop 理论 = 1/4 = 25%，取 35%
        #   alt  「后两项不同」的概率天然是 75%，修复前 56%，取 70%
        #   abb  修复前是 **100%**（任何序列都能变 ABB），修复后必须 <15%
        #   odds 环长>=3 且走完整圈，天然极稀有，取 5%
        limit = {"loop": 35.0, "alt": 70.0, "abb": 15.0, "odds": 5.0}[k]
        bad += _check("  %-5s %.1f%% (上限 %.0f%%)" % (k, rate, limit),
                      rate <= limit, "")

    # 2 符号维度（大小 / 单双）——abb 修复前这里 100% 命中
    print("  2 符号 / 60 期随机序列，命中率：")
    hit2 = {k: 0 for k in P.PATTERN_KEYS}
    for _ in range(N):
        seq = [random.choice(sym2) for _ in range(60)]
        for k in P.PATTERN_KEYS:
            got, t = P.detect(seq, k)
            if got >= P.DEFAULT_NEED[k] and t:
                hit2[k] += 1
    for k in P.PATTERN_KEYS:
        rate = 100.0 * hit2[k] / N
        limit = {"loop": 60.0, "alt": 60.0, "abb": 40.0, "odds": 2.0}[k]
        bad += _check("  %-5s %.1f%% (上限 %.0f%%)" % (k, rate, limit),
                      rate <= limit, "")

    # 追 target 的真实命中率必须接近随机基线（4 符号 25% / 2 符号 50%）
    print("  追 target 的真实命中率（4 符号，理论 25%）：")
    for k in P.PATTERN_KEYS:
        n_hit = n_ok = 0
        for _ in range(N):
            seq = [random.choice(sym4) for _ in range(61)]
            got, t = P.detect(seq[:-1], k)
            if got >= P.DEFAULT_NEED[k] and t:
                n_hit += 1
                if t == seq[-1]:
                    n_ok += 1
        if n_hit < 30:
            print("     %-5s 出手样本 %d（太少，跳过）" % (k, n_hit))
            continue
        rate = 100.0 * n_ok / n_hit
        # 允许 18%~32%（25% ± 7%），超出说明方向/逻辑有问题
        bad += _check("  %-5s %5d 次出手，命中 %.1f%%" % (k, n_hit, rate),
                      18.0 <= rate <= 32.0, "")
    return bad


# ---------------------------------------------------------------- 回归：文档里的旧断言
def test_legacy_expectations():
    """确保修复没有把文档 §4.5 里已确认的 17 项行为改坏。"""
    print("\n== 原有断言回归 ==")
    bad = 0
    cases = [
        ("loop", ["A", "A", "A", "A"], 4, "A"),
        ("loop", ["A", "A", "B"], 1, "B"),
        ("alt", ["A", "B", "A", "B"], 4, "A"),
        ("alt", ["A", "B", "A", "A"], 0, None),     # 断裂
        ("abb", ["A", "B", "B"], 3, "A"),
        ("abb", ["A", "B", "B", "A"], 4, "B"),
        ("abb", ["A", "B", "B", "A", "B"], 5, "B"),
        ("abb", ["A", "B", "B", "A", "B", "B"], 6, "A"),
        ("abb", ["A", "B", "B", "A", "B", "B", "A", "B", "B"], 9, "A"),
        ("odds", list("ABCDABCD"), 8, "A"),
        ("odds", list("ABCABC"), 6, "A"),
    ]
    for pat, seq, want_n, want_t in cases:
        got, t = P.detect(seq, pat)
        ok = got == want_n and t == want_t
        bad += _check("%-4s %-12s" % (pat, "".join(seq)), ok,
                      "-> (%s,%r) 期望 (%s,%r)" % (got, t, want_n, want_t))
    return bad


def main():
    fails = 0
    for fn in (test_loop, test_alt, test_abb, test_odds,
               test_legacy_expectations, test_random_noise):
        fails += fn()
    print("\n" + "=" * 60)
    if fails:
        print("失败 %d 项" % fails)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())
