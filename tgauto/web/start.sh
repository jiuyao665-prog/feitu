#!/bin/bash
# 战神飞投 (复刻) 一键启动
# 依赖环境：/root/venvs/tgauto (flask + requests)
# 注意：sdcard 为 FAT/exFAT，无法创建 venv，故虚拟环境放在 Linux 本地目录

cd "$(dirname "$0")" || exit 1
WEB_DIR="$(pwd)"
VENV=/root/venvs/tgauto

if [ ! -x "$VENV/bin/python" ]; then
  echo "[!] 虚拟环境不存在，正在创建..."
  mkdir -p /root/venvs
  python3 -m venv "$VENV" || exit 1
  "$VENV/bin/pip" install --quiet flask requests || exit 1
fi

# 结束旧进程（兼容 python / python3 两种 cmdline）
pkill -f "python3? api\.py" 2>/dev/null
sleep 1
# 兜底：若仍有残留占用 8899，强杀
for i in 1 2 3; do
  OLD_PID="$(pgrep -f 'python3? api\.py' 2>/dev/null | tr '\n' ' ')"
  if [ -z "$OLD_PID" ]; then break; fi
  echo "[!] 强杀残留进程: $OLD_PID"
  for p in $OLD_PID; do kill -9 "$p" 2>/dev/null; done
  sleep 1
done

echo "[*] 启动后端: $WEB_DIR/api.py"
nohup "$VENV/bin/python" api.py > /tmp/api.log 2>&1 &
NEW_PID=$!
sleep 4

# 校验：新进程必须存活，且探活成功，避免「旧进程顶包」的假就绪
if kill -0 "$NEW_PID" 2>/dev/null && curl -s -o /dev/null -w '' http://127.0.0.1:8899/ ; then
  echo "[OK] 服务已就绪 (pid=$NEW_PID)"
  echo "     本机访问: http://127.0.0.1:8899"
  IP=$(ip route get 1 2>/dev/null | awk '{print $7; exit}')
  [ -n "$IP" ] && echo "     局域网访问: http://$IP:8899"
  echo "     默认账号: admin / admin123"
else
  echo "[X] 启动失败，日志: /tmp/api.log"
  tail -20 /tmp/api.log
  exit 1
fi