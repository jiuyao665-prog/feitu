#!/bin/bash
# restart.sh —— 419FT 安全重启脚本（mk442）
#
# 为什么需要它：
#   原来的重启命令是
#       pkill -9 -f 'python admin_site.py'
#   `pkill -f` 是**正则全文匹配**，不是精确匹配。
#   只要哪个进程的命令行里含有这段子串，就会被一起 kill -9 掉。
#   实测已经踩过：重启后台时把主站 api.py 一起打掉了，全站 8899 直接 502。
#
# 本脚本的做法：
#   · 用 `pgrep -f` 取 PID 后，再用 /proc/<pid>/cmdline 精确核对，
#     只杀「参数确实以该脚本名结尾」的那个进程；
#   · 停之前先记录 PID，启动后再校验「新 PID 存活 + 端口可访问」，
#     避免出现「旧进程顶包」的假就绪；
#   · 只重启指定的服务，另一个进程完全不动。
#
# 用法：
#   ./restart.sh main        # 只重启主站 8899
#   ./restart.sh admin       # 只重启后台 8898
#   ./restart.sh all         # 两个都重启（先后台后前台）
#   ./restart.sh status      # 只看状态
set -u

WEB_DIR="$(cd "$(dirname "$0")" && pwd)"
PY=/root/venvs/tgauto/bin/python
LOGDIR=/tmp

# 精确判断某个 PID 是否真的是在跑 $1 这个脚本
is_target() {
  local pid="$1" script="$2"
  [ -r "/proc/$pid/cmdline" ] || return 1
  # cmdline 用 \0 分隔参数；把最后一个参数取出来比对
  local last
  last=$(tr '\0' '\n' < "/proc/$pid/cmdline" 2>/dev/null | tail -1)
  [ "$last" = "$script" ]
}

find_pids() {
  local script="$1" out="" pid
  for pid in $(pgrep -f "$script" 2>/dev/null); do
    if is_target "$pid" "$script"; then
      out="$out $pid"
    fi
  done
  echo "$out" | xargs 2>/dev/null
}

stop_one() {
  local script="$1" pids
  pids=$(find_pids "$script")
  if [ -z "$pids" ]; then
    echo "  · $script 未在运行"
    return 0
  fi
  echo "  · 停止 $script（PID: $pids）"
  kill -TERM $pids 2>/dev/null
  local i
  for i in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.5
    pids=$(find_pids "$script")
    [ -z "$pids" ] && return 0
  done
  echo "  · 优雅退出超时，强制 kill -9"
  kill -9 $pids 2>/dev/null
  sleep 1
  return 0
}

start_one() {
  local script="$1" port="$2" log="$3" url="$4"
  cd "$WEB_DIR" || return 1
  nohup "$PY" "$script" > "$log" 2>&1 &
  local pid=$!
  local i
  for i in $(seq 1 40); do
    sleep 0.5
    if ! kill -0 "$pid" 2>/dev/null; then
      echo "  ✗ $script 启动失败（进程已退出），日志尾部："
      tail -15 "$log"
      return 1
    fi
    local code
    code=$(curl -s -o /dev/null -m 2 -w '%{http_code}' "$url" 2>/dev/null)
    if [ "$code" != "000" ] && [ -n "$code" ]; then
      echo "  ✓ $script 已就绪（PID $pid，$url → $code）"
      return 0
    fi
  done
  echo "  ✗ $script 20 秒内未就绪，日志尾部："
  tail -15 "$log"
  return 1
}

health() {
  local m a
  m=$(curl -s -o /dev/null -m 3 -w '%{http_code}' http://127.0.0.1:8899/ 2>/dev/null)
  a=$(curl -s -o /dev/null -m 3 -w '%{http_code}' http://127.0.0.1:8898/admin/ 2>/dev/null)
  echo "  主站 8899: ${m:-000}"
  echo "  后台 8898: ${a:-000}"
  echo "  进程："
  local p
  for p in $(find_pids api.py); do echo "    api.py        PID $p"; done
  for p in $(find_pids admin_site.py); do echo "    admin_site.py PID $p"; done
  for p in $(find_pids tgbot.py); do echo "    tgbot.py      PID $p"; done
}

case "${1:-}" in
  main)
    echo "[重启主站]"
    stop_one api.py
    start_one api.py 8899 "$LOGDIR/api.log" http://127.0.0.1:8899/api/ping
    ;;
  admin)
    echo "[重启后台]"
    stop_one admin_site.py
    start_one admin_site.py 8898 "$LOGDIR/adm.log" http://127.0.0.1:8898/admin/api/ping
    ;;
  bot)
    # 卡密机器人：没有 HTTP 端口，用「进程存活 + 日志有新输出」判断就绪
    echo "[重启卡密机器人]"
    stop_one tgbot.py
    cd "$WEB_DIR" || exit 1
    nohup "$PY" tgbot.py > "$LOGDIR/tgbot.log" 2>&1 &
    sleep 5
    if pgrep -f tgbot.py >/dev/null 2>&1; then
      echo "  ✓ tgbot.py 已启动（日志 $LOGDIR/tgbot.log）"
      tail -6 "$LOGDIR/tgbot.log"
    else
      echo "  ✗ tgbot.py 启动失败，日志："
      tail -15 "$LOGDIR/tgbot.log"
      exit 1
    fi
    ;;
  all)
    echo "[重启后台]"
    stop_one admin_site.py
    start_one admin_site.py 8898 "$LOGDIR/adm.log" http://127.0.0.1:8898/admin/api/ping
    echo "[重启主站]"
    stop_one api.py
    start_one api.py 8899 "$LOGDIR/api.log" http://127.0.0.1:8899/api/ping
    ;;
  status|"")
    echo "[状态]"
    health
    exit 0
    ;;
  *)
    echo "用法: $0 {main|admin|bot|all|status}"
    exit 1
    ;;
esac

echo "[结果]"
health