---
title: 器件手册解读 Agent 完整方案
version: V1.0
date: 2026-09-12
status: 方案设计
---

# 器件手册解读 Agent 完整方案

## 1. 方案摘要

本方案建设一个面向电子器件研发场景的“器件手册解读 Agent”。用户可以输入公司器件代码、上传器件手册，并提出参数查询、条件判断、计算、配置流程提取或整本手册总结等问题。

系统拆分为两个边界清晰的部分：

1. **器件手册 Agent**：理解用户目标、制定执行计划、选择工具、迭代读取证据、执行确定性计算或规则判断，并组织最终答案。
2. **器件手册知识库服务**：管理文档资产和版本，负责 SRM 文档获取、上传去重、解析缓存、结构化切块、索引检索、证据定位、全文分段读取，并通过 REST 和 MCP 暴露稳定能力。

核心原则是：**Agent 负责任务，知识库负责事实；LLM 负责理解与表达，确定性代码负责数值和规则。**

当前 `datasheet_agent` 项目定位为器件手册知识库核心服务及其 MCP 适配层。Agent 基于 Claude Agent SDK 等 Agent 框架独立建设，不与知识库服务耦合发布。

## 2. 建设目标与范围

### 2.1 建设目标

- 通过器件代码自动定位并获取公司 SRM 中的器件手册。
- 支持用户上传 PDF，后续扩展 DOCX 的正式入库。
- 缓存原始文件、解析产物、Markdown、图片及结构化 Chunk，避免重复解析。
- 为局部问题提供精确、可过滤、可重排、可追溯的证据检索。
- 将 BM25 + 向量语义混合检索作为所有文档长期可用的基础能力和兜底路径。
- 为整本手册类任务提供目录发现、章节读取和批量遍历能力，而不是一次性塞入全文。
- 对每个答案保留器件、文档版本、页码、区域和原文证据。
- 将数值比较、单位换算、阈值判断等操作交给确定性工具。
- 后续异步建立带条件、版本和证据的结构化参数事实库，先以影子模式与混合检索对比，再依据评测结果逐类开放查询路由。

### 2.2 一期范围

- 器件代码或上传 PDF 对应的单文档检索与问答。
- SRM 下载适配、文档缓存、异步解析、状态查询和失败重试。
- BM25、向量、RRF 和 Rerank 混合检索。
- 目录、章节、Chunk、表格行、脚注和页面证据读取。
- MCP 工具封装及现有 REST API 保留。
- 简单参数问答与证据约束回答作为可选工具和评测基线。

### 2.3 非目标

- 不让 LLM 直接承担最终电气合规判定。
- 不承诺从任意曲线或复杂图片中自动读取精确数值。
- 不在一期完成所有器件、所有参数的全量结构化。
- 不将 Agent 的会话、规划和业务输出状态存入知识库核心数据库。
- 不把 MCP 当作唯一访问协议，普通业务系统仍可通过 REST 调用核心能力。

## 3. 服务场景

### 3.1 原理图评审

输入通常为器件代码、原理图上下文和一个带条件的问题，例如：

> 该器件是不是陶瓷材质？如果是，最大允许电流是否超过 20 A？

Agent 将问题拆成事实查询和规则判断：

1. 解析器件代码和判断条件。
2. 获取对应器件手册及明确版本。
3. 检索材质、最大电流及其测试条件。
4. 执行单位归一化和阈值比较。
5. 输出结论、适用条件、风险和来源证据。

这里的比较结果必须由规则或计算工具产生，不能依赖 LLM 心算。

### 3.2 简单参数问答

典型问题包括最大额定电压、典型静态电流、某引脚功能、封装尺寸和工作温度范围。Agent 一般只需调用一次或少量几次证据检索，必要时调用简单问答工具，并核对型号、单位、Min/Typ/Max 和条件。

### 3.3 条件判断与派生计算

问题同时包含多个事实、条件分支或计算，例如：

- 在指定输入电压和温度下，某参数是否满足阈值？
- 根据采样电阻和手册公式计算量程。
- 解码默认寄存器值，确定多个控制位及对应转换时间。

Agent 应分别检索原始值、位域定义、映射表和模式说明，再调用确定性计算工具。输出必须区分手册原值与派生结果，并展示公式和代入量。

### 3.4 软件配置流程提取

目标是遍历寄存器说明、初始化章节、时序要求和注意事项，形成包含操作顺序、寄存器地址、位域、赋值、前置条件及异常处理的表格。这类任务不能依靠单次 Top-K 检索，应先读取目录，识别所有相关章节，再逐节抽取并执行覆盖检查。

### 3.5 整本手册总结或关键参数表

Agent 先读取目录和文档元数据，按章节分批读取，对各章节生成中间结果，最后进行归并、去重和一致性检查。对于未读取的章节必须明确标记，不能暗示已经完成全手册覆盖。

