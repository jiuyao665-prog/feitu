# -*- coding: utf-8 -*-
"""
投注引擎调度器（自研）。

职责：把「配置(settings_model) + 开奖源(pc28) + 引擎内核(engine_core) + TG(tg_api)」
串成闭环。竞品的引擎在它服务器上，这段是 tgauto 自己的等价实现。

一轮流程（每 5 秒被 api._poll_loop 调一次）：
  1. 读配置 / 策略 / 窗口
  2. 定时窗口判定（scheduleEnabled）
  3. 期号变更才触发（避免同一期重复发注）
  4. 收割上一期结果 → 结算 profit，写 records
  5. 5 条止盈止损 + 回撤判定 → 命中即停
  6. engine_core.build_bet_message 生成文案
  7. engine_core.compute_window_delays 决定各窗口延迟，异步发出
"""
import time
import random
import threading

import settings_model as sm
import engine_core as ec
import engine_core_mart as em
import custom_play as cpx
import chase_store as cs
import bet_store as bs
import pair_store as ps
import dragon_store as ds
import ev_store as evs

try:
    import wait_store as ws          # 【伺机而动】连败触发下注（独立模块）
except Exception:
    ws = None

try:
    import user_ctx as _uc
except Exception:
    _uc = None

# 【mk360】统一返本结算（盈亏口径修复）
#   问题：_settle() 之前只按名义赔率算，完全没走 refund_rules，
#   于是总览「今日盈亏 / 余额」跟实际派彩永远对不上（13/14 该返本的被算成赢）。
#   现在所有单注都走 refund_rules.settle_item()，与 bet_store / pair_store 同口径。
try:
    import refund_rules as _rr
except Exception:
    _rr = None


# ---------------------------------------------------------------------------
# 【多用户】每用户一份运行态 RT
#   RT 是代理对象：RT[...] 自动路由到「当前用户」的运行态。
#   引擎线程按用户逐个 set_current 后调用 tick，天然隔离。
# ---------------------------------------------------------------------------
def _blank_rt():
    return {
        "last_issue": None,      # 已发注的期号
        "pending": None,         # 待结算: {"issue":.., "bet":.., "ts":..}
        "sent": {},              # issue -> [发送结果]
        "start_ts": None,
        "rounds": 0,
        "profit": 0.0,
        "peak_profit": 0.0,
        "stopped_reason": None,
        "busy": False,
        # 修复 v5#3：倍投/结算共用状态
        "last_bet_shape": "",
        "last_draw": None,
        "last_is_lose": False, "last_settled_profit": None,
        # v6 新增：封盘前触发去重
        "pre_sent_issue": None,  # 已在"封盘前"下发过的期号
        "pre_window_left": None, # 上次触发时剩余秒数（用于日志/调试）
        "pre_balance": None,     # 下注前静默查到的余额快照
        # 【mk169】下注后机器人自动回的余额回执解析结果（与 pre_balance 对称）
        "post_balance": None,    # 下注后被动监听到的余额快照（dict）
        "post_issue": None,      # 该回执对应的期号（便于日志/排查）
        # mk43 修复：连输/连赢计数器（chase 玩法与倍投的唯一触发依据）
        #   原实现只在 tick 里用 RT.get("lose_streak") 读、从不写入、也未初始化，
        #   导致连输数恒为 0 → 追号/倍投在实盘静默失效。
        "lose_streak": 0,
        "win_streak": 0,
        "settled_rounds": 0,     # 已结算期数（区别于已发注 rounds）
    }


class _RTStore(object):
    def __init__(self):
        self._d = {}
        self._lk = threading.RLock()

    def of(self, username):
        u = str(username or "admin")
        with self._lk:
            r = self._d.get(u)
            if r is None:
                r = _blank_rt()
                self._d[u] = r
            return r


_RTS = _RTStore()


class _RTProxy(dict):
    def _cur(self):
        if _uc is not None:
            try:
                return _RTS.of(_uc.get_current())
            except Exception:
                pass
        return _RTS.of("admin")

    def __getitem__(self, k):        return self._cur()[k]
    def __setitem__(self, k, v):     self._cur()[k] = v
    def __delitem__(self, k):        del self._cur()[k]
    def __contains__(self, k):       return k in self._cur()
    def __iter__(self):              return iter(self._cur())
    def __len__(self):               return len(self._cur())
    def get(self, k, d=None):        return self._cur().get(k, d)
    def setdefault(self, k, d=None): return self._cur().setdefault(k, d)
    def pop(self, k, *a):            return self._cur().pop(k, *a)
    def keys(self):                  return self._cur().keys()
    def values(self):                return self._cur().values()
    def items(self):                 return self._cur().items()
    def update(self, *a, **kw):      return self._cur().update(*a, **kw)
    def copy(self):                  return dict(self._cur())


# 运行态（跨 tick 保持）—— 按用户隔离
RT = _RTProxy()
_LOCK = threading.Lock()


def reset_runtime():
    with _LOCK:
        RT.update({
            "last_issue": None, "pending": None, "sent": {},
            "start_ts": time.time(), "rounds": 0,
            "profit": 0.0, "peak_profit": 0.0,
            "stopped_reason": None, "busy": False,
            "last_bet_shape": "", "last_draw": None, "last_is_lose": False, "last_settled_profit": None,
            "pre_sent_issue": None, "pre_window_left": None, "pre_balance": None,
            # 【mk169】必须与 _blank_rt() 成对，否则重置后残留旧回执
            "post_balance": None, "post_issue": None,
            "lose_streak": 0, "win_streak": 0, "settled_rounds": 0,
        })


def runtime_view():
    return {
        "start_ts": RT["start_ts"], "rounds": RT["rounds"],
        "profit": round(RT["profit"], 2), "peak_profit": round(RT["peak_profit"], 2),
        "stopped_reason": RT["stopped_reason"],
        "last_issue": RT["last_issue"],
    }


def _now_min_cn():
    """北京时间分钟数（沙箱可能是 UTC，+8 修正）。"""
    t = time.gmtime()
    return (t.tm_hour + 8) % 24 * 60 + t.tm_min


def _draw_ok(draw):
    """【mk73】判断一条"开奖"数据是否为有效已开奖结果。

    背景（用户反馈「下注还没开奖就提示赢了/输了」）：
      上游开奖源不稳定时，checkData 会返回**占位/未开奖**记录（sum 为 0 或空）。
      这些占位被动当作真实开奖参与结算，导致：
        · sum=0 → 判「小双」，立刻给出输赢，而此时当期根本还没开奖
        · 结算写入 records 后，前端「最近下注」就出现提前显示输赢、且金额对不上
    判据（PC28 是三个骰子，**每颗 0~9**，所以和值域是 0~27，
    且 sum 必等于三数之和）：
      · sum 必须是 0~27 的整数
      · 若给出 num1/num2/num3，则必须都是 0~9 且三数之和等于 sum
    不满足 → 视为「还没开奖」，跳过结算，等下一轮上游刷新。

    【mk360 修复】这里原来写的是 3~18（那是「三颗 1~6 骰子」的范围），
    与真实的 0~9 骰子不符。后果：
      · 和值 0/1/2 与 19~27 的真实开奖被当成「还没开奖」，
        对应注单永远不结算 → 记录里缺这些期、总览盈亏少算；
      · 19~27 全是「大」，所以「押大赢了却不见盈利」的观感最明显。
    pc28_source.is_settled() 用的就是 0~27，这里与它对齐。
    """
    try:
        s = draw.get("sum")
        if s is None or str(s) == "":
            return False
        s = int(s)
    except Exception:
        return False
    if s < 0 or s > 27:
        return False
    try:
        nums = [draw.get("num1"), draw.get("num2"), draw.get("num3")]
        if all(n is not None and str(n) != "" for n in nums):
            vi = [int(n) for n in nums]
            if any(x < 0 or x > 9 for x in vi):
                return False
            if sum(vi) != s:
                return False
    except Exception:
        # 三数解析失败：宁可跳过（等下一轮），也不误判输赢
        return False
    return True


def _settle(pending, hist_map):
    """按上一期真实开奖结算 pending 投注，返回 (profit, win, actual, sum)。

    修复 v5#3：命中判定不再用 `actual_dir in bet_text` 的宽泛子串匹配
    （那会让"大单"文案被"大双"判赢），改为解析文案中的注单做精确形态比对，
    并收编 engine_core.bet_judge 作为倍投基准，保证结算口径与倍投口径一致。
    修复 v5#5：amount 按注数摊销，利润 = 单注利润 × 命中注数。

    【mk360】盈亏口径修复（这是「自动计算盈亏有问题」的根因）：
      ① 全部改走 refund_rules.settle_item()：命中但触发盘口返本 → 盈亏 0，
         不再被算成「赢 (赔率-1)×注额」。
      ② 返本时 win 仍为 True（这一注确实命中了），只是净收益 0；
         这样倍投档位不会被「返本」误判为输而继续翻倍。
      ③ shapes 为空时的兜底不再用 amount × 赔率（那是毛额），
         改成 amount × (赔率-1)（净额），并同样过返本规则。
    """
    if not pending:
        return 0.0, False, None, None
    issue = str(pending.get("issue") or "")
    it = hist_map.get(issue)
    if not it:
        return 0.0, False, None, None
    # 【mk73】占位/未开奖数据不参与结算（防「未开奖就提示输赢」）
    if not _draw_ok(it):
        return 0.0, False, None, None
    try:
        s = int(it.get("sum", 0))
    except Exception:
        return 0.0, False, None, None
    actual_dir = "大" if s >= 14 else "小"
    actual_oe = "单" if s % 2 else "双"
    actual = actual_dir + actual_oe

    bet_text = pending.get("bet") or ""
    amount = float(pending.get("amount") or 0)

    # 解析文案里所有出现过的形态（精确词，不做前缀模糊匹配）
    shapes = _extract_shapes(bet_text)

    if not shapes:
        # 无法解析形态（异常文案）：按整体方向兜底，但不误判
        if actual_dir in bet_text and actual_oe in bet_text:
            # 【mk360】净额口径 + 返本规则
            _p, _stt, _ = _item_net(it, actual_dir + actual_oe, amount, _base_odds())
            return round(_p, 2), _stt in ("win", "refund"), actual, s
        return -amount, False, actual, s
    # 修复 v5#5：逐注结算，命中注按盘口赔率赚，未命中注亏掉单注本金。
    # 【mk72 用户口径 B】命中盈亏 = 单注额 × 赔率（不再硬编码 1.95）
    n = len(shapes)
    unit_amount = amount / n
    win_count = 0
    refund_count = 0
    profit = 0.0
    for sh in shapes:
        _p, _stt, _ = _item_net(it, sh, unit_amount, _shape_odds(sh))
        profit += _p
        if _stt == "win":
            win_count += 1
        elif _stt == "refund":
            # 返本：算「命中」，但净收益 0
            refund_count += 1
    # 命中 = 赢 或 返本（返本也说明这注开出来了，倍投应回基础档）
    return round(profit, 2), (win_count + refund_count) > 0, actual, s


