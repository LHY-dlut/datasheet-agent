# 20 题评测全过程说明

> 面向刚接手项目的同学：从“数据是什么”到“分数怎么来的”，按实际执行顺序说明。
> 本文对应 2026-12-01 的最终结果；代码提交：`f8129a5 功能：支持DOCX手册入库与MinerU解析`。

## 0. 一句话概括

把 Langfuse 的 20 道题按“单手册 / 多手册”分成两组；把题目引用的 PDF/DOCX 手册解析、切块、索引进知识库；单手册题让 chat Agent 拿着一个 `document_id` 回答，多手册题让 review Agent 逐份手册查证后汇总；最后用独立 LLM Judge 对照 `gold_answer` 和证据打分，生成 JSON/Markdown 报告。

## 1. 数据从哪来

源文件：

```text
/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml
```

20 条记录的字段：

| 字段 | 作用 |
|---|---|
| `question_id` | q001–q020 |
| `question` | 题目原文 |
| `material_code` | 12 位器件代码 |
| `answer` | 参考标准答案（gold） |
| `document_answers[]` | 该题依赖的手册 |
| `document_answers[].attachment_path` | 手册路径 |
| `document_answers[].sources[]` | SRM 来源（型号、供应商、文件 URL 等） |
| `document_answers[].原文引用[]` | 从手册中摘出的证据文本 |

### 分组规则

按 `document_answers` 去重后的 `attachment_path` 数量：

- `== 1`：单手册，3 题（q006、q007、q012）
- `>= 2`：多手册，17 题

对应产物：

| 文件 | 说明 |
|---|---|
| [single_manual_3.yaml](single_manual_3.yaml) | 3 题原始记录，逐字节保留 |
| [multi_manual_17.yaml](multi_manual_17.yaml) | 17 题原始记录，逐字节保留 |
| [single_manual_3.eval_golden.yaml](single_manual_3.eval_golden.yaml) | schema 1.3 适配层 |
| [multi_manual_17.eval_golden.yaml](multi_manual_17.eval_golden.yaml) | schema 1.3 适配层 |

### 61 份附件

`answer_artifacts/documents/<64位sha256>/` 下：

- 57 份 PDF
- 4 份 DOCX（q009）

目录名等于源文件 SHA-256，因此知识库 id 可直接推导为：

```text
document_id = doc-<sha256 前 32 位>
```

这 61 份在 2026-11-30 已逐一校验目录名与文件哈希一致。

## 2. 文档怎么进知识库

```text
POST /v1/documents
  -> IngestionService.ingest_document
     -> DocumentStorage.stage_document     # 校验 PDF/DOCX、算 SHA-256
     -> SHA-256 去重
     -> DocumentStorage.commit_source      # source.pdf / source.docx
     -> MinerUClient.submit                # 上传 + 创建 parse job
     -> 轮询 job，下载 ZIP
     -> DocumentStorage.materialize_result # markdown/middle_json/structured_content/images
     -> DocumentPipeline.process
        -> DatasheetNormalizer             # 结构化切块、表格/脚注/页码
        -> XinferenceClient Embedding
        -> ElasticsearchChunkStore         # datasheet-agent-chunks-v2
        -> status = ready
```

关键代码：

- 入库状态机：[service.py](src/datasheet_agent/ingestion/service.py)
- 文件校验/落盘：[storage.py](src/datasheet_agent/ingestion/storage.py)
- MinerU 协议：[mineru.py](src/datasheet_agent/adapters/mineru.py)
- 切块：[normalization/service.py](src/datasheet_agent/normalization/service.py)
- 索引：[indexing/service.py](src/datasheet_agent/indexing/service.py)

### PDF 与 DOCX 的差异（本次新增）

- PDF：`page_range="all"`，MIME `application/pdf`。
- DOCX：MIME 使用 Word 的 MIME，**不能传 `page_range`**；MinerU 会按整篇解析。
- DOCX 的 ZIP 产物与 PDF 一样，包含 `markdown.md`、`middle_json.json`、`structured_content.json`、`images/`。
- DOCX 不再做“页数必须覆盖全文”的 PDF 专用校验。
- q009 的 3 份 DOCX 含 EMF 图片，MinerU 4.0.2 会报 `Unsupported image MIME subtype: x-emf`；评测脚本把 EMF 替换成 1×1 PNG 占位后再上传，文本/表格不受影响。