### 3.6 用户上传手册问答

用户上传文件后，知识库服务立即计算哈希并创建或复用异步入库任务。Agent 查询任务状态，待文档 `ready` 后再执行检索。上传文件不得仅凭文件名认定为已有文档。

## 4. 总体架构与解耦

```mermaid
flowchart TB
    U[用户 / 原理图评审系统] --> A[器件手册 Agent]
    A -->|MCP tools| M[MCP Adapter]
    A -->|计算与规则| R[确定性规则/计算工具]
    M --> K[知识库核心服务]
    B[普通业务系统] -->|REST API| K
    K --> C[文档目录与版本服务]
    K --> I[入库与解析流水线]
    K --> Q[检索与证据服务]
    K --> F[全文/章节读取服务]
    K --> S[可选简单问答服务]
    C --> SRM[公司 SRM]
    I --> MU[MinerU]
    I --> FS[文件与解析产物缓存]
    I --> ES[Elasticsearch]
    Q --> ES
    Q --> X[Embedding / Rerank]
    I -.非阻塞异步抽取.-> P[结构化参数事实库]
    K --> P
    Q -.长期兜底与证据核验.-> R
    P -.条件化事实.-> R
```

### 4.1 解耦原则

- **协议解耦**：知识库核心能力通过内部应用接口实现，REST 与 MCP 只是两种入口。
- **状态解耦**：入库任务由知识库管理，Agent 只轮询状态，不持有解析器内部状态。
- **模型解耦**：Agent 使用的推理模型与知识库的 Embedding、Rerank、简单问答模型可以独立配置。
- **数据解耦**：Agent 不直接访问 Elasticsearch、SQLite 或文件目录，只通过稳定工具契约获取内容。
- **发布解耦**：Agent 的工作流变化不要求重建文档索引；索引升级也不应改变 Agent 的业务意图模型。
- **证据解耦**：Chunk ID 和证据对象由知识库产生，Agent 只能引用实际返回的证据。

## 5. 职责划分

| 能力 | Agent 层 | 知识库服务层 |
|---|---|---|
| 用户意图理解 | 负责 | 不负责 |
| 问题拆解与执行计划 | 负责 | 不负责 |
| 器件代码解析 | 提取输入、处理歧义 | 查询器件目录和文档映射 |
| SRM 文档获取 | 发起工具调用 | 鉴权、下载、校验、记录来源 |
| 上传与去重 | 发起工具调用、轮询 | 哈希判重、缓存和任务状态机 |
| PDF/DOCX 解析 | 不关心实现 | 调用解析器并保存产物 |
| 切块和索引 | 不负责 | 规范化、向量化、索引版本管理 |
| 检索策略 | 决定查什么、是否继续查 | 执行过滤、召回、融合、精排和扩展 |
| 全文任务 | 制定章节遍历计划、归并结果 | 提供目录与分章节读取 |
| 数值计算与条件判断 | 调用确定性工具并解释 | 提供有条件的原始事实 |
| 最终答案 | 负责组织和交付 | 可提供简单问答基线，不拥有业务最终结论 |
| 证据与来源 | 验证覆盖并引用 | 提供页码、bbox、版本和原文 |
| 权限与审计 | 传递用户上下文 | 执行文档权限、租户隔离和访问审计 |

### 5.1 Agent 不应承担的职责

- 猜测文档版本或在版本冲突时静默选择。
- 直接连接搜索引擎或读取知识库内部存储路径。
- 使用常识补充手册未明确给出的关键电气事实。
- 通过自然语言推理替代单位换算、寄存器解码和阈值比较代码。
- 在没有遍历所有目标章节时宣称“完整提取”。

### 5.2 知识库服务不应承担的职责

- 理解跨系统业务目标或维护长对话规划。
- 决定原理图是否最终合规。
- 自动把所有问题升级成长耗时的全文分析任务。
- 将检索相关性分数解释为事实置信度。

## 6. Agent 层设计

### 6.1 Agent 输入

```text
user_query
component_code?          公司器件代码
document_id?             已选定的文档
uploaded_file?           用户上传文件句柄
schematic_context?       网络、电压、电流、温度等评审上下文
output_format?           文本、JSON、Markdown 表格等
user_identity            用于 SRM 和知识库授权
```

### 6.2 意图与任务类型

| 类型 | 示例 | 推荐策略 |
|---|---|---|
| `local_fact` | 最大输入电压是多少 | 单轮检索，核对限定条件 |
| `pin_lookup` | 5 号脚的功能 | 引脚章节过滤与精排 |
| `conditional_check` | 最大电流是否超过 20 A | 多事实检索 + 规则比较 |
| `derived_calculation` | 根据公式计算采样范围 | 检索公式及输入 + 计算工具 |
| `register_decode` | 默认值对应什么模式 | 寄存器值、位域、映射表多跳检索 |
| `document_synthesis` | 总结整本手册 | 目录驱动、分章节 Map-Reduce |
| `configuration_extraction` | 提取全部软件配置步骤 | 章节遍历 + 结构化抽取 + 覆盖检查 |
| `document_compare` | 两个 Revision 有何差异 | 明确两份文档，逐章节对比 |
| `insufficient_or_conflict` | 型号不明或版本冲突 | 请求澄清或拒答 |

