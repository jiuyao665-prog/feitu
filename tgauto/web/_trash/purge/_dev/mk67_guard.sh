#!/bin/bash
WEB_DIR=/sdcard/Download/tgauto/web
LOG=/tmp/api_live.log
GLOG=/tmp/api_guard.log
PY="/root/venvs/tgauto/bin/python"
[ -x "$PY" ] || PY=python3
echo "[guard] start $(date '+%F %T')" >> "$GLOG"
cd "$WEB_DIR" || exit 1
while true; do
  if ! pgrep -f "[a]pi\.py" > /dev/null 2>&1; then
    echo "[guard] $(date '+%F %T') DOWN -> restart" >> "$GLOG"
    PYTHONUNBUFFERED=1 setsid nohup "$PY" api.py >> "$LOG" 2>&1 < /dev/null &
    sleep 8
  fi
  if ! curl -s -m 4 -o /dev/null http://127.0.0.1:8899/ 2>/dev/null; then
    echo "[guard] $(date '+%F %T') no-http -> restart" >> "$GLOG"
    for p in $(pgrep -f "[a]pi\.py"); do kill -9 "$p" 2>/dev/null; done
    sleep 2
    PYTHONUNBUFFERED=1 setsid nohup "$PY" api.py >> "$LOG" 2>&1 < /dev/null &
    sleep 8
  fi
  sleep 20
done
