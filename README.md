# Datasheet Agent

器件手册证据问答服务。已实现 PDF 入库、MinerU 解析、结构化切块、Elasticsearch
混合检索、Xinference 重排和基于证据的结构化问答。阶段 3～5 统一使用 LlamaIndex
的 `TextNode`、`BaseRetriever`、Node Postprocessor、Prompt 和 OpenAI-compatible LLM。

## 环境

- Python 3.10+
- uv

## 安装与运行

```bash
uv sync --dev
uv run datasheet-agent
```

默认监听 `http://127.0.0.1:8001`，健康接口为：

```bash
curl http://127.0.0.1:8001/health
```

也可以不启动 API，直接探测依赖：

```bash
uv run datasheet-agent-health
```

服务地址和能力参数统一使用 `DATASHEET_` 前缀的环境变量配置，完整示例见
本地 `.env`。没有配置的外部服务报告为 `not_configured`，不会使用推测值。

## PDF 入库

上传采用异步任务模式：

```bash
curl -X POST \
  -F 'file=@/path/to/datasheet.pdf;type=application/pdf' \
  http://127.0.0.1:8001/v1/documents

curl http://127.0.0.1:8001/v1/documents/<document_id>
curl -X POST http://127.0.0.1:8001/v1/documents/<document_id>/retry
```

状态依次为 `uploaded -> parsing -> parsed -> normalizing -> normalized -> indexing -> ready`。
`parsed` 后自动规范化、生成向量并写入 ES；`ready` 后才允许检索和问答。相同 SHA-256
的文件会返回已有文档，不重复解析。

运行资产默认保存在：

```text
runtime/datasheet-agent/
├── metadata.sqlite3
└── objects/<sha-prefix>/<sha256>/
    ├── source.pdf
    ├── mineru-result.zip
    └── parsed/
        ├── document.md
        ├── middle.json
        ├── content_list.json
        ├── chunks.jsonl
        └── images/
```

## 检索与问答

检索支持 `bm25`、`vector` 和 `hybrid` 三种模式；响应包含 BM25、向量、RRF 和
Rerank 的排名/分数，且所有查询强制使用 `document_id` 过滤。

```bash
curl -X POST http://127.0.0.1:8001/v1/search \
  -H 'Content-Type: application/json' \
  -d '{
    "document_id": "<document_id>",
    "question": "What is the maximum supply voltage?",
    "mode": "hybrid",
    "rerank": true,
    "limit": 10
  }'

curl -X POST http://127.0.0.1:8001/v1/ask \
  -H 'Content-Type: application/json' \
  -d '{
    "document_id": "<document_id>",
    "question": "What is the maximum supply voltage?"
  }'
```

单文档重建不会影响其他文档：

```bash
curl -X POST http://127.0.0.1:8001/v1/documents/<document_id>/reindex
```

ES 模板文件位于 `deployment/elasticsearch/index-template.json`。当前 `datasheet_agent`
账号没有 `manage_index_templates` 集群权限，服务会告警并用同一 mapping 直接创建版本索引；
生产环境应由 ES 管理员预先安装模板。

问答只接受本次上下文中的 `chunk_id` 引用；源数值和单位必须出现在引用证据中，
派生值必须携带公式与输入量。无证据、型号/版本冲突或结构化输出无法校验时返回低置信度拒答。

导入已有解析数据：

```bash
uv run datasheet-agent-import-legacy --dataset-root dataset/datasheets
```

legacy 导入不会复制原始文件，状态标记为 `legacy`；内容相同但目录名不同的手册通过逻辑
别名共享同一物理文档。后续正式上传相同 PDF 时会升级为完整 MinerU 解析，不会因已有
Markdown 而跳过结构化产物生成。

## 开发检查

```bash
uv run ruff format --check .
uv run ruff check .
uv run mypy
uv run pytest
```

## 黄金集评测

```bash
uv run python dataset/golden/validate_golden.py
uv run datasheet-agent-evaluate \
  --golden dataset/golden/eval_golden.yaml \
  --online-url http://127.0.0.1:8001 \
  --evidence-map dataset/golden/evidence_map.yaml \
  --split test \
  --modes hybrid \
  --rerank \
  --answers \
  --candidate-limit 50 \
  --concurrency 2 \
  --report-json reports/stage6/test-end-to-end.json \
  --report-markdown reports/stage6/test-end-to-end.md
```

不传结果文件和 `--online-url` 时，评测命令只加载并校验黄金集。人工证据文本与实际
Chunk ID 分开维护：`evidence_review.yaml` 保存 AI 复核决策，`evidence_map.yaml` 保存绑定
当前 `chunks.jsonl` 指纹的运行时真值。报告同时给出 evidence 任一 Chunk 命中率和全部
Chunk 覆盖率，避免跨行表证据被单一指标误读。结果文件契约见 `dataset/golden/README.md`。

2026-09-10 首版基线使用 25 份手册、7,915 个 Chunk、50 条 evidence（映射到 83 个
Chunk）。tuning 集比较后冻结 `hybrid + bge-reranker-v2-m3`、`RERANK_TOP_N=20`：
Evidence hit@10 为 0.575，保留 20 条后的 hit 为 0.725。最新独立 test 的 Evidence
hit@10 为 0.458、保留 20 条后的 hit 为 0.583、MRR 为 0.328；尚未达到实施计划的
90% 验收门槛。可复现报告位于 `reports/stage6/`。

传入 `--answers` 时，答案质量由独立的 LLM Judge 判定，不再使用参数名或字符串完全匹配
作为在线验收分数。裁判模型由 `JUDGE_LLM_MODEL` 配置，复用 `DATASHEET_LLM_URL` 和
`DATASHEET_LLM_API_KEY`；当前与问答模型相同，均为 `yjq-minimax-m3-openai`。报告保存每题
verdict、七个评分
维度、错误项、简短理由、置信度、裁判模型及 rubric 版本。详细口径见
`doc/LLM_Judge评分设计.md`。

`reports/stage6/test-end-to-end.json` 和 `test-end-to-end-final.json` 中的答案分数由迁移前的
规则评分器生成，只作为历史调试记录。当前 Judge 基线为
`test-end-to-end-judge-final.json`：12/12 完成裁判，4 题通过，pass rate 为 0.333。

## 当前边界

黄金证据目前是 AI 复核，仍需工程师对照 PDF 终审。复杂全管脚审查、跨行条件表和图中
曲线仍是主要漏召回来源；图片/曲线只索引标题和脚注，不会从像素推断数值。外部 LLM
延迟波动明显，最新 answer P50 约 9.4 秒、P95 约 71.8 秒，Judge P50 约 8.0 秒、P95
约 17.7 秒。ES 账号仍需管理员补充模板管理
权限，或预先安装 `deployment/elasticsearch/index-template.json`。