意图分类只是规划起点，不应成为不可变标签。Agent 在发现证据分散或问题范围扩大时，可以从局部检索升级为章节遍历。

### 6.3 标准执行循环

```mermaid
flowchart TD
    A[解析用户目标与实体] --> B{已有明确 document_id?}
    B -- 否 --> C[解析器件代码/上传文件]
    C --> D[选择文档与 Revision]
    B -- 是 --> E[确认文档状态]
    D --> E
    E --> F{任务范围}
    F -- 局部事实 --> G[混合检索证据]
    F -- 全文/全量 --> H[读取目录并生成章节计划]
    H --> I[分章节读取/检索/抽取]
    G --> J{证据是否完整且一致}
    I --> J
    J -- 否，可继续 --> K[改写查询或扩大范围]
    K --> G
    J -- 否，不可继续 --> L[澄清或证据不足]
    J -- 是 --> M[确定性计算/规则]
    M --> N[生成带引用答案]
    N --> O[覆盖度与引用自检]
```

Agent 应设置最大工具调用次数、最大章节读取量和超时预算。到达预算后返回已完成范围、缺失范围和继续执行建议，不能无限循环。

### 6.4 证据策略

- 每个关键结论至少关联一个有效 `chunk_id`。
- 数值必须同时保留单位、qualifier、测试条件和适用型号。
- 同一结论依赖多个 Chunk 时全部引用，例如寄存器默认值、位域定义和映射表。
- 多文档任务必须在答案中区分每份文档的 Revision。
- 检索未覆盖完整问题时优先继续查找，而不是根据语言模型知识补全。
- 图片或曲线只有文字说明时，不从像素中虚构数值；需要时转交受控 VLM 核验工具。

### 6.5 确定性工具

建议 Agent 层配置以下纯函数工具：

- 单位归一化与量纲检查；
- Min/Typ/Max 和范围比较；
- 十六进制、二进制及寄存器位域解码；
- 公式计算及有效数字处理；
- 条件表达式求值；
- 表格字段一致性检查；
- 覆盖清单检查，例如是否遍历所有寄存器章节。

计算工具的输入必须来自有引用的手册事实，输出记录公式、操作数和计算结果。

### 6.6 Agent 输出契约

```json
{
  "conclusion": "结论或证据不足说明",
  "answer_type": "local_fact | conditional_check | document_synthesis",
  "parameter_values": [],
  "conditions": {},
  "calculations": [],
  "applicable_mpn": [],
  "document_versions": [],
  "evidence": [],
  "coverage": {
    "scope": "local | selected_sections | full_document",
    "processed_sections": [],
    "omitted_sections": []
  },
  "warnings": [],
  "confidence": "high | medium | low"
}
```

## 7. 知识库服务设计

### 7.1 服务分层

```text
REST API / MCP Adapter
        ↓
Application Services
  ├─ Document Catalog
  ├─ Ingestion Orchestrator
  ├─ Retrieval & Evidence
  ├─ Outline & Section Reader
  └─ Optional Simple QA
        ↓
Domain Models & Ports
        ↓
SRM / MinerU / Elasticsearch / Xinference / File Storage / Metadata DB
```

核心服务保持模块化单体，只有在某模块需要独立扩容、不同可用性或独立发布时再拆分微服务。

### 7.2 文档身份与版本模型

必须区分以下概念：

- `component_code`：公司内部器件代码。
- `mpn`：厂商料号，可包含封装、温度和等级后缀。
- `document_id`：一份逻辑文档及版本的稳定标识。
- `document_revision`：文档明确标注的 Revision 或发布日期。
- `source_uri`：SRM 记录、上传来源或外部来源。
- `blob_sha256`：原始文件内容哈希，是物理去重依据。
- `artifact_version`：解析器及规范化算法版本。

同一器件代码可以映射多份文档，同一文件也可能被多个器件代码引用。文档目录需支持 Datasheet、Errata、Application Note 等类型，默认问答不能将它们无差别混合。

### 7.3 缓存与去重规则

文件名只能作为候选查找条件，不能作为缓存命中依据。推荐流程：

1. 流式接收或下载文件，同时计算 SHA-256。
2. 使用 `blob_sha256` 查询物理文件是否存在。
3. 已存在时复用文件和解析产物，并新增器件代码/来源映射。
4. 不存在时保存原件并创建解析任务。
5. 如果解析器版本、切块版本或 Embedding 版本变化，只重建对应下游产物。

### 7.4 SRM 适配器