def _item_net(draw, content, amount, odds):
    """【mk360】单注净盈亏（统一走返本规则）。

    返回 (profit, state, reason)，state ∈ win / lose / refund。
      · refund_rules 可用 → 直接用它的口径（与 bet_store / pair_store 一致）
      · 不可用 → 退回朴素算法，但仍是「净额」而不是毛额
    """
    if _rr is not None:
        try:
            return _rr.settle_item(draw, content, amount, odds)
        except Exception:
            pass
    # 兜底：朴素净额算法（没有返本概念）
    try:
        sh = str(content or "")
        amt = float(amount or 0)
        od = float(odds or 0)
        s = int(draw.get("sum"))
    except Exception:
        return 0.0, "lose", ""
    big = "大" if s >= 14 else "小"
    odd = "单" if s % 2 else "双"
    hit = False
    if sh in ("大单", "大双", "小单", "小双"):
        hit = (sh == big + odd)
    elif sh in ("大", "小"):
        hit = (sh == big)
    elif sh in ("单", "双"):
        hit = (sh == odd)
    if not hit:
        return round(-amt, 2), "lose", ""
    if od <= 0:
        return round(-amt, 2), "lose", "赔率未定义"
    return round(amt * (od - 1.0), 2), "win", ""


_SHAPE_WORDS = ("大单", "大双", "小单", "小双", "大", "小", "单", "双", "龙", "虎")


def _base_odds():
    """大小单双的基础赔率（当前盘口预设）。取不到时兜底 1.98（网盘默认）。"""
    try:
        import odds_model as _om
        for _c in ("大", "单"):
            _v = float(_om.get("base", _c) or 0)
            if _v > 0:
                return _v
    except Exception:
        pass
    return 1.98


def _shape_odds(shape):
    """按形态词取盘口赔率（【mk72 口径 B】：命中盈亏 = 单注额 × 赔率）。

    大单/大双/小单/小双 → combo 组合盘；大/小/单/双 → base 大小单双；
    龙/虎 → lh 龙虎盘。取不到时按 base 兜底。
    """
    try:
        import odds_model as _om
        _s = str(shape or "")
        if _s in ("大单", "大双", "小单", "小双"):
            _v = float(_om.get("combo", _s) or 0)
            if _v > 0:
                return _v
        elif _s in ("龙", "虎", "合"):
            _v = float(_om.get("lh", _s) or 0)
            if _v > 0:
                return _v
        else:
            _v = float(_om.get("base", _s) or 0)
            if _v > 0:
                return _v
    except Exception:
        pass
    return _base_odds()


def _extract_shapes(text: str):
    """从投注文案中抽取形态词，长词优先，避免 大单 被拆成 大/单。"""
    out, i, n = [], 0, len(text or "")
    while i < n:
        for w in _SHAPE_WORDS:
            if text.startswith(w, i):
                out.append(w)
                i += len(w)
                break
        else:
            i += 1
    return out


def _shape_hit(shape: str, actual_dir: str, actual_oe: str) -> bool:
    """形态是否命中开奖（大/小/单/双 各自独立，龙虎按 大/小 近似）。"""
    if shape in ("大单", "大双", "小单", "小双"):
        return shape == actual_dir + actual_oe
    if shape == "大":
        return actual_dir == "大"
    if shape == "小":
        return actual_dir == "小"
    if shape == "单":
        return actual_oe == "单"
    if shape == "双":
        return actual_oe == "双"
    if shape == "龙":
        return actual_dir == "大"
    if shape == "虎":
        return actual_dir == "小"
    return False


def _pre_bet_balance(tg, target, wait=8, main_coin=None, detail=None):
    """下注前静默实时查余额（不弹窗，拿快照判断是否够下注）。

    复用 tg_api.WORKER.ask_balance，失败/超时返回 None，不阻断主流程。
    main_coin（mk72）：主币种，必须透传，否则余额解析会走默认优先级取错币种。
    detail（mk156）：可选 dict；失败时把原因写进 detail["error"]。
        —— 刻意保持「成功=dict / 失败=None」的返回语义不变，
           因为调用方有 `if snap:` 的成功判断，改返回类型会被误判为成功。
    """
    if not tg or not hasattr(tg, "ask_balance"):
        if detail is not None:
            detail["error"] = "TG 未初始化或无查余额能力"
        return None
    try:
        r = tg.ask_balance(target, "余额", wait, main_coin=main_coin)
        if isinstance(r, dict) and r.get("ok"):
            return r
        if detail is not None:
            detail["error"] = str((r or {}).get("error") or (r or {}).get("msg") or "ok=false")
    except Exception as e:
        print("[dispatch] 静默查余额失败:", repr(e), flush=True)
        if detail is not None:
            detail["error"] = "查余额异常: %s" % e
    return None


def _fmt_b(v):
    """余额显示格式：整数不带小数，其余保留 2 位。"""
    try:
        f = float(v or 0)
    except Exception:
        return str(v)
    return str(int(f)) if abs(f - int(f)) < 1e-9 else ("%.2f" % f)


def _balance_num(snap):
    """从 ask_balance 结果里取主币种金额（float），取不到返回 None。"""
    if not isinstance(snap, dict):
        return None
    for k in ("main_amount", "amount", "balance"):
        try:
            v = snap.get(k)
            if v is None or v == "":
                continue
            return float(str(v).replace(",", ""))
        except Exception:
            continue
    return None


def _record_balance_snapshot(state, snap, issue=None, log=None, as_base=False, recalib=False):
    """把本次查到的余额落盘，并写进「余额历史」。

    用户口径（mk72 更新）：
      - baseBalance = 「启动引擎时」首次真实查到的余额，作为本轮盈亏的基准
        （as_base=True 时强制写入；未设置时首次查询也自动写入）
      - 余额 = baseBalance + 本轮累计盈亏（由 api./api/stats 计算展示）
      - 每次查询追加一条 balance_log（时间/余额/期号/差值）
    返回 (余额, 差值) 或 (None, None)。
    """
    cur = _balance_num(snap)
    if cur is None:
        return None, None
    try:
        state["balance"] = round(cur, 2)
    except Exception:
        pass
    # 【mk72】基础余额：本轮第一次查到（或显式 as_base）时固定下来
    try:
        _has_base = state.get("baseBalance") is not None
        # 【mk114 优化·C 方案】recalib=True：定期校准 —— 用真实余额重置基准、
        #   把本轮盈亏清零，使「自算余额」的漂移归零（基准时点推进到当前）。
        _recalib = bool(recalib)
        if as_base or not _has_base or _recalib:
            state["baseBalance"] = round(cur, 2)
            _st0 = state.get("settings") or {}
            if not isinstance(_st0, dict):
                _st0 = {}
            _st0["baseBalance"] = round(cur, 2)
            _st0["baseBalanceAt"] = int(time.time())
            if _recalib:
                _st0["lastCalibAt"] = int(time.time())
                _st0["lastCalibBalance"] = round(cur, 2)
                _st0["lastCalibBets"] = int(len(state.get("records") or []))
            state["settings"] = _st0
            if log and as_base:
                log("基础余额已锁定：%s（本轮盈亏以此为基准）" % _fmt_b(cur), "info")
            if log and _recalib and not as_base:
                log("余额已自动校准：%s（自算漂移归零，基准时点推进）" % _fmt_b(cur), "info")
    except Exception:
        pass
    try:
        st = state.get("settings") or {}
        if not isinstance(st, dict):
            st = {}
        prev = st.get("lastBalance")
        st["lastBalance"] = round(cur, 2)
        st["lastBalanceAt"] = int(time.time())
        state["settings"] = st
    except Exception:
        pass

    delta = None
    try:
        logs = state.get("balance_log")
        if not isinstance(logs, list):
            logs = []
        if logs:
            try:
                delta = round(cur - float(logs[-1].get("balance") or 0), 2)
            except Exception:
                delta = None
        logs.append({
            "ts": int(time.time()),
            "balance": round(cur, 2),
            "issue": str(issue or ""),
            "delta": delta,
        })
        # 只保留最近 2000 条，防止文件无限膨胀
        state["balance_log"] = logs[-2000:]
    except Exception:
        pass

    if log and delta is not None and abs(delta) > 1e-9:
        log("余额变动 %s%.2f → 当前 %.2f（期%s）" % (
            "+" if delta > 0 else "", delta, cur, issue or "-"),
            "success" if delta > 0 else "warn")
    return round(cur, 2), delta


