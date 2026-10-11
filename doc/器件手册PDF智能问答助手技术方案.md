---
title: 器件手册 PDF 智能问答助手技术方案
version: V1.0
date: 2026-09
status: 技术验证与一期建设方案
---

# 器件手册 PDF 智能问答助手技术方案

> 核心决策：复用已经部署的 MinerU（Layout+）、本地 Embedding 与 Rerank 服务，以 Elasticsearch 同时承担 BM25、向量索引、元数据过滤和候选召回。RRF 优先在 Elasticsearch 内完成；如果许可证或版本不支持，则在自有 Retrieval Service 中实现。LlamaIndex 不作为核心检索引擎，仅在后续需要查询分解、多工具调用或复杂工作流时作为可选编排层。

## 部署与存储落地

- 主业务、PostgreSQL 和 Elasticsearch 通过 Docker Compose 统一部署；公共依赖由 `docker-compose-base.yaml` 定义，主业务通过 `docker-compose.yaml` 的 `include` 引入；容器使用内部地址，本地主服务通过已发布的端口连接。
- REST `/v1/*` 与 Streamable HTTP MCP `/mcp` 共享一个进程、连接池和后台任务生命周期。
- PostgreSQL 保存文档、任务、别名和章节目录，替换 SQLite；新部署从原始 PDF 重新入库，不迁移旧数据。
- 原始文件、解析产物和分块文件保存在 `/data` 具名卷；PostgreSQL 和 ES 分别使用具名卷，不使用绑定挂载。
- MinerU、Embedding、Rerank、LLM 和 SRM 保持外接。ES 使用 Basic 功能，RRF 在应用层完成。
- 暂不引入 MinIO 或 S3 适配器。后续若需多机器共享文件，再评估对象存储及分块读取缓存方式。
- `/health/live` 用于容器存活检查，`/health/ready` 检查 PostgreSQL/ES，`/health` 报告全部依赖；备份恢复流程见 README。

## 1. 方案摘要

本方案面向电子器件数据手册（Datasheet）的精确问答场景。系统目标不是提供一般性的文档聊天，而是从版本明确的器件手册中，稳定检索参数、测试条件、脚注、引脚说明和应用约束，并输出可定位到原始 PDF 页码及区域的证据。

一期采用文档级 RAG 完成通用问答；二期可对 Electrical Characteristics、Absolute Maximum Ratings、Pin Functions 等高价值表格进行结构化参数抽取，为原理图自动评审提供确定性数据接口。

![器件手册 PDF 智能问答助手流程架构图](./器件手册PDF问答助手流程架构图.svg)

## 2. 建设背景

器件手册通常包含：

- 多栏正文和复杂阅读顺序；
- 跨页表格、合并单元格及重复表头；
- Min/Typ/Max、单位、测试条件和脚注之间的强关联；
- 曲线、时序图、框图和封装图；
- 同一手册覆盖多个系列型号和封装；
- Datasheet、Errata、Application Note 等多个文档来源；
- 新旧 Revision 并存。

简单的“PDF 转纯文本 + 固定长度切块 + 向量检索”容易出现以下问题：

- 型号混淆；
- Min/Typ/Max 列错位；
- 遗漏测试条件与脚注；
- 将 Absolute Maximum 误认为推荐工作条件；
- 引用页面不真正支持答案；
- 相似参数或相似器件被语义检索误召回。

## 3. 建设目标与范围

### 3.1 建设目标

1. 支持按器件料号、厂商、文档版本、封装和章节类型进行严格过滤。
2. 同时利用 BM25 的精确匹配能力和向量检索的语义召回能力。
3. 使用本地 Rerank 模型提升候选证据的相关性排序。
4. 答案必须携带手册版本、页码、章节、表格及原文证据。
5. 对证据不足、型号不一致或版本冲突的查询能够拒答或给出风险提示。
6. 为后续接入原理图、BOM 和网表自动评审保留结构化参数接口。

### 3.2 一期不包含的范围

- 不对所有参数进行全量结构化抽取；
- 不承诺完全自动读取任意坐标曲线，图表问答作为低置信度或视觉核验能力；
- 不让 LLM 直接作出最终电气合规判定，关键判断逐步转为结构化数据与确定性规则。

## 4. 总体架构

