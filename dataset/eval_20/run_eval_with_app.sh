#!/usr/bin/env bash
# One-click runner for the Langfuse 20-question comparison.
#
#   1. check the app port (reuse a healthy instance, otherwise fail)
#   2. check Elasticsearch connectivity from the configured DATASHEET_ELASTICSEARCH_URL
#   3. start uvicorn on the configured host/port when the port is free
#   4. poll /health/ready until the app is ready (bounded)
#   5. verify the server-side agent model, then run run_eval.sh
#
# Usage:
#   bash dataset/eval_20/run_eval_with_app.sh
#
# Optional environment:
#   PORT=8001                 override the app port
#   START_TIMEOUT=300         seconds to wait for /health/ready
#   CONCURRENCY=1             eval concurrency
#   REPORT_DIR=reports/eval20 report directory
#   AGENT_MODEL=RCH_SYS_YJQ_GLM_5_3
#   JUDGE_MODEL=RCH_SYS_YJQ_GLM_5
#   ALLOW_MODEL_MISMATCH=1    do not fail when /health reports another agent model
#   KEEP_APP=1                keep the started app running after the eval
#   ES_INSECURE=1             curl -k for a self-signed Elasticsearch certificate
#   INGEST=1                  upload local PDFs before running the eval
#   INGEST_GROUP=single       single | multi | all (default: single)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

REPORT_DIR="${REPORT_DIR:-reports/eval20}"
CONCURRENCY="${CONCURRENCY:-1}"
AGENT_MODEL="${AGENT_MODEL:-RCH_SYS_YJQ_GLM_5_3}"
JUDGE_MODEL="${JUDGE_MODEL:-RCH_SYS_YJQ_GLM_5}"
START_TIMEOUT="${START_TIMEOUT:-300}"
KEEP_APP="${KEEP_APP:-0}"
ALLOW_MODEL_MISMATCH="${ALLOW_MODEL_MISMATCH:-0}"
ES_INSECURE="${ES_INSECURE:-0}"
INGEST="${INGEST:-0}"
INGEST_GROUP="${INGEST_GROUP:-single}"
MULTI_RUNNER="${MULTI_RUNNER:-local}"

# httpx cannot parse the environment's socks:// all_proxy; keep internal hosts direct.
export no_proxy="${no_proxy:-localhost,127.0.0.1,10.233.179.130,iscp.zte.com.cn,wxai-rch.zx.zte.com.cn}"
export NO_PROXY="$no_proxy"
unset all_proxy ALL_PROXY

# bge-m3 via Xinference rejects very long ASCII/code-heavy rows; 4096 tokens
# keeps q016-sized chunks embeddable while remaining well above normal chunks.
export DATASHEET_EMBEDDING_MAX_INPUT_TOKENS="${DATASHEET_EMBEDDING_MAX_INPUT_TOKENS:-4096}"

APP_PID=""
STARTED=0
REUSED=0
APP_LOG=""

fail() {
    echo "ERROR: $*" >&2
    exit 1
}

info() {
    echo "== $* =="
}

require_command() {
    command -v "$1" >/dev/null 2>&1 || fail "未找到命令：$1"
}

cleanup() {
    local status=$?
    trap - EXIT INT TERM
    if [[ "$STARTED" == "1" ]]; then
        if [[ "$KEEP_APP" == "1" ]]; then
            echo "保留应用进程 pid=$APP_PID，日志=$APP_LOG"
        else
            echo "停止应用进程 pid=$APP_PID"
            kill -TERM -- "-$APP_PID" 2>/dev/null || kill -TERM "$APP_PID" 2>/dev/null || true
            for _ in {1..20}; do
                kill -0 "$APP_PID" 2>/dev/null || break
                sleep 0.2
            done
            kill -KILL -- "-$APP_PID" 2>/dev/null || kill -KILL "$APP_PID" 2>/dev/null || true
        fi
    fi
    exit "$status"
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------- prerequisites
[[ -f .env ]] || fail "缺少 .env。先执行：cp .env.example .env，再填写数据库/ES/LLM 配置。"
require_command uv
require_command curl
require_command python3
[[ -f dataset/eval_20/run_eval.sh ]] || fail "缺少 dataset/eval_20/run_eval.sh"
[[ -f dataset/eval_20/validate_eval20.py ]] || fail "缺少 dataset/eval_20/validate_eval20.py"

# ---------------------------------------------------------------- load settings
info "读取 .env 配置"
CONFIG_OUTPUT="$(
    uv run --frozen --quiet python - <<'PY'
import shlex

from datasheet_agent.config import get_settings

settings = get_settings()
password = (
    settings.elasticsearch_password.get_secret_value()
    if settings.elasticsearch_password
    else ""
)


def emit(name, value):
    print("%s=%s" % (name, shlex.quote("" if value is None else str(value))))


emit("CFG_PORT", settings.port)
emit("CFG_HOST", settings.host)
emit("CFG_ES_URL", settings.elasticsearch_url)
emit("CFG_ES_USER", settings.elasticsearch_username or "")
emit("CFG_ES_PASS", password)
emit(
    "CFG_DB_URL",
    settings.database_url.get_secret_value() if settings.database_url else "",
)
emit("CFG_LLM_MODEL", settings.llm_model or "")
emit("CFG_JUDGE_MODEL", settings.judge_llm_model or "")
PY
)" || fail "读取配置失败；请检查 .env 与依赖是否可用（uv sync --dev）"