def _absorb_balance_receipt(state=None, snap=None, issue=None, log=None):
    """【mk169】把「下注后余额回执」写进既有余额状态机。

    复用 _record_balance_snapshot（不另造字段），额外记录 balanceQuery，
    保证总览页/重启后都能看到这次回执。全程不抛异常，失败只记日志。
    state 缺省时走 api.STATE 代理（自动路由到「当前用户」，与引擎线程一致）。
    返回 (余额, 差值) 或 (None, None)。
    """
    import sys as _sys
    # 取状态：优先用传入的 state，否则用 api.STATE 代理（按当前用户路由）
    _api = _sys.modules.get("api")
    if state is None:
        try:
            state = _api.STATE if _api is not None else None
        except Exception:
            state = None
    if state is None:
        return None, None
    bal, delta = None, None
    try:
        bal, delta = _record_balance_snapshot(state, snap, issue=issue, log=log)
    except Exception as e:
        try:
            if log:
                log("余额回执写回异常: %r" % (e,), "warn")
        except Exception:
            pass
        return None, None
    if bal is None:
        return None, None
    try:
        _tg = snap.get("target") if isinstance(snap, dict) else None
        state["balanceQuery"] = {
            "status": "ok", "target": str(_tg or ""),
            "at": int(time.time()), "amount": round(float(bal), 2),
            "error": "", "tries": 1, "source": "bet_receipt",
        }
        RT["post_balance"] = snap
        RT["post_issue"] = str(issue or "")
    except Exception:
        pass
    try:
        if log:
            log("  下注后余额回执：%s%s（期%s）" % (
                _fmt_b(bal),
                "" if delta is None else "（本次变动 %s%s）" % (
                    "+" if delta > 0 else "", _fmt_b(delta)),
                issue or "-"), "success")
    except Exception:
        pass
    # 立刻落盘，避免「回执已到、进程被重启」导致数据丢（mk156 教训）
    try:
        if _api is not None and hasattr(_api, "_save_state"):
            _api._save_state()
    except Exception:
        pass
    return bal, delta


def _pre_bet_seconds(cfg):
    """触发点 = 距下期开奖剩余多少秒以内开始下发（**越大 = 下得越早**）。

    用户反馈「为什么必须倒计时才下？早下不是更好吗」—— 完全正确。
    历史成因：本项目的触发逻辑由竞品的「期号变更触发」改成「封盘前触发」，
    结果下注时机被压到封盘线附近（距开奖仅 30~60 秒），时间余量极小：
      · 网络慢一点 / TG 限流重试一次 → 直接错过封盘，整期废单
      · 多窗口逐个发（间隔 2~5s），最后一个群更靠后
    而 PC28 每期 210 秒，盘口从上一期开奖后就一直收注，**完全没必要等**。

    现在语义统一为「距开奖多少秒触发」：
        调大 = 更早下（推荐）；调小 = 贴近封盘下。
    默认 150s（≈ 上期开奖后 60 秒就下），留足 2 分钟余量给多群发送和重试。

    安全边界：
      · 下界 5s   —— 再小就没意义
      · 上界 195s —— 再大就会踩到「上一期刚开奖、上游数据还没刷新」，
                     此时 get_latest 可能仍返回旧期号，导致期号算错重复下注。

    【老配置迁移】见 api._migrate_settings()：旧语义（封盘前 N 秒）在
    加载时已一次性改写为新语义并落盘，这里不再做数值猜测。
    """
    try:
        v = int(float(cfg.get("preBetSec")))
    except Exception:
        v = 150
    # 兼容：若配了 closeAheadSec，至少保证领先封盘线 5 秒
    try:
        _ca = int(float(cfg.get("closeAheadSec")))
        if _ca > 0 and v < _ca + 5:
            v = _ca + 5
    except Exception:
        pass
    return max(5, min(v, 195))


def _bet_target(windows, default=None):
    """确定下注目标群：优先第一个 enabled 窗口的 target/username/id。
    【mk94】防「改群后仍发旧群」：每次下注前先从磁盘重读 engine_state.json 的
    windows，用落盘最新值覆盖内存（api._poll_loop 每轮传入的 windows 是内存快照，
    改群只写盘、不重启时内存仍是旧值 → 会继续发到旧群）。读盘失败回退内存态。
    【多用户】读的是「当前用户」的状态文件。
    """
    _os = __import__("os")
    _io = __import__("io")
    _json = __import__("json")
    try:
        if _uc is not None:
            _fp = _uc.path_of("engine_state.json")
        else:
            _fp = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)),
                                "engine_state.json")
        with _io.open(_fp, encoding="utf-8") as _f:
            _d = _json.load(_f)
        # 【mk134】按 TG 账号槽位取：slot>0 用 _slots[N] 里的 windows，
        #   否则会读到主账号的窗口 → 把注发到错误的群。
        _sl = 0
        try:
            _tm = __import__("sys").modules.get("tg_api")
            if _tm is not None:
                _sl = max(0, int(_tm.get_slot() or 0))
        except Exception:
            _sl = 0
        if _sl > 0:
            _dw = ((_d.get("_slots") or {}).get(str(_sl)) or {}).get("windows")
        else:
            _dw = _d.get("windows")
        if isinstance(_dw, list) and _dw:
            windows = _dw
        elif _sl > 0:
            # 该账号还没配窗口时，绝不能用主账号的窗口兜底
            windows = []
    except Exception:
        pass  # 读盘失败用内存态
    for w in (windows or []):
        t = w.get("target") or w.get("username") or w.get("id")
        if t:
            return t
    return default


def _numf(v, d=0.0):
    try:
        return float(v)
    except Exception:
        return d

def _self_destruct_delay(cfg):
    """mk72: 计算本条消息的自毁延时（秒）。
    取 autoDelMin~autoDelMax 区间随机值；两值均 <=0 时返回 0 表示关闭。
    """
    lo = _numf((cfg or {}).get("autoDelMin"), 0.0)
    hi = _numf((cfg or {}).get("autoDelMax"), 0.0)
    if lo <= 0 and hi <= 0:
        return 0.0
    if lo <= 0:
        lo = hi
    if hi <= 0:
        hi = lo
    if lo > hi:
        lo, hi = hi, lo
    return round(random.uniform(lo, hi), 2)

# ===========================================================================
# 【mk335】发送重试
# ---------------------------------------------------------------------------
# 下注消息发送失败（异常 / 非 ok）或回复失败（FLOOD_WAIT 等限流），
# 一律等 3 秒再试，最多 3 次。用户口径：「最大次数只有三次」。
# ===========================================================================
RETRY_MAX = 3          # 总尝试次数（首次 + 2 次重试）
RETRY_GAP = 3.0        # 每次失败后等待秒数


def _log_or_noop(log=None, msg="", level="info"):
    """【mk476】安全日志：log 可能没传进来（老调用点），绝不能因此再抛异常。

    为什么需要它：
      原来 _retry_send_msg / _send_async 直接调 log(...)，但这俩函数
      签名里根本没有 log 参数 → 一旦走到这些分支就 NameError，
      而 NameError 又被上层 except 吞掉，导致「后台发注异常」这种
      毫无信息量的日志，真正的失败原因永远看不到。
    """
    try:
        if callable(log):
            log(msg, level)
    except Exception:
        pass
    return None


def _retry_send_msg(tg, target, text, deadline_sec=None, elapsed=0.0,
                    log=None):
    """带重试的发送。返回 (result_dict, elapsed)。

    重试规则：
      · 任何失败都重试（不只是限流），因为用户要的是「确保每次都能下注成功」
      · 间隔 3 秒；若是 TG 限流（FLOOD_WAIT/SLOWMODE），按它给的秒数走
      · 最多 3 次
      · 剩余预算不够时提前放弃，避免拖到封盘后发废单

    【口径】成功判定只看 tg.send_message 的返回值（ok=True）。
    发出去之后群里到底有没有显示这条消息，**不做二次校验**，默认发送成功。
    （用户明确要求：不要为了「群里收不到」再去查群消息，那会拖慢出单。）
    """
    r = {"ok": False, "msg": ""}
    for attempt in range(RETRY_MAX):
        try:
            r = tg.send_message(target, text)
        except Exception as e:
            r = {"ok": False, "msg": repr(e)}
        if not isinstance(r, dict):
            r = {"ok": bool(r), "msg": ""}
        if r.get("ok"):
            if attempt > 0:
                _log_or_noop(log, "  [重试成功] %s 第 %d 次尝试发出"
                             % (target, attempt + 1), "info")
            return r, elapsed

        # 失败：判断还要不要重试
        if attempt >= RETRY_MAX - 1:
            _log_or_noop(log, "  [重试失败] %s 已尝试 %d 次，放弃"
                         % (target, RETRY_MAX), "warn")
            break

        msg = str(r.get("msg") or "")
        up = msg.upper()
        wait = RETRY_GAP
        # 限流时按 TG 给的时间走（+1 秒余量）
        if any(k in up for k in ("FLOOD", "TOO MANY", "RETRY", "SLOWMODE")):
            try:
                import re as _re2
                mm = _re2.search(r"FLOOD_WAIT[_ ]*(\d+)", up)
                if not mm:
                    mm = _re2.search(r"SLOWMODE[_ ]*(\d+)", up)
                if mm:
                    wait = int(mm.group(1)) + 1
            except Exception:
                pass
            wait = min(max(wait, 2), 30)

        # 剩余预算保护
        if deadline_sec is not None:
            try:
                if wait >= (float(deadline_sec) - 2.0 - elapsed):
                    _log_or_noop(log, "  [重试放弃] %s 剩余时间不足（需等 %ss），不再重试"
                                 % (target, wait), "warn")
                    break
            except Exception:
                pass

        _log_or_noop(log, "  [重试] %s 第 %d 次失败（%s），%ss 后重试" % (
            target, attempt + 1, msg[:80] or "未知错误", wait), "warn")
        time.sleep(wait)
        elapsed += wait
    return r, elapsed