| 层级 | 组件 | 职责 |
|---|---|---|
| 文档处理 | MinerU Layout+ | 恢复阅读顺序、文本块、表格、图片及坐标信息 |
| 模型服务 | 本地 Embedding | 生成查询与文档向量 |
| 检索底座 | Elasticsearch | BM25、kNN、元数据过滤、候选召回和高亮 |
| 精排服务 | 本地 Rerank | 对融合候选进行语义相关性重排 |
| 应用服务 | Retrieval Service | 查询解析、RRF、上下文扩展和证据组装 |
| 生成层 | LLM / VLM | 基于证据回答，必要时核验表格或图表区域 |
| 可选编排 | LlamaIndex | 查询路由、复杂查询分解和多工具工作流 |

主链路：

```text
PDF 与元数据
    ↓
MinerU Layout+
    ↓
规范化与结构化切块
    ↓
Embedding + Elasticsearch 索引
    ↓
BM25 TopK + kNN TopK
    ↓
RRF 融合
    ↓
本地 Rerank
    ↓
父块 / 表头 / 脚注 / 相邻块扩展
    ↓
LLM 证据回答
    ↓
PDF 页码与 bbox 高亮
```

## 5. 核心设计原则

### 5.1 解析结果与原始证据并存

索引文本、表格结构、页码和 bbox，同时保留 PDF 原件与页面图像。用户查看引用时，应能跳转至原始页面并高亮相应区域。

### 5.2 精确过滤先于相关性排序

已经识别出的完整 MPN、Revision 和文档类型应优先作为 filter，而不是只放进相关性 query 中加权，避免相似型号串扰。

### 5.3 召回与精排分离

Elasticsearch 负责高召回、低延迟候选获取；本地 Rerank 负责高精度排序。不要让大模型承担第一阶段全文检索。

### 5.4 先精排、后扩展

先对粒度适中的证据单元重排，再补充完整表头、脚注、父章节和相邻块。否则完整表格和大段上下文容易稀释 Rerank 判断。

### 5.5 答案可追溯

任何数值型结论必须绑定：

- 数值与单位；
- Min/Typ/Max；
- 测试及适用条件；
- 参数类别；
- 适用型号、封装和温度等级；
- 文档 Revision、页码、表格和 bbox。

### 5.6 无证据不作答

没有找到能够直接支持结论的证据时，返回“不确定”并说明缺失信息；存在多版本冲突时，不得静默选择其中一个结果。

## 6. 文档处理与切块

### 6.1 MinerU 输出规范化

在 MinerU 输出之后增加统一规范化层，将 block、table、image、caption、footnote 等对象转换为稳定的内部 Schema。

规范化层负责：

- 生成 `document_id`、`chunk_id`、`parent_id`；
- 继承页码、bbox、标题路径和 Revision；
- 识别元素类型和标准章节类型；
- 建立父子块和相邻块关系；
- 对跨页表格恢复重复表头和续表关系；
- 生成供 BM25、Embedding 和 Rerank 使用的不同文本表示。

### 6.2 切块策略

| 元素类型 | 推荐粒度 | 必须携带的上下文 |
|---|---|---|
| 普通段落 | 按章节或语义边界切分 | 标题路径、前后关系、页码 |
| 电气参数表 | 表格行或同一参数的连续多行 | 表名、列头、条件列、脚注、适用型号 |
| 引脚表 | 单引脚或相关引脚组 | 引脚号、名称、I/O 类型、描述、封装 |
| 列表或步骤 | 保持完整列表 | 父标题、顺序编号 |
| 图片或曲线 | 图片区域及说明文字 | caption、附近段落、页码与 bbox |
| 跨页表格 | 逻辑表保持同一 `parent_id` | 重复表头、续表标记、脚注 |

表格不能只按固定 token 数量切分。以下裸文本没有足够语义：

```text
VIH | 1.2 | - | - | V
```

用于 BM25、Embedding 和 Rerank 的增强文本至少应包含：

```text
章节标题 + 表格标题 + 列头 + 当前行 + 测试条件 + 脚注 + 适用型号
```

## 7. Elasticsearch 索引设计

### 7.1 推荐字段

