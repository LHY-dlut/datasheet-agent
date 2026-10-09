#!/usr/bin/env bash
# 独立启动 Agent 后端；默认通过 stdio 自动调用知识库 MCP。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
exec uv run --frozen --with 'langgraph-cli[inmem]==0.4.33' langgraph dev \
    --host "${AGENT_HOST:-127.0.0.1}" --port "${AGENT_PORT:-2024}" \
    --no-browser --no-reload --n-jobs-per-worker "${LANGGRAPH_N_JOBS:-4}"