def _send_async(cfg, windows, text, tg, deadline_sec=None, log=None):
    """按配置逐窗口发送。

    deadline_sec: 本次发送的可用时间预算（= 距封盘的剩余秒数）。

    【mk3·修正 · 为什么不再等 betDelay】
        竞品里 betDelay 的语义是「上一期**开奖后**再等 N 秒才下注」，
        是在「期号一变就立刻下」的前提下、加一个冷却间隔用的。
        本项目早已改成「距开奖还剩 N 秒触发」的倒计时模式，
        此时 betDelay 再从触发点往后拖 80s，纯属自我延误：
          · 触发点距开奖 150s，再等 80.5s → 实际发出去只剩 70s 余量
          · 多窗口叠加 interval 后，最后一个群还要更晚
          · 一旦限流重试，直接错过封盘
        所以现在**不再把 betDelay 当作发送前等待**，而是把
        `trigger 剩余时间` 本身当作排期基准：窗口只按 intervalMin~Max
        做间隔错峰（避免同一秒连发触发 TG 限流），立即开始发送。
    """
    # 窗口错峰间隔（避免多群同一秒连发被 TG 限流）；0 时给 2~5s 安全默认
    i_lo = _numf(cfg.get("intervalMin"), 0.0)
    i_hi = _numf(cfg.get("intervalMax"), 0.0)
    if i_hi < i_lo:
        i_lo, i_hi = i_hi, i_lo
    if not i_lo and not i_hi:
        i_lo, i_hi = 2.0, 5.0
    interval = (i_lo + i_hi) / 2.0
    results = []
    _elapsed = 0.0
    for i, w in enumerate(windows):
        # 首窗立即发；后续窗口按 interval 错峰
        d = 0.0 if i == 0 else interval
        # 可用时间保护：等待会把预算用光则放弃等待立即发
        if deadline_sec is not None and d > 0:
            try:
                _budget = max(1.0, float(deadline_sec) - 2.0)
                if (_elapsed + d) >= _budget:
                    d = 0.0
            except Exception:
                pass
        if d > 0:
            time.sleep(d)
            _elapsed += d
        # mk43 修复：发送目标口径与 _bet_target 统一（优先 target），
        # 否则窗口只配 target 字段时这里取到 None，send_message(None,...) 必失败。
        target = (w.get("target") or w.get("username")
                  or w.get("name") or w.get("id"))
        if not target:
            results.append({"window": w.get("title") or w.get("name"),
                            "target": None, "ok": False, "msg": "窗口无有效目标(target/username/id)"})
            continue
        # 【mk335】下注/回复失败自动重试
        #   用户要求：失败就等 3 秒重试，最多 3 次，确保尽量发出去。
        #   两种失败都要覆盖：
        #     ① 发送失败（网络超时、异常、TG 返回非 ok）
        #     ② 回复失败（限流 FLOOD_WAIT，上一条消息没确认送达）
        #   上限 3 次（首次 + 2 次重试），间隔 3 秒；限流时按 TG 给的等待时间走，
        #   但不超过 3 次。剩余时间预算不足则提前放弃，避免发到封盘后成废单。
        r, _elapsed = _retry_send_msg(tg, target, text, deadline_sec, _elapsed,
                                     log=log)
        if not isinstance(r, dict):
            r = {"ok": bool(r), "msg": ""}
        _mid = r.get("msg_id")
        results.append({"window": w.get("title") or w.get("name"),
                        "target": target, "ok": r.get("ok"), "msg": r.get("msg"),
                        "msg_id": _mid})
        # mk72: 发单成功后按 autoDelMin~autoDelMax 随机延时自毁（0=关闭）
        # 【mk86】修复「自毁刚开始有效后面无效」：
        #   ① 原调用无 on_done 日志 → FLOOD_WAIT 删除失败完全静默，用户以为功能坏了
        #   ② 延时加 0~2s 抖动 + 多群逐个延时，避免同一秒 5 个 delete 并发打 TG 触发限流
        if r.get("ok") and _mid and hasattr(tg, "schedule_self_destruct"):
            try:
                _d = _self_destruct_delay(cfg)
                if _d > 0:
                    _d = round(_d + random.uniform(0.0, 2.0), 2)
                    _tg_owner = None
                    try:
                        if _uc is not None:
                            _tg_owner = _uc.get_current()
                    except Exception:
                        pass

                    def _del_done(ok, res, _t=target, _m=_mid, _o=_tg_owner):
                        try:
                            if ok:
                                _log_or_noop(log, "  [自毁OK] %s #%s 已撤回"
                                             % (_t, _m), "info")
                            else:
                                _log_or_noop(log, "  [自毁FAIL] %s #%s %s（已入兜底队列）" % (
                                    _t, _m, str((res or {}).get("msg") or "")[:100]), "warn")
                        except Exception:
                            pass
                    tg.schedule_self_destruct(target, _mid, _d, on_done=_del_done)
            except Exception:
                pass
        if not r.get("ok"):
            # 【mk2·修复】原为 break —— 第一个窗口失败就中断，后面群全部不发。
            # 实测：gansha91 配了 3 个窗口，只要第 1 个发送失败（目标格式错/
            # 未加入该群/瞬时网络抖动），后 2 个群就永远收不到注单。
            # 改为 continue：各窗口独立尝试，一个失败不影响其它窗口。
            continue
    return results


def _start_bg_send(cfg, windows, text, tg, log, deadline_sec=None, issue=None):
    """【mkfix·核心】把发注放到后台线程执行，立即返回。

    背景（本 bug 的根因）：
        api._poll_loop 是**单线程 for 循环逐个用户**调 tick()。而 _send_async()
        开头按配置要 time.sleep(betDelay)，默认 betDelayMin/Max = 80/81 秒。
        于是「第一个命中封盘窗口的用户」会把整个轮询堵死 80 秒；等轮到后面
        的用户时，剩余秒数早已 <= 0，tick 判定 in_window=False 直接返回。
        表现就是：**每期只有一个号能下注，其他号全部静默罢工**。

    修复：发注交给独立线程跑，tick 立即返回，轮询继续服务下一个用户。
        每个用户有各自独立的 TGWorker（独立 session/独立 asyncio 循环），
        并发发送互不干扰。线程内显式 set_current(owner) 保证日志/状态写对用户。
    """
    owner = None
    try:
        if _uc is not None:
            owner = _uc.get_current()
    except Exception:
        owner = None

    _wtoks = []          # 【mk169】本次发送注册的余额回执监听（发注前挂、发注后统一收/销）

    def _run():
        try:
            if _uc is not None and owner:
                _uc.set_current(owner)
        except Exception:
            pass
        try:
            # 【mk169】发注前先挂「被动余额回执监听”——机器人回执可能比注册更快到达。
            #   注意：只监听、不发「余额」关键词，用户侧无任何额外消息。
            try:
                _wmain = str((cfg or {}).get("mainCoin") or "").strip().upper() or None
                if tg and hasattr(tg, "balance_watch_open"):
                    _wseen = set()
                    for _w in (windows or []):
                        _t = str(_w.get("target") or _w.get("username")
                                 or _w.get("name") or _w.get("id") or "")
                        if not _t or _t in _wseen:
                            continue
                        _wseen.add(_t)
                        _tk = tg.balance_watch_open(_t, main_coin=_wmain)
                        if isinstance(_tk, dict) and _tk.get("ok"):
                            _wtoks.append(_tk)
            except Exception as _we:
                log("余额回执监听注册异常: %r" % (_we,), "warn")
            results = _send_async(cfg, windows, text, tg, log=log,
                                  deadline_sec=deadline_sec)
            # 【mk3·可观测性】逐窗口打明细。
            # 历史问题：这里只打一条「成功/失败」汇总，
            # 于是「3 个群有时发 2 个有时发 3 个」完全无法定位是哪个群挂了。
            _okn = 0
            _seen = set()
            for _r in (results or []):
                _t = str(_r.get("target") or "")
                _seen.add(_t)
                _flg = "OK  " if _r.get("ok") else "FAIL"
                if _r.get("ok"):
                    _okn += 1
                log("  [群%s] %-22s %s %s" % (
                    _flg, _t, _r.get("window") or "",
                    ("" if _r.get("ok") else str(_r.get("msg") or "")[:120])),
                    "info" if _r.get("ok") else "warn")
            # 有窗口压根没进 results（异常跳过）也要暴露出来
            for _w in (windows or []):
                _t = str(_w.get("target") or _w.get("username")
                         or _w.get("name") or _w.get("id") or "")
                if _t and _t not in _seen:
                    log("  [群SKIP] %-22s %s 未发送（异常跳过）" % (
                        _t, _w.get("title") or _w.get("name") or ""), "warn")
            _tot = len(windows or [])
            log("封盘前下发 下期%s：%s → %d/%d 群成功" % (
                issue, text, _okn, _tot),
                "success" if _okn else "error")
            try:
                RT["sent"][str(issue)] = results
            except Exception:
                pass
            # 【mk169】等回执并写回余额状态机。
            #   等待上限 12s（机器人回执通常 1~3s）；即便失败也绝不阻断主流程，
            #   更不影响上面的发注结果与自毁队列。
            #
            # 【mk463】监听没拿到时，改走「主动拉取最近消息」兜底。
            #   根因：实时监听注册可能因 TG 未授权/worker 刚启动而失败，
            #   一旦失败就永远收不到回执，余额只能靠本地加减法越算越偏。
            #   拉取路径天然可每期校准，且不依赖监听是否注册成功。
            _got_any = False
            if _wtoks:
                try:
                    _wr = tg.balance_watch_wait_all(_wtoks, wait=12)
                    _items = (_wr or {}).get("items") or {}
                    if not _items:
                        log("  下注后余额回执未收到（%s）" % (
                            (_wr or {}).get("error") or "超时"), "warn")
                    for _ci, _sn in _items.items():
                        try:
                            if isinstance(_sn, dict):
                                _sn.setdefault("target", _ci)
                            _absorb_balance_receipt(None, _sn, issue=issue, log=log)
                            _got_any = True
                        except Exception as _ae:
                            log("余额回执写回失败: %r" % (_ae,), "warn")
                except Exception as _we2:
                    log("余额回执等待异常: %r" % (_we2,), "warn")

            # 【mk463】兜底：主动拉取群里最近消息，找带余额的下注回执
            if not _got_any and tg is not None and windows:
                try:
                    _wmain2 = None
                    try:
                        _wmain2 = str((cfg or {}).get("mainCoin") or "").strip().upper() or None
                    except Exception:
                        _wmain2 = None
                    # 【mk464】优先用「本轮我们发出那条消息的 msg_id」锁定本人
                    #   send_message 返回 msg_id，用它反查 sender_id 最精确，
                    #   零误判（每个用户都能靠这个认自己那条回执）。
                    _mid_map = {}
                    for _r0 in (results or []):
                        if not isinstance(_r0, dict):
                            continue
                        _t0 = str(_r0.get("target") or "").strip()
                        _m0 = _r0.get("msg_id")
                        if _t0 and _m0:
                            _mid_map[_t0] = _m0
                    for _w2 in (windows or []):
                        _t2 = str(_w2.get("target") or _w2.get("username")
                                  or _w2.get("name") or _w2.get("id") or "")
                        if not _t2:
                            continue
                        _sent_mid = _mid_map.get(_t2)
                        try:
                            _fr = tg.fetch_bet_receipt_balance(
                                _t2, limit=15, main_coin=_wmain2, issue=issue,
                                sent_msg_id=_sent_mid)
                        except Exception as _fe:
                            log("  回执拉取异常: %r" % (_fe,), "warn")
                            continue
                        if isinstance(_fr, dict) and _fr.get("ok"):
                            _amt2 = _fr.get("amount")
                            log("  回执校准余额：%s（期%s，来源：主动拉取）" % (
                                _fmt_b(_amt2), issue or "-"), "success")
                            _absorb_balance_receipt(
                                None,
                                {"main_amount": _amt2, "main": _fr.get("main"),
                                 "balances": _fr.get("balances") or {},
                                 "target": _t2},
                                issue=issue, log=log)
                            _got_any = True
                            break
                        else:
                            log("  回执拉取未命中：%s" % (
                                (_fr or {}).get("error") if isinstance(_fr, dict) else _fr,),
                                "warn")
                except Exception as _fe2:
                    log("回执拉取兜底异常: %r" % (_fe2,), "warn")
        except Exception as _e:
            log("后台发注异常(下期%s): %r" % (issue, _e), "warn")
        finally:
            # 【mk169】无论成功失败，必须注销回执监听，防止 handler 泄漏
            try:
                if _wtoks and tg and hasattr(tg, "balance_watch_close_all"):
                    tg.balance_watch_close_all(_wtoks)
            except Exception:
                pass
            try:
                if _uc is not None:
                    _uc.clear_current()
            except Exception:
                pass

    t = threading.Thread(target=_run, name="bgsend-%s" % (owner,), daemon=True)
    t.start()
    return t


