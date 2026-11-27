# -*- coding: utf-8 -*-
"""清理测试阶段残留数据（多用户架构版）。

多用户改造后，每个账号的数据在 web/data/users/<username>/ 下。本脚本：
  1. 备份（旧全局文件 + 所有用户目录）
  2. 把旧全局文件迁移给 admin（保住 admin 的策略配置）
  3. 对每个账号：清空运行记录/日志/运行态，保留策略配置与账号信息
  4. 移除 web/ 根目录下的旧全局文件（内容已备份）

清掉的：投注记录、引擎日志、余额盈亏、下注/追号/杀组运行态、TG 绑定痕迹
保留的：账号密码会员期、马丁策略配置（码数/阶梯/排除项）、各模块金额与分组设置
"""
import os
import sys
import shutil
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import user_ctx as uc
import api

LEGACY = ["engine_state.json", "bet_config.json", "chase_config.json",
          "pair_config.json", "engine_settings.json", "engine_plays.json"]
STORE_MODS = [("bet_store", "普通下注"), ("chase_store", "自动追号"), ("pair_store", "特殊杀组")]
STRAT_KEYS = ("regular", "chase", "algorithm", "dragon", "miss")


def backup():
    bak = os.path.join(HERE, "_bak_clean_%s" % time.strftime("%Y%m%d_%H%M%S"))
    os.makedirs(bak, exist_ok=True)
    n = 0
    for fn in LEGACY:
        p = os.path.join(HERE, fn)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(bak, fn))
            n += 1
    udir = uc.USERS_DIR
    if os.path.isdir(udir):
        for u in os.listdir(udir):
            src = os.path.join(udir, u)
            if os.path.isdir(src):
                try:
                    shutil.copytree(src, os.path.join(bak, "users", u))
                    n += 1
                except Exception:
                    pass
    print("[备份] %d 项 -> %s" % (n, os.path.basename(bak)))
    return bak


def target_users():
    users = set()
    udir = uc.USERS_DIR
    if os.path.isdir(udir):
        users.update(d for d in os.listdir(udir)
                     if os.path.isdir(os.path.join(udir, d)))
    users.update(api.USERS.keys())
    users.add("admin")
    return sorted(users)


def clean_user(u):
    uc.set_current(u)
    uc.ensure_all(u)
    try:
        api._load_state(u)
    except Exception:
        pass
    rec_n = len(api.STATE.get("records") or [])
    api.STATE["records"] = []
    api.STATE["log"] = []
    api.STATE["engine_running"] = False
    api.STATE["engine_started_at"] = None
    api.STATE["current_issue"] = None
    api.STATE["windows"] = []
    api.STATE["tg_bound_at"] = None
    api.STATE["tg_last_login"] = None
    api.STATE["strategies"] = {k: False for k in STRAT_KEYS}
    su = api.STATE.get("user")
    if isinstance(su, dict):
        su["username"] = u
    cs = api.STATE.get("core_strategy")
    if isinstance(cs, dict):
        cs["state"] = {}
        cs["lastBet"] = None
    api._save_state()
    det = ["记录%d条" % rec_n]
    for mn, lb in STORE_MODS:
        try:
            mod = __import__(mn)
            d = mod.load()
            old = dict(d.get("state") or {})
            d["state"] = mod._blank_state()
            d["enabled"] = False
            mod.save(d)
            det.append("%s=%s" % (lb, old.get("status")))
        except Exception as e:
            det.append("%s失败%r" % (lb, e))
    return " | ".join(det)


def drop_legacy():
    """旧全局文件：重命名为 .migrated 保留，不直接删（防止二次迁移读脏数据）。"""
    gone = []
    for fn in LEGACY:
        p = os.path.join(HERE, fn)
        if os.path.exists(p):
            try:
                dst = p + ".migrated"
                if os.path.exists(dst):
                    os.remove(dst)
                os.rename(p, dst)
                gone.append(fn)
            except Exception:
                pass
    if gone:
        print("[遗留] web/ 旧全局文件已归档为 .migrated: %s" % ", ".join(gone))


if __name__ == "__main__":
    print("=" * 56)
    print("清理测试残留数据（多用户架构）")
    print("=" * 56)
    backup()
    try:
        api._load_users()
    except Exception as e:
        print("[警告] _load_users: %r" % e)
    try:
        moved = uc.migrate_global_to_user("admin")
        if moved:
            print("[迁移] admin 初始化 <- %s" % ", ".join(moved))
    except Exception as e:
        print("[警告] 迁移失败: %r" % e)
    print()
    for u in target_users():
        try:
            print("[清理] %-22s %s" % (u, clean_user(u)))
        except Exception as e:
            print("[清理] %-22s 失败: %r" % (u, e))
    uc.clear_current()
    print()
    drop_legacy()
    print()
    print("完成。策略配置与账号信息未改动。")