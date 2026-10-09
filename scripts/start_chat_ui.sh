#!/usr/bin/env bash
# 启动官方 Agent Chat UI 和标准 LangGraph Server；先运行 ./start_agent.sh。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
UI_DIR="$ROOT/runtime/agent-chat-ui"
# 固定官方源码版本，升级时显式更新。
UI_COMMIT=28cfb43a62b7179ed4065dd761e16ece8c29d983
for tool in uv git pnpm; do
    command -v "$tool" >/dev/null || { echo "缺少命令：$tool" >&2; exit 1; }
done
if [ ! -d "$UI_DIR/.git" ]; then
    git clone https://github.com/langchain-ai/agent-chat-ui.git "$UI_DIR"
    git -C "$UI_DIR" checkout "$UI_COMMIT"
fi
if [ "$(git -C "$UI_DIR" rev-parse HEAD)" != "$UI_COMMIT" ]; then
    echo "UI 源码版本与固定版本不一致，请检查 $UI_DIR" >&2
    exit 1
fi
# SDK 使用恢复存储记录 run_id，Cancel 才会请求后端取消任务。
UI_PATCH="$ROOT/scripts/agent-chat-ui.patch"
# 按文件判断补丁状态，兼容已经应用过旧版补丁的运行目录。
while IFS= read -r ui_file; do
    if git -C "$UI_DIR" apply --include="$ui_file" --check "$UI_PATCH" 2>/dev/null; then
        git -C "$UI_DIR" apply --include="$ui_file" "$UI_PATCH"
    elif ! git -C "$UI_DIR" apply --include="$ui_file" --reverse --check "$UI_PATCH" 2>/dev/null; then
        echo "官方 UI 适配补丁无法应用：$ui_file，请检查 $UI_DIR" >&2
        exit 1
    fi
done < <(git -C "$UI_DIR" apply --numstat "$UI_PATCH" | cut -f3)
for port in 2024 3000; do
    if (exec 3<>"/dev/tcp/127.0.0.1/$port") 2>/dev/null; then
        echo "端口 $port 已占用，请先停止对应服务。" >&2
        exit 1
    fi
done
export DATASHEET_AGENT_MCP_URL="${DATASHEET_AGENT_MCP_URL:-$(uv run --frozen python -c 'import os; from datasheet_agent.config import get_settings; print(get_settings().agent_mcp_url or "http://127.0.0.1:" + os.environ.get("MCP_PORT", "8013") + "/mcp")')}"
uv run --frozen python - <<'CHECK'
from datasheet_agent.config import get_settings
settings = get_settings()
if not settings.llm_url or not settings.llm_model:
    raise SystemExit("请配置 DATASHEET_LLM_URL 和 DATASHEET_LLM_MODEL")
CHECK
# 补齐旧安装曾跳过的两项构建，后续安装按 package.json 白名单执行。
(cd "$UI_DIR" && CI=true pnpm install --frozen-lockfile && pnpm rebuild esbuild unrs-resolver)
export NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:2024}"
export NEXT_PUBLIC_ASSISTANT_ID=datasheet_agent
# 这两个进程只在本机监听；部署地址可由浏览器端环境变量覆盖。
uv run --frozen --with 'langgraph-cli[inmem]==0.4.33' langgraph dev \
    --host 127.0.0.1 --port 2024 --no-browser --no-reload --n-jobs-per-worker "${LANGGRAPH_N_JOBS:-4}" > "$ROOT/runtime/langgraph-chat.log" 2>&1 &
GRAPH_PID=$!
trap 'kill -TERM "$GRAPH_PID" 2>/dev/null || true; wait "$GRAPH_PID" 2>/dev/null || true' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
for _ in $(seq 1 60); do
    if ! kill -0 "$GRAPH_PID" 2>/dev/null; then
        cat "$ROOT/runtime/langgraph-chat.log" >&2
        exit 1
    fi
    if (exec 3<>/dev/tcp/127.0.0.1/2024) 2>/dev/null; then break; fi
    sleep 1
done
if ! (exec 3<>/dev/tcp/127.0.0.1/2024) 2>/dev/null; then
    echo "LangGraph Server 启动超时，请查看 runtime/langgraph-chat.log" >&2
    exit 1
fi
echo "官方聊天 UI：http://localhost:3000；LangGraph 日志：runtime/langgraph-chat.log"
(cd "$UI_DIR" && pnpm dev --webpack --hostname 127.0.0.1 --port 3000)