def tick(state, pc28, tg, log, GAME_TYPE="jnd28"):
    """被 _poll_loop 每 5 秒调用一次。返回本 tick 的动作描述（或 None）。"""
    if not state.get("engine_running"):
        return None
    if RT["busy"]:
        return None

    cfg = state.get("settings") or sm.parse(sm.dump(sm.DEFAULT))
    strategies = state.get("strategies") or {}
    windows = [w for w in (state.get("windows") or []) if w.get("enabled", True)]

    # 1) 定时窗口
    if not ec.in_schedule(cfg, _now_min_cn()):
        return "non-schedule"

    # 2) 拿当前期 + 历史
    issue = state.get("current_issue")
    if not issue:
        return None
    q = str(issue.get("qishu") or "")
    hist = pc28.get_history(GAME_TYPE, 30) or []
    hist_map = {str(x.get("qishu")): x for x in hist}

    # 3) 结算上一期
    # 【自动追号】独立结算：命中判定用真实和值，赔率取盘口 sumnum
    try:
        _chr = cs.settle(hist_map, log)
        if _chr:
            RT["profit"] += _chr["profit"]
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            if _chr["win"]:
                RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                RT["lose_streak"] = 0
            else:
                RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                RT["win_streak"] = 0
            try:
                state.setdefault("records", []).append({
                    "issue": _chr["issue"], "text": "\u548c\u503c%d" % _chr["number"],
                    "betText": _chr.get("betText") or "",
                    "amount": _chr["amount"], "actual": str(_chr["sum"]),
                    "status": "win" if _chr["win"] else "lose",
                    "profit": _chr["profit"], "ts": int(time.time()),
                    "sum": _chr["sum"], "dir": "", "oe": "",
                    "core": "chase",
                })
            except Exception:
                pass
            if _chr.get("stopped"):
                log("自动追号已停止：%s" % (_chr.get("reason") or ""), "warn")
    except Exception as _e:
        log("自动追号结算异常: %r" % (_e,), "warn")
    # 【杀组算法】独立结算：按真实和值判定大小/单双/组合盘，并推进倍投档位
    try:
        _bhr = bs.settle(hist_map, log)
        if _bhr:
            RT["profit"] += _bhr["profit"]
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            try:
                state.setdefault("records", []).append({
                    "issue": _bhr["issue"],
                    "text": " ".join(_bhr.get("hit") or []) or "杀组算法",
                    "betText": _bhr.get("betText") or "",
                    "amount": _bhr["amount"], "actual": str(_bhr["sum"]),
                    "status": "win" if _bhr["win"] else "lose",
                    "profit": _bhr["profit"], "ts": int(time.time()),
                    "sum": _bhr["sum"], "dir": "", "oe": "",
                    "core": "bet",
                })
            except Exception:
                pass
    except Exception as _e:
        log("杀组算法结算异常: %r" % (_e,), "warn")
    # 【特殊杀组】独立结算：一注组合 + 一注单双
    try:
        _phr = ps.settle(hist_map, log)
        if _phr:
            RT["profit"] += _phr["profit"]
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            try:
                state.setdefault("records", []).append({
                    "issue": _phr["issue"],
                    "text": " ".join(_phr.get("hit") or []) or "特殊杀组",
                    "betText": _phr.get("betText") or "",
                    "stake": _phr.get("stake"),
                    "payout": _phr.get("payout"),
                    "amount": _phr["amount"], "actual": str(_phr["sum"]),
                    "status": "win" if _phr["win"] else "lose",
                    # mk336-record：带上返本标记，前端显示成「返」
                    "refund": bool(_phr.get("refund")),
                    "profit": _phr["profit"], "ts": int(time.time()),
                    "sum": _phr["sum"], "dir": "", "oe": "",
                    "core": "pair",
                })
            except Exception:
                pass
    except Exception as _e:
        log("特殊杀组结算异常: %r" % (_e,), "warn")
    # 【长龙捕手】独立结算：龙势出注
    try:
        _dhr = ds.settle(hist_map, log)
        if _dhr:
            RT["profit"] += _dhr["profit"]
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            if _dhr["win"]:
                RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                RT["lose_streak"] = 0
            else:
                RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                RT["win_streak"] = 0
            try:
                state.setdefault("records", []).append({
                    "issue": _dhr["issue"],
                    "text": " ".join(_dhr.get("hit") or []) or "长龙捕手",
                    "betText": _dhr.get("betText") or "",
                    "stake": _dhr.get("stake"),
                    "payout": _dhr.get("payout"),
                    "amount": _dhr.get("stake"), "actual": str(_dhr["sum"]),
                    "status": "win" if _dhr["win"] else "lose",
                    "profit": _dhr["profit"], "ts": int(time.time()),
                    "sum": _dhr["sum"], "dir": "", "oe": "",
                    "core": "dragon",
                })
            except Exception:
                pass
    except Exception as _e:
        log("长龙捕手结算异常: %r" % (_e,), "warn")
    # 【最优组合】独立结算：EV 最优配比出注（正期望盘口）
    try:
        _ehr = evs.settle(hist_map, log)
        if _ehr:
            RT["profit"] += _ehr["profit"]
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            if _ehr["win"]:
                RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                RT["lose_streak"] = 0
            else:
                RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                RT["win_streak"] = 0
            try:
                state.setdefault("records", []).append({
                    "issue": _ehr["issue"],
                    "text": " ".join(_ehr.get("hit") or _ehr.get("refund") or []) or "最优组合",
                    "betText": _ehr.get("betText") or "",
                    "stake": _ehr.get("stake"),
                    "payout": _ehr.get("payout"),
                    "amount": _ehr.get("stake"), "actual": str(_ehr["number"]),
                    "status": "win" if _ehr["win"] else "lose",
                    "profit": _ehr["profit"], "ts": int(time.time()),
                    "sum": _ehr["number"], "dir": "", "oe": "",
                    "core": "ev",
                })
            except Exception:
                pass
    except Exception as _e:
        log("最优组合结算异常: %r" % (_e,), "warn")
    # 【伺机而动】独立结算：多任务，逐个按真实开奖判定
    if ws is not None:
        try:
            _wlist = ws.settle(hist_map, log) or []
            for _whr in _wlist:
                RT["profit"] += _whr["profit"]
                RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
                RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
                if _whr["win"]:
                    RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                    RT["lose_streak"] = 0
                else:
                    RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                    RT["win_streak"] = 0
                try:
                    state.setdefault("records", []).append({
                        "issue": _whr["issue"],
                        "text": " ".join(_whr.get("hit") or []) or "伺机而动",
                        "betText": _whr.get("betText") or "",
                        "stake": _whr.get("stake"),
                        "amount": _whr["amount"], "actual": str(_whr["sum"]),
                        "status": "win" if _whr["win"] else "lose",
                        "profit": _whr["profit"], "ts": int(time.time()),
                        "sum": _whr["sum"], "dir": "", "oe": "",
                        "core": "wait:%s" % (_whr.get("playName") or ""),
                    })
                except Exception:
                    pass
                if _whr.get("stop"):
                    log("伺机而动「%s」：%s（已回到监听状态）" % (
                        _whr.get("playName") or "", _whr.get("reason") or ""), "info")
        except Exception as _e:
            log("伺机而动结算异常: %r" % (_e,), "warn")
    # 【自定义玩法】总开关打开时，结算全部自定义策略（多条同时运行）
    try:
        _cplist, _cps = cpx.all_active()
        for _cpl in _cplist:
            if not _cpl.get("lastBet"):
                continue
            _cr = cpx.settle(_cpl, hist_map, log)
            if _cr:
                RT["profit"] += _cr["profit"]
                RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
                RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
                if _cr["win"]:
                    RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                    RT["lose_streak"] = 0
                else:
                    RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                    RT["win_streak"] = 0
                try:
                    state.setdefault("records", []).append({
                        "issue": "", "text": "自定义 %s" % (_cr.get("actual") or ""),
                        "amount": None, "actual": _cr.get("actual"),
                        "status": "win" if _cr["win"] else "lose",
                        "profit": _cr["profit"], "ts": int(time.time()),
                        "sum": _cr.get("sum"), "dir": "", "oe": "",
                        "core": "custom:%s" % (_cpl.get("name") or ""),
                    })
                except Exception:
                    pass
                if _cr.get("stopped"):
                    # 多策略同时运行：只停这一条，其它条继续（不再整个引擎停止）
                    log("自定义策略「%s」已达最大连输期数，该条停止下注（其它策略继续）"
                        % (_cpl.get("name") or ""), "warn")
    except Exception as _e:
        log("自定义结算异常: %r" % (_e,), "warn")

    # 【策略大厅·打通】马丁策略启用时，先结算马丁注单（按真实开奖逐位置推进状态机）
    try:
        _mcfg = em.load()
        _cmode = False
        try:
            _cpx_d, _ = cpx.current()
            _cmode = bool(_cpx_d) or cpx.master_enabled()
        except Exception:
            _cmode = False
        # 【mk454】hunter_all 策略走 hunter_store 自己的结算
        _is_hunter = str(_mcfg.get("id") or "") == "hunter_all"
        if (not _cmode) and _is_hunter:
            try:
                import hunter_store as _HS
                _hr = _HS.settle_for_engine(hist_map, log)
                if _hr:
                    RT["profit"] += _hr["profit"]
                    RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
                    RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
                    if _hr["win"]:
                        RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                        RT["lose_streak"] = 0
                    else:
                        RT["win_streak"] = 0
                        RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
            except Exception as _he:
                log("伺机而动结算异常: %r" % (_he,), "warn")
        elif (not _cmode) and em.is_active(_mcfg) and _mcfg.get("lastBet"):
            _mr = em.settle(_mcfg, hist_map, log)
            if _mr:
                RT["profit"] += _mr["profit"]
                RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
                RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
                if _mr["win"]:
                    RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                    RT["lose_streak"] = 0
                else:
                    RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                    RT["win_streak"] = 0
                try:
                    state.setdefault("records", []).append({
                        "issue": _mcfg.get("lastBetIssue") or "",
                        "text": "马丁 %s" % (_mr.get("actual") or ""),
                        "amount": None, "actual": _mr.get("actual"),
                        "status": "win" if _mr["win"] else "lose",
                        "profit": _mr["profit"], "ts": int(time.time()),
                        "sum": _mr.get("sum"), "dir": "", "oe": "",
                        "core": _mcfg.get("id"),
                    })
                except Exception:
                    pass
                if _mr.get("allExhausted"):
                    state["engine_running"] = False
                    RT["stopped_reason"] = "马丁策略全部位置已到末档（c<=1 无法回本）"
                    log("马丁策略全部位置超出有效档位，引擎自动停止（防 c<1 必死档）", "warn")
                    return "stopped:martingale-exhausted"
    except Exception as _e:
        log("马丁结算异常: %r" % (_e,), "warn")

    if RT["pending"]:
        profit, win, actual, sumv = _settle(RT["pending"], hist_map)
        if actual is not None:
            # 修复 v5#3：倍投基准统一走 bet_judge（draw/loss 两种模式），
            # 结算口径与倍投口径不再分裂。
            RT["last_bet_shape"] = "".join(_extract_shapes(RT["pending"].get("bet") or ""))
            RT["last_draw"] = dict(hist_map.get(str(RT["pending"].get("issue"))) or {})
            RT["last_settled_profit"] = profit
            try:
                RT["last_is_lose"] = bool(ec.bet_judge(cfg, RT.get("last_draw"), RT))
            except Exception:
                RT["last_is_lose"] = not win
            RT["profit"] += profit
            RT["peak_profit"] = max(RT["peak_profit"], RT["profit"])
            # mk43 修复：维护连输/连赢计数器（chase/倍投的唯一触发依据）
            if RT["last_is_lose"]:
                RT["lose_streak"] = int(RT.get("lose_streak") or 0) + 1
                RT["win_streak"] = 0
            else:
                RT["win_streak"] = int(RT.get("win_streak") or 0) + 1
                RT["lose_streak"] = 0
            RT["settled_rounds"] = int(RT.get("settled_rounds") or 0) + 1
            state.setdefault("records", []).append({
                "issue": RT["pending"].get("issue"),
                "text": RT["pending"].get("bet"),
                "amount": RT["pending"].get("amount"),
                "actual": actual, "status": "win" if win else "lose",
                "profit": profit, "ts": int(time.time()),
                "sum": sumv,
                "dir": (actual[:1] if actual else ""),
                "oe": (actual[1:2] if actual else ""),
            })
            log("第%s期结算 %s 利润%.2f，累计%.2f" % (
                RT["pending"].get("issue"), "赢" if win else "输",
                profit, RT["profit"]), "success" if win else "warn")
            RT["pending"] = None

    # 4) 判停（含余额）
    # 修复 v5#4：删除 `RT["rounds"] + 0` 死代码，轮次只在发注成功处 +1（见下方）
    bal = float((state.get("user") or {}).get("balance") or 0)
    reason = ec.check_stop_conditions(cfg, RT, bal)
    if reason:
        state["engine_running"] = False
        RT["stopped_reason"] = reason
        log("引擎自动停止：%s" % reason, "warn")
        return "stopped:" + reason

    # 5) 封盘前触发（v6 改造：由"期号变更"改为"封盘前 N 秒"）
    #    逻辑：拿下一期期号 + 剩余秒数，当 0 < left <= preBetSec 且该期未发过 → 发注。
    #    同一期只发一次（pre_sent_issue 去重）；发注目标是"下一期"，不是当前已开奖期。
    pre_sec = _pre_bet_seconds(cfg)
    try:
        nxt_issue, left = pc28.get_next_issue_info(GAME_TYPE)
    except Exception as e:
        log("取下一期信息失败 %r" % (e,), "warn")
        nxt_issue, left = None, None

    if not nxt_issue or left is None:
        # mk43 修复：上游抖动时不再静默跳过整期，有限频告警（60s 内只报一次），
        # 避免"上游挂了但用户毫无感知"导致整期漏单。
        _warn_ts = float(RT.get("_next_issue_warn_ts") or 0)
        if time.time() - _warn_ts > 60:
            RT["_next_issue_warn_ts"] = time.time()
            log("封盘前检查失败：上游未返回下一期信息（get_next_issue_info=None），本期跳过",
                "warn")
        return None

    in_window = (0 < int(left) <= pre_sec)
    # 【mk114 修复·重复下单】去重改为「持久化已发期号」+ 内存双保险。
    #   旧实现只看内存 RT["pre_sent_issue"]，而 reset_runtime()（启动引擎 / 策略切换）
    #   会把它清零 → 同一期在封盘前又发一次，表现为「封盘后又下一次」。
    #   现在把已发期号写进 state["settings"]["sentIssues"]（_save_state 会持久化），
    #   无论内存怎么重置都不会同期重发。
    _sent_list = (state.get("settings") or {}).get("sentIssues") or []
    _sent_set = set(str(x) for x in _sent_list)
    already = (str(nxt_issue) == str(RT.get("pre_sent_issue"))) or (str(nxt_issue) in _sent_set)
    if not in_window:
        return None
    if already:
        return None

    # —— 命中封盘前窗口，开始组装下期投注 ——
    # 用"下一期"作为目标期号生成文案
    fake_issue = {"qishu": nxt_issue}
    # mk40：取前端 5 玩法真实配置，构造决策上下文（连挂/上期形态/金额基准）
    play_cfg = state.get("play_cfg") or {}
    _bet_ctx = {
        "runtime": {
            "lose_streak": int(RT.get("lose_streak") or 0),
            "win_streak": int(RT.get("win_streak") or 0),
            "last_bet_shape": RT.get("last_bet_shape") or "",
            "last_is_lose": bool(RT.get("last_is_lose")),
            "profit": RT.get("profit") or 0,
            "rounds": RT.get("rounds") or 0,
        },
        "base_amount": float(cfg.get("amount") or 1),
        "engine": "mk40",
    }
    # 【下注方式二选一】custom=自定义玩法（多条同时运行）；builtin=自带策略（马丁）
    _ctext = None
    _camt = None
    _cmeta = None
    _cplay = None
    _csent = []          # [(play, meta)] 多条策略，发注后逐条记录注单
    try:
        _cplist, _ = cpx.all_active()
        _segs = []
        _sumamt = 0.0
        for _cp in _cplist:
            try:
                _cb = cpx.build(_cp)
            except Exception as _e:
                log("自定义组单异常(%s): %r" % (_cp.get("name") or "", _e), "warn")
                continue
            if not _cb:
                continue       # 该条已达最大连输 -> 跳过，其它条继续
            _t, _a, _m = _cb
            _segs.append(_t)
            _sumamt += float(_a or 0)
            _csent.append((_cp, _m))
        if _segs:
            _ctext = " ".join(_segs)
            _camt = round(_sumamt, 2)
            _cmeta = _csent[0][1]
    except Exception as _e:
        log("自定义组单异常: %r" % (_e,), "warn")

    # 【策略大厅·打通】马丁核心策略启用 → 用马丁文案（A/B/C 位覆盖码 + 阶梯注额）
    _mtext = None
    _mamt = None
    _mmeta = None
    _mcfg2 = None
    try:
        _mcfg2 = em.load()
        # 【mk454】hunter_all：交给 hunter_store 出单（52 条独立线）
        _is_hunter2 = (str(_mcfg2.get("id") or "") == "hunter_all")
        if _ctext is None and _is_hunter2 and em.is_active(_mcfg2):
            try:
                import hunter_store as _HS2
                _hb = _HS2.build_for_engine(issue=nxt_issue)
                if _hb:
                    _mtext, _mamt, _mmeta = _hb
                else:
                    return "pre-hunter-no-trigger"   # 还没到 4 连挂
            except Exception as _he2:
                log("伺机而动出单异常: %r" % (_he2,), "warn")
                return "pre-hunter-error"
        elif _ctext is None and em.is_active(_mcfg2):
            _b = em.build(_mcfg2)
            if _b:
                _mtext, _mamt, _mmeta = _b
            else:
                return "pre-mart-no-position"   # 所有位置都已停投
    except Exception as _e:
        log("马丁组单异常: %r" % (_e,), "warn")

    # 【自动追号】独立于「下注方式二选一」，开关打开即按固定注额追同一和值
    _chase_text = None
    _chase_amt = None
    _chase_meta = None
    try:
        _cb2 = cs.build()
        if _cb2:
            _chase_text, _chase_amt, _chase_meta = _cb2
    except Exception as _e:
        log("自动追号组单异常: %r" % (_e,), "warn")
    # 【杀组算法】独立于下注方式，开关打开即按各组设置出注
    _bet_text = None
    _bet_amt = None
    _bet_meta = None
    try:
        _bb = bs.build()
        if _bb:
            _bet_text, _bet_amt, _bet_meta = _bb
    except Exception as _e:
        log("杀组算法组单异常: %r" % (_e,), "warn")
    # 【特殊杀组】独立于其他下注方式
    _pair_text = None
    _pair_amt = None
    _pair_meta = None
    try:
        _pb = ps.build()
        if _pb:
            _pair_text, _pair_amt, _pair_meta = _pb
    except Exception as _e:
        log("特殊杀组组单异常: %r" % (_e,), "warn")
    # 【长龙捕手】独立于其他下注方式（顺势跟龙：龙长 >= 阈值就押这条龙）
    _drag_text = None
    _drag_amt = None
    _drag_meta = None
    try:
        _db = ds.build()
        if _db:
            _drag_text, _drag_amt, _drag_meta = _db
    except Exception as _e:
        log("长龙捕手组单异常: %r" % (_e,), "warn")
    # 【最优组合】独立于其他下注方式：按精确枚举的正期望配比出注
    _ev_text = None
    _ev_amt = None
    _ev_meta = None
    try:
        _eb = evs.build()
        if _eb:
            _ev_text, _ev_amt, _ev_meta = _eb
    except Exception as _e:
        log("最优组合组单异常: %r" % (_e,), "warn")
    # 【伺机而动】连败触发式下注（独立模块）：只有状态机处于「下注中」才出单
    _wait_text = None
    _wait_amt = None
    _wait_meta = None
    if ws is not None:
        try:
            _wb = ws.build()
            if _wb:
                _wait_text, _wait_amt, _wait_meta = _wb
        except Exception as _e:
            log("伺机而动组单异常: %r" % (_e,), "warn")
    # 【mk114 重构·多模块叠加】旧逻辑是「谁命中就用谁」的互斥链，导致同时开多个
    #   模块时后面的被静默丢弃 —— 典型现象就是「追号开关开了却没效果」
    #   （只要同期还开着最优组合/马丁/杀组算法，追号就永远不出注）。
    #   现在改为叠加：本期所有已开启模块的注单合并成一张单发出，
    #   金额取各部件之和；各模块仍各自 mark_sent 独立结算，互不干扰。
    _parts = []          # [(text, amt)]
    if _ctext is not None:
        _parts.append((_ctext, _camt))
    if _mtext is not None:
        _parts.append((_mtext, _mamt))
    if _chase_text:
        _parts.append((_chase_text, _chase_amt))
    if _bet_text:
        _parts.append((_bet_text, _bet_amt))
    if _pair_text:
        _parts.append((_pair_text, _pair_amt))
    if _drag_text:
        _parts.append((_drag_text, _drag_amt))
    if _ev_text:
        _parts.append((_ev_text, _ev_amt))
    if _wait_text:
        _parts.append((_wait_text, _wait_amt))
    _legacy_text = None
    if not _parts:
        # 老协议兜底：仅当「投注配置」页确实有玩法开启时才参与组单。
        # 残留的 strategies.regular=True 不再能绕过卡片偷偷发注。
        _legacy_on = any(bool(strategies.get(_k))
                         for _k in ("regular", "algorithm", "dragon", "miss"))
        if _legacy_on:
            _lmsgs = ec.build_bet_message(cfg, fake_issue, strategies, hist,
                                          play_cfg=play_cfg, ctx=_bet_ctx)
            if _lmsgs:
                _legacy_text = _lmsgs[0]["content"]
        if not _legacy_text:
            return "pre-no-prediction"

    # mk68: 跟投模式已交 follow_watch.py 真跟投（监听目标用户实时复制），
    # 引擎不再自行预测发单，避免与跟投双发。
    try:
        _st = (state or {}).get("strategies") or {}
        if _st.get("chase"):
            _fw_on = False
            try:
                from follow_watch import WATCHER as _FW
                _fw_on = bool((getattr(_FW, "cfg", None) or {}).get("enabled"))
            except Exception:
                _fw_on = False
            if _fw_on:
                return "pre-delegated-to-follow"
    except Exception:
        pass

    # 汇总文案：所有已开启模块空格拼接；无卡片则用老协议文案
    if _parts:
        text = " ".join(str(p[0]) for p in _parts if p and p[0])
    else:
        text = _legacy_text or ""
    # mk43 修复：amt 必须等于文案里各注金额之和（内容/金额 空格循环）。
    _sum_amt = 0.0
    for _tok in str(text or "").replace("|", " ").split():
        if "/" in _tok:
            try:
                _sum_amt += float(_tok.rsplit("/", 1)[1])
            except Exception:
                pass
    # 【mk114】多模块叠加后，金额直接取文案求和（最可靠）；
    #   单模块时仍用其组件上报金额兜底（兼容旧接口），二者应一致。
    _part_amt = 0.0
    for _p in _parts:
        try:
            _part_amt += float(_p[1] or 0)
        except Exception:
            pass
    _single_only = (len(_parts) <= 1)
    _chase_only = bool(_chase_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _chase_text)
    _bet_only = bool(_bet_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _bet_text)
    _pair_only = bool(_pair_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _pair_text)
    _drag_only = bool(_drag_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _drag_text)
    _ev_only = bool(_ev_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _ev_text)
    _wait_only = bool(_wait_text) and _single_only and \
        (len(_parts) == 1 and _parts[0][0] == _wait_text)
    if _camt is not None and not _parts:
        amt = round(float(_camt), 2)      # 自定义：Σ 各项金额（含倍投）
    elif _mamt is not None and not _parts:
        amt = round(float(_mamt), 2)      # 马丁：金额 = Σ(每码注额 × 码数)
    elif _sum_amt > 0:
        amt = round(_sum_amt, 2)          # 叠加场景：以文案求和为准
    elif _part_amt > 0:
        amt = round(_part_amt, 2)
    elif _chase_only:
        amt = round(float(_chase_amt), 2)
    elif _bet_only:
        amt = round(float(_bet_amt), 2)
    elif _pair_only:
        amt = round(float(_pair_amt), 2)
    elif _drag_only:
        amt = round(float(_drag_amt), 2)
    elif _ev_only:
        amt = round(float(_ev_amt), 2)
    elif _wait_only:
        amt = round(float(_wait_amt), 2)
    else:
        amt = round(_sum_amt, 2) if _sum_amt > 0 else \
            float(cfg.get("amount") or (state.get("settings") or {}).get("amount") or 1)

    target = _bet_target(windows)

    RT["busy"] = True
    try:
        # 5.1) 下注前静默实时查余额（不弹窗），拿到快照供低余额判断
        # mk71: 全局余额策略 lowBalanceAction 三分支
        #   no_check  = 不查余额直接下注（跳过查询与门槛判断）
        #   continue  = 查了余额，不足也继续下注
        #   auto_stop = 查了余额，不足则本期跳过
        _lba = str(cfg.get("lowBalanceAction") or "no_check").strip()
        if _lba not in ("no_check", "continue", "auto_stop"):
            _lba = "no_check"
        snap = None
        if _lba != "no_check" and tg and target:
            snap = _pre_bet_balance(tg, target, 8,
                                    main_coin=str((state.get("settings") or {}).get("mainCoin") or ""))
        RT["pre_balance"] = snap
        RT["low_balance_action"] = _lba
        # 【余额口径】把本次真实查到的余额落盘（不随引擎重置），并记入余额历史
        if snap:
            try:
                # 【mk114 优化·C 方案】每 N 期校准一次：本次查询若落在校准点，
                # 用真实余额重置基准（漂移归零），否则仅记录快照。
                _rc_every = 20
                try:
                    _rc_every = int((state.get("settings") or {}).get("calibEvery") or 20)
                    if _rc_every < 1:
                        _rc_every = 20
                except Exception:
                    _rc_every = 20
                _rc_last = 0
                try:
                    _rc_last = int((state.get("settings") or {}).get("lastCalibBets") or 0)
                except Exception:
                    _rc_last = 0
                _rc_now = int(len(state.get("records") or []))
                _rc_do = (_rc_now - _rc_last) >= _rc_every
                _record_balance_snapshot(state, snap, nxt_issue, log,
                                         recalib=bool(_rc_do))
                if _rc_do:
                    RT["last_calib_issue"] = str(nxt_issue)
            except Exception as _e:
                log("余额快照记录失败: %r" % (_e,), "warn")
        # mk68: 未配置 minBalance 时默认按本次文案实需金额作门槛（否则门槛=0 使检查失效）
        _cfg_guard = float(cfg.get("minBalance") or 0)
        low_guard = _cfg_guard if _cfg_guard > 0 else float(amt or 0)
        if _lba == "auto_stop" and snap and low_guard > 0:
            try:
                cur_amt = float(snap.get("main_amount") or 0)
            except Exception:
                cur_amt = 0.0
            if cur_amt < low_guard:
                RT["pre_sent_issue"] = str(nxt_issue)   # 本期跳过，避免每 5s 重试
                RT["pre_window_left"] = int(left)
                return "pre-skip-low-balance(%.4f<%s)" % (cur_amt, low_guard)

        # 【mk114 重构·多模块叠加】text 已在上面汇总了所有已开启模块的注单，
        #   这里直接使用，不再重复拼接（旧互斥链的 _extra 拼接已废弃）。
        send_text = text
        # 【mk233】免费版必须带 "419FT" 前缀（单独一行）。
        #   VIP 版不带。判定走 api._plan_of，取不到时按 VIP 处理（不误伤付费用户）。
        try:
            # 【mk287】api.py 以 __main__ 运行，import api 会拿到空副本
            #   （USERS 为空 → _plan_of 返回 free → VIP 也被加前缀）。
            #   必须从 sys.modules 里找真正在跑的那个模块。
            _uname0 = None
            try:
                import user_ctx as _uc0
                _uname0 = _uc0.get_current()
            except Exception:
                _uname0 = None
            _api0 = None
            try:
                import sys as _sys0
                for _nm0 in ("__main__", "api"):
                    _m0 = _sys0.modules.get(_nm0)
                    if _m0 is not None and hasattr(_m0, "_plan_of"):
                        _api0 = _m0
                        break
                if _api0 is None:
                    import api as _api0  # 兜底
            except Exception:
                _api0 = None
            _plan0 = "vip"
            if _api0 is not None and _uname0:
                try:
                    _plan0 = _api0._plan_of(_uname0)
                except Exception:
                    _plan0 = "vip"
            if _plan0 == "free" and send_text and not str(send_text).startswith("419FT"):
                send_text = "419FT\n" + str(send_text)
                log("免费版注单已加 419FT 前缀", "info")
        except Exception as _e:
            log("免费版前缀处理异常: %r" % (_e,), "warn")
        # 【mk224】期号占位：在真正发送之前就把本期写进持久化 sentIssues。
        #   原实现只在发送流程末尾写入，而 _start_bg_send 是后台线程，
        #   下一轮 tick（5s 后）读不到本期 → 同一期重复生成注单
        #   （线上实测 3498239 一期生成 4 份不同内容）。
        #   这里「先占位再发送」：发送失败也不回滚，宁可少发一次，
        #   也不能同期重复下单造成资金损失。
        try:
            _st2 = state.get("settings")
            if not isinstance(_st2, dict):
                _st2 = {}
                state["settings"] = _st2
            _sal2 = _st2.get("sentIssues")
            if not isinstance(_sal2, list):
                _sal2 = []
            _sv2 = str(nxt_issue)
            if _sv2 not in _sal2:
                _sal2.append(_sv2)
            _st2["sentIssues"] = _sal2[-200:]
        except Exception as _e:
            log("期号占位失败: %r" % (_e,), "warn")
        if windows and tg:
            # 【mkfix·核心】后台线程发送，tick 立即返回，不再堵死单线程轮询。
            # 详见 _start_bg_send 的说明（这是「只有一个号能下注」的根因修复）。
            # 【mk2】deadline 用「距封盘的剩余秒数」：left 是距*开奖*秒数，
            # 减去封盘提前量才是真正可用的发送时间预算。
            try:
                _ca = int(float((cfg or {}).get("closeAheadSec") or 30))
            except Exception:
                _ca = 30
            _to_close = int(left) - max(0, _ca)
            _start_bg_send(cfg, windows, send_text, tg, log,
                           deadline_sec=max(1, _to_close), issue=nxt_issue)
            results = []
            log("封盘前%s秒 下期%s 下发（后台发送）：%s（距开奖%s秒 / 距封盘%s秒）" % (
                pre_sec, nxt_issue, send_text, left, _to_close), "info")
        else:
            results = []
            log("封盘前 下期%s 生成：%s（无窗口/TG未连接，仅记录）" % (nxt_issue, send_text), "info")

        RT["sent"][str(nxt_issue)] = results
        # 自定义：逐条记录本期注单，供下一期按真实开奖结算（多条同时运行）
        if _csent:
            for _cp, _m in _csent:
                try:
                    cpx.mark_sent(_cp, nxt_issue, _m)
                except Exception as _e:
                    log("自定义记录注单失败: %r" % (_e,), "warn")
        elif _mtext is not None and _mmeta is not None and _mcfg2 is not None:
            # 【mk455 修复】hunter 策略的 meta 不能喂给 em.mark_sent：
            #   em.mark_sent 会把它写进 engine_core_mart 的 lastBet，
            #   切回马丁策略时拿到的就是脏数据，会算错账。
            #   hunter 自己在 build_for_engine() 里已经 mark_bet 过，这里跳过即可。
            if _mmeta.get("hunter"):
                pass
            else:
                try:
                    em.mark_sent(_mcfg2, nxt_issue, _mmeta)
                except Exception as _e:
                    log("马丁记录注单失败: %r" % (_e,), "warn")
        if _chase_text and _chase_meta is not None:
            try:
                cs.mark_sent(nxt_issue, _chase_meta)
            except Exception as _e:
                log("自动追号记录注单失败: %r" % (_e,), "warn")
        if _bet_text and _bet_meta is not None:
            try:
                bs.mark_sent(nxt_issue, _bet_meta)
            except Exception as _e:
                log("杀组算法记录注单失败: %r" % (_e,), "warn")
        if _pair_text and _pair_meta is not None:
            try:
                ps.mark_sent(nxt_issue, _pair_meta)
            except Exception as _e:
                log("特殊杀组记录注单失败: %r" % (_e,), "warn")
        if _drag_text and _drag_meta is not None:
            try:
                ds.mark_sent(nxt_issue, _drag_meta)
            except Exception as _e:
                log("长龙捕手记录注单失败: %r" % (_e,), "warn")
        if _ev_text and _ev_meta is not None:
            try:
                evs.mark_sent(nxt_issue, _ev_meta)
            except Exception as _e:
                log("最优组合记录注单失败: %r" % (_e,), "warn")
        if _wait_text and _wait_meta is not None:
            try:
                ws.mark_sent(nxt_issue, _wait_meta)
            except Exception as _e:
                log("伺机而动记录注单失败: %r" % (_e,), "warn")
        RT["last_issue"] = str(nxt_issue)
        RT["pre_sent_issue"] = str(nxt_issue)
        # 【mk114 修复·重复下单】持久化已发期号（保留最近 200 期），
        # 使去重不再依赖可被 reset_runtime() 清零的内存变量。
        try:
            _stsettings = state.get("settings")
            if not isinstance(_stsettings, dict):
                _stsettings = {}
                state["settings"] = _stsettings
            _sal = _stsettings.get("sentIssues")
            if not isinstance(_sal, list):
                _sal = []
            _sv = str(nxt_issue)
            if _sv not in _sal:
                _sal.append(_sv)
            _stsettings["sentIssues"] = _sal[-200:]
        except Exception as _e:
            log("已发期号落盘失败: %r" % (_e,), "warn")
        RT["pre_window_left"] = int(left)
        RT["rounds"] += 1
        shapes_n = len(_extract_shapes(text)) or 1
        RT["pending"] = None if (_chase_only or _bet_only or _pair_only or _drag_only or _ev_only or _wait_only) else {"issue": str(nxt_issue), "bet": text, "amount": amt,
                         "unit_amount": round(amt / shapes_n, 2),
                         "bet_count": shapes_n, "ts": time.time()}
        return "pre-bet:%s@%ss-left" % (nxt_issue, left)
    finally:
        RT["busy"] = False
    return "bet:" + q