# 参数抽取实现合入说明

> **作者**：yj  
> **对应分支 / 提交**：`ghb`（代码最新提交 `7a71d48`，含评测产物提交 `f4ef424`）  
> **适用项目**：`datasheet-agent`  
> **用途**：供代码合并、服务部署验收，以及「器件手册解读」Skill 接入参数抽取 REST API 参考

---

## 1. 模块概览

在 `datasheet-agent` 既有文档入库、MinerU 解析、结构化规范化、阅读与混合检索底座之上，新增独立模块 `src/datasheet_agent/extraction/`，提供器件手册**结构化参数抽取、单位与公式归一化、证据溯源回填、PostgreSQL 版本隔离缓存**能力。

对外接口形态：
- **RESTful API**（`src/datasheet_agent/api/parameters.py`）：主供「器件手册解读」Skill（通过内置 API Reference）与外部系统调用，支持单文档与多文档批量并发抽取；
- **MCP 工具**（`src/datasheet_agent/mcp/`）：仅新增 **1 个**原子工具 `extract_datasheet_parameters`（MCP 总工具数由 8 个增至 9 个）；其余参数接口仅保留为 REST 端点，不在 MCP 暴露。

---

## 2. 代码改动清单与合并注意事项

### 2.1 新增生产文件（需完整合入）

| 路径 | 职责说明 |
|---|---|
| `src/datasheet_agent/extraction/__init__.py` | 包导出入口 |
| `src/datasheet_agent/extraction/models.py` | 领域模型与严格 Pydantic DTO（枚举、参数规格、模板、抽取事实、任务记录、对比结果） |
| `src/datasheet_agent/extraction/profiles.py` | 6 套内置器件参数模板、29 个标准参数定义，以及 `profile_id / parameter_keys / parameter_names / custom_parameters` 统一解析器 |
| `src/datasheet_agent/extraction/locator.py` | 章节与表格语义域分类、双路候选证据定位（目录/表格遍历 + ES 混合检索补盲）、分域分批与二阶段按需兜底定位 |
| `src/datasheet_agent/extraction/extractor.py` | OpenAI 兼容异步 LLM 抽取客户端、分域 Prompt 构造、并发控流与截断二分拆批 |
| `src/datasheet_agent/extraction/normalizer.py` | 语义域/符号/型号/证据/量纲校验守卫、SI 单位与相对公式归一化、主表优先去重与同条件冲突保留 |
| `src/datasheet_agent/extraction/comparator.py` | 纯确定性多手册横向对齐引擎（保留供 REST `/v1/parameters:compare` 与离线评测使用） |
| `src/datasheet_agent/extraction/repository.py` | PostgreSQL 版本化持久化（`parameter_extraction_jobs`、`extracted_parameter_facts`） |
| `src/datasheet_agent/extraction/service.py` | `ExtractionService` 统一应用编排层，供 REST 与 MCP 共用 |
| `src/datasheet_agent/api/parameters.py` | FastAPI `/v1` 参数相关路由（5 个端点） |
| `tests/extraction/test_normalizer_and_locator.py` | 抽取引擎核心逻辑单元测试 |
| `tests/extraction/test_comparator_and_api.py` | REST 端点、MCP 抽取工具及多手册对比器集成测试 |

### 2.2 修改的既有文件（合并冲突重点关注区）

