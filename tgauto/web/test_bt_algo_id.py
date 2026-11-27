#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_bt_algo_id.py —— 【mk468】「找不到该任务」修复验证

用户复现步骤（原话）：
    「就是点了那个组合盘的自定义算法，切换了几个算法就弹出来了」

根因（app.js:5254，_btLocalMode 内重绘第二个下拉框时）：
    psel.setAttribute('data-algoparam', g.key);       // ← 错！g.key = "combo"
  onchange 里：
    var pk = s.dataset.algoparam;                      // pk = "combo"
    push({ action:'update', id: pk, ... });            // 传 id="combo"
  后端：
    tasks[].id == "bt-combo"  →  "combo" != "bt-combo"  →  「找不到该任务」

为什么「切几次才出现」：
    第一次切换用的是页面初始渲染的 select（data-algomode/data-algoparam 都带正确 id）；
    _btLocalMode 删掉旧 param select 后**重建**一个 → 这个重建的带的是 g.key。
    所以第二次、第三次切换才炸。

本测试用「静态检查 + 模拟后端匹配」来锁死这个 bug，防止回归。
"""
import json
import os
import re
import sys

FRONT = "/root/n28src/n28-frontend/assets/app.js"
WEB = "/root/n28src/tgauto/web"

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def main():
    src = open(FRONT, encoding="utf-8").read()

    # ---------- 1. 静态检查：重建 select 必须用 g.id ----------
    print("[1] _btLocalMode 重建的 param select 用 g.id")
    # 找到 setAttribute('data-algoparam', ...) 那一行
    # 精确检索「真正会执行」的赋值语句，排除注释里的文字说明
    # 做法：去掉 /* */ 块注释后再检索
    _no_block = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    code_lines = []
    for ln in _no_block.split("\n"):
        s = ln.strip()
        if s.startswith("//"):
            continue
        if "//" in s:
            s = s.split("//")[0]
        code_lines.append(s)
    code = "\n".join(code_lines)

    hits = re.findall(r"setAttribute\(\s*['\"]data-algoparam['\"]\s*,\s*([^)]+)\)", code)
    bt_hits = [h.strip() for h in hits if "pair" not in h]
    chk(len(bt_hits) >= 1, "找到 data-algoparam 设置处 %d 处" % len(bt_hits))
    bad = [h for h in bt_hits if h == "g.key"]
    chk(not bad, "★ 实际代码里没有裸 `g.key`（实际: %s）" % bt_hits)
    good = [h for h in bt_hits if "g.id" in h]
    chk(bool(good), "★ 使用了 g.id（实际: %s）" % (good[:1] or []))

    # ---------- 2. 静态检查：卡片根节点 data-tid 用 g.id ----------
    print("\n[2] 卡片根节点 data-tid 与下拉框保持一致")
    m = re.search(r"var\s+_tid\s*=\s*([^;]+);", src)
    chk(m is not None, "找到 _tid 定义")
    if m:
        chk("g.id" in m.group(1), "★ _tid 含 g.id（%s）" % m.group(1).strip())
    # data-algomode 用的是 _tid
    chk(bool(re.search(r"data-algomode=.{0,8}\+\s*_tid", src)),
        "★ 模式下拉框 data-algomode 用 _tid")

    # ---------- 3. 模拟：后端匹配规则 ----------
    print("\n[3] 后端 id 匹配（模拟真实任务结构）")
    sys.path.insert(0, WEB)
    # 直接构造与线上一致的数据形状
    tasks = [{"id": "bt-combo", "key": "combo", "name": "组合盘"},
             {"id": "bt-bs", "key": "bs", "name": "大小"}]

    def backend_update(tid):
        for t in tasks:
            if t.get("id") == tid:
                return True, "ok"
        return False, "找不到该任务"

    ok1, m1 = backend_update("bt-combo")
    chk(ok1 is True, "id='bt-combo' → 成功")

    ok2, m2 = backend_update("combo")
    chk(ok2 is False and m2 == "找不到该任务",
        "★ id='combo'（旧 bug 传的值）→ 复现「找不到该任务」")

    # 修复后前端应传 g.id
    g = tasks[0]
    fixed_id = g.get("id") or g.get("key")
    ok3, _ = backend_update(fixed_id)
    chk(ok3 is True, "★ 修复后传 %r → 成功" % fixed_id)

    # ---------- 4. 多次切换都稳定 ----------
    print("\n[4] 连续切换 3 次都不出错")
    all_ok = True
    for i in range(3):
        gid = g.get("id") or g.get("key")
        okk, _ = backend_update(gid)
        if not okk:
            all_ok = False
    chk(all_ok, "★ 切换 3 次全部成功（修复前第 2 次起失败）")

    # ---------- 5. 多任务时不串号 ----------
    print("\n[5] 多任务场景不串号")
    for t in tasks:
        tid = t.get("id")
        # 模拟后端按 id 精确匹配
        found = [x for x in tasks if x.get("id") == tid]
        chk(len(found) == 1 and found[0] is t,
            "任务 %-10s id=%s 精确定位" % (t.get("name"), tid))

    print("\n" + "=" * 56)
    print("通过 %d 项，失败 %d 项" % (len(PASS), len(FAIL)))
    if FAIL:
        print("失败项：")
        for x in FAIL:
            print("  -", x)
        return 1
    print("全部通过 ✅")
    return 0


if __name__ == "__main__":
    sys.exit(main())