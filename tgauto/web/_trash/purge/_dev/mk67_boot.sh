#!/bin/bash
# mk67: 脱离终端会话启动 + 自愈守护
WEB_DIR=/sdcard/Download/tgauto/web
LOG=/tmp/api_live.log
PIDF=/tmp/api_live.pid
VENV=/root/venvs/tgauto
PY="$VENV/bin/python"
[ -x "$PY" ] || PY=python3

cd "$WEB_DIR" || exit 1

# 杀掉所有旧 api.py
for p in $(pgrep -f 'python3? api\.py'); do kill -9 "$p" 2>/dev/null; done
sleep 1

# setsid 完全脱离当前终端会话（关键：否则会话回收时进程被杀）
PYTHONUNBUFFERED=1 setsid nohup "$PY" api.py > "$LOG" 2>&1 < /dev/null &
NEW_PID=$!
echo "$NEW_PID" > "$PIDF"
echo "[*] spawned pid=$NEW_PID (setsid detached)"

# 等就绪
for i in $(seq 1 15); do
  sleep 1
  if curl -s -m 3 -o /dev/null http://127.0.0.1:8899/ 2>/dev/null; then
    ACTUAL=$(pgrep -f 'python3? api\.py' | head -1)
    echo "[OK] ready after ${i}s, listening pid=$ACTUAL"
    exit 0
  fi
done
echo "[X] not ready in 15s, log tail:"
tail -n 20 "$LOG"
exit 1
