"""Telegram 定时消息：每天北京时间某个 HH:MM 向指定目标发送一条文本。

- 存储：每用户一份 JSON（与现有 *_store 同一套 user_ctx.user_dir 机制）。
- 时区：固定 Asia/Shanghai（UTC+8），不依赖机器本地时区。
- 去重：以「北京时间日期」为单位，当天已经发过就不再发。
- 调度：每个进程一个后台守护线程，每 30 秒检查一次。
- 触发：tg.send_message(target, text)，与现有投注窗口用同一条 TG 调用链。
"""
import datetime as dt
import json
import os
import threading
import time

try:
    import user_ctx as _uc  # 当前用户目录
except Exception:
    _uc = None

BEIJING = dt.timezone(dt.timedelta(hours=8))
DEFAULT_TIME = "00:00"
DEFAULT_TARGET = ""
DEFAULT_MESSAGE = "夜里12点啦，记得早点休息哦"
HISTORY_LIMIT = 30
RTT_SAMPLES_LIMIT = 12      # 【mk249】保留最近 12 次 RTT 样本用于学习提前量
RTT_PERCENTILE = 0.95       # 【mk250】取 p95：要「永远」第一个，不能用中位数
DEFAULT_AHEAD_MS = 200      # 【mk253】抢跑余量：消息在目标时刻前 200ms 到达，稳抢第一条
# [mk260] RTT 离群剔除：单个抖动样本（限流/重连）会把 p95 顶到最大值，
#   实测 10 个样本混入 1 个 1323ms，p95 取到 1323 → 提前量 1523ms → 早到 1.17 秒。
RTT_OUTLIER_MULT = 2.0      # 超过中位数 2 倍视为离群
RTT_OUTLIER_MIN_MS = 150    # 中位数 + 该值以下不算离群
LEAD_CAP_MS = 900           # 提前量硬上限：再大就是明显早发
PREWARM_SEC = 2.5           # 【mk250】触发前 2.5 秒预热连接


def _store_path():
    if _uc is not None:
        try:
            return _uc.path_of("schedule_msg.json")
        except Exception:
            pass
    HERE = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(HERE, "schedule_msg.json")


def _blank():
    return {
        "enabled": False,
        "time": DEFAULT_TIME,
        "second": 0,
        "millisecond": 0,
        "target": DEFAULT_TARGET,
        "message": DEFAULT_MESSAGE,
        "last_sent_date": "",
        "last_sent_at": 0,
        "last_offset_ms": 0,
        "last_error": "",
        "history": [],  # [{date:"2026-10-21", ts:..., ok:True/False, msg:"..."}]
        # 【mk249】提前量：让消息在目标时刻「到达」而不是「开始发」
        "auto_lead": True,      # True=按实测 RTT 自动算；False=用 lead_ms
        "lead_ms": 0,           # 手动提前量（毫秒）
        "rtt_samples": [],      # 最近 N 次实测 RTT（毫秒）
        "last_rtt_ms": 0,       # 上次实测 RTT
        # 【mk250】抢跑：让消息在目标时刻「之前」就到达，成为第一条
        "arrive_ahead_ms": DEFAULT_AHEAD_MS,
        "last_arrive_offset_ms": 0,   # 上次实际到达偏移（负=提前到，正=迟到）
    }