对应脚本：[ingest_local_pdfs.py](ingest_local_pdfs.py)。它支持：

- `--group single|multi|all`
- 自动解密空密码加密 PDF
- 自动替换 DOCX 中的 EMF
- `--dry-run`

## 3. 两条评测链路

### 3.1 单手册：chat Agent + 单 document_id

脚本：[run_single_manual_eval.py](run_single_manual_eval.py)

流程：

1. 加载 schema 1.3 适配层，拿到 `case.document_id`（适配层中是 `legacy:<name>`）。
2. 从 `metadata.document_ids` 换成真实 `doc-<hash>`，因为 schema 1.3 强制 legacy 形式。
3. `chat.create_graph()` 构建生产 chat Agent，工具来自 MCP。
4. 每题调用 `evaluate_case`：
   - prompt：`请使用已入库手册 document_id=... 回答：...`
   - 收集 Agent 的全部 `AIMessage.tool_calls`；
   - 从 MCP 工具返回中收集该文档的 evidence；
   - 取最终答案，过滤 `<think>`；
   - 把「答案 + 答案实际引用的证据」交给 Judge。
5. `write_report` 写 JSON/Markdown。

单手册是**一题一个文档**，Agent 只在这个文档内检索/阅读。

### 3.2 多手册：review Agent + 多文档

脚本：[run_multi_manual_local.py](run_multi_manual_local.py)

生产路径本应是 `POST /v1/datasheet-agent/ask`，其 review 图：

```text
prepare_documents -> investigate_documents -> aggregate -> finalize
```

- `prepare_documents`：正常走 SRM `resolve_datasheet` + `ingest_datasheet`。
- `investigate_documents`：对每份手册独立查证，产出 items + evidence。
- `aggregate`：把多手册结论合并。
- `finalize`：校验引用，产出 `ReviewResponse`。

**本次为什么不用生产路径**：当前没有 `coclaw` 凭证/本地 SSO，SRM 返回鉴权失败，`prepare_documents` 直接失败。所有手册已经用 SHA-256 入库，因此本地 runner 用子类覆盖 `prepare`，直接把 4–7 个 `document_id` 注入 review 图；`investigate/aggregate/finalize` 原样复用。

多手册每题可能有 2–7 份手册，review 会逐份查证后汇总；Judge 看汇总答案和它引用的 evidence。

### 3.3 工具次数为什么多手册是 0

报告里的“工具次数”取 `len(row["tool_calls"])`。

- 单手册 `evaluate_case` 会从 `AIMessage.tool_calls` 收集，所以 13/15/12 是准确的。
- 多手册本地 runner 用 `graph.ainvoke` 只拿最终 `ReviewResponse`，没有把内部工具调用写回 `row`，所以恒为 0。

实际调用是发生的：应用日志有 2000+ 次 `/mcp` 请求，q001 有 5 个 items / 23 条 evidence，q003 有 24 个 items / 43 条 evidence。要准确统计需要加 LangChain callback，已有报告要重跑才有数字。

## 4. 分数怎么来的

Judge 实现：[judge.py](src/datasheet_agent/evaluation/judge.py)

评分维度（0–4）：

- `response_correct`
- `semantic_correctness`
- `numeric_correctness`
- `unit_correctness`
- `qualifier_correctness`（min/typ/max）
- `condition_completeness`（测试条件、型号分支）
- `citation_groundedness`（答案引用的证据是否支持结论）

判定：

- **pass**：response_correct 且所有关键维度 ≥ 3，无改变答案的事实错误
- **partial**：部分正确，但有实质遗漏或局部错误
- **fail**：核心结论/数值错误、拒答行为错误或证据编造

报告字段：

- `cases[]`：逐题答案、工具轨迹（单手册）、实际证据、Judge 结果、耗时
- `metrics`：各维度均分、pass/partial/fail 数
- `pass_rate_all_attempted`：pass 数 / 全部作答数（跳过不计入）

## 5. 完整执行命令