SRM 能力通过端口隔离，不把公司特定协议渗透到核心领域模型。适配器至少实现：

```text
resolve_component(component_code, user_context)
list_documents(component_code, document_type?, revision?)
download_document(srm_document_id, user_context)
```

需要明确处理：登录凭证传递、用户权限、多文档选择、下载审计、超时重试、限流、文件损坏以及 SRM 元数据与手册正文型号不一致。

### 7.5 入库流水线

```text
received
→ validating
→ cached
→ parsing
→ parsed
→ normalizing
→ normalized
→ embedding
→ indexing
→ ready

任一处理阶段 → failed，可带原阶段重试
```

流水线职责包括：

- 文件类型、签名、大小、页数、加密状态及恶意内容校验；
- MinerU 任务提交、轮询、恢复和产物下载；
- 保存原件、Markdown、图片、`middle.json`、`content_list.json` 和任务元数据；
- 恢复阅读顺序、页面坐标、标题、表格、脚注和相邻关系；
- 生成稳定 Chunk ID 和不同检索文本表示；
- 批量生成向量并幂等写入版本化索引；
- 只有所有必需产物可用时才进入 `ready`。

### 7.6 规范化与切块

| 内容 | 粒度 | 强制上下文 |
|---|---|---|
| 普通正文 | 标题内语义段落 | 标题路径、页面、前后关系 |
| 电气参数表 | 参数行或关联行组 | 表名、表头、单位、条件、脚注 |
| 引脚表 | 单引脚或相关引脚组 | 引脚号、名称、类型、封装 |
| 寄存器表 | 字段或取值行 | 地址、位域、默认值、访问类型 |
| 操作步骤 | 完整有序列表 | 父标题、序号、前置条件 |
| 图和曲线 | caption 与说明 | 图片资产、页面、bbox，不臆测图值 |
| 跨页表格 | 逻辑表 + 行 Chunk | 重复表头、续表关系、脚注 |

表格行的 `retrieval_text` 应包含标题、标准化表头、当前行、共享条件和脚注，而 `source_text` 保留原始内容以便审计。

### 7.7 检索链路

```text
结构化过滤 document_id / mpn / revision / section_type
→ BM25 Top-K
+ Vector Top-K
→ RRF 融合
→ Rerank
→ 父块、表头、脚注、寄存器同族及邻居扩展
→ Evidence 列表
```

检索服务必须：

- 强制文档或明确文档集合过滤，禁止默认全库串扰；
- 返回 BM25、Vector、RRF、Rerank 各阶段排名和分数；
- 区分检索候选与最终扩展上下文；
- 支持章节、元素类型、型号、符号和页码过滤；
- 对表格、寄存器和全管脚问题提供领域化扩展策略；
- 不把相关性分数包装成事实可信度。

### 7.8 全文与章节读取

为复杂 Agent 任务提供独立于 Top-K 检索的遍历接口：

- 文档目录、章节层级和页码范围；
- 按章节 ID 读取规范化内容；
- 按页范围读取；
- 获取某章节全部表格或寄存器块；
- 分页游标和内容预算；
- 下载原始 PDF、Markdown 或解析产物。

章节读取应返回稳定内容 ID，使 Agent 可以记录已经处理的范围并去重。

### 7.9 可选简单问答

现有 `/v1/ask` 保留为知识库的便利能力：

- 服务简单参数问答和非 Agent 客户端；
- 提供直接 RAG 的质量基线；
- 只允许引用本次上下文中的证据；
- 证据不足、型号或版本冲突时拒答；
- 不替代 Agent 对复杂任务的规划和完整性检查。

### 7.10 数据存储

| 存储 | 内容 |
|---|---|
| 对象/文件存储 | 原始 PDF/DOCX、MinerU ZIP、Markdown、JSON、图片、Chunk 快照 |
| 元数据数据库 | 文档目录、器件映射、版本、哈希、任务状态、产物版本、权限和审计索引 |
| Elasticsearch | BM25 字段、向量、过滤字段、Chunk 关系和证据定位 |
| 结构化参数库（二期） | 参数事实、条件、单位、适用范围、版本和证据关系 |

当前单机阶段可继续使用文件系统和 SQLite；生产化后根据并发、容灾和租户需求迁移到对象存储与 PostgreSQL。MongoDB 不作为预设结论，应通过结构化参数查询模型验证后决定。

### 7.11 双路查询与异步增强

混合检索和结构化参数查询都能服务局部信息问答，但它们不是可直接互换的两套搜索引擎：

| 能力 | 混合检索 | 结构化参数查询 |
|---|---|---|
| 返回对象 | 原始段落、表格行和证据 | 归一化、带条件的参数事实 |
| 核心优势 | 覆盖广、无需预定义 Schema | 确定性强、便于过滤、比较和计算 |
| 主要风险 | 漏召回、条件错配、生成偏差 | Schema 不覆盖、抽取或条件绑定错误 |
| 长期定位 | 所有文档的基础能力与兜底路径 | 已覆盖参数类型的可选增强路径 |

