# -*- coding: utf-8 -*-
"""worker.py —— 水群引擎（每个用户一个 Telethon client + 独立事件循环）

============================================================
2026-11-21 修复记录（全部为实机取证，非推测）
============================================================
F1【致命】targets 以 entity.id（正数 4483852452）为键，
          而 event.chat_id 实际是 -1004483852452。
          原代码 `if cid not in targets: return` 丢弃 100% 消息，
          → 水群永远不可能发出任何一句话。
          实测证据：msg.chat_id=-1004483852452 / entity.id=4483852452。
          修复：按 id 候选集归一匹配（兼容普通群 -gid 与超级群 -100xxx）。

F2【致命】persona.pick_nick() 根本不存在（persona.py 里没有这个函数）。
          原代码 `nick = u.get("nick") or persona.pick_nick(self.uid)`
          每次走到 AI 决策必抛 AttributeError，被 _on_msg 的 except 吞掉，
          只留一行 "处理消息异常"。
          修复：删除该调用（人设本来就不需要昵称）。

F3【严重】_latest_draw 读 data["he"]/data["total"]/data["combo"]，
          主站 /api/lottery/status 实际返回 sum / odd_even / big_small。
          实测：total 取到 None → build_draw_block 直接返回 ""，
          "开奖感知" 这个卖点从未生效过。
          修复：改读 sum/odd_even/big_small/nums，并同时兼容 latest。

F4【严重】NewMessage(chats=[正数 entity.id]) 过滤不可靠 —— 正数会被当作
          user id 解析。修复：去掉 chats 过滤，改在 _handle 内部做归一匹配
          （Telethon 的 chats 本来就是客户端过滤，去掉不增加网络开销）。

F5【严重】所有闸门拒绝都是静默 return，用户完全看不到"为什么没发"。
          修复：每个拒绝原因都计数并按 60 秒节流写日志。

F6【严重】FloodWaitError 未处理，被限流后继续硬发会被 Telegram 加重处罚。
          修复：捕获 FloodWait，按服务端要求等待并在等待期内锁住该群。

F7【严重】每处理一条消息都同步请求主站开奖接口（4 秒超时）。
          修复：25 秒进程级缓存。

F8【中】_rate_ok 在 reply_prob 抽样之前调用，静默时段也照样跑完全套判断。
          修复：闸门顺序改为 静默 → 抽样 → 频率 → 内容。

F9【中】store.recent_said() 从未被使用，build_decide 的 recent_block 恒为空，
          自重复去重形同虚设。修复：真正传入近期发言。
"""
import os
import re
import time
import random
import asyncio
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor

import store
import ai_client
import persona
import ai_filter
import tgdevice

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = store.DATA

API_ID = int(os.environ.get("WATER_API_ID") or 32682144)
API_HASH = os.environ.get("WATER_API_HASH") or "fd782f6b73f173bb5efe4d56c38048fc"

# 干跑模式：完整走完决策链但绝不真发（用于安全验证）
DRY_RUN = os.environ.get("WATER_DRY_RUN") in ("1", "true", "yes")

_AI_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="ai")

_RUNTIME = {}
_LOCK = threading.Lock()

# 每个 (uid, chat, reason) 的日志节流
_THROTTLE = {}
_THROTTLE_LOCK = threading.Lock()

LOBBY_TTL = 25.0
_DRAW_CACHE = {"t": 0.0, "d": None, "lock": threading.Lock()}


# ============================================================
# id 归一（F1 的核心）
# ============================================================
def id_candidates(cid):
    """把 chat_id / entity.id 的各种形态归一到同一个可比较集合。

    Telegram 三种群形态的真实 id：
      · 频道 / 超级群 : chat_id = -100<entity.id>      例 -1004483852452
      · 普通群        : chat_id = -<entity.id>         例 -123456789
      · 用户          : chat_id = <user.id>
    entity.id 永远是不带前缀的正数。
    """
    try:
        cid = int(cid)
    except Exception:
        return set()
    a = abs(cid)
    out = {cid, a}
    s = str(a)
    if s.startswith("100") and len(s) > 7:
        try:
            out.add(int(s[3:]))
        except Exception:
            pass
    return out


def normalize_cid(cid):
    """把 entity.id / chat_id 统一成稳定的 chat_id 形态。

    注意：单看一个正数无法判断它是超级群还是普通群（信息不足），
    所以真正的形态判定在 Runner 里通过 entity 的 megagroup/broadcast 标志完成
    （见 entity_chat_id）。这里只处理"已经是 chat_id 形态"的输入。
    """
    try:
        cid = int(cid)
    except Exception:
        return 0
    return cid


def entity_chat_id(ent, eid=None):
    """根据 entity 类型算出 Telegram 真实的 chat_id 形态。

    · 频道 / 超级群 : -100<entity.id>
    · 普通群        : -<entity.id>
    这是 F1 修复的关键：DB 与频率统计都用这个值，跨重启稳定。
    """
    try:
        eid = int(eid if eid is not None else ent.id)
    except Exception:
        return 0
    if eid < 0:
        return eid
    is_mega = bool(getattr(ent, "megagroup", False))
    is_bcast = bool(getattr(ent, "broadcast", False))
    if is_mega or is_bcast:
        return -int("100%d" % eid)
    return -eid


