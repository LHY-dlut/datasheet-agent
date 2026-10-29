#!/usr/bin/env bash

# 由langgraph server承载
# 独立启动 Agent 后端；默认通过 stdio 自动调用知识库 MCP。
# MCP stdio 重连涉及依赖库同步 I/O，开发服务器需要允许阻塞调用。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
AGENT_HOST="${AGENT_HOST:-127.0.0.1}"
AGENT_PORT="${AGENT_PORT:-2024}"
if (exec 3<>"/dev/tcp/$AGENT_HOST/$AGENT_PORT") 2>/dev/null; then
    echo "Agent 端口 $AGENT_PORT 已占用。请先停止旧后端，再运行本脚本。" >&2
    exit 1
fi
exec uv run --frozen --with 'langgraph-cli[inmem]==0.4.33' langgraph dev \
    --host "$AGENT_HOST" --port "$AGENT_PORT" \
    --no-browser --no-reload --allow-blocking --n-jobs-per-worker "${LANGGRAPH_N_JOBS:-4}"