eval "$(printf '%s\n' "$CONFIG_OUTPUT" | grep '^CFG_')"
[[ -n "${CFG_PORT:-}" ]] || fail "无法从 .env 读取 DATASHEET_PORT"
[[ -n "${CFG_DB_URL:-}" ]] || fail "未配置 DATASHEET_DATABASE_URL；应用无法连接 PostgreSQL，评测无法启动。"

PORT="${PORT:-$CFG_PORT}"
HOST="${HOST:-$CFG_HOST}"
BASE_URL="http://127.0.0.1:${PORT}"
APP_LOG="$REPORT_DIR/app.log"

echo "app: host=$HOST port=$PORT"
echo "agent model (expected): $AGENT_MODEL"
echo "judge model: $JUDGE_MODEL"
mkdir -p "$REPORT_DIR"

# ---------------------------------------------------------------- 1) port
info "1/5 检查端口 $PORT"
port_busy() {
    if command -v ss >/dev/null 2>&1; then
        ss -ltn 2>/dev/null | awk -v p=":${PORT}" '$4 ~ p"$" {found=1} END {exit !found}'
    else
        (exec 3<>"/dev/tcp/127.0.0.1/${PORT}") 2>/dev/null
    fi
}

if port_busy; then
    REUSE_HEALTH=""
    if curl -fsS --max-time 3 "$BASE_URL/health/live" >/dev/null 2>&1 \
        && REUSE_HEALTH="$(curl -fsS --max-time 5 "$BASE_URL/health" 2>/dev/null)" \
        && printf '%s' "$REUSE_HEALTH" | grep -Eq '"application"[[:space:]]*:[[:space:]]*"datasheet-agent"'; then
        REUSED=1
        echo "端口已被现有 datasheet-agent 占用且 /health 正常，复用该实例。"
    else
        fail "端口 $PORT 被占用，但不是健康的 datasheet-agent；请先停止占用进程，或设置 PORT 换端口。"
    fi
else
    echo "端口 $PORT 空闲。"
fi

# ---------------------------------------------------------------- 2) Elasticsearch
info "2/5 检查 Elasticsearch 连通性"
[[ -n "${CFG_ES_URL:-}" ]] || fail "未配置 DATASHEET_ELASTICSEARCH_URL，无法进行评测。"
ES_BASE="${CFG_ES_URL%/}"
ES_HEALTH_URL="$ES_BASE/_cluster/health?wait_for_status=yellow&timeout=5s"
CURL_AUTH=()
CURL_TLS=()
[[ -n "${CFG_ES_USER:-}" ]] && CURL_AUTH=(-u "${CFG_ES_USER}:${CFG_ES_PASS:-}")
[[ "$ES_INSECURE" == "1" ]] && CURL_TLS=(-k)

if ! ES_JSON="$(curl -fsS --max-time 15 "${CURL_TLS[@]}" "${CURL_AUTH[@]}" "$ES_HEALTH_URL")"; then
    fail "Elasticsearch 不可达：$ES_HEALTH_URL（检查 .env 的 URL/账号密码、服务状态与网络）"
fi
ES_STATUS="$(printf '%s' "$ES_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("status","unknown"))' 2>/dev/null || echo unknown)"
echo "Elasticsearch cluster status: $ES_STATUS"
[[ "$ES_STATUS" != "red" ]] || fail "Elasticsearch cluster status=red；索引不可写，请先恢复集群。"

