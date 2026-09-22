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

## 从器件代码获取手册

SRM 接入优先沿用调用方身份：请求头传入 `coclaw-empno`、`coclaw-token`，可选传入
`coclaw-appcode`。服务不会保存凭证。先查询候选文档：

```bash
curl -H 'coclaw-empno: <employee-number>' \
  -H 'coclaw-token: <token>' \
  http://127.0.0.1:8001/v1/components/002010300023/documents
```

选定 PDF 后下载并进入现有入库状态机；有多个 PDF 时必须指定 `file_name`：

```bash
curl -X POST \
  -H 'Content-Type: application/json' \
  -H 'coclaw-empno: <employee-number>' \
  -H 'coclaw-token: <token>' \
  -d '{"component_code":"002010300023","file_name":"manual.pdf"}' \
  http://127.0.0.1:8001/v1/srm/documents:ingest
```

SRM 地址、签名地址、租户和超时可分别通过 `DATASHEET_SRM_MATERIAL_SPLIT_URL`、
`DATASHEET_SRM_SIGNATURE_URL`、`DATASHEET_SRM_TENANT_ID` 和
`DATASHEET_SRM_REQUEST_TIMEOUT_SECONDS` 覆盖。当前入库解析链仅支持 PDF；DOC/DOCX 会在
候选列表中展示为不可入库。

本地调试且 `DATASHEET_ENVIRONMENT=development` 时，如果请求没有携带认证头，服务会先
读取 `coclaw_empno`、`coclaw_token`、`coclaw_appcode` 环境变量；前两个仍缺失时，再访问
本机 UDS `https://127.0.0.1:19996/requestToken?appId=1000000000` 获取认证。UDS 地址和超时
可通过 `DATASHEET_LOCAL_SSO_URL`、`DATASHEET_LOCAL_SSO_TIMEOUT_SECONDS` 覆盖。该回退在
`test` 和 `production` 环境禁用。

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

融合排序为可选开关，默认关闭：`DATASHEET_RERANK_RAW_RANK_WEIGHT`（范围 `[0,1]`，默认
`0`）设为 `0` 时完全保持 reranker 返回顺序与 score；设为 `>0` 时仅对 reranker 实际
返回的候选按 reciprocal-rank 融合 raw/rerank 顺序（`fusion = weight/raw_rank +
(1-weight)/rerank_rank`），metadata 中的 `rerank_score` 始终保留真实值。

## RRF 通道权重与权重消融

Hybrid 检索的 BM25/向量通道权重由 `DATASHEET_RETRIEVAL_BM25_RRF_WEIGHT` 和
`DATASHEET_RETRIEVAL_VECTOR_RRF_WEIGHT` 控制（默认各 `1.0`，必须为正有限数）。原始
权重先归一化到总和 2，再按 `w_bm25/(60+bm25_rank) + w_vector/(60+vector_rank)` 融合，
因此只有权重比例起作用；默认 1:1 的有效权重恰为 (1.0, 1.0)，与未加权 RRF 公式逐位
一致。权重只影响 `hybrid` 模式；`bm25`/`vector` 单通道检索保留原始通道分数，不受
权重影响，`/v1/search` 请求体不暴露权重字段。

BM25/向量权重 × Reranker 联合消融使用独立入口（每个 profile 会在专用端口起停一个
独立服务实例，不影响已有服务，也不修改 `.env`、索引或别名）：

```bash
uv run datasheet-agent-weight-sweep            # 默认端口 8011，输出 reports/atomic/weight-sweep/
uv run datasheet-agent-weight-sweep --auto-port  # 8011 被占用时自动扫描 8011..8030
```

