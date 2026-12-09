#!/usr/bin/env bash
# 一键运行 datasheet-rag golden 单手册题评测：
#   1) 语料预检（缺手册自动下载、缺解析自动补齐）
#   2) legacy 导入 + 检索索引（已 ready 的文档自动跳过）
#   3) datasheet-agent-evaluate-review 结构化查证评测（chunk ID直接绑定原文）
#
# 前置：ES/Postgres 已起（docker-compose-base.yaml）、8001 服务已启动
# （uv run datasheet-agent）、embedding/rerank/LLM 依赖 .env 配置可达。
# 手册 PDF 与解析产物不入库；首次运行由 prepare_corpus.py 自动下载。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
cd "$ROOT"

REPORT="${REPORT:-reports/agent/external-datasheet-rag-review-test.json}"
SPLIT="${SPLIT:-test}"
CONCURRENCY="${CONCURRENCY:-2}"
# 默认模型与 .env 一致；可用环境变量覆盖
AGENT_MODEL="${AGENT_MODEL:-RCH_SYS_YJQ_GLM_5_3}"
JUDGE_MODEL="${JUDGE_MODEL:-RCH_SYS_YJQ_GLM_5}"

echo "== 1/3 语料预检 =="
uv run python dataset/external/datasheet-rag/prepare_corpus.py --require-mineru

echo "== 2/3 导入与索引 =="
uv run python dataset/external/datasheet-rag/import_and_index.py

echo "== 3/3 运行评测 ($SPLIT, concurrency=$CONCURRENCY) =="
DATASHEET_LLM_MODEL="$AGENT_MODEL" \
JUDGE_LLM_MODEL="$JUDGE_MODEL" \
DATASHEET_JUDGE_LLM_MAX_TOKENS="${DATASHEET_JUDGE_LLM_MAX_TOKENS:-16384}" \
DATASHEET_JUDGE_LLM_MAX_RETRIES="${DATASHEET_JUDGE_LLM_MAX_RETRIES:-4}" \
  uv run datasheet-agent-evaluate-review \
  --golden dataset/external/datasheet-rag/eval_golden.yaml \
  --split "$SPLIT" \
  --concurrency "$CONCURRENCY" \
  --report "$REPORT"

echo "评测完成：$REPORT（.md 同目录）"