| 字段 | 类型 | 用途 |
|---|---|---|
| `chunk_id` | keyword | 证据单元唯一标识 |
| `document_id` | keyword | 文档及版本唯一标识 |
| `manufacturer` | keyword | 制造商过滤 |
| `mpn` | keyword[] | 原始完整料号 |
| `mpn_normalized` | keyword[] | 受控归一化料号 |
| `applicable_mpn` | keyword[] | 当前块实际适用的型号 |
| `document_type` | keyword | datasheet、errata、application_note 等 |
| `document_revision` | keyword | 文档版本过滤及展示 |
| `section_type` | keyword | 标准章节类型 |
| `section_title` | text + keyword | 标题检索和字段加权 |
| `table_title` | text + keyword | 表格标题检索 |
| `symbols` | keyword + text | VIH、RθJA、tSU(DAT) 等符号 |
| `element_type` | keyword | paragraph、table_row、figure、footnote |
| `page` | integer | 来源页码 |
| `bbox` | integer[] | 原文区域定位 |
| `parent_id` | keyword | 父块和完整表格扩展 |
| `neighbor_ids` | keyword[] | 相邻上下文扩展 |
| `text` | text | BM25 全文检索 |
| `text_vector` | dense_vector | 向量相似度检索 |

### 7.2 示例文档

```json
{
  "chunk_id": "ti_tps5430_rev_e_p12_table_7_5_row_4",
  "document_id": "ti_tps5430_rev_e",
  "manufacturer": "Texas Instruments",
  "mpn": ["TPS5430", "TPS5430DDAR"],
  "applicable_mpn": ["TPS5430"],
  "document_type": "datasheet",
  "document_revision": "Rev. E",
  "section_type": "electrical_characteristics",
  "section_title": "Electrical Characteristics",
  "table_title": "Electrical Characteristics",
  "element_type": "table_row",
  "symbols": ["VIH", "EN"],
  "page": 12,
  "bbox": [70, 220, 530, 410],
  "parent_id": "table_7_5",
  "text": "Electrical Characteristics | VIH | EN high-level input voltage ...",
  "footnotes": ["Specified over the full temperature range"],
  "text_vector": []
}
```

### 7.3 标识符处理

- MPN 同时保存原始形式、大小写归一化形式和受控别名；
- 不得简单删除所有连字符、斜杠和器件后缀；
- 参数符号建立领域词典，例如 `VIH`、`VIL`、`ICC`、`RθJA`、`TJ`、`tR`、`tF`；
- 保留希腊字母、括号及上下标语义；
- 对产品家族手册维护 `applicable_mpn`；
- 已明确识别的 MPN 应作为 filter，而不是只使用 boost。

## 8. 混合检索方案

### 8.1 查询解析

查询首先经过轻量解析，提取 MPN、制造商、参数符号、章节倾向、单位和意图。料号与参数符号优先通过正则和领域词典识别；难以判定的自然语言意图再交给 LLM 分类。

示例：

```json
{
  "mpn": "TPS5430",
  "symbols": ["EN", "VIH"],
  "intent": "parameter_lookup",
  "section_types": [
    "electrical_characteristics",
    "recommended_operating_conditions"
  ]
}
```

### 8.2 第一阶段召回

| 通道 | 作用 | 初始参数 |
|---|---|---|
| BM25 | 精确匹配料号、参数符号、寄存器、引脚和章节名称 | Top 50 |
| kNN | 召回含义相近但措辞不同的应用说明和约束 | `k=50`，`num_candidates=200~500` |
| RRF | 融合两路排名，规避 BM25 与向量分数量纲不同 | `window=50~100` |
| Rerank | 对融合候选进行高精度语义重排 | 输入 30~50，保留 8~12 |

BM25 字段加权基线：

```text
mpn^10
symbols^8
table_title^4
section_title^3
text^1
footnotes^1
```

以上参数仅作为第一版起点，最终必须基于专项评测集调优。

### 8.3 RRF

RRF 公式：

```text
RRF_score(d) = Σ 1 / (rank_constant + rank_i(d))
```

推荐起点：

```text
rank_constant = 60
```

实现优先级：

1. Elasticsearch 原生 RRF：过滤一致、一次请求、链路清晰；需要确认部署版本和许可证。
2. 自有 Retrieval Service：分别调用 BM25 和 kNN，再按 `chunk_id` 执行 RRF；实现简单、可控且可观测。
3. LlamaIndex `QueryFusionRetriever`：适合快速原型或多后端，但不建议成为生产核心检索链路。

## 9. Rerank 与上下文扩展

### 9.1 Rerank 输入

对于表格行，Rerank 输入建议组合为：

```text
section_title
+ table_title
+ column_headers
+ row_text
+ conditions
+ footnotes
+ applicable_mpn
```

