#!/usr/bin/env bash
# QIUOS 自研组件一键启动脚本
# 用法: ./scripts/start_services.sh [start|stop|status]

set -e
BASE="$(cd "$(dirname "$0")/.." && pwd)"
PID_DIR="/tmp/qiuos-pids"
mkdir -p "$PID_DIR"

start_one() {
  local name="$1" port="$2" cmd="$3" dir="$4"
  if [ -f "$PID_DIR/$name.pid" ] && kill -0 "$(cat "$PID_DIR/$name.pid")" 2>/dev/null; then
    echo "[$name] 已在运行 (PID $(cat "$PID_DIR/$name.pid"))"
    return
  fi
  (cd "$dir" && nohup bash -c "$cmd" >/tmp/qiuos-$name.log 2>&1 & echo $! > "$PID_DIR/$name.pid")
  echo "[$name] 已启动 (端口 $port)"
}

stop_one() {
  local name="$1"
  if [ -f "$PID_DIR/$name.pid" ]; then
    kill "$(cat "$PID_DIR/$name.pid")" 2>/dev/null || true
    rm -f "$PID_DIR/$name.pid"
    echo "[$name] 已停止"
  fi
}

status_one() {
  local name="$1" port="$2"
  if [ -f "$PID_DIR/$name.pid" ] && kill -0 "$(cat "$PID_DIR/$name.pid")" 2>/dev/null; then
    echo "[$name] 运行中 (端口 $port)"
  else
    echo "[$name] 未运行"
  fi
}

case "${1:-status}" in
  start)
    echo "=== 启动 QIUOS 自研组件 ==="
    start_one desktop 8777 "python3.11 -m http.server 8777 --bind 127.0.0.1" "$BASE/desktop/FluentOS-On-Web"
    start_one backend 8890 "python3.11 -m uvicorn server:app --port 8890" "$BASE/backend"
    start_one ime     8897 "python3.11 -m http.server 8897 --bind 127.0.0.1" "$BASE/ime"
    start_one installer 8899 "python3.11 -m uvicorn server:app --port 8899" "$BASE/installer"
    start_one provision 8896 "python3.11 -m uvicorn server:app --port 8896" "$BASE/desktop/provision"
    ;;
  stop)
    echo "=== 停止 QIUOS 自研组件 ==="
    for n in desktop backend ime installer provision; do stop_one "$n"; done
    ;;
  status)
    echo "=== QIUOS 组件状态 ==="
    status_one desktop 8777
    status_one backend 8890
    status_one ime 8897
    status_one installer 8899
    status_one provision 8896
    ;;
  *)
    echo "用法: $0 [start|stop|status]"
    exit 1
    ;;
esac
