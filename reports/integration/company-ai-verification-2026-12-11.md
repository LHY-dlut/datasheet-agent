# 合并验收报告：codex/parallel-evidence-workflows → 公司 develop

日期：2026-12-11
执行：本地 Claude Code（DeepSeek Harness 不可用期间代为执行提示词 T1~T4）
范围：合并收尾、全链路测试、排查清单。**未 push origin，未动生产索引/数据卷/共享 MinerU**。

## 0. 结论摘要

| 项 | 结果 |
|---|---|
| 合并 | ✅ develop 已快进 `43761cb → ca3b413`（40 提交），另加 2 条收尾提交 |
| 单元/集成测试 | ✅ 654 通过 / 0 失败 / 0 错误（注入测试库后） |
| 依赖健康 | ✅ MinerU 4.0.2 / ES 8.19.22 / bge-m3 / reranker / LLM 网关 / PG 全 healthy |
| REST 端点 | ✅ 8/8 验证通过（含 `/v1/parameters:compare`，792.8s） |
| MCP 契约 | ✅ 9 工具，与 `doc/mcp-tools.yaml` 一致，无 filters/cursor 残留声明 |
| Skill | ✅ 打包 8 文件；客户端三场景通过 |
| 阻塞项 | ⚠️ P0 一项：LLM 网关间歇 402 余额不足导致抽取批次失败 |

## 1. T1 收尾合并（已完成）

1. `git checkout develop && git merge --ff-only codex/company-integrate-20261210` → `ca3b413`
2. 提交 `f398242`：登记 （过程材料已归档）、
   （过程材料已归档）、（过程材料已归档）；
   （过程材料已归档） 的悬空引用改为「本地留存 + tag 标注」
3. 提交 `cc1f18e`：`.gitignore` 增加 `reports/agent/runs.jsonl`、`reports/github-review/`、
   `uvicorn_8001.log`、`reports/agent/table-column-audit-poc.jsonl`
4. 基线 tag `baseline-single-90-2026-12-04` 已存在且指向 `9615505`，无需补打
5. 保留未动：`evaluation/models.py` 本地改动、`.env.example` stash、`.env`

## 2. T2 全链路测试

### 2.1 单元/集成（注入测试库）
```
PW=$(grep '^POSTGRES_PASSWORD=' .env | cut -d= -f2- | tr -d '"')
ENC=$(python3 -c "import urllib.parse,sys;print(urllib.parse.quote(sys.argv[1],safe=''))" "$PW")
DATASHEET_TEST_DATABASE_URL="postgresql://datasheet:${ENC}@127.0.0.1:5432/datasheet_test" uv run pytest -q
```
结果：**654 passed, 0 failed, 0 error**。测试库为本机 docker PG 的 `datasheet_test` 空库
（每例自动建/删一次性 schema）。未注入时 109 个 ERROR 全部为缺测试库，注入后清零。

### 2.2 依赖健康（`GET /health`）
MinerU 4.0.2（支持 structured_content/middle_json/zip）、ES 8.19.22（basic，rrf_supported=false）、
embedding bge-m3/1024 维/8192 tokens、rerank bge-reranker-v2-m3、LLM 网关、PG —— 全部 healthy。
服务已重启为合并后代码（旧进程为合并前版本）。

### 2.3 REST 冒烟（真实服务 + 真实文档 `legacy:OPA188`）

| 端点 | 结果 |
|---|---|
| `POST /v1/search`（hybrid+rerank） | ✅ 3 命中 / 3.1s；返回 chunk_id、page、bbox、四路排名 |
| `GET /v1/evidence/{chunk_id}` | ✅ 真实原文 + heading_path/page/bbox |
| `GET /v1/documents/{id}/outline` | ✅ 76 章节（section_id/level/page_from/chunk_count/element_counts） |
| `POST /v1/documents/{id}/sections:read` | ✅ 2 块 / truncated / next_cursor；块含 content、column_headers、footnotes |
| `POST /v1/ask` | ✅ 26.2s；答案带表号/页码/chunk_id 引用（严格回答风格） |
| `GET /v1/parameter-profiles` | ✅ 6 套模板（ldo/mosfet/logic_interface/crystal/fuse/generic_ic） |
| `POST /v1/parameter-extractions` | ✅ 17 facts（13 found / 4 not_applicable）；首次约 10 分钟；同指纹二次请求 `cached: true` 秒级返回 |
| `POST /v1/parameters:compare` | ✅ HTTP 200 / 792.8s（13.2 分钟，含 OPA211 全新抽取）；mode=`same_component_verify`，8 参数行 × 2 文档，检出 2 处冲突（supply_voltage_operating、quiescent_current）并给出各册数值与条件描述 |

