# Langfuse 20 题对照评测：单/多手册分组

日期：2026-11-30  
状态：分组、schema 1.3 适配层、runner 与离线校验已完成；真实评测待服务启动。  
源文件：`/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml`  
源文件 SHA-256：`7ef64922985d726748d02434ebb92183a72798ddf79c8ca814c43601dd24896a`

## 0. 结论

- 20 题按**手册份数**分组：**3 道单手册 + 17 道多手册**。
- 源文件没有 `srm_list`、`expected_evidence`、`expected_answer`、`judge_criteria` 字段；本目录不臆造这些字段，只做原字段保留、分组和到 schema 1.3 的等价映射。
- 单手册：`q006`、`q007`、`q012`；其余 17 题全部为多手册（2–7 份）。
- 评测模型对齐 2026-11-30 更新后的默认值：agent=`RCH_SYS_YJQ_GLM_5_3`，judge=`RCH_SYS_YJQ_GLM_5`。

## 1. 源数据核验

| 项目 | 事实 |
|---|---|
| 记录数 | 20（`question_id` 唯一） |
| 唯一物料代码 | 18 个（`006030100133`、`009050100047` 各出现 2 次） |
| 唯一手册 PDF | 61 份（按 `document_answers[].attachment_path` 去重） |
| 每题物料代码数 | 恒为 1（149 条原始导出 `material_codes` 也全部长度为 1） |
| 数据质量 | `q009` 的 `status=partial`；`q002` 的 `review_status=已确认x`（疑似笔误，未改） |
| 源字段 | `question_id`、`source_index`、`question`、`material_code`、`answer`、`status`、`issues`、`review_status`、`document_answers[]` |

`document_answers[]` 内含 `attachment_path`、`sources[]`（`item_no`、`brand_style`、供应商、`file_url` 等）、`answer`、`原文引用[]`。**手册份数来自 `attachment_path`，不是 `sources` 条数**：`q012` 只有 1 份手册，但有 2 条 SRM 来源。

## 2. 分组统计

规则：`document_answers` 中去重 `attachment_path` 数 `== 1` → 单手册；`>= 2` → 多手册。

| 手册数 | 题数 | 题号 |
|---:|---:|---|
| 1 | 3 | q006、q007、q012 |
| 2 | 5 | q005、q008、q013、q015、q018 |
| 3 | 2 | q016、q019 |
| 4 | 3 | q002、q003、q009 |
| 5 | 2 | q001、q014 |
| 6 | 1 | q020 |
| 7 | 4 | q004、q010、q011、q017 |

| 题号 | 物料代码 | 手册数 | SRM 来源数 | 分组 |
|---|---|---:|---:|---|
| q001 | 003010200242 | 5 | 5 | 多 |
| q002 | 014030300030 | 4 | 4 | 多 |
| q003 | 005100100002 | 4 | 5 | 多 |
| q004 | 006030100133 | 7 | 8 | 多 |
| q005 | 044050200016 | 2 | 2 | 多 |
| q006 | 003030200180 | 1 | 1 | **单** |
| q007 | 012100300046 | 1 | 1 | **单** |
| q008 | 030012000084 | 2 | 2 | 多 |
| q009 | 042111900205 | 4 | 4 | 多 |
| q010 | 006030100133 | 7 | 8 | 多 |
| q011 | 009050100047 | 7 | 11 | 多 |
| q012 | 007010100129 | 1 | 2 | **单** |
| q013 | 005010100038 | 2 | 2 | 多 |
| q014 | 002060100055 | 5 | 7 | 多 |
| q015 | 002030200003 | 2 | 3 | 多 |
| q016 | 006021300092 | 3 | 8 | 多 |
| q017 | 009050100047 | 7 | 11 | 多 |
| q018 | 005090100012 | 2 | 2 | 多 |
| q019 | 014030200032 | 3 | 3 | 多 |
| q020 | 009080100029 | 6 | 7 | 多 |

## 3. 产物

| 文件 | 内容 |
|---|---|
| `single_manual_3.yaml` | 3 题原始记录，按源文本块逐字节拼接，未改任何字段 |
| `multi_manual_17.yaml` | 17 题原始记录，同上 |
| `single_manual_3.eval_golden.yaml` | schema 1.3 适配层，可被 `load_golden_dataset` 校验；单手册可直接走桥接 runner |
| `multi_manual_17.eval_golden.yaml` | schema 1.3 适配层；多手册走 review runner |
| `build_eval20.py` | 可复现生成脚本（分组 + 适配层） |
| `validate_eval20.py` | 离线校验（字段保留、schema 不变量、证据来源） |
| `run_single_manual_eval.py` | 单手册评测：生产 chat graph + 真实 `doc-<sha[:32]>` id |
| `run_multi_manual_eval.py` | 多手册评测：review 接口 + 同一 LLM Judge |
| `run_eval.sh` | 一键：校验 → 单手册 → 多手册（要求 8001 已启动） |
| `run_eval_with_app.sh` | 端到端一键：端口检查 → ES 连通性 → 启动 8001 → 等 `/health/ready` → 校验模型 →（可选）上传本地 PDF → `run_eval.sh` |
| `ingest_local_pdfs.py` | 把本地 `answer_artifacts/documents/<sha>/` 下的 PDF/DOCX 上传入库；自动解密加密 PDF、替换 DOCX 中的 EMF 图片 |