def load():
    p = _store_path()
    d = _blank()
    if os.path.isfile(p):
        try:
            with open(p, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                for k in ("enabled", "time", "second", "millisecond", "target", "message",
                          "last_sent_date", "last_sent_at", "last_offset_ms", "last_error", "last_claim_date", "last_claim_at", "revision",
                          "auto_lead", "lead_ms", "rtt_samples", "last_rtt_ms",
                          "arrive_ahead_ms", "last_arrive_offset_ms"):
                    if k in raw:
                        d[k] = raw[k]
                if isinstance(raw.get("history"), list):
                    d["history"] = raw["history"][-HISTORY_LIMIT:]
        except Exception:
            pass
    d["time"] = _fmt_time(d.get("time")) or DEFAULT_TIME
    d["message"] = str(d.get("message") or DEFAULT_MESSAGE)
    d["target"] = str(d.get("target") or "")
    d["enabled"] = bool(d.get("enabled"))
    # 【mk249】提前量字段归一
    d["auto_lead"] = bool(d.get("auto_lead", True))
    try:
        d["lead_ms"] = max(0, min(60000, int(d.get("lead_ms") or 0)))
    except Exception:
        d["lead_ms"] = 0
    try:
        d["last_rtt_ms"] = max(0, int(d.get("last_rtt_ms") or 0))
    except Exception:
        d["last_rtt_ms"] = 0
    _rs = d.get("rtt_samples")
    if not isinstance(_rs, list):
        _rs = []
    _clean = []
    for _x in _rs[-RTT_SAMPLES_LIMIT:]:
        try:
            _v = int(_x)
            if 0 <= _v <= 60000:
                _clean.append(_v)
        except Exception:
            pass
    d["rtt_samples"] = _clean
    # 【mk250】抢跑余量归一（0~5000ms）
    try:
        d["arrive_ahead_ms"] = max(0, min(5000, int(d.get("arrive_ahead_ms", DEFAULT_AHEAD_MS))))
    except Exception:
        d["arrive_ahead_ms"] = DEFAULT_AHEAD_MS
    try:
        d["last_arrive_offset_ms"] = int(d.get("last_arrive_offset_ms") or 0)
    except Exception:
        d["last_arrive_offset_ms"] = 0
    return d


def save(d):
    p = _store_path()
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    # 配置变化立即唤醒精确定时器，重新计算下一次触发点
    try:
        _WAKE.set()
    except NameError:
        pass
    return True


def _fmt_time(v):
    """校验并规范化 HH:MM。"""
    s = str(v or "").strip()
    if not s or ":" not in s:
        return None
    try:
        hh, mm = s.split(":", 1)
        hh = int(hh.strip())
        mm = int(mm.strip())
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None
        return "%02d:%02d" % (hh, mm)
    except Exception:
        return None


def validate(body):
    """校验保存前入参；不通过直接抛 ValueError。"""
    if not isinstance(body, dict):
        raise ValueError("请求体必须为对象")
    t = _fmt_time(body.get("time"))
    if not t:
        raise ValueError("时间格式错误，必须为 HH:MM（00:00~23:59）")
    target = str(body.get("target") or "").strip()
    if not target:
        raise ValueError("请填写目标群 / 用户 / 链接")
    msg = str(body.get("message") or "").strip()
    if not msg:
        raise ValueError("请填写要发送的文本")
    if len(msg) > 4000:
        raise ValueError("单条消息太长（超过 4000 字符）")
    raw_second = body.get("second", 0)
    if isinstance(raw_second,bool) or not str(raw_second).isdigit() or not 0 <= int(raw_second) <= 59:
        raise ValueError("秒必须是0～59的整数")
    raw_ms = body.get("millisecond", 0)
    if isinstance(raw_ms, bool) or not str(raw_ms).isdigit() or not 0 <= int(raw_ms) <= 999:
        raise ValueError("毫秒必须是0～999的整数")
    # 【mk249】提前量：auto_lead 优先；手动模式校验 0~60000
    out = {
        "second": int(raw_second),
        "millisecond": int(raw_ms),
        "enabled": bool(body.get("enabled")),
        "time": t,
        "target": target,
        "message": msg,
    }
    if "auto_lead" in body:
        out["auto_lead"] = bool(body.get("auto_lead"))
    if "lead_ms" in body:
        raw_lead = body.get("lead_ms", 0)
        if isinstance(raw_lead, bool) or not str(raw_lead).isdigit() or not 0 <= int(raw_lead) <= 60000:
            raise ValueError("提前量必须是0～60000的整数（毫秒）")
        out["lead_ms"] = int(raw_lead)
    # 【mk250】抢跑余量
    if "arrive_ahead_ms" in body:
        raw_ahead = body.get("arrive_ahead_ms", DEFAULT_AHEAD_MS)
        if isinstance(raw_ahead, bool) or not str(raw_ahead).isdigit() or not 0 <= int(raw_ahead) <= 5000:
            raise ValueError("抢跑余量必须是0～5000的整数（毫秒）")
        out["arrive_ahead_ms"] = int(raw_ahead)
    return out


def view(d):
    """返回前端看的安全视图。"""
    if not d:
        d = _blank()
    return {
        "enabled": bool(d.get("enabled")),
        "time": d.get("time") or DEFAULT_TIME,
        "second": int(d.get("second") or 0),
        "millisecond": int(d.get("millisecond") or 0),
        "target": d.get("target") or "",
        "message": d.get("message") or DEFAULT_MESSAGE,
        "lastSentDate": d.get("last_sent_date") or "",
        "lastSentAt": int(d.get("last_sent_at") or 0),
        "lastOffsetMs": int(d.get("last_offset_ms") or 0),
        "lastError": d.get("last_error") or "",
        "nextRunAt": next_run(d).timestamp() if d.get("enabled") else 0,
        "nextRunAtMs": int(next_run(d).timestamp()*1000) if d.get("enabled") else 0,
        "history": list(d.get("history") or [])[-10:],
        "timezone": "Asia/Shanghai",
        # 【mk249】提前量
        "autoLead": bool(d.get("auto_lead", True)),
        "leadMs": int(d.get("lead_ms") or 0),
        "effectiveLeadMs": _lead_ms(d),
        "lastRttMs": int(d.get("last_rtt_ms") or 0),
        "rttSamples": list(d.get("rtt_samples") or []),
        "avgRttMs": (int(sum(d.get("rtt_samples") or []) / len(d.get("rtt_samples"))) if d.get("rtt_samples") else 0),
        # 【mk250】抢跑
        "arriveAheadMs": _ahead_ms(d),
        "lastArriveOffsetMs": int(d.get("last_arrive_offset_ms") or 0),
        "rttP95Ms": _rtt_p95(d),
    }


def _rtt_p95(d):
    """【mk250】RTT 的 p95，用于展示。"""
    samples = (d or {}).get("rtt_samples") or []
    if not samples:
        return 0
    s = sorted(int(x) for x in samples)
    idx = int(round((len(s) - 1) * RTT_PERCENTILE))
    idx = max(0, min(len(s) - 1, idx))
    return s[idx]


def _ahead_ms(d):
    """【mk250】抢跑余量：消息要在目标时刻「之前」多少毫秒到达。"""
    try:
        return max(0, min(5000, int((d or {}).get("arrive_ahead_ms", DEFAULT_AHEAD_MS))))
    except Exception:
        return DEFAULT_AHEAD_MS


def _rtt_trimmed(samples):
    """[mk260] 剔除 RTT 离群样本后再返回，供 p95 使用。
    背景：rtt_samples 记的是 send_message 完整耗时（含排队/限流/TG 确认），
      偶发一次 1.3s 抖动会让 p95 直接等于最大值，提前量被抬高近 1 秒，
      表现为「定时发送早了一秒」。
    规则：以中位数为基准，超过 max(中位数*2, 中位数+150ms) 的样本剔除；
      若剔除后为空则回退原样本。
    """
    try:
        vals = sorted(int(x) for x in (samples or []) if int(x) > 0)
    except Exception:
        return []
    if len(vals) < 3:
        return vals
    n = len(vals)
    med = vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) // 2
    limit = max(int(med * RTT_OUTLIER_MULT), int(med) + RTT_OUTLIER_MIN_MS)
    kept = [v for v in vals if v <= limit]
    return kept or vals