固定运行 5 个 profile（`bm25-only`、`hybrid-50-50`、`hybrid-70-30`、`hybrid-80-20`、
`hybrid-90-10`），每个 profile 均含 raw 与 +rerank 两个阶段，冻结其余参数
（`top_k=50`、`num_candidates=300`、RRF `window=60`、`rank_constant=60`、
`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`）。每个 profile 启动前会用相同环境
变量的子进程读回 `Settings` 实际解析值并与计划比对，报告中的权重等实验配置来自该
读回值而非标签。sweep 只运行 `tuning` split（无 `--split` 参数，结构上不可能运行
test），也不调用 `/v1/ask`；sweep 会在启动每个临时服务前、以及该服务退出后再各做
一次只读 `GET /_alias/<alias>` 验证 alias 已唯一指向目标索引，任何需要切换 alias 的配置
都会被拒绝；汇总报告给出 raw/rerank 两个 leaderboard（相对
`hybrid-50-50` 基线执行失败数、隔离、EH@10/RS@10 不降与无新增 requirement failure 的
资格守卫）、同权重 rerank 前后变化，以及每个 profile 相对基线的逐题增减。单次
`--experiment-config` 也可将实验配置快照写入普通 atomic 在线报告。sweep 结论属于
tuning 上的实验记录，不构成 production 冻结配置。

2026-09-21 权重消融结果（tuning 28 requirements，索引 `datasheet-agent-chunks-v2`，
全 profile 隔离 100%、零失败，完整数据见 `reports/atomic/weight-sweep/summary.md`）：
raw leaderboard（`## Leaderboards` → raw）第一名为 `hybrid-90-10`，但 rerank
leaderboard（`## Leaderboards` → rerank）中所有偏离 1:1 的 profile 均被资格守卫淘汰
（EH@10/RS@10 低于 `hybrid-50-50` 基线 0.964，且各引入 1～3 个新增 requirement
failure），leader 仍为 `hybrid-50-50`（EH@10=RS@10=0.964）。据此确认当前选定检索配置
保持 **Hybrid 5:5（requested 1:1，即两个 RRF 权重维持默认 `1.0`，不改代码默认值）+
Reranker，`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`**。这是当前选定的检索
配置记录，不意味着独立 test 质量门槛已通过（2026-09-20 冻结配置在 19 条 test 上
Evidence hit@10=81.1%，仍低于 90% 目标）；复现命令即上文 `datasheet-agent-weight-sweep`。

2026-09-10 首版基线使用 25 份手册、7,915 个 Chunk、50 条 evidence（映射到 83 个
Chunk）。当前冻结检索配置为 `hybrid + bge-reranker-v2-m3`、`RERANK_TOP_N=50`、
`DATASHEET_RERANK_RAW_RANK_WEIGHT=0.40`（raw/rerank 融合），BM25/向量
`top_k=50`、`num_candidates=300`、RRF `window=60`、`rank_constant=60`，评测
`candidate_limit=50`。tuning 集（28 条）Exp C 阶段 hybrid+rerank 的 Evidence
hit@10 与 Requirement success@10 均为 0.9643，报告见
`reports/atomic/tuning-exp-c-normalization.*`。

冻结配置在黄金集人工修正后的 19 条 test 上的唯一一次正式运行（2026-09-20，
`v2/frozen-exp-c-corrected-benchmark`，报告见
`reports/atomic/test-corrected-frozen-exp-c.*`，分析见同名 `-analysis.md`）：
19 requirements、retrieval failures=0、document isolation=100%；hybrid+rerank
Evidence hit@5/10/20=0.668/0.811/0.837，Requirement success@5/10/20=0.474/0.737/0.737，
Chunk recall@10=0.634，MRR=0.699，nDCG@10=0.578。**test 集 Evidence hit@10=81.1%，
未达 90% 门槛；success@10=73.7%，未达 85% 目标**，与 tuning 0.9643 的差距主要来自穷举类（scope:exhaustive）与表格正文
混合类问题；5 条未满足 requirement 的 case 为 `9:i2c_pin_electrical_type`、
`45:adc_conversion_times`、`50:pin_mapping`、`54:bus_interface_pins`、
`87:device_type`。该结果为一次性冻结运行的事实记录，未据此调参或复跑。
`reports/atomic/test-frozen-exp-c.*`（15 条 test）因黄金集人工修正后 test 扩充为
19 条而作废，仅作历史记录。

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