# ---------------------------------------------------------------- 3) start app
if [[ "$REUSED" == "0" ]]; then
    info "3/5 启动 8001 应用"
    : > "$APP_LOG"
    APP_CMD=(
        uv run --frozen uvicorn datasheet_agent.main:app
        --host "$HOST"
        --port "$PORT"
        --log-level info
    )
    export PYTHONUNBUFFERED=1
    if command -v setsid >/dev/null 2>&1; then
        setsid "${APP_CMD[@]}" >>"$APP_LOG" 2>&1 &
    else
        "${APP_CMD[@]}" >>"$APP_LOG" 2>&1 &
    fi
    APP_PID=$!
    STARTED=1
    disown "$APP_PID" 2>/dev/null || true
    echo "应用进程 pid=$APP_PID，日志=$APP_LOG"
else
    info "3/5 复用现有应用，跳过启动"
fi

# ---------------------------------------------------------------- 4) readiness
info "4/5 等待 $BASE_URL/health/ready"
READY=0
WAITED=0
while (( WAITED < START_TIMEOUT )); do
    if [[ "$STARTED" == "1" ]] && ! kill -0 "$APP_PID" 2>/dev/null; then
        echo "应用进程已退出，最后 40 行日志：" >&2
        tail -n 40 "$APP_LOG" >&2 || true
        fail "应用启动失败"
    fi
    HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 "$BASE_URL/health/ready" || true)"
    if [[ "$HTTP_CODE" == "200" ]]; then
        READY=1
        break
    fi
    sleep 2
    WAITED=$((WAITED + 2))
done

if [[ "$READY" != "1" ]]; then
    echo "等待 /health/ready 超时（${START_TIMEOUT}s），最后 40 行日志：" >&2
    [[ -n "$APP_LOG" ]] && tail -n 40 "$APP_LOG" >&2 || true
    fail "应用未就绪"
fi

HEALTH_JSON="$(curl -fsS --max-time 10 "$BASE_URL/health")" || fail "无法读取 $BASE_URL/health"
APP_STATUS="$(printf '%s' "$HEALTH_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("status","unknown"))' 2>/dev/null || echo unknown)"
SERVER_MODEL="$(printf '%s' "$HEALTH_JSON" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(((d.get("services") or {}).get("llm") or {}).get("capabilities",{}).get("model") or "")' 2>/dev/null || true)"
echo "应用就绪：health=$APP_STATUS，server agent model=${SERVER_MODEL:-unknown}"

if [[ -z "$SERVER_MODEL" ]]; then
    fail "服务端 /health 未报告 LLM 模型；请确认 .env 的 DATASHEET_LLM_URL / DATASHEET_LLM_MODEL 已配置。"
fi
if [[ "$SERVER_MODEL" != "$AGENT_MODEL" ]]; then
    if [[ "$ALLOW_MODEL_MISMATCH" == "1" ]]; then
        echo "WARN: 服务端模型 $SERVER_MODEL 与期望 $AGENT_MODEL 不一致；按 ALLOW_MODEL_MISMATCH=1 继续。" >&2
    else
        fail "服务端 agent 模型是 $SERVER_MODEL，期望 $AGENT_MODEL。请用 DATASHEET_LLM_MODEL=$AGENT_MODEL 重启应用，或设置 ALLOW_MODEL_MISMATCH=1。"
    fi
fi

# ---------------------------------------------------------------- 5/5 ingest + evaluate
if [[ "$INGEST" == "1" ]]; then
    info "上传本地手册（group=$INGEST_GROUP）"
    INGEST_MANIFEST="dataset/eval_20/ingest_manifest.json"
    uv run --frozen python dataset/eval_20/ingest_local_pdfs.py \
        --group "$INGEST_GROUP" \
        --base-url "$BASE_URL" \
        --mapping-out "$INGEST_MANIFEST"
    uv run --frozen python - "$INGEST_MANIFEST" <<'PY'
import json
import sys
from pathlib import Path

base = Path("dataset/eval_20/local_document_map.json")
payload = json.loads(base.read_text(encoding="utf-8")) if base.exists() else {"remap": {}}
manifest = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
payload.setdefault("remap", {}).update(manifest.get("remap") or {})
base.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print("document map updated:", len(payload["remap"]), "entries")
PY
fi

info "5/5 运行 20 题对照评测（先单手册，再多手册）"
export REPORT_DIR CONCURRENCY AGENT_MODEL JUDGE_MODEL MULTI_RUNNER
bash dataset/eval_20/run_eval.sh