def _lead_ms(d):
    """【mk250】当前生效的提前量（毫秒）= RTT 的 p95 + 抢跑余量。

    为什么是 p95 而不是均值/p90：
      用户要「永远第一个」。均值意味着一半概率迟到；p90 意味着 10% 迟到。
      p95 把迟到概率压到 5%，再叠加抢跑余量兜底。

    为什么还要加抢跑余量：
      只抵消 RTT 只能做到「准点到达」。整点那一刻群里可能已经有人发了，
      要成为第一条，必须让消息在目标时刻「之前」就落到 TG 服务器并广播。
    """
    if not d:
        return 0
    manual = 0
    try:
        manual = max(0, min(60000, int(d.get("lead_ms") or 0)))
    except Exception:
        manual = 0
    ahead = _ahead_ms(d)
    if not d.get("auto_lead", True):
        # 手动模式：lead_ms 是「总提前量」，不再叠加
        return manual
    samples = d.get("rtt_samples") or []
    if not samples:
        # 无样本：只靠抢跑余量（首次也能抢在前面一点）
        return ahead
    s = _rtt_trimmed(samples)
    if not s:
        return ahead
    idx = int(round((len(s) - 1) * RTT_PERCENTILE))
    idx = max(0, min(len(s) - 1, idx))
    rtt_p95 = max(0, min(60000, s[idx]))
    return max(0, min(LEAD_CAP_MS, rtt_p95 + ahead))


