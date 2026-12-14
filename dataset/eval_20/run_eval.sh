#!/usr/bin/env bash
# Run the Langfuse 20-question comparison: single-manual first, then multi-manual.
# Prerequisites: .env configured, PostgreSQL/Elasticsearch up, app on :8001.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

REPORT_DIR="${REPORT_DIR:-reports/eval20}"
CONCURRENCY="${CONCURRENCY:-1}"
AGENT_MODEL="${AGENT_MODEL:-RCH_SYS_YJQ_GLM_5_3}"
JUDGE_MODEL="${JUDGE_MODEL:-RCH_SYS_YJQ_GLM_5}"
BASE_URL="${BASE_URL:-http://127.0.0.1:8001}"
MULTI_RUNNER="${MULTI_RUNNER:-local}"
DOCUMENT_MAP="${DOCUMENT_MAP:-dataset/eval_20/local_document_map.json}"

# httpx cannot parse the environment's socks:// all_proxy; keep internal hosts direct.
export no_proxy="${no_proxy:-localhost,127.0.0.1,10.233.179.130,iscp.zte.com.cn,wxai-rch.zx.zte.com.cn}"
export NO_PROXY="$no_proxy"
unset all_proxy ALL_PROXY

echo "== 0/3 离线校验分组与适配层 =="
uv run --frozen python dataset/eval_20/validate_eval20.py

echo "== 1/3 服务健康检查 =="
if ! curl -fsS --max-time 5 "$BASE_URL/health/live" >/dev/null; then
    echo "服务不可用：$BASE_URL/health/live" >&2
    echo "请先启动 PostgreSQL/ES 与 uv run datasheet-agent，并确认 .env 已配置。" >&2
    exit 1
fi

mkdir -p "$REPORT_DIR"

echo "== 2/3 单手册 3 题（agent=$AGENT_MODEL, judge=$JUDGE_MODEL）=="
uv run --frozen python dataset/eval_20/run_single_manual_eval.py \
    --report "$REPORT_DIR/single_manual.json" \
    --concurrency "$CONCURRENCY" \
    --agent-model "$AGENT_MODEL" \
    --judge-model "$JUDGE_MODEL"

echo "== 3/3 多手册 17 题（runner=$MULTI_RUNNER，agent=$AGENT_MODEL, judge=$JUDGE_MODEL）=="
if [[ "$MULTI_RUNNER" == "local" ]]; then
    uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
        --report "$REPORT_DIR/multi_manual.json" \
        --concurrency "$CONCURRENCY" \
        --review-timeout 900 \
        --document-map "$DOCUMENT_MAP" \
        --agent-model "$AGENT_MODEL" \
        --judge-model "$JUDGE_MODEL"
else
    echo "注意：多手册的 agent 运行在 8001 服务内，runner 会通过 /health 校验模型；"
    echo "      若服务不是用 DATASHEET_LLM_MODEL=$AGENT_MODEL 启动，会直接失败。"
    uv run --frozen python dataset/eval_20/run_multi_manual_eval.py \
        --report "$REPORT_DIR/multi_manual.json" \
        --base-url "$BASE_URL" \
        --concurrency "$CONCURRENCY" \
        --agent-model "$AGENT_MODEL" \
        --judge-model "$JUDGE_MODEL"
fi

echo "完成：$REPORT_DIR/single_manual.json / $REPORT_DIR/multi_manual.json（同名 .md）"
