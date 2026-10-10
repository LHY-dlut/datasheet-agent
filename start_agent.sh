#!/usr/bin/env bash
# 独立启动 Agent 后端；默认通过 stdio 自动调用知识库 MCP。
# MCP stdio 重连涉及依赖库同步 I/O，开发服务器需要允许阻塞调用。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
exec uv run --frozen --with 'langgraph-cli[inmem]==0.4.33' langgraph dev \
    --host "${AGENT_HOST:-127.0.0.1}" --port "${AGENT_PORT:-2024}" \
    --no-browser --no-reload --allow-blocking --n-jobs-per-worker "${LANGGRAPH_N_JOBS:-4}"