| 路径 | 改动内容 |
|---|---|
| `src/datasheet_agent/main.py` | 在 `lifespan` 中初始化 `ExtractionRepository`、`OpenAICompatibleExtractionClient`（按需）与 `ExtractionService`，挂载至 `app.state.extraction_service`，注册 `parameters_router` |
| `src/datasheet_agent/config.py` | 新增 6 个可选配置项 `DATASHEET_EXTRACTION_*`（均有默认值，兼容旧 `.env`） |
| `src/datasheet_agent/ingestion/repository.py` | 新增只读方法 `list_by_component_code(component_code)`，支持按 12 位物料代码查找本地已入库手册 |
| `src/datasheet_agent/mcp/inputs.py` | 新增嵌套输入模型 `CustomParameterInput` |
| `src/datasheet_agent/mcp/models.py` | 新增 `extract_datasheet_parameters` 对应的输出 DTO |
| `src/datasheet_agent/mcp/metadata.py` | `phase1ToolCount` 从 `8` 更新为 `9`；新增 `extract_datasheet_parameters` 元数据；将其余 3 个参数接口显式记为 `excluded (rest_only)` |
| `src/datasheet_agent/mcp/server.py` | 注册 `extract_datasheet_parameters` 工具（支持提交抽取及按 `job_id` 查询任务） |
| `doc/mcp-tools.yaml` | 同步导出的 9 工具 MCP 契约快照（由 `datasheet-agent-mcp-export` 生成，请勿手工修改） |
| `src/datasheet_agent/adapters/elasticsearch.py` | 顺带修复：ES `/_bulk` 写入改为分批提交（上限 200 chunk / 4MB），修复大手册索引 413 报错（建议一并合入） |
| `src/datasheet_agent/ingestion/storage.py`<br>`src/datasheet_agent/ingestion/legacy.py` | 顺带修复：放行仅带权限密码（无打开密码）的只读 PDF，仅拦截需要密码才能打开的加密 PDF（建议一并合入） |

### 2.3 非运行依赖目录与合并避坑提醒

- **无需合入线上部署的目录**：`eval/` 目录下为离线评测黄金集、评测脚本及历次评测报告，不参与线上服务运行，合并至主干/部署分支时可按需跳过。
- **重要提醒（`.env` 备份）**：本分支历史提交包含 `744cf04 (chore: stop tracking .env)`。如果目标分支此前仍追踪 `.env`，**执行 `git merge` 前请务必先备份本地/服务器上的 `.env` 文件**，防止合并时将其从工作目录删除。

---

## 3. 部署与合入验收

### 3.1 数据库与环境配置
- **数据库零手动迁移**：服务启动时 `ExtractionRepository.initialize()` 会自动以 `CREATE TABLE IF NOT EXISTS` 幂等创建两张表（`parameter_extraction_jobs`、`extracted_parameter_facts`）及查询索引，不修改任何原有表结构。
- **环境变量**：复用现有 `DATASHEET_DATABASE_URL`、`DATASHEET_STORAGE_ROOT` 与 `DATASHEET_LLM_*` 即可启动，无需新增必填项。可选参数抽取配置及默认值如下：
  - `DATASHEET_EXTRACTION_MAX_CONCURRENCY=3`
  - `DATASHEET_EXTRACTION_BATCH_MAX_CHARS=8000`
  - `DATASHEET_EXTRACTION_MAX_RETRIES=2`
  - `DATASHEET_EXTRACTION_DEFAULT_WAIT_SECONDS=60.0`
  - `DATASHEET_EXTRACTION_SCHEMA_VERSION=1.0.0`
  - `DATASHEET_EXTRACTION_EXTRACTOR_VERSION=1.0.0`

### 3.2 合入后验证命令

```bash
# 1. 运行抽取与 MCP 契约单测
uv run pytest tests/extraction/ tests/mcp/test_server.py

# 2. 校验 MCP YAML 契约一致性（若合并时调整了 MCP 工具代码，先执行不带 --check 的命令重导出）
uv run datasheet-agent-mcp-export --check

# 3. 代码规范与类型检查
uv run ruff check src/ tests/
uv run mypy src/
```

服务启动后可用以下命令快速冒烟（确认接口挂载正常）：
```bash
curl -s "http://127.0.0.1:8000/v1/parameter-profiles" | head -c 300
```

---

## 4. RESTful API 说明（可直接复用至 Skill `reference`）

### 4.1 端点总览与 Skill 选用建议

后端共注册 5 个 `/v1` 参数端点，接入「器件手册解读」Skill 时**只需暴露前 2 个核心接口**（第 3 个可选），避免过多重叠接口干扰 Agent 决策：