对于普通段落，组合标题路径、当前正文和必要的父块摘要。

### 9.2 处理顺序

1. 对 RRF 融合后的 30~50 个候选执行本地 Rerank。
2. 保留最相关的 8~12 个证据单元。
3. 命中表格行时补齐列头、表名、脚注和 `applicable_mpn`。
4. 命中正文时补齐父章节标题、相邻块和关联图片说明。
5. 按文档版本、页码和元素顺序去重、排序后交给 LLM。

## 10. 答案生成与证据约束

LLM 只允许根据检索证据作答。数值型答案采用固定输出结构：

| 输出项 | 要求 |
|---|---|
| 结论 | 直接回答问题，明确是否可确定 |
| 参数值 | 数值、单位、Min/Typ/Max |
| 适用条件 | 电源、温度、负载、模式、封装等 |
| 参数类别 | Absolute Maximum、Recommended 或 Electrical Characteristics |
| 适用对象 | 完整 MPN、封装和温度等级 |
| 来源 | 文档名、Revision、页码、章节、表格或图号 |
| 证据 | 原文摘录及 bbox，可在 PDF.js 中高亮 |
| 风险提示 | 证据不足、版本冲突或图表估读时显式提示 |

示例：

> 在 VCC=1.8 V、TA=-40°C~125°C 条件下，VIH 最小值为 1.2 V。该值属于 Recommended Operating Conditions。来源：TPSxxxx Rev. D，第 17 页，Electrical Characteristics 表。

## 11. 针对器件手册全文信息类任务的解决方案

“总结整本器件手册并将关键参数整理到 Excel”以及“对比两份器件手册并输出参数对比 Excel”属于全文信息类任务。此类任务需要证明处理范围和遗漏范围，不能依赖一次 Top-K 检索，也不能将整本 Markdown 一次性塞给 LLM。系统应以文档目录为覆盖骨架，以章节分页读取保证完整性，以混合检索补查分散证据，并以带来源的结构化中间结果承接摘要、对比和 Excel 导出。

![器件手册全文信息类任务处理流程](./assets/full-document-information-task-flow.drawio.svg)

如图所示，两类任务共用文档身份确认、结果组装和 Excel 导出能力，中间根据结构化事实的可用性分流。无结构化参数库时通过章节遍历生成任务级临时事实；结构化参数可用时优先复用已审核事实，再用章节读取和 RAG 补齐描述性或未覆盖信息。两条路径最终都必须经过证据核验、确定性比较和覆盖检查。

### 11.1 一期：无结构化参数库

一期不建设永久参数库，但全文任务仍需在任务执行期间形成临时结构化事实，避免 LLM 直接从长文本生成最终 Excel。推荐流程如下：

1. **确认文档身份**：锁定 `document_id`、完整 MPN、Revision、文档类型和解析产物版本；双手册任务分别记录两份文档身份，不允许跨版本混合证据。
2. **建立覆盖计划**：调用目录接口获取章节树、表格和图片等元素统计。整本总结遍历全部有效章节；关键参数任务至少覆盖产品特性、Absolute Maximum Ratings、Recommended Operating Conditions、Electrical Characteristics、Pin Functions、Thermal Information、时序、封装与应用限制等相关章节。
3. **定义任务级 Schema**：根据器件类别和用户目标确定本次需要抽取的参数类别、标准参数名和输出列。该 Schema 只服务当前任务，不要求写入永久参数库。
4. **按章节 Map 抽取**：分页读取章节，分别产出章节摘要、临时参数事实、限制条件和 Evidence。混合检索用于补查跨章节说明、脚注、测试条件、适用型号和冲突项，不替代章节遍历。
5. **全局 Reduce**：执行参数名和单位归一化、Min/Typ/Max 对齐、条件绑定、重复事实合并及冲突检测；每个数值继续保留 `chunk_id`、页码、Revision 和原文定位。
6. **覆盖检查**：核对计划章节是否全部读取、分页是否完整、目标参数类别是否处理，并显式记录遗漏章节、解析异常和低置信度图表。
7. **确定性导出**：由程序根据结构化中间结果生成 Excel，LLM 只生成摘要和差异说明，不直接拼装工作簿或计算数值差异。

临时参数事实建议至少包含：

```text
canonical_name, original_name, symbol,
value_min, value_typ, value_max, unit, qualifier,
conditions, temperature_range, package, applicable_mpn,
document_id, document_revision, chunk_id, page,
confidence, status
```

