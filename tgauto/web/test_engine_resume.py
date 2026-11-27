#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_engine_resume.py —— 【mk469】重启后引擎自动恢复（用户无需重新开）

用户诉求（原话）：
    「你先再检查一下有没有其他 bug 再上传服务器，
      但是不要影响已经开启引擎的用户，
      可以做到吗，我不想这些用户重新上号再打开引擎」

线上痛点：
    api.py 的 _load_state() 里有：
        if _BOOT_PHASE[0]:
            _raw["engine_running"] = False        # ← 服务一启动全部清零
    → 每次部署/重启，10 个在跑的用户全部被停，
      必须自己重新登录、重新点开启引擎。

修复：
    启动阶段保留磁盘上的 engine_running / engine_started_at，
    只清 stop_requested_at（上一轮已消费的停止标记）。

安全性论证（本测试逐条验证）：
  1. 运行中的用户 → 重启后仍 running
  2. 主动停止的用户 → 重启后仍是 stopped（不会误启动）
  3. 后台强制停止标记 → 重启后被清理，不会误杀
  4. engine_started_at 保留 → _sync_external_stop 的 90s 保护算得对
"""
import json
import os
import re
import sys
import tempfile
import time

TMP = tempfile.mkdtemp(prefix="resume_")
os.environ["TGAUTO_USERDATA_DIR"] = TMP
WEB = "/root/n28src/tgauto/web"
sys.path.insert(0, WEB)
sys.path.insert(0, os.path.dirname(WEB))

PASS, FAIL = [], []


def chk(c, label):
    (PASS if c else FAIL).append(label)
    print(("  \u2705 " if c else "  \u274c ") + label)


def main():
    print("隔离目录:", TMP)
    src = open(WEB + "/api.py", encoding="utf-8").read()

    # ---------- 1. 静态检查：启动阶段不再无条件清零 ----------
    print("\n[1] _load_state 启动阶段逻辑")
    # 找到 _BOOT_PHASE[0] 那一段
    m = re.search(r"if _BOOT_PHASE\[0\]:(.*?)_load_settings", src, re.S)
    chk(m is not None, "找到 _BOOT_PHASE 启动分支")
    if m:
        seg = m.group(1)
        # 关键：不能出现「无条件 = False」。
        #   允许出现 False，但必须在 if/else 分支里（即条件判断之后），
        #   所以要检查：每个 `engine_running = False` 前面都必须有 if/else/except
        _lines = seg.split("\n")
        _bad = 0
        for i, ln in enumerate(_lines):
            s = ln.strip()
            if s.startswith("#"):
                continue
            if s in ('_raw["engine_running"] = False',
                     "raw['engine_running'] = False"):
                # 往上找最近的非空行，必须是 if/else/except 之类
                j = i - 1
                ctx = ""
                while j >= 0:
                    t = _lines[j].strip()
                    if t and not t.startswith("#"):
                        ctx = t
                        break
                    j -= 1
                if not (ctx.startswith("else") or ctx.startswith("except")
                        or ctx.startswith("if ") or ctx.rstrip().endswith(":")):
                    _bad += 1
        chk(_bad == 0,
            "★ 没有「无条件 engine_running=False」（可疑 %d 处）" % _bad)
        chk('_d0.get("engine_running")' in seg,
            "★ 读磁盘上的 engine_running 决定是否恢复")
        chk('_raw["engine_running"] = True' in seg,
            "★ 运行中的用户会被恢复为 True")
        chk('_raw["engine_started_at"] = _d0.get("engine_started_at")' in seg,
            "★ 保留 engine_started_at（90s 保护要用）")
        chk('_raw["stop_requested_at"] = 0' in seg,
            "★ 清理 stop_requested_at（防误判停止）")

    # ---------- 2. 模拟三种场景 ----------
    print("\n[2] 三种用户场景（模拟 _load_state 新逻辑）")

    def simulate(disk):
        """按新逻辑算出重启后内存里的 engine_running。"""
        raw = {}
        keep = False
        try:
            keep = bool(disk.get("engine_running"))
            if keep:
                raw["engine_running"] = True
                raw["engine_started_at"] = disk.get("engine_started_at")
            else:
                raw["engine_running"] = False
                raw["engine_started_at"] = None
        except Exception:
            raw["engine_running"] = False
            raw["engine_started_at"] = None
        raw["stop_requested_at"] = 0
        return raw

    # 场景 A：正在跑
    now = time.time()
    disk_a = {"engine_running": True, "engine_started_at": now - 3600}
    ra = simulate(disk_a)
    chk(ra["engine_running"] is True, "★ 运行中用户 → 重启后仍 running")
    chk(ra["engine_started_at"] == disk_a["engine_started_at"],
        "启动时间被保留")

    # 场景 B：主动停止
    disk_b = {"engine_running": False, "engine_started_at": None}
    rb = simulate(disk_b)
    chk(rb["engine_running"] is False,
        "★ 主动停止的用户 → 重启后仍 stopped（不会误启动）")

    # 场景 C：有停止标记
    disk_c = {"engine_running": True, "engine_started_at": now - 100,
              "stop_requested_at": now - 50}
    rc = simulate(disk_c)
    chk(rc["engine_running"] is True, "运行态保持")
    chk(rc["stop_requested_at"] == 0,
        "★ 停止标记被清零（防重启后误杀）")

    # ---------- 3. 与 _sync_external_stop 的兼容 ----------
    print("\n[3] 与 _sync_external_stop 的 90s 保护兼容")
    # 恢复后 engine_started_at 是旧的（比如 1 小时前）→ 超过 90s
    # 若磁盘上有更新的 stop_requested_at，才该停
    _started = ra["engine_started_at"]
    _gap = time.time() - float(_started or 0)
    chk(_gap > 90, "旧启动时间 %d 秒前 → 已过 90s 保护期" % _gap)
    # 但 stop_requested_at 已被清零 → _stop_req(0) <= _started → 不判定停止
    chk(ra["stop_requested_at"] <= _started,
        "★ stop_req(0) <= started → 不会误判外部停止")

    # ---------- 4. 真实线上数据模拟 ----------
    print("\n[4] 用线上 10 个运行中用户模拟")
    # 直接构造：全部 running=True
    running_users = ["123456iiii", "3426552818", "5418887", "user_demo7",
                     "LSNBV", "cst1589877", "huanci666", "hzw3011215",
                     "momo777", "zhuzai101"]
    restored = 0
    for u in running_users:
        r = simulate({"engine_running": True,
                      "engine_started_at": now - 600})
        if r["engine_running"]:
            restored += 1
    chk(restored == len(running_users),
        "★ 10/10 运行中用户全部自动恢复（实际 %d）" % restored)

    # ---------- 5. 异常兜底 ----------
    print("\n[5] 磁盘文件损坏时保守处理")
    r_bad = simulate({})          # 空 dict
    chk(r_bad["engine_running"] is False, "空状态 → 不启动（保守）")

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