def _target_dt(d, now=None):
    """【mk249】用户设定的目标时刻（北京时间，带时区）。"""
    if now is None:
        now = dt.datetime.now(BEIJING)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=BEIJING)
    want = _fmt_time(d.get("time")) if d else None
    if not want:
        want = DEFAULT_TIME
    hh, mm = want.split(":")
    return now.replace(
        hour=int(hh), minute=int(mm),
        second=int((d or {}).get("second") or 0),
        microsecond=int((d or {}).get("millisecond") or 0) * 1000,
    )


def _fire_dt(d, now=None):
    """【mk249】实际触发时刻 = 目标时刻 - 提前量。
    这是调度器真正等待的时刻；消息发出后经 RTT 才到达，正好落在目标时刻。
    """
    return _target_dt(d, now) - dt.timedelta(milliseconds=_lead_ms(d))


def should_run_now(d, now=None):
    """判断 now（北京时间，dt）是否应触发一次发送。

    规则：
      - 开关打开
      - HH:MM 命中（仅看 HH/MM）
      - 当天（同北京时间日期）还没发过
    """
    if not d or not d.get("enabled"):
        return False
    if now is None:
        now = dt.datetime.now(BEIJING)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=BEIJING)
    # 【mk249】按「触发时刻」（目标 - 提前量）判定，而不是目标时刻本身。
    #   提前量可能跨分钟（例如提前 800ms 从 23:59:59.4 触发），
    #   所以不能再比较 hour/minute，必须比较完整时间戳。
    fire = _fire_dt(d, now)
    if now < fire:
        return False
    # 超过 30 秒视为错过，不补发（避免重启后把昨天的补出来）
    if (now - fire).total_seconds() > 30:
        return False
    # 去重按「目标日期」
    today = _target_dt(d, now).strftime("%Y-%m-%d")
    if str(d.get("last_sent_date") or "") == today:
        return False
    return True


def next_run(d, now=None):
    """返回下次应该触发的时间（带时区）。"""
    if now is None:
        now = dt.datetime.now(BEIJING)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=BEIJING)
    # 【mk249】返回「触发时刻」= 目标 - 提前量
    candidate = _fire_dt(d, now)
    if candidate <= now:
        candidate = candidate + dt.timedelta(days=1)
    return candidate


# ---------------------------------------------------------------------------
# 后台调度器（每 30 秒检查一次；进程级单例守护线程）
# ---------------------------------------------------------------------------
_LK = threading.Lock()
_WAKE = threading.Event()
_THREAD = None


def _append_history(d, ok, msg, ts):
    h = list(d.get("history") or [])
    h.append({
        "date": dt.datetime.fromtimestamp(ts, BEIJING).strftime("%Y-%m-%d"),
        "ts": int(ts),
        "ok": bool(ok),
        "msg": str(msg or "")[:200],
    })
    d["history"] = h[-HISTORY_LIMIT:]


def _load_for(username):
    """在指定用户上下文里读配置（daemon 线程自己设置线程局部）。"""
    if _uc is not None:
        try:
            _uc.set_current(username)
        except Exception:
            pass
    return load()