单手册任务在 Reduce 阶段将章节摘要归并为整本摘要，并将关键参数按类别输出。双手册任务必须使用同一任务级 Schema 分别抽取两份手册，再按 `canonical_name + conditions + package + applicable_mpn` 对齐；比较结果应区分相同、不同、仅 A 存在、仅 B 存在、未说明、条件不同不可比和证据冲突，不能把“未给出”解释为零。

建议的 Excel 工作表如下：

| 任务 | 工作表 |
|---|---|
| 单手册总结 | `Document Info`、`Summary`、`Key Parameters`、`Pins`、`Evidence`、`Coverage and Warnings` |
| 双手册对比 | `Document Comparison`、`Parameter Comparison`、`Only in A`、`Only in B`、`Evidence`、`Coverage and Warnings` |

### 11.2 二期：已有结构化参数库

结构化参数库上线后，标准参数不必在每次全文任务中重新抽取。文档完成 RAG 入库后，系统异步抽取并保存版本化、带条件和证据的参数事实；查询时先判断结构化任务状态、Schema 覆盖、审核状态和文档版本，再决定是否使用。

推荐流程如下：

1. 根据 `document_id`、Revision、MPN、封装和 Schema 版本查询已审核或通过规则校验的结构化事实。
2. 单手册总结直接按参数类别聚合；双手册对比按标准参数键和适用条件对齐，并由确定性程序完成单位换算、范围比较和差异计算。
3. 对功能描述、设计建议、寄存器流程、图表以及 Schema 未覆盖内容，继续使用目录驱动的章节读取和混合检索补齐。
4. 对 Absolute Maximum Ratings 等高风险事实回查原始 Evidence；条件缺失、版本冲突或事实状态为 `partial`、`failed`、`stale` 时，回退一期流程。
5. 合并结构化事实、章节摘要、证据和覆盖信息，由确定性导出程序生成 Excel。

结构化参数库的价值不仅是降低延迟，更重要的是复用抽取结果、统一参数名称和单位、支持精确过滤及批量比较。它不能替代全文读取和混合检索：描述性信息、复杂步骤、特殊脚注、曲线和新增参数仍由 RAG 路径覆盖。两条路径应长期并行，高风险结论采用“结构化事实 + RAG 原文核验 + 确定性规则”。

### 11.3 统一质量与输出约束

- 每个关键参数必须同时保留数值、单位、Min/Typ/Max、测试条件、适用型号、Revision 和 Evidence。
- 双手册比较必须先独立抽取、再标准化对齐，不让某一份手册单方面定义比较维度。
- Excel 中的计算列和比较状态由确定性代码产生，并保留到原始页码或 Evidence 的引用。
- 输出必须报告 `processed_sections`、`omitted_sections`、解析异常和结构化 Schema 覆盖范围，不能在未完整遍历时宣称已总结全文。
- 全文任务应采用异步任务、分页续读和断点恢复机制，并设置最大章节读取量、模型调用预算和超时限制。

## 12. LlamaIndex 的定位

LlamaIndex 与 Elasticsearch 不属于同一层级：

- Elasticsearch 是检索引擎和证据底座；
- LlamaIndex 是 RAG/Agent 编排框架。

当前阶段不建议通过 LlamaIndex 分别创建 BM25 Retriever 和 Vector Retriever，再把 Elasticsearch 仅作为普通向量存储。

| 场景 | 是否建议使用 LlamaIndex |
|---|---|
| 单轮器件手册问答 | 非必需，FastAPI + Elasticsearch Client 更直接 |
| BM25 + kNN + RRF | 优先由 Elasticsearch 或 Retrieval Service 完成 |
| 查询分解 | 可使用，例如先查供电条件，再判断接口兼容性 |
| 多工具调用 | 可使用，例如同时查询手册、BOM、原理图和规则库 |
| 复杂 Agent 工作流 | 可作为编排层，但检索接口保持独立 |

建议将 Retrieval Service 设计成独立接口。无论上层使用自研应用、LlamaIndex 还是其他 Agent 框架，都复用同一套可观测、可评测的检索逻辑。

## 13. 服务设计

