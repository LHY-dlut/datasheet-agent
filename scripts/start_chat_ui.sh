#!/usr/bin/env bash
# 独立启动官方 Agent Chat UI；Agent 后端由 ./start_agent.sh 启动。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
UI_DIR="$ROOT/runtime/agent-chat-ui"
# 固定官方源码版本，升级时显式更新。
UI_COMMIT=28cfb43a62b7179ed4065dd761e16ece8c29d983
for tool in git pnpm; do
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
UI_PORT="${UI_PORT:-3000}"
if (exec 3<>"/dev/tcp/127.0.0.1/$UI_PORT") 2>/dev/null; then
    echo "端口 $UI_PORT 已占用，请先停止对应服务。" >&2
    exit 1
fi
# 补齐旧安装曾跳过的两项构建，后续安装按 package.json 白名单执行。
(cd "$UI_DIR" && CI=true pnpm install --frozen-lockfile && pnpm rebuild esbuild unrs-resolver)
export NEXT_PUBLIC_API_URL="${NEXT_PUBLIC_API_URL:-http://localhost:2024}"
export NEXT_PUBLIC_ASSISTANT_ID=datasheet_agent
echo "官方聊天 UI：http://localhost:$UI_PORT；Agent：$NEXT_PUBLIC_API_URL"
cd "$UI_DIR"
exec pnpm dev --webpack --hostname "${UI_HOST:-127.0.0.1}" --port "$UI_PORT"