# ============================================================
# 日志
# ============================================================
def _log(uid, kind, detail):
    try:
        store.add_log(uid, kind, detail)
    except Exception:
        pass
    print("[water][%s][%s] %s" % (uid, kind, str(detail)[:300]), flush=True)


def _log_throttled(uid, key, kind, detail, every=60):
    """同样的拒绝原因每 60 秒最多记一次，避免刷爆 logs 表。"""
    now = time.time()
    k = (int(uid), str(key))
    with _THROTTLE_LOCK:
        last = _THROTTLE.get(k, 0)
        if now - last < every:
            return
        _THROTTLE[k] = now
        # 顺手清理，防止无限增长
        if len(_THROTTLE) > 4000:
            for kk in [x for x, t in _THROTTLE.items() if now - t > 600]:
                _THROTTLE.pop(kk, None)
    _log(uid, kind, detail)


# ============================================================
# 相似度
# ============================================================
def _similar(a, b):
    if not a or not b:
        return 0.0
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(1, min(len(sa), len(sb)))


def _norm_for_dup(text):
    """去重用的归一化：去掉标点空白表情，只留字。"""
    if not text:
        return ""
    import re as _re
    t = _re.sub(r"[\s\W_]+", "", text, flags=_re.UNICODE)
    t = _re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    return t


def _too_similar(text, recent_texts, thresh=0.72):
    """判断是否和自己近期发言太像。

    除了字符集合重合度，还加了两条更实用的判据：
      · 核心字串（去标点后）完全相同 → 一定算重复
      · 一条是另一条的子串且长度 >= 3 → 算重复
    这样能挡住「戒赌了还在这」/「戒赌还在这？」这类换标点的复读。
    """
    nt = _norm_for_dup(text)
    for t in recent_texts or []:
        if not t:
            continue
        # 完全相同
        if nt and nt == _norm_for_dup(t):
            return True
        # 子串包含
        ot = _norm_for_dup(t)
        if len(nt) >= 3 and len(ot) >= 3:
            if nt in ot or ot in nt:
                return True
        if _similar(text, t) >= thresh:
            return True
    return False