新文档完成解析、切块和混合检索索引后即可进入 `ready` 并支持问答，不等待结构化参数抽取。结构化抽取作为独立异步任务运行；已缓存文档也必须区分“RAG 可用”和“结构化事实可用”，不能因文件已缓存就默认切换查询路径。

## 8. MCP 工具设计

MCP 层只做参数校验、鉴权上下文传递、领域错误转换和结果裁剪，不复制核心业务逻辑。

| MCP 工具 | 主要输入 | 主要输出 | 说明 |
|---|---|---|---|
| `resolve_datasheet` | 12 位 `component_code` | SRM 候选文档列表 | 返回现有 `item_uuid`、`brand_style`、文件信息和可入库标志；不支持 MPN/Revision 查询 |
| `ingest_datasheet` | `component_code`、可选 `file_name` | `document_id`, `mineru_task_id`, `status` | 下载 SRM PDF 并创建或复用任务 |
| `get_ingestion_status` | `document_id` | 文档状态、产物可用性和错误 | 支持异步轮询 |
| `search_evidence` | `document_id`, `queries[1..8]` | 按 `query_id` 分组的 Evidence 列表 | 批量并发执行原子查询；默认混合检索和 Rerank，不负责问题分解 |
| `get_evidence` | `chunk_id` | 完整证据及定位 | 用于展开被裁剪内容 |
| `get_document_outline` | `document_id` | 目录、章节 ID 和元素数量 | 全文任务入口 |
| `read_document_sections` | 文档、章节 ID、游标 | 带元素类型的内容块和下一游标 | 支持批量、限额和断点 |
| `get_document_artifact` | 文档、格式 | 受控资源引用 | PDF、Markdown 或解析产物 |

一期共发布上述 8 个工具。`list_section_elements` 的能力合并到目录和章节响应；`ask_datasheet` 不发布为 MCP 工具，避免与 Agent 生成答案的职责重复；`get_structured_parameters` 待二期结构化事实通过影子评测后再发布。工具由 Python 接口定义，自动导出的契约保存在 [`doc/mcp-tools.yaml`](./mcp-tools.yaml)，运行时仍以 MCP `tools/list` 的发现结果为准。

### 8.1 工具返回约束

- 大文件返回受控资源 URI 或下载令牌，不直接塞入 MCP 文本结果。
- 列表接口必须分页并给出是否截断。
- 每次返回携带 `document_id`、Revision 和内容版本。
- 错误使用稳定错误码，例如 `DOCUMENT_NOT_READY`、`AMBIGUOUS_DOCUMENT`、`EVIDENCE_NOT_FOUND` 和 `ACCESS_DENIED`。
- MCP 会话身份必须映射到知识库鉴权上下文，不允许使用服务公共身份绕过 SRM 权限。

## 9. 关键业务流程

### 9.1 器件代码首次查询

```mermaid
sequenceDiagram
    actor User as 用户
    participant Agent as 解读 Agent
    participant KB as 知识库 MCP
    participant SRM as SRM
    participant Pipe as 入库流水线
    User->>Agent: 器件代码 + 问题
    Agent->>KB: resolve_datasheet
    KB->>SRM: 查询器件与文档
    SRM-->>KB: 文档列表和版本
    KB-->>Agent: 候选文档
    Agent->>KB: ingest_datasheet
    KB->>SRM: 下载文件
    KB->>Pipe: 哈希、解析、切块、索引
    KB-->>Agent: task_id / processing
    Agent->>KB: get_ingestion_status
    KB-->>Agent: ready / document_id
    KB--)Pipe: 后台异步提取结构化参数
    Agent->>KB: search_evidence
    KB-->>Agent: 排序证据
    Agent-->>User: 带证据答案
```

### 9.2 已缓存简单问答

Agent 解析问题后首先确认缓存文档的状态和版本，再将一至八个已规划的原子查询放入一次 `search_evidence` 调用获取证据。返回结果按输入 `query_id` 分组，Agent 据此维护证据覆盖状态；检索层不自行分解问题或跨查询合并排名。知识库 REST `/v1/ask` 仅用于演示、基线和评测，不是 Agent 的生产调用路径。

已缓存只表示跳过下载、解析和建索引，不表示一次检索就能覆盖复合问题。以“该器件是不是陶瓷材质？如果是，最大允许电流是否超过 20 A？”为例，Agent 应先检索材质并检查证据是否直接、适用于目标型号且无版本冲突；确认材质为陶瓷后，再检索最大允许电流及温度、封装、测试条件和脚注。若候选证据被裁剪、条件缺失或数值冲突，Agent 根据当前证据暴露的缺口改写查询，按章节、表格、脚注或同义词执行定向补召回，直至证据充分或达到检索预算。最终的单位归一化和 `> 20 A` 判断由确定性规则工具完成。若材质不是陶瓷，或达到预算后仍不能确认，则跳过后续电流判断，并明确给出否定结论或证据不足。