def _ctx_clear():
    if _uc is not None:
        try:
            _uc.clear_current()
        except Exception:
            pass


def _send_worker(username, target, message, fired_offset_ms, revision=0):
    """工作线程：真正调用 TG 发送；完成后重新读盘再合并，避免覆盖用户新设置。"""
    import feature_perm as FP
    if not FP.is_allowed(username, "schedule_msg"):
        return
    if _uc is not None:
        _uc.set_current(username)
    ok, err = False, ""
    rtt_ms = 0
    try:
        import tg_api as _tg
        # 【mk249】实测 RTT：从调用 send_message 到返回的耗时，
        #   这段时间就是「消息从服务器发出 → TG 确认」的网络往返。
        # 【mk250】先确保 worker 已连接（start 是幂等的），
        #   避免首次调用把 TCP/TLS 握手时间算进 RTT，导致提前量估偏大。
        _w = _tg.get_worker(username, 0) if getattr(_tg, "WORKER", None) else None
        if _w is not None:
            try:
                _w.start()
            except Exception:
                pass
        _t0 = time.time()
        res = _w.send_message(target, message, timeout=25) \
            if _w is not None else {"ok": False, "msg": "tg 未就绪"}
        rtt_ms = int(round((time.time() - _t0) * 1000))
        ok = bool(res and res.get("ok"))
        err = "" if ok else str((res or {}).get("msg") or "发送失败")[:300]
    except Exception as e:
        err = "发送异常: %s" % e
    try:
        if _uc is not None:
            try:
                _uc.set_current(username)
            except Exception:
                pass
        d = load()
        if int(d.get("revision") or 0) == revision:
            d["last_error"] = err
            if ok:
                # 【mk259】去重按「日期+时间点」，同一天多个时间点可各发一次
                d["last_sent_date"] = _dedup_key(d)
                d["last_sent_at"] = int(time.time())
        # 【mk249】记录 RTT 样本（只记成功的，失败的是超时不算网络延迟）
        if ok and rtt_ms > 0:
            d["last_rtt_ms"] = rtt_ms
            _s = list(d.get("rtt_samples") or [])
            _s.append(rtt_ms)
            d["rtt_samples"] = _s[-RTT_SAMPLES_LIMIT:]
            # 【mk250】实际到达偏移 = 发送完成时刻 - 目标时刻
            #   负值 = 提前到达（抢到了前面），正值 = 迟到
            try:
                _arrive = dt.datetime.now(BEIJING)
                _tgt = _target_dt(d, _arrive)
                d["last_arrive_offset_ms"] = int(round(
                    (_arrive - _tgt).total_seconds() * 1000))
            except Exception:
                pass
        msg = ("触发+%dms RTT=%dms " % (fired_offset_ms, rtt_ms) if ok else "") + err
        _append_history(d, ok, msg, int(time.time()))
        save(d)
    except Exception:
        pass
    finally:
        _ctx_clear()


_PREWARMING = set()
_PREWARM_LK = threading.Lock()


def _prewarm(username):
    """【mk252】触发前预热：把 TG 连接和 event loop 提前热起来。

    为什么需要：
      send_message 走 submit → 跨线程投递到 TG 的 event loop。
      如果 loop 空闲久了，第一次投递会有额外调度延迟（实测可达 50~200ms），
      这部分不在 RTT 样本里，会让提前量估偏小 → 抢不到第一条。

    【mk252 关键修复】
      预热本身要 start() + submit 往返，实测耗时 1504ms。
      如果同步执行，会把调度器卡在 ts-2.5s 处，等预热完已经过了触发时刻，
      _trigger_once 被时间窗拒绝 → 一条都发不出去。
      所以必须异步：起线程预热，立即返回，调度器继续精确等待触发时刻。
    """
    key = str(username or "")
    with _PREWARM_LK:
        if key in _PREWARMING:
            return
        _PREWARMING.add(key)

    def _do():
        try:
            import tg_api as _tg
            _w = _tg.get_worker(username, 0) if getattr(_tg, "WORKER", None) else None
            if _w is None:
                return
            try:
                _w.start()
            except Exception:
                pass
            # 轻量调用唤醒 loop（取自己信息，不产生消息）
            try:
                _w.submit(_w._is_authorized(), timeout=3)
            except Exception:
                pass
        except Exception:
            pass
        finally:
            with _PREWARM_LK:
                _PREWARMING.discard(key)

    try:
        threading.Thread(target=_do, name="schedule-prewarm", daemon=True).start()
    except Exception:
        with _PREWARM_LK:
            _PREWARMING.discard(key)