## 4. 字段映射

| 源字段 | 适配层字段 | 说明 |
|---|---|---|
| `question` | `question` | 原样，不做任何改写 |
| `answer` | `gold_answer` | 原样 |
| `material_code` | `material_code` | 原样 |
| `document_answers[].原文引用[]` | `evidence[].quote` | 原样；`type` 按是否表格推断，`section` 取引用内标题，缺失时写“手册原文” |
| `document_answers[].attachment_path` | `metadata.cases[].manuals` + `document_ids` | 保留文件、SHA-256、`doc-<sha[:32]>` |
| `document_answers[].sources[]` | `metadata.cases[].srm_list` | 展平保留，**不**写进 case，避免伪造 schema 字段 |
| `status` / `review_status` | `metadata.cases[]` | 原样保留，便于追溯 `q009` partial 与 `q002` 笔误 |
| — | `difficulty` / `category` | 由问题文本启发式生成，仅为评测元数据，不是源字段 |
| — | `document_id` | 为通过 schema 1.3 写成 `legacy:<datasheet_name>`；真实 id 在 `metadata.document_ids` |

`datasheet_name` 取首份手册文件名去扩展名；`document_id` 因此是 legacy 形式。真实知识库 id 按入库规则 `doc-<sha256[:32]>` 推导：

| 题号 | 手册文件 | 推导 document_id |
|---|---|---|
| q006 | `NewItemSSCM202112022961782.pdf` | `doc-264144be672025deddd3f4ca0c408e1c` |
| q007 | `Spec2023082500114.pdf` | `doc-7dd6022f36d6235fb8d237aecb02521a` |
| q012 | `SPEC2022060900080.pdf` | `doc-fa825eb8dfdfab6efa94865442b994fe` |

多手册题的真实 id 全部保存在各自 `metadata.cases[].document_ids`。

## 5. 与 `datasheet-agent-evaluate-chat` 的兼容性

适配层能通过 `load_golden_dataset` 的 schema 1.3 校验（`schema_version`、`cases`、必填字段、`runnable` 需有 evidence、`document_id == legacy:<datasheet_name>` 等）。但有两个结构性限制：

1. **document_id 被硬编码为 legacy 形式**（`evaluation/models.py:145`），真实 KB id 是 `doc-<hash>`。因此单手册 3 题用 `run_single_manual_eval.py` 桥接：先正常加载 schema 1.3，再把 `case.document_id` 替换为 `metadata.document_ids` 中的真实 id，之后复用同一套 `evaluate_case` 与 `write_report`。
2. **一个 case 只能有一个 `document_id`**（`evaluation/agent.py:91` 拼 prompt、`:48` 过滤证据），多手册 2–7 份无法表达。多手册 17 题因此走 `POST /v1/datasheet-agent/ask`（review agent 按器件代码解析全部候选手册），再用同一个 `OpenAICompatibleJudge` 评分。

直接运行 `datasheet-agent-evaluate-chat --golden single_manual_3.eval_golden.yaml` 会通过校验，但会拿 `legacy:` id 去查库；除非知识库确实按 legacy 名称入库，否则会查不到。**推荐用本目录 runner，不要直接用该命令跑真实数据。**

## 6. 运行

前置：`.env` 已配置 `DATASHEET_DATABASE_URL`、ES、embedding、rerank、LLM、MinerU；PostgreSQL/ES 已启动；8001 服务已就绪。

```bash
# 端到端一键（推荐）：端口 → ES → 启动 8001 → 等就绪 → 单手册 → 多手册
bash dataset/eval_20/run_eval_with_app.sh

# 若 8001 已手动启动，只跑评测
bash dataset/eval_20/run_eval.sh

# 离线校验（不需要服务）
python3 dataset/eval_20/validate_eval20.py
```

`run_eval_with_app.sh` 的行为：

1. 端口被健康且 `application=datasheet-agent` 的实例占用时复用；否则端口被其他进程占用直接失败。
2. 用项目 `Settings` 读取 `.env` 的 ES URL/账号，请求 `/_cluster/health`；不可达或 `status=red` 直接失败。
3. 端口空闲时用 `uv run --frozen uvicorn datasheet_agent.main:app` 启动，日志写 `reports/eval20/app.log`。
4. 轮询 `/health/ready`（默认 300s），再读 `/health` 校验 `services.llm.capabilities.model == RCH_SYS_YJQ_GLM_5_3`。
5. 可选：`INGEST=1` 时先调用 `ingest_local_pdfs.py` 上传本地 PDF（默认 `INGEST_GROUP=single`，即 3 份单手册 PDF）。
6. 调用 `run_eval.sh`；默认退出时停止它启动的进程，`KEEP_APP=1` 可保留。

