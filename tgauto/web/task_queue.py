"""task_queue.py —— 服务器重任务单线程队列。

背景：预热、回测、报数、跟投等任务此前各自开线程，互相抢占 CPU，
在 136 账号 + 34 引擎场景下单核长期打满，页面表现为“卡一辈子”。

做法：
  * 所有重任务统一提交到本队列；
  * 同一时刻只执行一个任务（串行），互不叠加；
  * 同名任务在排队时去重（last-wins），避免堆积；
  * 任务异常只记录，不杀死队列线程；
  * 提供 stats() 供运维观察队列长度与最近耗时。
"""
import threading
import time
import traceback

_LOCK = threading.RLock()
_COND = threading.Condition(_LOCK)
_PENDING = {}          # name -> (fn, args, kwargs)
_ORDER = []            # 排队顺序
_THREAD = None
_RUNNING = {"name": None, "started": 0.0}
_STATS = {"done": 0, "error": 0, "last_cost": 0.0, "last_name": "", "last_error": ""}
_MAX_LOG = 30
_HISTORY = []


def _worker():
    while True:
        with _COND:
            while not _ORDER:
                _COND.wait()
            name = _ORDER.pop(0)
            item = _PENDING.pop(name, None)
            if item is None:
                continue
            fn, args, kwargs = item
            _RUNNING["name"] = name
            _RUNNING["started"] = time.time()
        t0 = time.time()
        err = ""
        try:
            fn(*args, **kwargs)
        except Exception as e:
            err = repr(e)
            with _LOCK:
                _STATS["error"] = int(_STATS.get("error") or 0) + 1
                _STATS["last_error"] = err
            try:
                print("[queue] task %s failed: %s" % (name, err), flush=True)
            except Exception:
                pass
        finally:
            cost = round(time.time() - t0, 3)
            with _LOCK:
                _RUNNING["name"] = None
                _RUNNING["started"] = 0.0
                _STATS["done"] = int(_STATS.get("done") or 0) + 1
                _STATS["last_cost"] = cost
                _STATS["last_name"] = name
                _HISTORY.append({"name": name, "cost": cost, "err": err,
                                 "ts": int(time.time())})
                del _HISTORY[:-_MAX_LOG]
            _COND.notify_all()


def start():
    """幂等启动队列线程。"""
    global _THREAD
    with _LOCK:
        if _THREAD is not None and _THREAD.is_alive():
            return False
        _THREAD = threading.Thread(target=_worker, name="heavy-task-queue", daemon=True)
        _THREAD.start()
    return True


def submit(name, fn, *args, **kwargs):
    """提交任务。同名任务未开始执行时会被新的覆盖（last-wins）。"""
    start()
    with _COND:
        if name in _PENDING:
            _PENDING[name] = (fn, args, kwargs)
            return {"ok": True, "queued": True, "replaced": True,
                    "pending": len(_ORDER)}
        _PENDING[name] = (fn, args, kwargs)
        _ORDER.append(name)
        _COND.notify()
    return {"ok": True, "queued": True, "replaced": False, "pending": len(_ORDER)}


def run_latest(name, fn, *args, **kwargs):
    """阻塞式「等前一个同名任务结束再跑」，用于必须串行的重计算。

    若队列线程正忙，本调用会等待，避免多个重计算并行叠加把 CPU 打满。
    """
    start()
    done = threading.Event()
    box = {}

    def _job():
        try:
            box["ret"] = fn(*args, **kwargs)
        except Exception as e:
            box["err"] = e
        finally:
            done.set()

    submit(name, _job)
    done.wait()
    if "err" in box:
        raise box["err"]
    return box.get("ret")


def busy():
    with _LOCK:
        return _RUNNING["name"] is not None


def stats():
    with _LOCK:
        return {"running": _RUNNING["name"], "running_for": (
            round(time.time() - _RUNNING["started"], 2) if _RUNNING["started"] else 0),
            "pending": len(_ORDER), "pending_names": list(_ORDER),
            "done": _STATS["done"], "error": _STATS["error"],
            "last": _STATS["last_name"], "last_cost": _STATS["last_cost"],
            "last_error": _STATS["last_error"], "history": list(_HISTORY[-10:])}