![已缓存手册参数问答的多轮 Agentic RAG 时序图](./assets/agent-solution/cached-agentic-rag-sequence.drawio.svg)

图中的召回循环由 Agent 的证据充分性检查驱动，不固定检索次数。每轮都必须保留查询意图、过滤条件、返回证据和停止原因；最终答案引用的型号、Revision、数值及适用条件必须来自同一文档版本。结构化结果在后台以影子模式执行；只有某类参数达到评测门槛后，Agent 才能在该类问题上优先使用二期结构化查询。若事实未就绪、Schema 不覆盖、条件不完整或版本冲突，则回退上述混合检索流程。

### 9.3 全手册配置提取

1. 调用 `get_document_outline` 获取章节范围。
2. 识别寄存器、初始化、接口、时序、保护和应用注意事项章节。
3. 对章节建立待处理清单。
4. 通过 `read_document_sections` 分页读取并抽取中间结构。
5. 使用目录的元素数量和章节内容块的元素类型检查表格、图片等内容的覆盖率。
6. 合并重复步骤，保留分支条件和文档顺序。
7. 输出配置表、未覆盖内容、冲突和全部证据。

## 10. 核心数据契约

### 10.1 Document

```text
document_id, component_codes, manufacturer, mpn,
document_type, document_revision, publication_date,
source_system, source_uri, source_name, source_type,
blob_sha256, status, artifact_version,
markdown_path/resource_uri, artifact_path/resource_uri,
page_count, structured_extraction_status,
created_at, updated_at, error
```

### 10.2 Chunk

```text
chunk_id, document_id, parent_id, neighbor_ids,
element_type, section_type, section_id, heading_path,
table_title, column_headers, row_text, conditions, footnotes,
manufacturer, mpn, applicable_mpn, symbols,
page, bbox, coordinate_system, page_size,
source_text, retrieval_text, text_vector,
parser_version, normalizer_version
```

### 10.3 Evidence

```text
chunk_id, document_id, document_revision, page, bbox,
section_id, section_title, element_type,
bm25_rank, vector_rank, rrf_score, rerank_score,
text, conditions, applicable_mpn, artifact_version
```

### 10.4 StructuredParameterFact（二期）

```text
fact_id, component_code, manufacturer, mpn,
parameter_name, symbol, value_min, value_typ, value_max,
unit, qualifier, conditions, temperature_range,
package, applicable_mpn, document_id, document_revision,
evidence_chunk_ids, extraction_method,
review_status, confidence, schema_version
```

结构化事实必须保留证据引用，Revision 变化后不能静默覆盖旧事实。

## 11. 混合检索与结构化参数库的协同演进

### 11.1 能力定位

混合检索是长期保留的通用能力，并非等待结构化参数库完成后的临时方案。结构化参数库的主要价值是把特定参数转化为可以精确过滤、比较和计算的条件化事实，而不只是降低查询延迟。

两条路径长期并行，由 Agent 在问题级别路由：

```text
问题进入
  ├─ 结构化任务未完成 / Schema 不覆盖 → 混合检索
  ├─ 标准参数且事实已审核             → 结构化查询 + 原始证据
  ├─ 高风险电气判断                   → 结构化查询 + RAG 核验 + 确定性规则
  └─ 描述、步骤、引脚或未知问题       → 混合检索
```

### 11.2 触发方式与生命周期

结构化抽取应在文档首次成功完成 RAG 入库或抽取器版本升级后触发，而不是每次问答后触发。用户查询可以提高既有任务的优先级，但不能重复创建任务。

推荐任务状态：

```text
not_scheduled → pending → running → partial / ready
                              └──→ failed
文档、Schema 或抽取器版本变化 → stale
```

任务使用以下组合保证幂等：

```text
document_id + document_revision + artifact_version
+ schema_version + extractor_version
```

`partial` 表示只完成部分参数域，查询时仍必须检查具体 Schema 和事实覆盖，不能把它视为整份文档已经结构化。

### 11.3 上线与路由策略

结构化能力初期采用影子模式：正式答案继续来自混合检索，同时后台运行结构化查询并记录两条路径的答案、证据、延迟和冲突。影子结果不直接展示给用户，也不自动覆盖 RAG 结果。

某一参数类别只有同时满足以下条件才允许结构化优先：

1. 任务状态为 `ready`，且结果未因文档或抽取器升级变为 `stale`；
2. 当前问题属于已支持的参数 Schema；
3. 查询条件能够完整映射到结构化字段；
4. MPN、Revision、封装和适用范围明确；
5. 抽取结果通过规则校验或人工审核；
6. 每个事实仍能回溯到原始 Chunk 和手册页面。