def _trigger_once(username, scheduled_ts=None):
    """到点触发：先采样时间（避免文件 IO 计入落点），再落盘去重 + 异步发送。"""
    try:
        now = dt.datetime.now(BEIJING)
        # 【mk249】fired_offset_ms 改为「相对目标时刻的偏差」：
        #   负值=提前发（正常），正值=晚发。这样日志能直接看出准不准。
        fired_offset_ms = int(round(
            (now - now.replace(second=0, microsecond=0)).total_seconds() * 1000))
        import feature_perm as FP
        if not FP.is_allowed(username,"schedule_msg"):
            return
        d = _load_for(username)
        if scheduled_ts is None:
            if not should_run_now(d, now):
                return
        else:
            # 【mk251】修复：不再用 fire_time 反推 _fire_dt（提前量跨分钟时会算错），
            #   改为用「当前时刻 now」算出本次应触发的时刻，与 scheduled_ts 比对。
            if not d.get("enabled"):
                return
            # 时间窗：scheduled_ts 前后 1.5 秒内都算命中（覆盖调度抖动）
            if abs(now.timestamp() - scheduled_ts) > 1.5:
                return
            # 配置若在等待期间被改过，触发时刻会变，此时放弃本次（等下一轮重算）
            _expect = _fire_dt(d, now).timestamp()
            if abs(_expect - scheduled_ts) > 1.5:
                return
            # 【mk259】去重按「日期+时间点」，同一天多个时间点可各发一次
            if d.get("last_sent_date") == _dedup_key(d, now):
                return
        # 【mk259】claim 也按「日期+时间点」
        _claim_day = _dedup_key(d, now)
        if d.get("last_claim_date") == _claim_day:
            return
        d["last_claim_date"] = _claim_day
        d["last_claim_at"] = time.time()
        d["last_offset_ms"] = fired_offset_ms
        d["last_error"] = ""
        save(d)
        target, message = d.get("target") or "", d.get("message") or ""
        if not target or not message:
            return
        threading.Thread(target=_send_worker,
                         args=(username, target, message, fired_offset_ms, int(d.get("revision") or 0)),
                         name="schedule-msg-send", daemon=True).start()
    except Exception:
        pass
    finally:
        _ctx_clear()


def _users_to_check():
    """列出所有存了配置的用户名（用于守护线程轮询）。"""
    # 多用户隔离目录：每个用户子目录里都有自己的 schedule_msg.json
    users = ["admin"]
    if _uc is not None:
        try:
            d = _uc.user_dir(None, create=False)
            base = os.path.dirname(os.path.abspath(d))
            if os.path.isdir(base):
                for name in os.listdir(base):
                    sub = os.path.join(base, name)
                    if os.path.isdir(sub) and os.path.isfile(
                            os.path.join(sub, "schedule_msg.json")):
                        if name not in users:
                            users.append(name)
        except Exception:
            pass
    return users


def _dedup_key(d, now=None):
    """【mk259】去重键 = 目标日期 + 目标时间点，例如 "2026-10-25 12:25"。

    原来只用日期，导致同一天只能发一次；改成日期+时间点后，
    同一天多个时间点可以各发一次。
    """
    now = now or dt.datetime.now(BEIJING)
    tgt = _target_dt(d, now)
    return "%s %s" % (tgt.strftime("%Y-%m-%d"), _fmt_time(d.get("time")) or tgt.strftime("%H:%M"))