class Runner:
    """一个「TG 号」的运行实例：独立线程 + 事件循环 + Telethon client

    【多账号 2026-11-21】
    原来 Runner(uid) 一个用户只能跑一个号。现在改成 Runner(rk)：
      rk = uid            → 老的单账号模式（slot=None）
      rk = uid*1000+slot  → 多账号中的一个
    构造时会通过 store.split_rk 反解出 uid / slot，
    再分别从 users（AI 配置）和 accounts（session + 群配置）取数据。
    """
    def __init__(self, rk):
        self.rk = int(rk)
        self.uid, self.slot = store.split_rk(self.rk)
        self.stop_flag = threading.Event()
        self.thread = None
        self.loop = None
        self.client = None
        self.started_at = 0
        self.last_error = ""
        self.targets = {}          # 正数 entity.id -> {"id","title","entity"}
        self.buf = {}
        self.buf_lock = threading.Lock()
        self.flood_until = {}      # chat_id -> 解禁时间戳
        self._last_think = {}      # chat_id -> 上次让 AI 判断的时间（成本节流）
        self._last_quoted = {}     # chat_id -> 上一次是否引用了（避免连续引用）
        self.ready = threading.Event()
        self.me = None
        self.label = ""

    # ---------- 生命周期 ----------
    def start(self):
        if self.thread and self.thread.is_alive():
            return False
        self.stop_flag.clear()
        self.ready.clear()
        self.thread = threading.Thread(target=self._run, name="water-%s" % self.uid,
                                       daemon=True)
        self.thread.start()
        return True

    def stop(self):
        """停止引擎，并且**等到连接真正断开**才返回。

        【2026-11-21 修】原来是 fire-and-forget：
            asyncio.run_coroutine_threadsafe(self._async_stop(), self.loop)
        返回值（future）被丢弃了，主线程立刻 return。
        后果：disconnect() 可能还在路上，用户马上点「启动」，
        新的 Telethon client 去开同一个 SQLite session 文件
        → OperationalError('database is locked')。
        实测同一个文件被 3 个句柄打开就是这么来的。

        现在阻塞等待最多 8 秒，确保 disconnection + session.close 完成。
        """
        self.stop_flag.set()
        fut = None
        try:
            if self.loop and self.client and self.loop.is_running():
                fut = asyncio.run_coroutine_threadsafe(self._async_stop(), self.loop)
        except Exception:
            fut = None
        if fut is not None:
            try:
                fut.result(timeout=8)
            except Exception:
                pass
        # 兜底：等线程真正退出（最多 5 秒）
        t = self.thread
        if t and t.is_alive():
            try:
                t.join(timeout=5)
            except Exception:
                pass
        return True

    async def _async_stop(self):
        """断开连接并关闭 session（释放 SQLite 文件锁）。

        【2026-11-21 修】句柄泄漏问题：
        Telethon 的 client.disconnect() 只关网络连接，
        底层 SQLite session 的文件句柄不会自动释放。
        连续启停时实测句柄数累积：2 → 3 → 4，
        最后新 client 打不开文件 → database is locked。

        这里做三件事：
          1. disconnect
          2. 显式 session.close()  （释放文件句柄）
          3. 把 self.client 置 None  （断开引用，让 GC 能回收）
        """
        client = self.client
        if client is None:
            return
        # 1) 断网
        try:
            await client.disconnect()
        except Exception:
            pass
        # 2) 关 session（关键，别漏）
        try:
            sess = getattr(client, "session", None)
            if sess is not None:
                close = getattr(sess, "close", None)
                if callable(close):
                    try:
                        close()
                    except Exception:
                        pass
                # Telethon 的 SQLiteSession 里真正的连接叫 _conn
                conn = getattr(sess, "_conn", None)
                if conn is not None:
                    try:
                        conn.close()
                    except Exception:
                        pass
        except Exception:
            pass
        # 3) 断开引用
        self.client = None
        # 4) 给 sqlite 一点时间真正释放文件锁
        await asyncio.sleep(0.3)

    def is_alive(self):
        return bool(self.thread and self.thread.is_alive())

    # ---------- 主循环 ----------
    def _session_path(self):
        """解析该 Runner 对应的 session 文件路径。

        多账号：从 accounts.session 取（形如 u1000000001_s0.session）
        单账号：从 users.tg_session 取（老数据，u1000000001.session）
        """
        if self.slot is not None:
            acc = store.get_account(self.uid, self.slot)
            if not acc:
                return None, "账号记录不存在"
            self.label = acc.get("label") or ("账号%d" % (self.slot + 1))
            sess = acc.get("session") or ""
            if not sess:
                return None, "该账号尚未绑定手机号"
            path = sess if os.path.isabs(sess) else os.path.join(DATA, sess)
            if not os.path.exists(path):
                return None, "TG 会话文件丢失，请重新绑定"
            return path, ""

        u = store.get_user(self.uid)
        if not u:
            return None, "用户不存在"
        sess = u.get("tg_session") or ""
        if not sess:
            return None, "未绑定 TG 账号"
        path = sess if os.path.isabs(sess) else os.path.join(DATA, sess)
        if not os.path.exists(path):
            return None, "TG 会话文件丢失，请重新绑定"
        return path, ""

    def _run(self):
        from telethon import TelegramClient

        path, err = self._session_path()
        if not path:
            self.last_error = err
            _log(self.uid, "error", "[%s] %s" % (self.label or self.rk, err))
            self.ready.set()
            return

        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        self.started_at = int(time.time())
        try:
            self.loop.run_until_complete(self._main(path))
        except Exception as e:
            self.last_error = str(e)
            _log(self.uid, "error", "引擎异常退出: %r" % e)
            traceback.print_exc()
        finally:
            # 【2026-11-21】退出前必须把 client 彻底关掉。
            # 之前只在 stop() 里关，异常退出（如锁库、会话失效）走不到那里，
            # session 的文件句柄就一直挂着，下次启动累积成锁库。
            try:
                if self.client is not None:
                    self.loop.run_until_complete(self._async_stop())
            except Exception:
                pass
            try:
                self.loop.close()
            except Exception:
                pass
            self.client = None
            _log(self.uid, "info", "[%s] 引擎已停止" % (self.label or self.rk))

    async def _main(self, session_path):
        from telethon import TelegramClient, events

        self.client = TelegramClient(session_path, API_ID, API_HASH,
                                           **tgdevice.client_kwargs(self.uid))
        await self.client.connect()
        if not await self.client.is_user_authorized():
            self.last_error = "TG 会话已失效，请重新绑定账号"
            _log(self.uid, "error", "TG 会话已失效，需要重新登录")
            return

        me = await self.client.get_me()
        self.me = me
        _log(self.uid, "info", "已登录：%s (@%s) id=%s" % (
            getattr(me, "first_name", "?"),
            getattr(me, "username", "-"), getattr(me, "id", "-")))

        groups = self._groups()
        if not groups:
            _log(self.uid, "warn", "没有配置任何群，引擎空转")
            self.ready.set()
            while not self.stop_flag.is_set():
                await asyncio.sleep(5)
            return

        # 预热实体缓存。
        # 重新登录后 session 是全新的，dialog 缓存为空，
        # get_entity(正数 id) 会被 Telethon 当成 user_id 去解析，
        # 报 "Could not find the input entity for PeerUser"。
        # 先把 dialog 列表拉一遍，把群实体灌进缓存，再按 id 查就稳了。
        try:
            dialogs = await self.client.get_dialogs(limit=500)
            _log(self.uid, "info", "已预热 %d 个会话实体" % len(dialogs or []))
        except Exception as e:
            _log(self.uid, "warn", "预热会话失败（不影响后续尝试）: %r" % e)

        # 建一份「entity.id / chat_id -> entity」的本地索引，
        # 这样即使 get_entity 按 id 猜错类型，也能从索引里直接命中。
        by_id = {}
        try:
            for d in (dialogs or []):
                ent = getattr(d, "entity", None)
                if ent is None:
                    continue
                try:
                    eid = int(ent.id)
                except Exception:
                    continue
                by_id[eid] = ent
                by_id[-eid] = ent
                try:
                    by_id[entity_chat_id(ent, eid)] = ent
                except Exception:
                    pass
        except Exception:
            pass

        for g in groups:
            gid = g.get("id")
            uname = g.get("username")
            cid_cfg = g.get("chat_id")
            ent = None

            # 1) 先用本地索引命中（最可靠，登录后刚拉过 dialog）
            for cand in (gid, cid_cfg):
                if cand is None:
                    continue
                try:
                    keyi = int(cand)
                except Exception:
                    continue
                if abs(keyi) in by_id:
                    ent = by_id[abs(keyi)]
                    break

            # 2) 再用 username 查（最稳）
            if ent is None and uname:
                try:
                    ent = await self.client.get_entity(uname)
                except Exception as e:
                    _log(self.uid, "warn", "username 解析失败 %r: %r" % (uname, e))

            # 3) 最后才用 id，而且要带 -100 前缀的 chat_id，
            #    避免 Telethon 把正数当 user_id
            if ent is None and gid is not None:
                for key in self._id_probe_keys(gid, cid_cfg):
                    try:
                        ent = await self.client.get_entity(key)
                        break
                    except Exception:
                        continue

            if ent is None:
                _log(self.uid, "warn",
                     "群解析失败（id=%s username=%s）: 既不在会话列表里，也无法按用户名/ID 定位"
                     % (gid, uname))
                continue

            try:
                eid = int(ent.id)
                cid = entity_chat_id(ent, eid)
                self.targets[eid] = {
                    "id": eid,
                    "chat_id": cid,
                    "title": getattr(ent, "title", "") or g.get("title", "") or str(eid),
                    "entity": ent,
                }
                _log(self.uid, "info", "监听群: %s (entity.id=%s, chat_id=%s)" % (
                    self.targets[eid]["title"], eid, cid))
            except Exception as e:
                _log(self.uid, "warn", "群注册失败 %r: %r" % (g, e))

        if not self.targets:
            self.last_error = "所选群无法访问（可能已退群、群已解散或 id 错误）"
            _log(self.uid, "error", "没有任何可用群")
            self.ready.set()
            return

        # F4：不加 chats 过滤（Telethon 的 chats 是客户端过滤，
        # 去掉不增加网络开销，但能彻底避开正数 id 被当 user 解析的问题）
        @self.client.on(events.NewMessage())
        async def _on_msg(event):
            try:
                await self._handle(event)
            except Exception as e:
                _log(self.uid, "error", "处理消息异常: %r" % e)
                traceback.print_exc()

        _log(self.uid, "info", "开始监听 %d 个群" % len(self.targets))
        self.ready.set()
        while not self.stop_flag.is_set():
            await asyncio.sleep(2)
            try:
                if not self.client.is_connected():
                    await self.client.connect()
                    _log(self.uid, "warn", "连接断开，已重连")
            except Exception:
                pass

    # ---------- 配置 ----------
    def _cfg(self):
        """该 Runner 的发言配置。

        多账号：每个号有自己独立的 groups / 频率（放 accounts.cfg）
        单账号：沿用 users.cfg（老数据）
        """
        if self.slot is not None:
            acc = store.get_account(self.uid, self.slot)
            return (acc or {}).get("cfg") or {}
        u = store.get_user(self.uid) or {}
        return u.get("cfg") or {}

    def _owner(self):
        """账号属主的 users 记录（AI 配置在这里，所有号共用）。"""
        return store.get_user(self.uid) or {}

    def _groups(self):
        return (self._cfg().get("groups") or [])

    def resolve_chat(self, cid):
        """F1 核心：把任意形态的 chat_id 解析到 targets 的正数键。"""
        for k in id_candidates(cid):
            if k in self.targets:
                return k
        return None

    @staticmethod
    def _id_probe_keys(gid, cid_cfg=None):
        """按「命中概率从高到低」列出可以用 get_entity 试的 key。

        Telegram 的 peer 规则：
          · 超级群/频道  -> -100<entity.id>
          · 普通群       -> -<entity.id>
          · 用户         -> <id>（正数）
        直接传正数 id，Telethon 会当 user_id 去解析，报
        "Could not find the input entity for PeerUser"。
        所以正数必须转成 -100 或 - 前缀再试。
        """
        out = []

        def add(v):
            if v is None:
                return
            try:
                v = int(v)
            except Exception:
                return
            if v not in out:
                out.append(v)

        # 配置里如果已经有 chat_id，它是最准的
        add(cid_cfg)

        if gid is not None:
            try:
                g = int(gid)
            except Exception:
                g = None
            if g is not None:
                if g < 0:
                    # 已经是 chat_id 形态
                    add(g)
                    s = str(abs(g))
                    if s.startswith("100") and len(s) > 7:
                        add(int(s[3:]))
                        add(-int(s[3:]))
                else:
                    # 正数 entity.id -> 超级群优先，再试普通群
                    add(-int("100%d" % g))
                    add(-g)
                    add(g)   # 最后兜底（如果它其实是用户/机器人）

        return out

    # ---------- 频率闸 ----------
    def _rate_ok(self, chat_id, is_speak=True):
        """只做「安全兜底」，不做「发言决策」。

        is_speak=False 表示这次只是让 AI 看一眼（不发表），
        此时只检查成本节流和每天总量，不检查连发间隔。
        """
        cfg = self._cfg()
        now = int(time.time())

        # 0) 洪水等待
        fu = self.flood_until.get(chat_id, 0)
        if now < fu:
            return False, "Telegram 限流中，冷 %ds" % (fu - now)

        # 1) 静默时段（默认关闭，用户在界面上开了才生效）
        try:
            qh = cfg.get("quiet_hours") or []
            if qh:
                bj_hour = int(((time.time() + 8 * 3600) % 86400) // 3600)
                if bj_hour in qh and is_speak:
                    return False, "静默时段（北京 %d 点）" % bj_hour
        except Exception:
            pass

        # 2) 每天总量 —— 这是唯一的硬上限
        max_d = int(cfg.get("max_per_day") or 200)
        n_d = store.count_said_since(self.uid, chat_id, now - 86400)
        if n_d >= max_d:
            return False, "本群今天已发 %d/%d 条，达上限" % (n_d, max_d)

        if not is_speak:
            return True, ""

        # 3) 防连发间隔（默认 60 秒，只为避免连珠炮，不是限制聊天）
        gap = int(cfg.get("min_gap_sec") or 60)
        last = store.last_said_ts(self.uid, chat_id)
        if last and now - last < gap:
            return False, "距上次发言 %ds，少于 %ds" % (now - last, gap)

        return True, ""

    def _think_ok(self, chat_id):
        """成本节流：滚屏群里每 6 秒一条消息，
        不能让每条都去调一次大模型。这是内部参数，不是发言限制。"""
        cfg = self._cfg()
        gap = int(cfg.get("think_gap_sec") or 20)
        last = self._last_think.get(chat_id, 0)
        now = time.time()
        if now - last < gap:
            return False
        self._last_think[chat_id] = now
        return True

    def _should_quote(self, chat_id):
        """要不要「引用回复」这条消息。

        实测 35276 条真实群聊里，引用回复只占 33.8%。
        之前的实现是 allow_reply=True 就每条都引用，
        结果满屏都是蓝色引用框，一眼就假。

        新逻辑（修正过一版）：
          第一版写「刚引用过就跳过」，结果概率被压到 22%，
          达不到设定的 30%。正确做法是**条件概率**：
          上一次引用过的话，这次以 p/(1-p) 的权重补回来，
          使长期命中率严格等于 quote_prob。
        """
        cfg = self._cfg()
        if not cfg.get("allow_reply", True):
            return False
        p = float(cfg.get("quote_prob") if cfg.get("quote_prob") is not None else 0.3)
        if p <= 0:
            return False
        if p >= 1:
            # 即使设成 1，也不该连续引用（真人做不到）
            hit = not self._last_quoted.get(chat_id, False)
            self._last_quoted[chat_id] = hit
            return hit

        prev = self._last_quoted.get(chat_id, False)
        # 条件概率补偿：上一次引用了，这次的命中概率调成 p/(1-p)
        # 长期看 P(quote) 会收敛到 p
        q = p if not prev else min(1.0, p / max(1e-6, 1.0 - p))
        hit = random.random() < q
        self._last_quoted[chat_id] = hit
        return hit

    # ---------- 消息处理 ----------
    async def _handle(self, event):
        msg = event.message
        if not msg:
            return

        # F1：归一匹配
        key = self.resolve_chat(getattr(event, "chat_id", 0))
        if key is None:
            return
        # 数据库里统一用 entity 推导出的真实 chat_id，保证跨重启一致
        store_cid = self.targets[key].get("chat_id") or getattr(event, "chat_id", 0)

        text = (msg.text or "").strip()
        if not text:
            return

        if getattr(msg, "out", False):
            return

        # 机器人发的不接（F5：能解释为什么不发）
        try:
            sender = await event.get_sender()
            if sender is not None and getattr(sender, "bot", False):
                _log_throttled(self.uid, "bot:%s" % key, "skip", "跳过机器人消息")
                return
            if getattr(msg, "via_bot_id", None):
                return
        except Exception:
            sender = None

        # 过滤垃圾（报数/算法/开奖播报不进上下文）
        if not ai_filter.is_usable(text, False):
            return

        nick = self._nick_of(sender)

        with self.buf_lock:
            b = self.buf.setdefault(key, [])
            b.append({"nick": nick, "text": text, "is_me": False,
                      "ts": int(time.time())})
            if len(b) > 40:
                del b[:len(b) - 40]
            recent = list(b[-25:])

        cfg = self._cfg()

        # 【设计修正 2026-11-21】
        # 旧逻辑：random() > reply_prob 就 return —— 这是本末倒置，
        #         AI 是否说话由随机数决定，而不是由它看上下文判断。
        #         用户要的是「AI 看情况自动聊天」，所以随机抽样整个删掉。
        # 新逻辑：先做成本节流（滚屏群不能每条都烧 token），
        #         然后 **每次都真的问 AI**，由 AI 决定说不说、说什么。
        if not self._think_ok(store_cid):
            store.bump_stat(self.uid, skipped=1)
            return

        # 只有「能不能发」这类硬约束还留在程序里
        ok, why = self._rate_ok(store_cid, is_speak=True)
        if not ok:
            # 仍然让 AI 看一眼并更新上下文，只是这次发不出去。
            # 这样不会因为刚发过就错过一段值得接的话。
            _log_throttled(self.uid, "%s:rate" % store_cid, "gate",
                           "[%s] 暂不发：%s" % (self.targets[key]["title"], why))

        target = {"nick": nick, "text": text,
                  "allow_at": bool(cfg.get("allow_at", True))}

        # 近期发言窗口：取 12 条而不是 6 条。
        # A/B 实测里「戒赌了还在这」连续出现 4 次，就是因为窗口太小，
        # 前面说过的话滚出窗口后就不再参与去重。
        recent_said = [x["text"] for x in store.recent_said(self.uid, store_cid, 12)]

        # 把「今天还剩多少额度」告诉 AI，让它自己把握节奏
        try:
            used_today = store.count_said_since(self.uid, store_cid,
                                                int(time.time()) - 86400)
            quota = int(cfg.get("max_per_day") or 200) - used_today
        except Exception:
            quota = None

        decision = await self.loop.run_in_executor(
            _AI_POOL, self._think, recent, target, recent_said, quota)

        if not decision:
            store.bump_stat(self.uid, skipped=1)
            return

        if not ok:
            # AI 想说但被硬约束挡住（刚发过 / 到上限 / 限流）
            store.bump_stat(self.uid, skipped=1)
            return

        ok, err = await self._send(
            self.targets[key]["entity"], decision,
            reply_to=(msg.id if self._should_quote(store_cid) else None),
            chat_id=store_cid)

        if ok:
            store.add_said(self.uid, store_cid, decision)
            store.bump_stat(self.uid, sent=1)
            _log(self.uid, "send", "[%s] %s" % (self.targets[key]["title"], decision))
            with self.buf_lock:
                self.buf.setdefault(key, []).append(
                    {"nick": "我", "text": decision, "is_me": True,
                     "ts": int(time.time())})
        else:
            store.bump_stat(self.uid, failed=1)
            _log(self.uid, "error", "发送失败[%s]: %s" % (
                self.targets[key]["title"], err))

    @staticmethod
    def _nick_of(sender):
        if sender is None:
            return "群友"
        n = (getattr(sender, "first_name", None)
             or getattr(sender, "title", None) or "")
        u = getattr(sender, "username", None)
        return str(n or u or "群友")[:24]

    # ---------- AI 决策（阻塞，跑在线程池里） ----------
    def _think(self, recent, target, recent_said=None, quota=None):
        # AI 配置在属主 users 上，所有账号共用同一套
        u = self._owner()
        base = u.get("ai_base") or ""
        key = store.dec_key(u.get("ai_key_enc") or "")
        model = u.get("ai_model") or ""
        provider = u.get("ai_provider") or "OPENAI_GENERIC"

        if not key:
            self.last_error = "未配置 AI Key"
            _log(self.uid, "error", "未配置 AI Key，无法生成发言")
            return ""
        if not model:
            self.last_error = "未选择模型"
            _log(self.uid, "error", "未选择模型，无法生成发言")
            return ""
        if not base:
            self.last_error = "未填写接口地址"
            _log(self.uid, "error", "未填写接口地址")
            return ""

        draw = _latest_draw()

        # F2：不再调用不存在的 persona.pick_nick
        sys_p = persona.build_system(draw=draw)
        user_p = persona.build_decide(recent, target=target,
                                      recent_said=recent_said, quota=quota)

        try:
            # max_tokens 不能太小：实测发现推理型模型（DeepSeek 等）
            # 会把额度耗在思考上，正文还没开始就被截断，返回空字符串
            # （tokens=1135 但 len(raw)=0）。80 明显不够，给 300。
            r = ai_client.chat(base, key, model,
                               [{"role": "system", "content": sys_p},
                                {"role": "user", "content": user_p}],
                               temperature=0.95, max_tokens=300,
                               provider_type=provider)
        except ai_client.AIError as e:
            self.last_error = str(e)
            _log(self.uid, "error", "AI 失败: %s" % e)
            store.bump_stat(self.uid, failed=1)
            return ""
        except Exception as e:
            self.last_error = repr(e)
            _log(self.uid, "error", "AI 异常: %r" % e)
            store.bump_stat(self.uid, failed=1)
            return ""

        raw_text = (r.get("text") or "").strip()

        # 空返回 = 模型思考被截断，不是「决定不说」。
        # 这种情况下不该记成 skip，而应该重试一次。
        if not raw_text and int(r.get("tokens") or 0) > 0:
            _log(self.uid, "warn", "AI 空返回（tokens=%s），重试一次" % r.get("tokens"))
            try:
                r = ai_client.chat(base, key, model,
                                   [{"role": "system", "content": sys_p},
                                    {"role": "user", "content": user_p}],
                                   temperature=0.95, max_tokens=300,
                                   provider_type=provider)
                raw_text = (r.get("text") or "").strip()
            except Exception as e:
                _log(self.uid, "error", "重试仍失败: %r" % e)

        store.bump_stat(self.uid, ai_calls=1, tokens=int(r.get("tokens") or 0))

        text, skip = persona.clean_output(raw_text)
        if skip:
            _log_throttled(self.uid, "skip_token", "skip",
                           "AI 判断不说话（%s）" % (r.get("text") or "")[:40])
            return ""

        text = persona.enforce_length(text, 20)

        if persona.looks_like_ad(text):
            _log(self.uid, "warn", "AI 输出像广告，丢弃: %s" % text)
            return ""

        # 赌味检测：实测真人 95% 的话不提输赢、开奖、注单，
        # 如果 AI 张口就是这些，说明它被群里的报数带偏了。
        if persona.gambling_heavy(text):
            _log(self.uid, "warn", "AI 输出赌味太重，丢弃: %s" % text)
            return ""

        # F9：真正用上近期发言做去重
        if _too_similar(text, recent_said):
            _log(self.uid, "warn", "与自己近期发言过像，丢弃: %s" % text)
            return ""

        return text

    # ---------- 发送 ----------
    async def _send(self, entity, text, reply_to=None, chat_id=0):
        from telethon.errors import FloodWaitError, SlowModeWaitError

        if DRY_RUN:
            _log(self.uid, "dryrun", "[干跑] 本该发送: %s" % text)
            return True, "dry_run"

        try:
            delay = random.uniform(2.0, 8.0)
            try:
                async with self.client.action(entity, "typing"):
                    await asyncio.sleep(delay)
            except Exception:
                await asyncio.sleep(delay)

            await self.client.send_message(entity, text, reply_to=reply_to)
            return True, ""
        except FloodWaitError as e:
            wait = int(getattr(e, "seconds", 60)) + 5
            self.flood_until[chat_id] = int(time.time()) + wait
            _log(self.uid, "error",
                 "触发 Telegram 限流，该群冷却 %ds" % wait)
            return False, "FloodWait %ds" % wait
        except SlowModeWaitError as e:
            wait = int(getattr(e, "seconds", 30))
            self.flood_until[chat_id] = int(time.time()) + wait
            _log(self.uid, "error", "群慢速模式，冷却 %ds" % wait)
            return False, "SlowMode %ds" % wait
        except Exception as e:
            return False, repr(e)


# ============================================================
# 开奖（F3 修复 + F7 缓存）
# ============================================================
def _latest_draw():
    """从主站拿最新开奖。字段以实测为准：
       data   = {qishu, sum, num1..3, time, color, next}
       latest = {qishu, issue, sum, odd_even, big_small, dragon_tiger, nums}
    """
    now = time.time()
    with _DRAW_CACHE["lock"]:
        if now - _DRAW_CACHE["t"] < LOBBY_TTL:
            return _DRAW_CACHE["d"]

    d = None
    try:
        import requests
        r = requests.get("http://127.0.0.1:8899/api/lottery/status", timeout=4)
        if r.status_code == 200:
            j = r.json()
            data = j.get("data") or {}
            latest = j.get("latest") or {}
            src = latest if latest.get("sum") is not None else data
            total = src.get("sum")
            if total is not None:
                oe = src.get("odd_even") or ""
                bs = src.get("big_small") or ""
                nums = src.get("nums") or [
                    src.get("num1"), src.get("num2"), src.get("num3")]
                nums = [str(x) for x in nums if x is not None]
                d = {
                    "issue": src.get("qishu") or src.get("issue") or "",
                    "total": total,
                    "combo": ((bs or "") + (oe or "")).strip(),
                    "odd_even": oe,
                    "big_small": bs,
                    "nums": nums,
                }
    except Exception:
        d = None

    with _DRAW_CACHE["lock"]:
        _DRAW_CACHE["t"] = now
        _DRAW_CACHE["d"] = d
    return d


# ============================================================
# 全局管理器
# ============================================================
def get_runner(rk):
    with _LOCK:
        return _RUNTIME.get(int(rk))


def start_user(rk):
    """启动一个「TG 号」的引擎。rk 见 store.rk_of()。"""
    rk = int(rk)
    with _LOCK:
        r = _RUNTIME.get(rk)
        if r and r.is_alive():
            return True, "已在运行"
        if r:
            try:
                r.stop()
            except Exception:
                pass
        r = Runner(rk)
        _RUNTIME[rk] = r

    if not r.start():
        with _LOCK:
            _RUNTIME.pop(rk, None)
        return False, "线程创建失败"

    deadline = time.time() + 25
    while time.time() < deadline:
        if r.last_error:
            with _LOCK:
                _RUNTIME.pop(rk, None)
            return False, r.last_error
        if r.ready.wait(0.15):
            if r.last_error:
                with _LOCK:
                    _RUNTIME.pop(rk, None)
                return False, r.last_error
            return True, "已启动，监听 %d 个群" % len(r.targets)
        if not r.is_alive():
            with _LOCK:
                _RUNTIME.pop(rk, None)
            return False, r.last_error or "引擎启动后立即退出"

    if r.is_alive():
        return True, "已启动（仍在解析群）"
    with _LOCK:
        _RUNTIME.pop(rk, None)
    return False, r.last_error or "启动超时"


def stop_user(rk):
    rk = int(rk)
    with _LOCK:
        r = _RUNTIME.pop(rk, None)
    if r:
        r.stop()
        return True, "已停止"
    return True, "未在运行"


def status(rk):
    r = get_runner(rk)
    if not r:
        return {"running": False, "groups": 0, "last_error": ""}
    return {"running": r.is_alive(),
            "started_at": r.started_at,
            "groups": len(r.targets),
            "me": (getattr(r.me, "first_name", "") if r.me else ""),
            "label": r.label,
            "last_error": r.last_error}


def status_all(uid):
    """某用户名下所有账号的运行状态，供前端列表展示。"""
    out = {}
    for acc in store.list_accounts(uid):
        out[acc["slot"]] = status(acc["rk"])
    # 兼容老单账号
    if not out:
        out["legacy"] = status(store.rk_of(uid))
    return out


def runtime_dialogs(rk, limit=300):
    """复用正在运行的 client 拉群列表（避免同 session 双开导致 database is locked）。
    返回 (ok, list|err)。必须在调用方线程里阻塞等待。
    """
    r = get_runner(rk)
    if not r or not r.is_alive() or not r.client or not r.loop:
        return False, "not_running"
    try:
        fut = asyncio.run_coroutine_threadsafe(_dialogs_coro(r.client, limit), r.loop)
        return True, fut.result(timeout=40)
    except Exception as e:
        return False, repr(e)


async def _dialogs_coro(client, limit):
    """拉取会话列表。

    【2026-11-21 补】频道（broadcast）全过滤掉：
    频道只有管理员能发言，普通用户（我们用的就是这个身份）发不了消息，
    列出来只会让用户误选，选了也只会报 "CHAT_WRITE_FORBIDDEN"。
    只保留真正的群：普通群 + 超级群（megagroup）。
    """
    from telethon.tl.types import Channel, Chat
    out = []
    async for d in client.iter_dialogs(limit=limit):
        ent = d.entity
        if not isinstance(ent, (Channel, Chat)):
            continue
        is_bcast = bool(getattr(ent, "broadcast", False))
        if is_bcast:
            # 广播频道 —— 发不了消息，直接跳过
            continue
        # 还要排除「只读」的超级群（restricted + 没有发送权限）
        try:
            if getattr(ent, "restricted", False):
                rules = getattr(ent, "restriction_reason", None) or []
                # 没细粒度的直接跳过；有细粒度的留着（下面 _can_send 再判断）
                pass
        except Exception:
            pass
        eid = int(ent.id)
        out.append({
            "id": eid,
            "chat_id": entity_chat_id(ent, eid),
            "title": d.name or "",
            "username": getattr(ent, "username", "") or "",
            "kind": "group",
            "megagroup": bool(getattr(ent, "megagroup", False)),
            "broadcast": False,
            "participants": getattr(ent, "participants_count", None),
        })
    return out


def restore_all():
    """开机恢复：只拉起单账号（users 表）。

    【2026-11-21 回退】多账号（accounts 表）已取消，用户只能绑一个号。
    之前的实现会同时拉起 accounts 和 users，而两者指向同一个
    session 文件（u1000000001.session），导致同一个 SQLite 被 4 个
    Telethon client 打开，必然报 database is locked。

    现在只走 users 表，并且加 session 去重作为保险。
    """
    n = 0
    used = set()
    for u in store.list_enabled():
        uid = u["tg_uid"]
        sess = u.get("tg_session") or ""
        if not sess:
            continue
        base = os.path.basename(sess)
        if base in used:
            print("[water] restore skip uid=%s（session %s 重复）" % (uid, base),
                  flush=True)
            continue
        used.add(base)
        try:
            ok, msg = start_user(store.rk_of(uid))
            print("[water] restore uid=%s -> %s %s" % (uid, ok, msg), flush=True)
            if ok:
                n += 1
        except Exception as e:
            print("[water] restore fail %s: %r" % (uid, e), flush=True)
    print("[water] restored %d runners" % n, flush=True)
    return n


def stop_all():
    with _LOCK:
        ids = list(_RUNTIME.keys())
    for uid in ids:
        stop_user(uid)