| 服务 | 主要接口 | 职责 |
|---|---|---|
| Document Service | `ingest` / `status` / `reindex` | 文档入库、版本管理、解析任务 |
| Embedding Service | `embed/query` / `embed/batch` | 本地向量生成 |
| Retrieval Service | `search` / `evidence` | 查询解析、ES 召回、RRF、上下文扩展 |
| Rerank Service | `rerank` | 候选精排 |
| QA Service | `ask` / `stream` | 提示词、答案生成和引用绑定 |
| Evaluation Service | `run` / `report` | 离线评测、回归和参数对比 |

推荐的检索响应：

```json
{
  "query": "TPS5430 的 EN 高电平阈值最小值是多少？",
  "parsed_query": {
    "mpn": "TPS5430",
    "symbols": ["EN", "VIH"]
  },
  "evidence": [
    {
      "chunk_id": "...",
      "document_id": "...",
      "revision": "Rev. E",
      "page": 12,
      "bbox": [70, 220, 530, 410],
      "bm25_rank": 1,
      "vector_rank": 5,
      "rrf_score": 0.0307,
      "rerank_score": 0.982,
      "text": "..."
    }
  ]
}
```

各阶段候选及分数应保留在调试日志或评测结果中，便于判断问题来自解析、召回、融合、精排还是生成。

### 13.1 MCP 工具面

MCP 是面向独立 Agent 的适配层，不复制核心服务逻辑。一期发布 8 个工具：

| 分类 | 工具 |
|---|---|
| 文档生命周期 | `resolve_datasheet`、`ingest_datasheet`、`get_ingestion_status` |
| 局部证据 | `search_evidence`、`get_evidence` |
| 全文读取 | `get_document_outline`、`read_document_sections`、`get_document_artifact` |

目录响应提供元素数量，章节响应提供带类型的内容块，因此不再单独发布 `list_section_elements`。`ask_datasheet` 与独立 Agent 的答案生成职责重复，只保留 REST 基线接口。`get_structured_parameters` 待二期结构化参数能力通过评测后再发布。

MCP 运行时通过 `tools/list` 发现工具；设计期的版本化契约见 [`doc/mcp-tools.yaml`](./mcp-tools.yaml)，由 Python 接口自动导出，作为 Mock Server 和契约测试的输入。

## 14. 评测方案

### 14.1 测试集构成

- 选择 30~50 份不同厂商、器件类型和版式的真实手册；
- 首期构建 100~200 个问题；
- 覆盖参数查询、约束判断、引脚说明、应用建议、跨页表格和图表问题；
- 加入相似型号、多 Revision、无答案和冲突答案等对抗样本；
- 每个问题标注 `document_id`、`page`、`element_id`、标准答案和必要条件。

### 14.2 指标

| 层级 | 指标 | 说明 |
|---|---|---|
| 解析 | 表格结构及阅读顺序正确率 | 检查表头、行列、脚注和跨页关系 |
| 召回 | Recall@5 / @10 / @50 | 标准证据是否进入候选集合 |
| 排序 | MRR、nDCG@10 | 正确证据的排名质量 |
| 答案 | Exact Match / 数值容差 | 值、单位和换算是否正确 |
| 条件 | Condition Completeness | 测试条件和 Min/Typ/Max 是否完整 |
| 引用 | Citation Precision | 引用页面是否真实支持结论 |
| 安全 | Abstention Accuracy | 无答案或冲突时是否正确拒答 |
| 性能 | P50/P95 延迟、吞吐 | 分解检索、Rerank 和生成耗时 |

### 14.3 必做消融实验

1. BM25 only、Vector only、BM25 + Vector + RRF。
2. 有/无 MPN 强过滤。
3. 有/无本地 Rerank。
4. 固定 token 切块与结构化切块。
5. 表格行裸文本与“表名 + 表头 + 行 + 脚注”增强文本。
6. Rerank 前扩展与 Rerank 后扩展。

## 15. 实施计划

| 阶段 | 建议周期 | 主要工作 | 交付物 |
|---|---:|---|---|
| 阶段 0：基线 | 1 周 | 选择 30~50 份手册，构建 100~200 个问题及证据标注 | 评测集、基线报告 |
| 阶段 1：检索 MVP | 2 周 | MinerU 规范化、ES Mapping、BM25/kNN、应用层 RRF | Retrieval API、检索评测 |
| 阶段 2：问答闭环 | 2 周 | 接入 Rerank、上下文扩展、引用与 PDF 高亮 | 问答服务、演示界面 |
| 阶段 3：质量提升 | 2~4 周 | 查询路由、型号/版本冲突、图表视觉核验、回归测试 | 质量报告、上线候选 |
| 阶段 4：评审扩展 | 持续 | 高价值参数结构化、规则引擎、原理图/BOM 接入 | 评审规则与参数 API |