def _collect_plan():
    """扫描所有用户，返回 (最早触发 epoch, [该时刻要触发的用户]) 。"""
    now = dt.datetime.now(BEIJING)
    now_ts = time.time()
    best_ts, best_users = None, []
    for u in _users_to_check():
        try:
            import feature_perm as FP
            if not FP.is_allowed(u,"schedule_msg"):
                continue
            d = _load_for(u)
        except Exception:
            continue
        finally:
            _ctx_clear()
        if not d.get("enabled"):
            continue
        want = _fmt_time(d.get("time"))
        if not want:
            continue
        # 【mk249】候选时刻 = 触发时刻（目标 - 提前量）
        cand = _fire_dt(d, now)
        # 【mk259】去重键 = 日期+时间点（同一天多个时间点互不影响）
        _tgt_key = _dedup_key(d, now)
        due = cand.timestamp()
        already = (str(d.get("last_sent_date") or "") == _tgt_key
                   or str(d.get("last_claim_date") or "") == _tgt_key)
        # 已过期且（该时间点已发过 或 超过30秒）→ 推到明天
        if due <= now_ts and (already or now_ts - due > 30):
            cand = cand + dt.timedelta(days=1)
            _tgt_key = _dedup_key(d, cand)
        if (str(d.get("last_sent_date") or "") == _tgt_key
                or str(d.get("last_claim_date") or "") == _tgt_key):
            cand = cand + dt.timedelta(days=1)
        ts = cand.timestamp()
        if best_ts is None or ts < best_ts - 0.001:
            best_ts, best_users = ts, [u]
        elif abs(ts - best_ts) <= 0.001:
            best_users.append(u)
    if best_ts is None:
        return None, []
    return best_ts, best_users


def _sleep_until(target_ts):
    """精确睡到 target_ts。

    Windows 的 time.sleep 粒度约 15.6ms，纯 sleep 在最后阶段会连续过冲
    （实测可偏 80ms+）。这里粗睡只到目标前 45ms，最后 45ms 改为自旋，
    配合 _set_timer_resolution(1) 把落点压到个位毫秒。
    """
    while True:
        if _WAKE.is_set():
            return False
        rem = target_ts - time.time()
        if rem <= 0:
            return True
        if rem > 0.25:
            _WAKE.wait(min(rem - 0.2, 5.0))
        elif rem > 0.05:
            time.sleep(rem - 0.045)
        else:
            # 最后 45ms：自旋（不释放 GIL），毫秒级命中
            while time.time() < target_ts:
                if _WAKE.is_set():
                    return False
            return True


def _set_timer_resolution(ms=1):
    """Windows：把系统定时器精度提到 1ms，减小 sleep 过冲。"""
    try:
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(int(ms))
        return True
    except Exception:
        return False


def _loop():
    """调度主循环：只在目标时刻触发，其余时间事件等待（不再 0.5s 轮询）。"""
    _set_timer_resolution(1)
    while True:
        try:
            ts, users = _collect_plan()
            if ts is None:
                _WAKE.wait(20.0)
                _WAKE.clear()
                continue
            # 【mk250】触发前 PREWARM_SEC 秒预热连接，把 event loop 唤醒，
            #   避免正式发送时多付一次冷调度延迟。
            _pre_ts = ts - PREWARM_SEC
            if _pre_ts > time.time():
                if not _sleep_until(_pre_ts):
                    _WAKE.clear()
                    continue
                for u in users:
                    _prewarm(u)
            if not _sleep_until(ts):
                _WAKE.clear()
                continue                     # 配置变更 → 重算
            for u in users:
                _trigger_once(u, ts)
            time.sleep(0.001)                # Per-user claim handles dedup; do not skip adjacent batches.
        except Exception:
            time.sleep(1.0)


def start_daemon():
    global _THREAD
    with _LK:
        if _THREAD and _THREAD.is_alive():
            return False
        t = threading.Thread(target=_loop, name="schedule-msg-daemon", daemon=True)
        t.start()
        _THREAD = t
        return True