可调环境变量：`PORT`、`START_TIMEOUT`、`CONCURRENCY`、`REPORT_DIR`、`AGENT_MODEL`、`JUDGE_MODEL`、`ALLOW_MODEL_MISMATCH`、`KEEP_APP`、`ES_INSECURE`、`INGEST`、`INGEST_GROUP`。

本地手册位置与可用性（2026-11-30 核对）：

- 根目录：`/home/10362846/下载/dataset1/sche_review_traj/answer_artifacts/documents/<sha256>/`
- 20 题引用的 61 份唯一附件全部存在，且 61 份 PDF 的目录名与文件 SHA-256 **逐一相等**；因此 `doc-<sha[:32]>` 映射成立。
- 单手册 3 题对应的 3 份 PDF 可直接入库。
- 多手册的 54 份唯一 PDF 可入库；`q009` 的 4 份附件均为 DOCX。DOCX 入库支持已在 `f8129a5` 合入；q009 的 EMF 图片由评测脚本替换为占位 PNG 后解析，q009 已跑通并 pass。

模型对齐方式：

- **单手册**：`run_single_manual_eval.py` 在本进程构建 chat graph，默认把 `DATASHEET_LLM_MODEL` 设为 `RCH_SYS_YJQ_GLM_5_3`；judge 设为 `RCH_SYS_YJQ_GLM_5`。
- **多手册**：agent 运行在已启动的 8001 服务里，runner 不能改服务端模型。runner 会读取 `GET /health` 的 `services.llm.capabilities.model`，与期望的 `RCH_SYS_YJQ_GLM_5_3` 比对，不一致直接失败；确认偏差后可加 `--allow-model-mismatch` 记录。
- 两者都设置 judge `max_tokens=16384`、`max_retries=4`，与上游 `dataset/external/datasheet-rag/run_eval.sh` 对齐。可用 `--agent-model` / `--judge-model` 覆盖。

运行前建议先确认推导的 document_id 存在：

```bash
curl -s http://127.0.0.1:8001/v1/documents/doc-264144be672025deddd3f4ca0c408e1c
```

若返回 404，说明该 PDF 不是以该内容哈希入库，需要把 `metadata.document_ids` 替换为知识库实际 id（可按 `attachment_path`/文件名查询数据库）。

## 7. 离线校验结果

`python3 dataset/eval_20/validate_eval20.py`：

```text
single_manual_3.eval_golden.yaml: cases=3 evidence=9 bytes=15352
multi_manual_17.eval_golden.yaml: cases=17 evidence=409 bytes=474441
source: 20 questions, single=3, multi=17
single ids: q006, q007, q012
multi ids: q001, q002, q003, q004, q005, q008, q009, q010, q011, q013, q014, q015, q016, q017, q018, q019, q020
evidence total: 418
ALL CHECKS PASSED
```

校验覆盖：20 题恰好覆盖一次；原始分组字段逐项与源文件相等；适配层 question/gold_answer/material_code 未变；`document_id == legacy:<datasheet_name>`；runnable 有 evidence；每条 evidence quote 都能在源文件对应题目的“原文引用”中找到；`doc-<sha[:32]>` 格式正确；id 唯一且为 1..N；全部 split=test。

## 8. 已知限制

- **document_id 是推导值**：来自 `answer_artifacts/documents/<64-hex>/` 目录名，未在真实 KB 校验；404 时需替换。
- **多手册 runner 的报告工具次数为 0**：review 接口只返回最终 items/evidence，不暴露完整工具轨迹；裁判仍使用答案引用的 evidence。
- **多手册的 agent 模型由 8001 服务决定**：runner 只能通过 `/health` 校验，不能替服务设置模型；服务需用 `DATASHEET_LLM_MODEL=RCH_SYS_YJQ_GLM_5_3` 启动。
- **category/difficulty 是启发式**：只影响裁判上下文与报告分组，不影响题目字段。
- **3 道单手册样本很小**：单/多对比只能看方向，不能做统计显著性结论。
- **同模型裁判**：judge 与 agent 不同（GLM_5 vs GLM_5_3），但仍是模型裁判，黄金答案未经工程师 PDF 终审。
- **源数据未清洗**：`q009` 为 partial；`q002` 的 `review_status` 有笔误；`q012` 答案包含过程性描述。按要求一律未改。
- 本目录属于评测数据/脚本，按 AGENTS.md 的非主线数据处理约定**不提交**。