## 16. 风险与应对

| 风险 | 表现 | 应对措施 |
|---|---|---|
| 表格解析错误 | Min/Typ/Max 或条件列错位 | 保存 bbox；抽样核验；低置信度时调用 VLM |
| 相似型号串扰 | 返回同系列其他型号参数 | MPN filter、`applicable_mpn`、版本隔离 |
| 脚注遗漏 | 数值正确但条件错误 | 表格行强制继承脚注，答案模板校验条件 |
| RRF 能力受限 | ES 版本或许可证不支持 | Retrieval Service 中实现 RRF |
| Rerank 延迟 | 候选较多导致 P95 上升 | 控制候选数、批量接口、缓存热门查询 |
| LLM 幻觉 | 补充证据中不存在的信息 | 证据约束、引用验证、无证据拒答 |
| 版本冲突 | 新旧手册混合回答 | `document_id` 隔离、默认最新版本、展示 Revision |

## 17. 一期验收标准

- 所有答案能够返回文档 Revision、页码和至少一个证据单元；
- 标准问题集 Recall@10 达到项目设定门槛，并显著高于 Vector-only 基线；
- 参数类问题不允许遗漏单位，Min/Typ/Max 和条件完整率单独统计；
- 相似型号、多 Revision 和无答案用例通过专项测试；
- 检索链路能够输出 BM25、kNN、RRF 与 Rerank 各阶段候选；
- 文档更新后可按 `document_id` 重建索引，不影响其他器件手册。

## 18. 二期：结构化参数与原理图评审

对于原理图评审中的高频参数，不应每次都依赖文档问答。二期将高价值表格抽取为带条件的结构化事实：

```json
{
  "mpn": "TPSxxxx",
  "parameter": "input_high_voltage",
  "symbol": "VIH",
  "value_min": 1.2,
  "value_typ": null,
  "value_max": null,
  "unit": "V",
  "conditions": {
    "vcc": "1.8 V",
    "temperature": "-40°C to 125°C"
  },
  "category": "recommended_operating_condition",
  "source_page": 17,
  "source_table": "Electrical Characteristics",
  "source_bbox": [72, 210, 530, 412],
  "confidence": 0.97
}
```

原理图评审时：

1. 从原理图、网表或 BOM 中提取设计条件；
2. 从结构化参数库查询器件边界；
3. 使用确定性规则完成电压、电流、时序和容差判断；
4. 使用文档 RAG 补充应用解释、脚注和证据；
5. 输出问题、证据、风险等级和修改建议。

## 19. 最终技术决策

一期采用以下主链路：

```text
MinerU Layout+
→ Elasticsearch BM25/kNN
→ RRF
→ 本地 Rerank
→ 上下文扩展
→ LLM 证据回答
```

Elasticsearch 是检索与证据底座；自有 Retrieval Service 封装查询解析、融合与扩展。LlamaIndex 暂不进入核心链路，待出现查询分解、多知识源和多工具编排需求后，以可替换的上层组件引入。

## 附录 A：推荐参数基线

| 参数 | 初始值 | 说明 |
|---|---:|---|
| BM25 TopK | 50 | 保证技术符号和精确关键词召回 |
| kNN k | 50 | 语义候选数量 |
| `num_candidates` | 200~500 | 按数据量与延迟调节 |
| RRF window | 50~100 | 融合候选窗口 |
| `rank_constant` | 60 | 无标注数据时的稳健起点 |
| Rerank input | 30~50 | 批量调用本地服务 |
| 最终证据 | 8~12 | 生成前执行父块和完整表格扩展 |
| Embedding 输入 | 增强后的检索文本 | 表格包含表名、表头、当前行和脚注 |

## 附录 B：参考资料

- [Elasticsearch Hybrid Search](https://www.elastic.co/docs/solutions/search/hybrid-search)
- [Elasticsearch RRF Retriever](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/retrievers/rrf-retriever)
- [Elasticsearch Semantic Reranking](https://www.elastic.co/docs/solutions/search/ranking/semantic-reranking)
- [MinerU 官方文档](https://opendatalab.github.io/MinerU/)
- [RAGFlow 官方文档](https://ragflow.io/docs/)
