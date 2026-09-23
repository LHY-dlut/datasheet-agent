#!/usr/bin/env bash
# datasheet-agent 一键启动/停止脚本
#
# 用法：
#   ./start_agent.sh            启动 MCP（知识库通道）+ 主 API 服务（Agent Runs API + 测试页）
#   ./start_agent.sh start      同上
#   ./start_agent.sh stop       停止本项目的 datasheet-agent / datasheet-agent-mcp 进程
#   ./start_agent.sh status     查看端口与进程状态
#
# 可用环境变量覆盖默认值：
#   MCP_PORT          MCP 端口，默认 8013
#   DATASHEET_PORT    主服务端口，默认取 .env 中的值（当前默认 8001）
#
# 说明：
#   - 启动前检测端口占用，避免两套实例共享同一 SQLite/objects 目录。
#   - DATASHEET_AGENT_MCP_URL 由脚本自动注入，无需写入 .env。
#   - Ctrl+C 会同时停止主服务与 MCP；MCP 日志在 runtime/logs/ 下。
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
LOG_DIR="$ROOT/runtime/logs"
DEFAULT_MCP_PORT=8013
DEFAULT_API_PORT=8001

MCP_PORT="${MCP_PORT:-$DEFAULT_MCP_PORT}"
if [ -n "${DATASHEET_PORT:-}" ]; then
  API_PORT="$DATASHEET_PORT"
elif [ -f .env ]; then
  API_PORT="$(grep -E '^DATASHEET_PORT=' .env | tail -1 | cut -d= -f2- | tr -d '\r' || true)"
fi
API_PORT="${API_PORT:-$DEFAULT_API_PORT}"
API_HOST="${DATASHEET_HOST:-127.0.0.1}"
if [ -f .env ]; then
  API_HOST="$(grep -E '^DATASHEET_HOST=' .env | tail -1 | cut -d= -f2- | tr -d '\r' || true)"
fi
API_HOST="${API_HOST:-127.0.0.1}"

API_PID=""
CLEANING_UP=0

# 列出监听在指定端口上的进程 PID（可能多个）
listeners_on_port() {
  ss -tlnp 2>/dev/null | awk -v port=":$1" '
    $4 ~ (port "$") {
      line = $0
      while (match(line, /pid=[0-9]+/)) {
        print substr(line, RSTART + 4, RLENGTH - 4)
        line = substr(line, RSTART + RLENGTH)
      }
    }' | sort -u
}

# 本项目目录下启动的 uv 包装进程（uv run datasheet-agent[-mcp]）
project_uv_pids() {
  local pid
  pgrep -u "$(id -u)" -f "uv run datasheet-agent" 2>/dev/null | while read -r pid; do
    [ "$(readlink -f "/proc/$pid/cwd" 2>/dev/null || true)" = "$ROOT" ] && echo "$pid"
  done
}