抽取样例（真实数据）：`supply_voltage_operating` → raw_values min ±2 / max ±18 V，
conditions 含 `TA: over operating free-air temperature range`、`supply_configuration: Split supply`。

### 2.4 MCP 契约
`doc/mcp-tools.yaml` 实际 9 工具：resolve_datasheet、ingest_datasheet、get_ingestion_status、
search_evidence、get_evidence、get_document_outline、read_document_sections、
get_document_artifact、**extract_datasheet_parameters**（新增）。无 filters/cursor 参数声明
（yaml 中唯一 `filters` 出现为描述文字）。本会话 MCP 客户端亦已看到第 9 工具上线。

### 2.5 Skill
- 打包：`uv run python deployment/package_datasheet_skill.py <out.zip>` → 8 文件
  （SKILL.md、agents/openai.yaml、scripts/datasheet_client.py、references/{api,install,parameters,workflows}.md、openapi.json），
  无多余嵌套目录，输出 sha256
- 客户端三场景：局部问答（search→evidence）、章节读取（outline→sections:read）、
  参数抽取（提交→缓存命中）全部通过
- 客户端需 `DATASHEET_API_BASE_URL` 环境变量（符合「Skill 只需应用地址」设计）

## 3. T3 排查结论

| # | 排查项 | 结论 |
|---|---|---|
| 1 | 数据-代码版本错位 | ⚠️ **有风险**：102 文档中 37 个为 `legacy:` 前缀（旧管线产物）。表格 colspan/多层表头/分块逻辑已改，旧 chunks 与新代码不一致；抽取结果 artifact_version `f5524cac3baeec58` 绑定旧产物。建议：可信结构化产物重归一化 + 影子索引对比后再替换，勿直接重建生产索引 |
| 2 | MCP filters/cursor 调用方 | ✅ 无风险：业务代码与 Skill 文档无调用方传这两个参数；契约已不声明 |
| 3 | `.env` 与新 config 对照 | ✅ 13 个新增字段全部有默认值，不补可运行。但 `extraction_max_concurrency` 默认 3，指南建议首次联调设 1 |
| 4 | 公司 LLM 网关能力 | ✅ `max_tokens=8192` 探测 HTTP 200、`finish_reason=stop`（未被截断）。但抽取期间一批次 3 次重试后 HTTPStatusError（见 P0） |
| 5 | 导入健康 | ✅ `import datasheet_agent.main` / `.extraction` 无报错 |

## 4. 问题分级

**P0（阻塞，需人工处理）**
- LLM 网关间歇 402 Insufficient Balance：日志 `extraction batch failed (domain=other, blocks=36):
  parameter extraction LLM failed after 3 attempt(s): HTTPStatusError`。抽取仍完成（17 facts），
  但该域参数缺失。需确认欠费账户（公司网关 or 个人中转）并充值/更换，否则抽取会间歇性缺项。

**P1（应修）**
- 37 个 legacy 文档产物与新分块逻辑错位（见 T3.1），影响检索/抽取准确性且不报错。
- **API 形状变更**：`POST /v1/search` 现要求 body 必填 `document_id` 字段，旧调用方把
  document_id 写在 question 文本里的写法会 422。需排查公司侧旧调用方/Skill 版本。

**P2（记录）**
- 对比端点耗时 13.2 分钟（主要成本是 OPA211 全新抽取，非对比本身）；本次用 OPA188 vs OPA211 两颗不同型号做 `same_component_verify`，检出的 2 处冲突属预期差异（不同器件本就不同），验证的是冲突检测机制而非同型号一致性。
- 抽取首次单册约 10 分钟（generic_ic 8 参数），慢于指南记录的 26 秒（OPA188 特定参数）；
  可能与网关延迟/402 重试有关。对比端点 13.2 分钟同理（串行两册抽取）。
- Skill 客户端依赖 `DATASHEET_API_BASE_URL`，建议写入安装文档显著位置。
- 抽取并发默认 3，建议公司首次联调 `.env` 设 `DATASHEET_EXTRACTION_MAX_CONCURRENCY=1`。

## 5. 建议后续动作

1. 确认并解决 402 账户问题后，重跑一次 OPA188 抽取核对 `domain=other` 参数是否补齐
2. 排查公司侧是否有调用方依赖旧 `/v1/search` 文本内 document_id 写法
3. 制定 legacy 37 文档的重归一化/影子索引方案（不动生产索引）
4. 若需验证同型号一致性，用同一器件的两份手册（或不同 revision）重跑 `/v1/parameters:compare`
5. 验收满意后 `git push origin develop`（本次按红线未推送）
6. 130 服务器 Compose 部署为独立验收项（指南第 9 节），未在本次范围