| 端点 | 方法 | 作用 | Skill 接入建议 |
|---|---|---|---|
| `/v1/parameter-extractions` | `POST` | 发起单份或多份手册的参数抽取（优先复用同版本缓存，缺漏再抽） | **核心必选** |
| `/v1/parameter-extractions/{job_id}` | `GET` | 轮询异步抽取任务状态与最终结果 | **核心必选** |
| `/v1/parameter-profiles` | `GET` | 查询内置 6 套模板与 29 个标准参数定义 | 可选（也可直接内置下方速查表） |
| `/v1/documents/{document_id}/parameters` | `GET` | 分页读取单文档已缓存参数 | 后端保留（抽取接口已自动读缓存） |
| `/v1/parameters:compare` | `POST` | 后端确定性多手册对比 | 后端保留（多手册对比在 Skill 层编排） |

### 4.2 核心接口规范

#### 1）`POST /v1/parameter-extractions` — 提交参数抽取
- **请求体（`JSON`，严禁未定义字段）**：
  - `document_ids`: `list[str]`（1~20 个已 `ready` 的 `document_id`）
  - `component_code`: `str`（12 位物料代码，自动关联本地已入库的全部对应手册）
  - `profile_id`: `str`（可选，6 套内置模板 ID 之一）
  - `parameter_keys`: `list[str]`（可选，1~50 个内置标准参数 key）
  - `parameter_names`: `list[str]`（可选，1~50 个自由参数名/中文名/符号；后端自动反查内置词典，未命中则按无域限制自由参数抽取，带物理单位时自动做 SI 换算）
  - `custom_parameters`: `list[ParameterSpec]`（可选，1~30 个完整自定义规格对象）
  - `target_mpn`: `str`（可选，系列手册中限定目标型号）
  - `force_refresh`: `bool`（默认 `false`；`true` 时强制跳过缓存重抽）
  - `wait`: `bool`（默认 `false`：`false` 立即返回 `202 Accepted` 及 `job_id`；`true` 同步等待直至完成或超时）
  - `wait_timeout_seconds`: `float`（可选，`0 < x <= 600`；`wait=true` 且省略时默认 `60s`）
  - *必填校验*：`document_ids` 与 `component_code` 至少传一个；`profile_id`、`parameter_keys`、`parameter_names`、`custom_parameters` 至少传一个。
- **状态码**：`200 OK`（任务已完成/部分完成/失败）、`202 Accepted`（任务 `pending` 或 `running`，需轮询）、`404`（文档或模板不存在）、`409`（文档尚未解析就绪）、`422`（入参校验失败）、`503`（抽取 LLM 未配置）。

#### 2）`GET /v1/parameter-extractions/{job_id}` — 查询任务状态与结果
- 轮询至顶层 `status` 变为 `completed`、`partial` 或 `failed`。
- **返回核心字段解读（`ExtractionJobRecord`）**：
  - 顶层：`job_id`、`status`、`document_ids`、`profile_id`、`parameter_keys`、`results[]`、`warnings`、`error`
  - 单文档结果 `results[i]`：`document_id`、`source_name`、`component_code`、`cached`、`status`、`facts[]`、`error`
  - 单条参数事实 `facts[j]`：
    - `parameter_key` / `parameter_name` / `raw_name` / `raw_symbol`
    - `status`：`found` / `not_found` / `ambiguous` / `not_applicable`（非 `found` 禁止编造数值）
    - `section_domain` / `value_type`
    - `raw_values`：手册原文值 `{min, typ, max, nominal, unit}`
    - `normalized_values`：统一标准 SI 单位后的数值与公式 `{min, typ, max, nominal, expression_min, expression_typ, expression_max, expression_nominal, unit}`（多手册比对时可直接按此对齐）
    - `conditions` / `raw_condition_text` / `applicable_mpn` / `package` / `footnotes`
    - `evidence[]`：溯源锚点数组，每项包含 `chunk_id`、`page`、`bbox`、`section_title`、`quote`
    - `conflict`（同文档同条件内部冲突标记）与 `warnings`