不满足任何一项时回退混合检索。高风险电气判断即使结构化结果可用，也建议调用 RAG 获取原始证据进行交叉核验，再由确定性规则输出结论。

### 11.4 建设顺序

1. 优先覆盖 Electrical Characteristics、Absolute Maximum Ratings、Recommended Operating Conditions 和 Pin Functions。
2. 建立参数、单位、qualifier、条件和型号适用范围的领域 Schema。
3. 由 LLM/VLM 生成候选事实，使用规则检查单位、表头和数值关系。
4. 高风险参数进入人工审核队列。
5. 提供精确过滤和范围比较工具。
6. 以影子模式与 RAG 并行运行，按参数类别比较质量并逐步开放路由。

### 11.5 存储选型

数据库应根据查询负载选择：

- 需要事务、版本关系、约束和复杂范围查询时，优先 PostgreSQL + JSONB。
- 需要快速验证高度可变的器件画像文档时，可以考虑 MongoDB。
- 早期实验可在 Elasticsearch 建立独立结构化索引，避免过早增加基础设施。

不论选择哪种数据库，都必须实现条件化事实和原始证据关联，而不是只保存一个扁平“参数名=数值”。

## 12. 安全、权限与治理

- SRM 查询和下载使用用户或受控委托身份，执行最小权限。
- 上传文档按租户、项目或用户权限隔离，不能因为哈希相同而泄露已存在文档信息。
- MCP 工具调用记录用户、会话、工具、文档、耗时和结果状态，但不记录明文密钥。
- 文件下载 URI 短期有效并绑定调用身份。
- 对上传文件执行格式、签名、大小、页数、加密和安全扫描。
- 文档删除、保留期限、Revision 淘汰和索引清理由统一生命周期策略管理。
- 外部 LLM 不应接收用户无权访问的 SRM 内容；生产部署需明确模型的数据边界。

## 13. 可观测性与可靠性

### 13.1 关键指标

- SRM 查询/下载成功率与 P50/P95 延迟；
- 哈希缓存命中率和重复解析避免量；
- MinerU 各阶段耗时、失败率和积压任务数；
- 每文档 Chunk 数、表格行数和异常空块数；
- BM25、向量、RRF、Rerank 的 Recall 和延迟；
- Agent 每类任务的工具调用次数、章节覆盖率和总耗时；
- 答案通过率、拒答正确率、引用支持度和版本匹配率；
- 结构化事实抽取覆盖率、审核通过率和版本陈旧率。
- 影子模式下 RAG/结构化答案一致率、冲突率及 Router 决策准确率。

### 13.2 可靠性要求

- 入库任务持久化，服务重启后可恢复。
- SRM 下载、MinerU 任务和索引写入都应幂等。
- 同一文档重建索引不影响其他文档。
- 索引使用版本别名切换，失败时可以回滚。
- 工具返回 `trace_id`，Agent 最终答案可关联完整调用链。

## 14. 评测方案

评测分四层进行，避免只看最终答案而无法定位问题：

### 14.1 文档与解析层

- 文档代码映射、Revision 选择和 SHA-256 去重正确率；
- 页面、标题、表格、脚注和 bbox 恢复质量；
- Chunk 稳定性及跨页表格完整性。

### 14.2 检索层

- BM25、Vector、Hybrid、Rerank 的 Recall@K、MRR 和 nDCG；
- 文档与型号隔离率；
- 多跳问题各证据组的覆盖率，而非只统计任一 Chunk 命中。

### 14.3 Agent 层

- 工具选择正确率和无效调用次数；
- 全文任务章节覆盖率；
- 参数、单位、qualifier 和条件完整性；
- 计算正确率、拒答正确率和引用支持度；
- 使用独立 LLM Judge 评价语义答案，同时保留人工复核入口。

### 14.4 结构化查询对比

评测不做一次性的“RAG 或结构化参数库”全局二选一，而是比较四种运行策略：

1. `RAG only`；
2. `Structured only`；
3. `Router`：根据任务状态、Schema 覆盖和事实质量选择路径；
4. `Structured + RAG verification`：结构化事实与原始证据交叉验证。

用例需要增加 `structured_eligible`、`required_fact_types`、`schema_covered` 和 `structured_fact_reviewed` 等标记。不能把结构化 Schema 尚未覆盖的问题直接计作结构化查询算法错误。

需要分别统计：

- 数据覆盖率；
- 已覆盖问题的答案正确率；
- 抽取准确率，以及单位、qualifier、条件和适用型号绑定准确率；
- 错误来自抽取、查询、路由还是规则执行；
- 延迟、成本、可解释性和版本一致性。

最终路由决策必须按参数类别设定准入门槛，不能只依据全量问题平均分。

## 15. 分阶段实施路线

### 阶段 A：知识库核心稳定化