wait_tcp() {
  local host="$1" port="$2" timeout="$3" i=0
  until (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null; do
    i=$((i + 1))
    [ "$i" -ge "$((timeout * 2))" ] && return 1
    sleep 0.5
  done
  return 0
}

stop_all() {
  local pid alive
  local -a pids=()
  # 一次性收集：端口监听进程 + 本项目的 uv 包装进程
  while read -r pid; do
    [ -n "$pid" ] && pids+=("$pid")
  done < <(listeners_on_port "$API_PORT"; listeners_on_port "$MCP_PORT"; project_uv_pids)
  if [ ${#pids[@]} -eq 0 ]; then
    echo "没有运行中的 datasheet-agent 进程。"
    return 0
  fi
  # 一并纳入直接子进程：TERM 关闭监听 socket 后，端口扫描会漏掉仍在收尾的
  # python 进程（uv 包装的子进程、主服务的 multiprocessing 子进程）
  while read -r pid; do
    [ -n "$pid" ] && pids+=("$pid")
  done < <(for pid in "${pids[@]}"; do pgrep -P "$pid" 2>/dev/null || true; done)
  for pid in "${pids[@]}"; do kill -TERM "$pid" 2>/dev/null || true; done
  for _ in $(seq 1 20); do
    alive=0
    for pid in "${pids[@]}"; do
      if kill -0 "$pid" 2>/dev/null; then alive=1; break; fi
    done
    [ "$alive" -eq 0 ] && break
    sleep 0.5
  done
  for pid in "${pids[@]}"; do kill -KILL "$pid" 2>/dev/null || true; done
  echo "已停止。"
}

cleanup() {
  [ "$CLEANING_UP" -eq 1 ] && return 0
  CLEANING_UP=1
  trap - INT TERM EXIT
  echo ""
  echo "正在停止服务……"
  stop_all >/dev/null 2>&1 || true
  exit 0
}

action_status() {
  local api_pids mcp_pids
  api_pids="$(listeners_on_port "$API_PORT" | tr '\n' ' ')"
  mcp_pids="$(listeners_on_port "$MCP_PORT" | tr '\n' ' ')"
  echo "主服务端口 $API_PORT: ${api_pids:-未监听}"
  echo "MCP    端口 $MCP_PORT: ${mcp_pids:-未监听}"
  if [ -n "$api_pids$mcp_pids" ]; then
    echo "uv 包装进程: $(project_uv_pids | tr '\n' ' ')"
  fi
}

action_start() {
  local busy_api busy_mcp
  busy_api="$(listeners_on_port "$API_PORT")"
  busy_mcp="$(listeners_on_port "$MCP_PORT")"
  if [ -n "$busy_api$busy_mcp" ]; then
    echo "端口被占用，先执行 ./start_agent.sh stop 或更换端口（当前状态如下）：" >&2
    action_status >&2
    exit 1
  fi

  mkdir -p "$LOG_DIR"
  trap cleanup INT TERM EXIT

  local mcp_log
  mcp_log="$LOG_DIR/mcp-$(date +%Y%m%d-%H%M%S).log"
  echo "[1/2] 启动 MCP 服务：端口 $MCP_PORT（日志 $mcp_log）"
  uv run datasheet-agent-mcp --transport streamable-http --host 127.0.0.1 --port "$MCP_PORT" \
    >"$mcp_log" 2>&1 &
  if ! wait_tcp 127.0.0.1 "$MCP_PORT" 30; then
    echo "MCP 30 秒内未就绪，日志末尾如下：" >&2
    tail -n 30 "$mcp_log" >&2 || true
    exit 1
  fi

  echo "[2/2] 启动主 API 服务：端口 $API_PORT"
  DATASHEET_AGENT_MCP_URL="http://127.0.0.1:$MCP_PORT/mcp" \
    uv run datasheet-agent &
  API_PID=$!

  # 后台探测健康状态，就绪后打印访问入口
  (
    for _ in $(seq 1 60); do
      if curl -fsS "http://$API_HOST:$API_PORT/health" >/dev/null 2>&1; then
        echo ""
        echo "==================================================================="
        echo " 服务就绪"
        echo "   测试页    http://$API_HOST:$API_PORT/agent"
        echo "   API 文档  http://$API_HOST:$API_PORT/docs"
        echo "   MCP 端点  http://127.0.0.1:$MCP_PORT/mcp"
        echo "   MCP 日志  $mcp_log"
        echo " Ctrl+C 停止全部服务；./start_agent.sh stop 可随时停止"
        echo "==================================================================="
        exit 0
      fi
      sleep 1
    done
  ) &

  set +e
  wait "$API_PID"
  local code=$?
  set -e
  echo "主服务已退出（exit $code）。"
  exit "$code"
}

case "${1:-start}" in
  start) action_start ;;
  stop) stop_all ;;
  status) action_status ;;
  *)
    echo "用法：$0 [start|stop|status]" >&2
    exit 2
    ;;
esac