### 4.3 内置模板与常用参数速查表

| `profile_id` | 适用器件 | 包含的 `parameter_keys` |
|---|---|---|
| `ldo` | LDO 线性稳压器 | `supply_voltage_operating`, `vin_abs_max`, `output_voltage`, `dropout_voltage`, `quiescent_current`, `output_current_max`, `min_output_capacitor`, `min_input_capacitor`, `operating_temperature` |
| `mosfet` | MOSFET | `vds_max`, `vgs_max`, `vgs_th`, `rds_on`, `id_continuous`, `qg_total`, `operating_temperature` |
| `logic_interface` | 逻辑 / 接口芯片 | `supply_voltage_operating`, `vin_abs_max`, `voh`, `vol`, `vih`, `vil`, `quiescent_current`, `propagation_delay`, `operating_temperature` |
| `crystal` | 晶振 | `nominal_frequency`, `load_capacitance`, `esr_max`, `shunt_capacitance`, `crystal_type`, `oscillation_mode`, `operating_temperature` |
| `fuse` | 保险丝 | `rated_current`, `rated_voltage`, `body_material`, `operating_temperature` |
| `generic_ic` | 通用 IC | `supply_voltage_operating`, `vin_abs_max`, `quiescent_current`, `voh`, `vol`, `vih`, `vil`, `operating_temperature` |

*注：`profile_id`、`parameter_keys`、`parameter_names`、`custom_parameters` 可单独使用也可组合混传（后端按 `parameter_key` 自动去重合并）。抽取上表 29 个内置 key 以外的任意参数时，直接传入 `parameter_names`（如 `["关断电流 (ISD)", "ESD HBM"]`）即可，无需手写 `custom_parameters`。*

### 4.4 典型调用示例

**示例 A：按内置标准参数 `parameter_keys` 精确抽取（推荐指定指标用法）**
```bash
# 1. 提交任务（立即返回 202 与 job_id）
curl -X POST "http://<host>:<port>/v1/parameter-extractions" \
  -H "Content-Type: application/json" \
  -d '{
    "document_ids": ["doc-10a2307db8c8c6eef63fd628e47737e0"],
    "parameter_keys": ["voh", "vol", "propagation_delay"],
    "wait": false
  }'

# 2. 轮询结果直至 status != "running"
curl "http://<host>:<port>/v1/parameter-extractions/<job_id>"
```

**示例 B：按自由参数名 `parameter_names` 抽取（支持中文、符号及模板外参数）**
```bash
curl -X POST "http://<host>:<port>/v1/parameter-extractions" \
  -H "Content-Type: application/json" \
  -d '{
    "document_ids": ["doc-10a2307db8c8c6eef63fd628e47737e0"],
    "parameter_names": ["VOH", "导通电阻", "关断电流 (ISD)", "ESD HBM"],
    "wait": false
  }'
```

**示例 C：按内置模板 `profile_id` 抽取单文档（带同步等待）**
```bash
curl -X POST "http://<host>:<port>/v1/parameter-extractions" \
  -H "Content-Type: application/json" \
  -d '{
    "document_ids": ["doc-70f97f78f6633aaf6bcadf446cb2969e"],
    "profile_id": "mosfet",
    "wait": true,
    "wait_timeout_seconds": 120
  }'
```

**示例 D：多手册批量抽取（一次传多 `document_ids` 或 `component_code`，供 Skill 对比）**
```bash
curl -X POST "http://<host>:<port>/v1/parameter-extractions" \
  -H "Content-Type: application/json" \
  -d '{
    "component_code": "003010200242",
    "profile_id": "ldo",
    "wait": false
  }'
```

---

## 5. MCP 工具说明