```bash
# 0) 分组与 schema 校验（离线）
python3 dataset/eval_20/validate_eval20.py

# 1) 入库单手册 3 份 PDF
uv run --frozen python dataset/eval_20/ingest_local_pdfs.py --group single

# 2) 跑单手册
uv run --frozen python dataset/eval_20/run_single_manual_eval.py \
  --report reports/eval20/single_manual.json

# 3) 入库多手册 PDF（54 份，自动解密空密码 PDF）
uv run --frozen python dataset/eval_20/ingest_local_pdfs.py --group multi

# 4) 跑多手册
uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
  --report reports/eval20/multi_manual.json --concurrency 2 --review-timeout 900

# 5) 单独跑 q009 DOCX
uv run --frozen python dataset/eval_20/ingest_local_pdfs.py \
  --group multi --question-ids q009 --mapping-out dataset/eval_20/q009_docx_ids.json
uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
  --case-ids 7 --document-map dataset/eval_20/q009_docx_ids.json \
  --report reports/eval20/q009.json
```

运行前必须保证：PostgreSQL、Elasticsearch、8001 服务、MinerU、Embedding、Rerank、LLM 可用；`.env` 已配置。

## 6. 本次结果

| 组别 | 题数 | pass | partial | fail | 通过率 |
|---|---:|---:|---:|---:|---:|
| 单手册 | 3 | 3 | 0 | 0 | 100% |
| 多手册 | 17 | 10 | 5 | 2 | 58.8% |
| 合计 | 20 | 13 | 5 | 2 | 65.0% |

多手册明细：

- pass：q001、q002、q003、q004、q005、q008、q009、q011、q018、q020
- partial：q010、q013、q017、q019、q016
- fail：q014、q015

q009 补 DOCX 后为 **pass**（224s），说明“连接器类型、无 VOH、逐型号说明”结论正确。

## 7. 时间花在哪

- 单手册：平均约 110s/题。
- 多手册：平均约 450s/题，最慢 q010/q017 约 895s（接近 900s 预算）。
- 7 手册、1000+ chunks 的题最容易触发：
  - 单手册查证超时
  - 答案合成预算耗尽
  - `DocumentAssessment` 结构化结果校验失败

## 8. 已知坑

1. **SRM 鉴权**：多手册生产路径需要 `coclaw` 凭证；当前用本地 review 绕过。
2. **q016 已重跑但仍 partial**：`doc-60b1e47f...` 先因 embedding 500 失败，降低输入上限并改为 ES 分批 bulk 后 reindex 到 ready；重跑后 3 份手册可用，但 2 份 review 查证失败，最终 partial。
3. **加密 PDF**：7 份 PDF 有加密标记，但空密码可解密，脚本自动解密后入库。
4. **DOCX EMF**：q009 的 EMF 图片 MinerU 不支持，评测脚本替换为占位 PNG；文本/表格保留。
5. **代理**：`.env` 所在 shell 的 `all_proxy=socks://` 会让 httpx 报错；应用/评测要 `unset all_proxy ALL_PROXY` 并设置不包含 `::1` 的 `no_proxy`。
6. **Docker**：旧版 Docker 的 seccomp 会阻止 PostgreSQL initdb 的 `popen`；容器需 `--security-opt seccomp=unconfined`。
7. **Judge 同模型偏差**：agent 与 judge 都是 GLM 系列，黄金答案未经工程师 PDF 终审，结论只能作为方向性参考。

## 9. 新人阅读顺序

1. 本文
2. [GROUPING.md](GROUPING.md)：数据分组、字段映射、适配层
3. [run_single_manual_eval.py](run_single_manual_eval.py) / [run_multi_manual_local.py](run_multi_manual_local.py)：两条评测链路
4. [evaluation/agent.py](src/datasheet_agent/evaluation/agent.py)：单手册 `evaluate_case`
5. [evaluation/judge.py](src/datasheet_agent/evaluation/judge.py)：评分口径
6. [ingestion/service.py](src/datasheet_agent/ingestion/service.py) + [adapters/mineru.py](src/datasheet_agent/adapters/mineru.py)：入库与解析
7. 报告：[single_manual.md](../../reports/eval20/single_manual.md)、[multi_manual.md](../../reports/eval20/multi_manual.md)