- 完成现有黄金集人工终审并提升检索、Rerank 和回答指标。
- 补齐章节目录、章节读取和元素枚举接口。
- 完善文档 Revision、类型和 MPN 元数据。
- 保持 `/v1/ask` 作为简单问答与评测基线。

### 阶段 B：SRM 与 MCP 接入

- 实现 SRM 适配器和用户权限透传。
- 建立器件代码、MPN、文档类型、Revision 和哈希映射。
- 为核心 REST 服务增加 MCP Adapter。
- 完成异步入库、检索、证据、目录和章节读取工具。

### 阶段 C：器件手册 Agent MVP

- 实现意图识别、文档选择、局部检索和证据回答。
- 接入单位换算、范围比较和寄存器解码工具。
- 实现工具预算、失败恢复、引用自检和结构化输出。
- 使用现有评测集建立 Agent 端到端基线。

### 阶段 D：复杂文档任务

- 实现目录驱动的章节遍历和 Map-Reduce 汇总。
- 支持配置步骤提取、完整引脚表和手册总结。
- 增加覆盖清单、断点续跑和长任务状态接口。
- 对时序图、曲线等场景引入受控 VLM 核验。

### 阶段 E：结构化参数与原理图评审

- 建立高价值参数 Schema 和异步抽取流水线。
- 建设人工审核与版本更新机制。
- 先以影子模式提供结构化参数查询，正式答案仍由 RAG 路径产生。
- 对 RAG、结构化查询、查询路由和双路核验进行对比评测。
- 达到参数类别级门槛后逐类开放结构化优先，并接入确定性规则接口。

## 16. 验收标准

### 16.1 知识库服务

- 同一内容重复提交不重复解析，且不因文件名相同误判。
- 新文档的 RAG `ready` 不等待结构化参数抽取，结构化任务状态可独立查询和重试。
- 器件代码可追溯到明确 MPN、文档类型和 Revision。
- 所有检索强制限定文档或授权文档集合。
- 每条 Evidence 可定位到原始文档页面和区域；无坐标的旧数据明确标记不可定位。
- 支持目录发现、章节分页读取和原始产物获取。
- MCP 与 REST 对同一核心能力具有一致语义和错误码。

### 16.2 Agent

- 简单问题能够选择正确文档和证据并给出引用答案。
- 条件与计算问题使用确定性工具，保留公式和输入证据。
- 复杂任务能够报告已处理和遗漏章节，不虚假宣称完整。
- 结构化事实未就绪、Schema 未覆盖或质量未达标时自动回退混合检索。
- 证据不足、型号不明和版本冲突时能够澄清或拒答。
- 最终答案不引用工具未返回的 Chunk。

### 16.3 原理图评审

- 关键数值比较和合规规则均可重复执行并具有明确输入。
- 规则结论能够回溯到结构化事实及原始手册证据。
- LLM 只负责意图理解和解释，不作为唯一判定器。

## 17. 与当前项目的关系

当前项目已经实现 PDF 异步入库、MinerU 解析缓存、结构化切块、Elasticsearch 混合检索、Xinference Rerank、证据定位、简单问答和 LLM Judge 评测。这些能力直接构成知识库核心服务的首版基础。

下一步不是推翻现有实现，而是在其上补充：

1. 文档目录、Revision 和器件代码映射模型；
2. SRM 访问适配器；
3. 文档目录及分章节读取接口；
4. MCP Adapter 和工具契约；
5. 独立 Agent 的规划、确定性工具及复杂任务工作流；
6. 二期结构化参数事实库。

## 18. 关键决策汇总

| 主题 | 决策 |
|---|---|
| 项目定位 | 当前项目作为器件手册知识库核心服务及 MCP 适配层 |
| Agent 实现 | 独立项目或独立部署，基于 Claude Agent SDK 等框架 |
| 对外协议 | REST 保留，MCP 面向 Agent 新增 |
| 缓存身份 | SHA-256 为物理去重依据，文件名仅用于候选查找 |
| 简单问答 | `/ask` 保留为便利工具和 RAG 评测基线 |
| 全文任务 | 目录驱动、分章节读取，不默认一次性注入全文 |
| 合规判断 | 确定性规则执行，LLM 负责理解和解释 |
| 混合检索定位 | 长期基础能力和兜底路径，新文档 RAG 就绪后立即可问 |
| 结构化抽取 | RAG 入库完成后异步触发，不阻塞 `ready`，保持幂等 |
| 双路关系 | 长期并行，由 Agent 按问题、覆盖度和质量路由；高风险问题双路核验 |
| 上线策略 | 先运行影子模式，评测达标后按参数类别逐步开放结构化优先 |
| 参数库存储 | 先定义 Schema 和查询负载，再在 PostgreSQL、MongoDB 或 ES 中选型 |
| 质量评价 | 分层评测解析、检索、Agent、结构化抽取和最终答案 |