- **接入路径**：随 `datasheet-agent` 主服务挂载于 `http://<host>:<port>/mcp`（也可通过 `uv run datasheet-agent-mcp --transport stdio|streamable-http` 独立启动）；完整工具契约见 `doc/mcp-tools.yaml`。
- **新增工具**：仅新增 **1 个**工具 `extract_datasheet_parameters`（MCP 总工具数由 8 个增至 9 个）。

### `extract_datasheet_parameters` 参数与用法
将“发起抽取”与“查询任务”合并为单一工具，支持两种调用模式：

1. **发起抽取（不传 `job_id`）**：
   - 目标手册：`document_ids`（1~20 个）或 `component_code`（12 位物料代码），至少传一个；
   - 目标参数：`profile_id`、`parameter_keys`、`parameter_names`、`custom_parameters`，至少传一个（可混传）；
   - 控制参数：`target_mpn`（可选）、`force_refresh`（默认 `false`）、`wait_timeout_seconds`（默认 `60.0`，上限 `300.0`）；
   - 工具默认同步等待至完成或超时；若大手册首次抽取超过 `wait_timeout_seconds`，将返回 `status: "running"` 及 `job_id`。
2. **查询任务（传入 `job_id`）**：
   - 仅传 `job_id`，返回该任务的最新状态与抽取结果。
- **返回结构**：与 REST `ExtractionJobRecord` 字段一致（`job_id`、`status`、`document_ids`、`profile_id`、`parameter_keys`、`results`、`warnings`、`error`），额外包含 `trace_id`。

**调用示例**：
```json
// 1. 发起抽取（按内置标准参数或模板）
{
  "document_ids": ["doc-70f97f78f6633aaf6bcadf446cb2969e"],
  "parameter_keys": ["vgs_th", "rds_on", "qg_total"],
  "wait_timeout_seconds": 90
}

// 2. 若返回 status == "running"，按 job_id 查询结果
{
  "job_id": "ext-..."
}
```

---

## 6. 接入「器件手册解读」Skill 的编排参考

在「器件手册解读」Skill 中，建议将参数抽取作为独立子工作流，与原有检索/章节读取接口形成清晰分工：

### 6.1 场景路由边界
- **走参数抽取 API（`POST /v1/parameter-extractions`）**：
  - 提取整类器件的结构化参数表（按模板或批量指标）；
  - 同料号多厂商手册一致性核对、跨型号选型横评的数据采集阶段。
- **走原有检索 / 章节读取 API**：
  - 概念/工作原理/应用电路解释、引脚功能文字描述、整章通读或单句证据核验。

### 6.2 标准工作流建议
1. **前置入库就绪**：无论用户输入 12 位物料代码（走 SRM 解析与入库接口）还是直接上传 PDF（走 `POST /v1/documents`），均先轮询 `GET /v1/documents/{document_id}` 确认目标手册 `status == "ready"`；
2. **发起抽取与拿数**：
   - 推荐默认使用 `wait=false` 提交并轮询 `GET /v1/parameter-extractions/{job_id}`，避免大手册首次抽取超过 HTTP/网关单次超时（命中缓存时结果会秒级完成）；
   - 常见指标优先用 `profile_id` / `parameter_keys`；用户提出模板外的新参数时直接传 `parameter_names`。
3. **多手册对比与报告生成**：
   - 一次传入全部待对比的 `document_ids`（或 12 位 `component_code`），后端并发抽取并自动复用已缓存版本；
   - Skill 拿到各手册的结构化 `facts` 后，优先对照 `normalized_values`（已换算标准 SI 单位）与 `conditions` 逐项比对，结合 `footnotes` 和文本语义给出一致性/差异判断，并附带 `evidence` 中的页码与原文摘录生成最终报告。
4. **缺失与歧义兜底**：
   - 当某参数返回 `not_found` 或 `ambiguous` 时，严禁推测或补齐数值；如需进一步确认，可联动 `POST /v1/search:batch` 或 `POST /v1/documents/{document_id}/sections:read` 回查原文。
