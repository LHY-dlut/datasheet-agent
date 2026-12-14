# Datasheet Agent

12月11日最新[广覆盖回归与上线前验收](reports/acceptance/company-release-2026-12-11/README.md)
区分模型质量、工程链路与公司现场；公司合并/部署见[本次补充指南](doc/合并交接/2026-12-11-公司上线验证与变更补充.md)。

公司侧接手与合并请先阅读[12月1日至12月10日交接指南](doc/合并交接/2026-12-10-公司AI接手与合并指南.md)，
其中包含源码锚点、完整差异清单、问题/代码位置、yj参数抽取、新Skill、合并顺序和现场验证要求。

面向DeepSeek Harness的“器件手册解读”Skill位于
[.agents/skills/datasheet-reader](.agents/skills/datasheet-reader/SKILL.md)，仅通过REST调用本服务，
覆盖物料代码/上传两种入口，以及局部问答、章节/全文阅读、参数抽取和多手册比较。
公司安装方法、环境变量与待验收项见[安装说明](.agents/skills/datasheet-reader/references/install.md)。
已补齐与同事yj文档对齐的[参数抽取专项参考](.agents/skills/datasheet-reader/references/parameters.md)，
并完成两册真实模型抽取、缓存与引用的小范围[链路验证](reports/skills/extraction-smoke-2026-12-10/README.md)。
在本项目目录启动Harness即可通过默认项目技能目录发现；其他项目可安装完整目录包。

```bash
uv run python deployment/export_skill_openapi.py --check
uv run python deployment/package_datasheet_skill.py /tmp/datasheet-reader.zip
```

包内脚本仅需Python3.10+标准库，无需安装项目依赖；配置应用地址后按Skill文档执行。
Skill包完成及REST验证不等同于130服务器部署或公司Harness触发已验收。

已集成同事 yj 的[参数抽取模块](doc/参数抽取实现合入说明--yj.md)，来源
`JIEpr0/datasheet-agent@64912d9`（抽取实现至`7a71d48`）。提供6套模板、29个标准参数、
自由参数名抽取、条件/单位归一化、原文证据及版本缓存。集成范围和兼容修复见
[合入记录](doc/参数抽取集成验证.md)。

安装继续使用 `uv sync --frozen`，环境和数据库沿用下文及`.env.example`。
服务启动自动创建抽取任务/事实表，无需删除已有数据。复用`DATASHEET_LLM_*`，启动不调用模型；
无LLM配置仍可读取模板，首次抽取需要配置模型。示例：

```bash
curl http://127.0.0.1:8000/v1/parameter-profiles
curl -X POST http://127.0.0.1:8000/v1/parameter-extractions \
  -H 'Content-Type: application/json' \
  -d '{"document_ids":["<ready-document-id>"],"parameter_keys":["voh","vol"],"wait":false}'
curl http://127.0.0.1:8000/v1/parameter-extractions/<job_id>
```

新MCP工具`extract_datasheet_parameters`支持提交及按job_id轮询，工具数由8变9。
原Review四个检索/阅读工具白名单保持原状；普通Chat可看到新增工具，重新评测需记录工具契约版本。
同版本内置参数支持持久化缓存；目标型号限定及自定义规格暂按请求抽取，不复用键不完整的通用缓存。
同步等待超时后继续轮询同一个job_id，避免重复提交。正常关停标记未完成任务失败；
进程强杀/机器掉电后的自动任务恢复尚不支持，不能把持久化记录理解为持久化执行队列。

器件手册证据问答服务。已实现 PDF 入库、MinerU 解析、结构化切块、Elasticsearch
混合检索、Xinference 重排和通过 Agent 工具调用完成的手册问答，以及 Evidence 详情、文档目录与
章节分页读取接口。阶段 3～5 统一使用 LlamaIndex
的 `TextNode`、`BaseRetriever` 和 Node Postprocessor；答案由 `agent/chat.py` 的 Agent 生成。

内部 gold20 拆分后的固定49题诊断、75题范围及缺件审查见
[内部单册诊断报告](reports/agent/internal49-current-2026-12-09/README.md)。
当前75个候选尚未完成原件/参考终审，不作为正式75题成绩。

可选单手册字段计划、完整性核验与后续子图并行设计见
[字段工作流与子图设计](doc/复杂问题字段工作流与子图并行设计.md)。
设置 `DATASHEET_FIELD_WORKFLOW_ENABLED=true` 可对明确单册ID启用试验路径；默认关闭。
复用原Chat入口和既有MCP，提供原文回填及缺项展示。明确单册ID且启用字段工作流时，可设置
`DATASHEET_FIELD_WORKFLOW_CONCURRENCY=2` 使用独立字段子图。
原理图评审入口支持 `DATASHEET_REVIEW_DOCUMENT_CONCURRENCY=2`，每册独立查证后汇总。两个并发配置均默认1。
设置 `DATASHEET_REVIEW_PLANNING_ENABLED=1` 可试用按册必答项计划、证据组查证与已完成结果保留。
该计划路径默认关闭：常规多册和q017尚有未解决的证据读取/电气覆盖问题，不能根据单册收益直接推广。
同一器件代码下对各册提出相同问题时，规划只返回一份问题模板，程序为每册展开独立ID和依赖，
减少重复规划输出；各册事实、证据和执行额度仍隔离。不同问题或跨册推导继续使用逐册明确计划。
多册路径在每册内部按已就绪的依赖层合并查证，关键前置项在剩余额度内至少分配4次工具/模型调用，
并预留完整原文读取；各层共用本册截止时间与总额度。单册字段并行仍按证据组执行。
请求内复用完整原文，模型与工具调用分别受查证/收尾截止时间约束。
计划只保留真正决定业务分支的硬依赖，独立事实可附适用条件返回。明确要求的跨册推导单独绑定
前提任务与引用；同单位、同口径区间交集由程序计算，定性比较使用有界模型调用。
明确的Min/Max或单一区间直接从已查证事实生成操作数，不额外调用模型抄写；
无法唯一定位的表达再进入有界归纳。推导记录保存操作数、引文和程序/模型路径。
数值与单位需能在来源事实中定位，条件是否语义可比仍需查证，不能把格式验证视为正确性证明。
`DATASHEET_REVIEW_PLANNING_ENABLED=0` 沿用逐册查证路径；原Chat入口不受这个开关影响。
首轮开发小样及退步记录见[字段工作流试验报告](reports/agent/internal-fields-pilot-2026-12-09/README.md)。
固定语料的逐题回归可使用 `deployment/evaluate_workflow_case.py`：先 `uv sync --frozen`，
通过未跟踪的 `.env` 配置现有LLM/MCP依赖，再执行：

```bash
uv run python deployment/evaluate_workflow_case.py \
  --input reports/agent/workflow-convergence-2026-12-09/input.json \
  --case M03 --arm after --commit <实际源码提交> \
  --mcp http://127.0.0.1:8006 --output /tmp/M03-after.json
```

脚本先核对文档SHA和块数，拒绝覆盖已有结果。比较两个源码版本时使用两个独立进程和同一输入，
复杂题两侧均启用字段路径，M题两侧均重新查证；它与历史“固定查证结果仅比较合成”的实验口径不同。
原理图评审场景的验证、逐册结果及料号来源复核见
[场景验证报告](reports/agent/schematic-review-followup/README.md)。
[本轮完整对照](reports/agent/workflow-convergence-2026-12-09/README.md)已完成24题与q017的50条记录。
复杂单册字段图有明确收益；多册仍有读取缺口，q017电气覆盖未达标，因此新多册计划保持显式启用。
当前同6题第二版为3 pass / 1 partial / 2 fail，存在适用性阻断和耗时开销，质量准入未通过。

## 代码架构

项目采用“HTTP 接口层 → 应用服务层 → 领域模型与基础设施适配层”的组织方式。
`main.py` 是组合根，负责读取配置、创建 PostgreSQL 连接池、外部客户端和应用服务，并将服务挂载到
`app.state`；业务模块不自行创建外部连接。

```text
                         FastAPI / api
                 请求校验、鉴权上下文、错误转换
                                  │
          ┌───────────────────────┼───────────────────────┐
          ▼                       ▼                       ▼
  IngestionService        RetrievalService       ReadingService
  上传、解析与状态机       检索与重排          证据、目录与章节
          │                       │                       │
          ▼                       ▼                       ▼
  DocumentPipeline        HybridRetriever       ChunkCatalog + Repository
  规范化、向量化、索引     BM25 + kNN + RRF       PostgreSQL 索引 + chunks.jsonl
          │                       │                       │
          └───────────┬───────────┴───────────────┬───────┘
                      ▼                           ▼
              domain 领域模型              adapters 外部适配器
              Document / Chunk       MinerU / ES / Xinference / SRM / SSO
```

依赖方向从 API 指向应用服务，再指向领域模型、持久化组件和外部适配器。
`api` 不包含解析、检索或证据组装逻辑；`adapters` 封装外部协议；`domain` 提供跨流程共享的
`Document`、`Chunk`、`Evidence` 和 `Answer` 数据契约。离线评测通过公开服务契约复用检索与
问答能力，不参与在线请求链路。

SRM 手册获取与入库由 `datasheets` module 统一编排。REST 和 MCP 是两个 adapter，
通过同一 interface 查询候选、选择 PDF、下载并提交入库；认证上下文由各入口提供。
候选保留非 PDF 附件，但仅 PDF 可入库，指定文件名采用精确匹配；多个匹配要求用户选择。
入库结果表示已受理或复用已有文档，不等待解析完成。失败分类集中在共享 implementation：
鉴权失败、文件字节或页数超限、无效 PDF、依赖不可用分别映射到各协议对应的错误。
这一 seam 让筛选与失败规则具有 locality，两个调用方共享 implementation 带来 leverage。
领域术语见 [GLOSSARY.md](GLOSSARY.md)。

### 启动与能力装配

`datasheet_agent.main:create_app()` 根据配置增量装配能力：

- PostgreSQL `DocumentRepository`、`ChunkCatalog` 和 `ReadingService` 始终初始化。
- 配置 SRM 地址后创建 `SRMClient`；开发环境还可创建本机 UDS SSO 客户端。
- 同时配置 Elasticsearch 和 Embedding 后创建 `DocumentPipeline`。
- 在索引能力基础上配置 Rerank 后创建 `RetrievalService`，检索不依赖 LLM。
- 配置 MinerU 后创建 `IngestionService`，并把 `DocumentPipeline` 作为下游处理器接入。
- Agent 可由独立 LangGraph Server 承载，原生管理线程、运行、checkpoint、流式输出和中断。
  `/v1/ask` 首次请求时懒加载同一个 Agent 构建逻辑，执行独立单轮问答。
  Agent 只通过 MCP 获取知识库内容，不直接访问知识库数据库、检索器或产物目录。

PostgreSQL 是启动必需依赖，连接失败时启动报错。其他外部服务未配置时，FastAPI 应用仍可
启动；依赖该服务的上传、检索、问答或
SRM 接口会报告能力不可用。Evidence、目录和章节读取链只依赖 PostgreSQL 与本地
`chunks.jsonl`，不依赖 MinerU、Elasticsearch、Embedding、Rerank 或 LLM。

### 核心数据流

PDF 上传与 SRM 入库共用同一状态机：

```text
POST /v1/documents ─┐
                    ├─> IngestionService
SRM 查询与 PDF 下载 ┘      │
                           ├─ 校验 PDF、计算 SHA-256、物理去重
                           ├─ DocumentStorage 缓存原件
                           ├─ MinerUClient 异步解析并保存 Markdown/JSON/图片
                           └─ DocumentPipeline
                                  ├─ DatasheetNormalizer 结构化切块
                                  ├─ XinferenceClient 生成 Embedding
                                  └─ ElasticsearchChunkStore 写入版本索引
                                         └─ 文档状态变为 ready
```

检索提供证据工具，Agent 自行决定查询与阅读步骤：

```text
POST /v1/search 或 /v1/search:batch
  └─ RetrievalService
       └─ HybridRetriever
            ├─ Elasticsearch BM25
            ├─ Elasticsearch kNN（查询向量由 Xinference 生成）
            └─ 应用层加权 RRF 融合
                 └─ 可选 Xinference Rerank ─> Evidence 列表

POST /v1/ask
  └─ agent/chat.py 的 Agent
       ├─ MCP 检索与阅读工具（search_evidence 等）
       └─ 最终回答文本 ─> {answer}
```

读取链直接访问持久化产物，与在线检索链解耦：

```text
GET  /v1/evidence/{chunk_id}             ─┐
GET  /v1/documents/{id}/outline           ├─> ReadingService
POST /v1/documents/{id}/sections:read    ─┘      ├─ DocumentRepository：文档元数据
                                                  ├─ ChunkCatalog：偏移、章节树、游标
                                                  └─ chunks.jsonl：原始 Chunk 内容
```

`ChunkCatalog` 在 PostgreSQL 中持久化 Chunk 字节偏移和章节目录，读取单条 Evidence 时无需扫描
整个产物。分页游标绑定文档、查询条件与 `artifact_version`；`chunks.jsonl` 内容变化后，
旧游标会失效。

### 源码目录

```text
src/datasheet_agent/
├── main.py             # REST/MCP 组合根、共享生命周期与依赖装配
├── database.py         # PostgreSQL 连接池
├── config.py           # DATASHEET_ 环境配置及校验
├── domain/             # Document、Chunk、Evidence、Answer 等领域模型
├── api/                # REST 路由、请求响应模型和领域错误映射
├── datasheets/         # REST/MCP 共用的候选查询、PDF 选择与下载入库规则
├── ingestion/          # 上传状态机、PostgreSQL 文档仓库、文件存储与 legacy 导入
├── normalization/      # MinerU 产物规范化、表格感知切块和检索文本增强
├── indexing/           # 规范化、Embedding、ES 写入和单文档重建编排
├── retrieval/          # BM25/kNN/RRF 混合召回、批量检索和 Rerank
├── agent/              # create_agent + MCPAdapter 简易工具调用 Agent
├── reading/            # Chunk 目录、Evidence 展开、目录和章节分页读取
├── mcp/                # FastMCP Server、Python 接口、YAML 导出和受控资源
├── adapters/           # MinerU、Elasticsearch、Xinference、SRM、SSO 和健康探测
├── evaluation/         # 黄金集加载、指标、LLM Judge、评测运行和权重扫描
├── errors.py           # 统一应用错误及 FastAPI 错误处理器
├── observability.py    # 结构化日志与请求日志
└── healthcheck.py      # 独立依赖健康检查命令
```

结构化参数库仍属于后续目标，不在上述在线模块与依赖链中。

## 环境

PDF合并数值列校正复用Poppler的原文坐标定位，Docker镜像已包含`poppler-utils`。
裸机Ubuntu部署安装`sudo apt-get install poppler-utils`，用`pdftohtml -v`确认可用；
无新增Python依赖。只在原PDF的行锚、表头和数值位置唯一且未超出原colspan时校正，
不把所有跨列数值改成Max。缺工具、扫描PDF无原文或位置不唯一时保留原解析并记录日志，
不应据此宣称该表列属性已经核验通过。原始PDF/HTML保持不变，新分块才应用校正。

- Python 3.10+
- uv

## Docker Compose 部署（推荐）

`docker-compose-base.yaml` 定义 PostgreSQL 17.11、Elasticsearch 8.19.22、端口和具名卷。
`docker-compose.yaml` 通过 `include` 引入公共依赖，再定义主业务服务。需要 Docker Compose
2.20.0 或更新版本；本地调试与完整部署共用依赖定义。
REST 与 MCP 在同一进程运行，共享仓库、连接池和入库/索引后台任务。
MinerU、Embedding、Rerank、LLM 和 SRM 继续使用现有服务，不在本 Compose 中部署。

新检出项目先复制配置；已有 `.env` 时保留原文件，只补充 `POSTGRES_PASSWORD`：

```bash
cp .env.example .env
# 编辑 .env，设置 POSTGRES_PASSWORD 和现有解析/模型服务地址
# Linux 宿主机设置 Elasticsearch 所需内核参数（已有更高值时无需修改）
sudo sysctl -w vm.max_map_count=1048576
docker compose up -d --build
```

Elasticsearch 分配 2 GiB 容器内存和 1 GiB JVM 堆；宿主机建议至少预留 4 GiB
可用内存给本部署。镜像构建使用公开 PyPI 锁定依赖，不复制 `.env`、测试数据或运行产物。

默认访问地址：

- REST：`http://127.0.0.1:8001/v1/`，OpenAPI：`http://127.0.0.1:8001/docs`。
- MCP：`http://127.0.0.1:8001/mcp`，使用 Streamable HTTP。
- `/health/live`：仅检查主进程，供 Docker 健康检查使用。
- `/health/ready`：检查 PostgreSQL 和 Elasticsearch；未就绪返回 503。
- `/health`：报告存储及外部解析/模型服务状态。存储就绪不代表外部模型已配置可用。

可用 `DATASHEET_HTTP_PORT` 修改宿主机端口，用 `DATASHEET_BIND_ADDRESS` 修改监听地址。
PostgreSQL 和 Elasticsearch 在两种运行方式中都发布宿主机端口，默认仅绑定
`127.0.0.1:5432` 和 `127.0.0.1:9200`，监听地址由 `DATASHEET_BIND_ADDRESS` 控制。
容器中的主服务使用内部服务地址，本地主服务使用本机端口。
Elasticsearch 在内部网络关闭认证。主服务按 production 环境运行，调用 SRM 的 REST/MCP
接口须传入 `coclaw-empno`、`coclaw-token`，不会访问宿主机 UDS。
容器配置中的 `127.0.0.1` 指向容器自身，外部模型和 MinerU 请配置为容器能访问的地址。

若使用另一个配置文件，在该文件中设置 `DATASHEET_ENV_FILE` 为其路径，再运行
`docker compose --env-file <配置文件> up -d --build`。Compose 固定覆盖主服务的数据库、
ES、文件目录和 Agent MCP 地址，其他配置通过环境变量传入。
数据库密码通过 `PGPASSWORD` 传给 libpq，密码包含 `@`、`:` 等字符时也无需 URL 编码。

### 具名卷与生命周期

| 卷键 | 容器目录 | 保存内容 |
|---|---|---|
| `datasheet-files` | `/data` | 源 PDF、解析 ZIP、Markdown、JSON、图片和分块文件 |
| `postgres-data` | `/var/lib/postgresql/data` | 元数据、任务、别名和章节目录 |
| `elasticsearch-data` | `/usr/share/elasticsearch/data` | 检索索引 |

所有数据均使用 Docker 具名卷，没有宿主机目录绑定挂载。默认项目名为 `datasheet-agent`，
实际卷名自动加此前缀；`docker compose -p <项目名>` 可创建独立部署。

```bash
docker compose ps
docker compose logs -f app
docker compose down                 # 停止并删除容器，保留具名卷
docker compose up -d               # 使用已有具名卷恢复
```

`docker compose down -v` 会删除此部署的数据卷，仅在明确需要清空数据时使用。
本次采用新数据库和数据卷，从原始 PDF 重新入库；旧 SQLite 和外部 ES 不自动迁移或删除。
需要完整检索时，配置 `.env.example` 中的 Embedding 和 Rerank 参数；`/v1/ask` 还需 LLM。

### 备份与恢复

数据库与文件一起备份。先停止 app，避免任务更新时形成不一致备份；下列命令通过
标准输入输出导出文件，不使用绑定挂载：

```bash
docker compose stop app
docker compose exec -T postgres pg_dump -U datasheet -d datasheet -Fc > metadata.dump
docker compose run --rm -T --no-deps app tar -C /data -czf - . > datasheet-files.tar.gz
docker compose start app
```

恢复到同版本、已启动 PostgreSQL 的部署时，保持 app 停止，并仅向目标部署的空文件卷恢复：

```bash
docker compose exec -T postgres pg_restore -U datasheet -d datasheet --clean --if-exists < metadata.dump
docker compose run --rm -T --no-deps app tar -C /data -xzf - < datasheet-files.tar.gz
docker compose start app
```

ES 索引是可重建数据；恢复数据库和解析产物后，通过
`POST /v1/documents/{document_id}/reindex` 为各文档重建索引。文件目录固定为 `/data`，
数据库中的产物路径与具名卷内容保持一致。

## 本地安装与运行

本地调试时可以只启动依赖服务，主服务通过 `uv` 或 IDE 运行：

```bash
docker compose -f docker-compose-base.yaml up -d --wait
```

该命令只启动 PostgreSQL 和 Elasticsearch，不构建或启动 app。两份文件的默认项目名
均为 `datasheet-agent`，因此依赖容器和具名卷可复用。

本地主服务的文件位于 `runtime/datasheet-agent`，容器主服务的文件位于 `/data`；数据库
保存具体文件路径，依赖复用不会自动共享这两处文件。切换主服务运行方式时，应确保目标
进程能访问已有文档路径；也可用 `-p <项目名>` 指定独立依赖实例，并调整端口和连接地址。
同一套依赖只运行一个主业务进程，避免后台任务重复处理。
若之前启动过容器中的 app，先执行 `docker compose stop app`，再运行本地主服务。

在现有 `.env` 中设置本地连接地址，保留 MinerU 和模型服务配置：

```dotenv
DATASHEET_ENVIRONMENT=development
DATASHEET_DATABASE_URL=postgresql://datasheet:你的数据库密码@127.0.0.1:5432/datasheet
DATASHEET_ELASTICSEARCH_URL=http://127.0.0.1:9200
DATASHEET_ELASTICSEARCH_USERNAME=
DATASHEET_ELASTICSEARCH_PASSWORD=
DATASHEET_AGENT_MCP_URL=http://127.0.0.1:8001/mcp
```

数据库密码须与 `POSTGRES_PASSWORD` 一致；连接 URL 中的特殊字符需要百分号编码。
配置 `DATASHEET_AGENT_MCP_URL` 后，`/v1/ask` 会使用本地 HTTP MCP，共享已有后台任务。
端口冲突时可设置 `DATASHEET_POSTGRES_PORT`、`DATASHEET_ELASTICSEARCH_PORT`，并同步
修改上述连接地址；修改主服务端口时也需同步更新 MCP 地址。

```bash
uv sync --dev
uv run datasheet-agent
```

停止本地依赖并保留数据卷：

```bash
docker compose -f docker-compose-base.yaml down
```

默认监听 `http://127.0.0.1:8001`，健康接口为：

```bash
curl http://127.0.0.1:8001/health
```

主服务同时提供 `/mcp`。独立 MCP 命令默认使用 stdio，适合由 Agent 客户端作为子进程启动：

```bash
uv run datasheet-agent-mcp
```

如需独立运行 MCP，也可使用另一个端口（不要与统一主服务连接同一数据库同时启动后台任务）：

```bash
uv run datasheet-agent-mcp --transport streamable-http --host 127.0.0.1 --port 8002
```

HTTP MCP 地址为 `http://127.0.0.1:8002/mcp`。调用 SRM 工具时优先使用
`coclaw-empno` 和 `coclaw-token` 请求头，可选 `coclaw-appcode`；前两个必须成对传递。
`development` 环境下，HTTP 和 stdio 在未携带身份时先读取凭据环境变量，再尝试本地 SSO。
`test` / `production` 环境下，HTTP 仍要求显式身份请求头。

`DATASHEET_ENVIRONMENT` 是服务运行环境配置，默认 `development`，也可设置为 `test` 或
`production`。可以在项目根目录 `.env` 中配置（环境变量优先于 `.env`）：

```dotenv
DATASHEET_ENVIRONMENT=development
DATASHEET_LOCAL_SSO_URL=https://127.0.0.1:19996/requestToken?appId=1000000000
DATASHEET_LOCAL_SSO_TIMEOUT_SECONDS=5
```

本地 SSO 客户端是服务内自动创建的 HTTP 调用对象，无需另行启动或注册；它会向上述
URL 获取当前本机登录用户的工号和 token。提供该接口的 UDS/SSO 服务需要在 MCP 服务
所在机器上运行，`127.0.0.1` 指向 MCP 进程所在机器；容器中则指向容器本身。

MCP 使用独立 FastMCP 4；8 个工具的输入由 Python 函数签名和严格类型定义，
输出由 Pydantic DTO 定义，运行时不读取 YAML。SDK v2 客户端使用 `httpx2`，其余 REST
调用继续使用 `httpx`。工具名称、参数、业务结果和错误格式保持兼容。

当前锁定 FastMCP 4.0.11 / MCP SDK 2.3.0，服务支持新版 `2026-07-28` 协议，以及
`2025-11-25` 等旧版握手协议。现有 Agent 使用 SDK 握手客户端；新客户端可自动协商新版
协议。认证在每次请求读取，知识库资源在服务生命周期内共享，不依赖 MCP 会话状态。

`doc/mcp-tools.yaml` 是自动导出的接口快照，提交到 Git，禁止手工修改工具 Schema：

```bash
uv run datasheet-agent-mcp-export
uv run datasheet-agent-mcp-export --check
```

CI 检查 YAML 与 Python 接口一致性。按照现有契约约定，导出文件的顶层元信息原样保留；
其中 `mcpProtocolRevision` 保留原值，不表示服务只支持该协议。实际协议支持范围以上述
说明与传输测试为准。

### LangGraph Agent 与官方 UI

Agent 按 MCP 实际工具 Schema 在调用前校验参数。参数错误以工具反馈交给模型纠正，
每个用户问题最多两轮；同一批并行调用的错误算一轮。初次错误和两轮纠正均失败时终止，
`/v1/ask` 沿用 502 失败响应。网络、鉴权和其他异常继续向上传递。

Agent 仿照 `agent_demo.py`，使用 `MCPAdapter` 加载知识库工具、
`init_chat_model` 连接模型、`create_agent` 完成工具调用和回答。
LangGraph Server 管理会话、checkpoint、流式输出和取消，Graph ID 为 `datasheet_agent`。

需要 Python 3.11+、Node.js、pnpm、git、uv，以及 `.env` 中的
`DATASHEET_LLM_URL`、`DATASHEET_LLM_MODEL`、`DATASHEET_LLM_API_KEY` 和已有知识库依赖配置。
在两个终端分别运行：

```bash
./start_agent.sh                 # Agent 后端，默认 http://127.0.0.1:2024
./scripts/start_chat_ui.sh       # 仅前端，默认 http://localhost:3000
```

两个脚本独立运行，Ctrl+C 只停止对应服务。后端默认通过 stdio 启动知识库 MCP，
无需另行启动 FastAPI 或 HTTP MCP。需要知识库 REST API 时单独运行 `uv run datasheet-agent`。
也可配置 `DATASHEET_AGENT_MCP_URL` 连接已启动的远程 HTTP MCP。
模型和知识库依赖仍由现有 `.env` 配置读取，认证仍由 MCP 服务处理。

前端使用官方 [agent-chat-ui](https://github.com/langchain-ai/agent-chat-ui)，固定 commit
`28cfb43a62b7179ed4065dd761e16ece8c29d983`，首次启动下载到 `runtime/agent-chat-ui`。
保留现有适配补丁和 Webpack 启动方式。打开 `http://localhost:3000` 即可聊天，例如：

```text
请查询器件 123456789012 的手册，并告诉我最大供电电压。
使用已入库手册 doc-1，查询 VIH 最小值。
```

同一线程保留消息历史，后续可以继续提问。工具调用由模型决定；
多手册选择通过普通对话完成，回答忠实性由系统提示约束。
旧固定流程图、确定性计算、结构化答案校验和专用预算配置已移除。

后端端口由 `AGENT_PORT` 覆盖；前端端口由 `UI_PORT` 覆盖。
后端地址变化时为前端设置 `NEXT_PUBLIC_API_URL`，例如：

```bash
AGENT_PORT=2025 ./start_agent.sh
NEXT_PUBLIC_API_URL=http://localhost:2025 ./scripts/start_chat_ui.sh
```

本地会话保存在 `.langgraph_api/`。修改 Agent 代码后重启后端。
开发启动启用 `--allow-blocking`，兼容 MCP stdio 重连时依赖库的同步 I/O；
否则工具调用可能被开发服务器阻塞检测中止并报 `BlockingError`。
知识库 `/v1/ask` 直接调用 `agent/chat.py` 的 Agent，仅接收 `question`，在问题中指定 `document_id` 或器件代码，
返回 `{answer}`；`answer` 是最终回答文本，可包含 Markdown。
每次请求独立，不共享对话历史。模型配置缺失返回 503；Agent 失败或没有最终回答返回 502。
旧固定 RAG、JSON 输出约束及参数/引用校验已移除。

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
的文件在处理过程中或成功后会返回已有文档，不重复解析；已有文档处于 `failed` 时，
再次上传或调用 MCP `ingest_datasheet` / REST SRM 入库会自动启动重试，保留原 `document_id`，
并返回重试后的当前状态。`reused=true` 表示复用了文档记录，不表示复用了失败结果。
客户端超时后可以再次调用：后台仍在处理时复用当前任务，后台已失败时重试。
重试会沿用可恢复的 MinerU 任务；远端任务已失败或不存在时重新提交解析。

## 从器件代码获取手册

文档元数据保存可空的 `component_code`（公司 12 位数字器件代码），仅 SRM 入库自动填写。
如果相同 SHA-256 的手册已被手动上传，SRM 入库会补齐器件代码并复用原 `document_id`，
不会仅因补齐属性重新解析或向量化；手动重复上传保留已有归属。同一手册只允许归属一个
器件代码，若已绑定其他代码，REST 返回 HTTP 409 / `document_component_conflict`，
MCP 返回 `DOCUMENT_COMPONENT_CONFLICT`，不覆盖归属或启动失败重试。
旧文档通过数据库初始化自动增加可空字段，未经过 SRM 入库的记录保持为空。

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

文档元数据和章节目录保存在 PostgreSQL；文件默认保存在下列目录，Compose 中根目录为 `/data`：

```text
runtime/datasheet-agent/
└── objects/<sha-prefix>/<sha256>/
    ├── source.pdf
    ├── mineru-result.zip
    └── parsed/
        ├── markdown.md
        ├── middle_json.json
        ├── structured_content.json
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
    "question": "document_id=<document_id> 的最大供电电压是多少？",
    "mode": "hybrid",
    "rerank": true,
    "limit": 10
  }'

curl -X POST http://127.0.0.1:8001/v1/ask \
  -H 'Content-Type: application/json' \
  -d '{
    "question": "document_id=<document_id> 的最大供电电压是多少？"
  }'
```

`/v1/ask` 返回示例：

```json
{"answer": "最大额定电压为32 V，来自手册第1页。"}
```

`/v1/ask` 文本响应不再包含 `parameter_values`、`evidence` 或 `confidence`。
需要评测 Agent 工具证据时，使用 `datasheet-agent-evaluate-chat`。

原理图评审专属入口采用最小实现：程序化准备手册（解析、入库、等待 ready），
每个手册由标准工具调用 Agent 自主检索并给出带页码引用的最终答案：

```bash
curl -X POST http://127.0.0.1:8001/v1/datasheet-agent/ask \
  -H 'Content-Type: application/json' \
  -d '{"question":"请查询器件代码030000000001对应LDO的最小输出电容要求。"}'
```

示例代码仅为格式示意。请求只有 `question`，须包含一个不同的连续12位器件代码。
响应包含 `status`、`answer`、`items`、`evidence`、`warnings`；业务状态为
`answered`、`partial`、`unresolved` 或 `failed`。接口不进行人工确认，首次解析会增加耗时。
`items` 按各手册内的引脚、参数或条件分支逐项返回事实、结论、条件和状态：
`supported`、`not_found`、`ambiguous`、`not_applicable` 或 `failed`。
`supported` 必须包含有效证据引用；引用不存在或缺少引用的项标记为 `failed`，
其他有效项继续保留。`evidence` 仅收录各项实际引用、且由工具返回的原文或检索摘要，
按文档和 chunk 去重，不包含全部检索命中。`answer` 由逐项结果生成。
所有项均已证实或不适用、且没有覆盖遗漏时为 `answered`；部分完成为 `partial`；
没有明确结果但存在查证失败时为 `failed`，否则为 `unresolved`。
设置 `DATASHEET_AGENT_MCP_URL` 可复用 HTTP MCP；模型配置与 `/v1/ask` 相同。
预算默认总时长300秒，可通过 `DATASHEET_REVIEW_TIMEOUT_SECONDS` 调整；
`DATASHEET_REVIEW_MAX_TOOL_CALLS`（默认 12）限制每份手册实际执行的查证工具次数，
并行调用逐个计数；参数校验拒绝的调用不计入，已发起但失败的调用计入。
`DATASHEET_REVIEW_MAX_MODEL_CALLS`（默认 16）独立限制查证模型调用次数。
任一预算用尽后停止检索，仅允许提交已有结果，并额外预留一次提交及一次纠错；
已完成项保留，未完成项如实返回失败状态。图递归上限仅作安全保护。
两个 Agent 共用 `DATASHEET_TOOL_INPUT_MAX_CORRECTIONS`（默认 4）控制工具参数
错误时回馈模型自纠的最大轮数，超出后该问题终止并如实报错。

首版框架的无外部服务测试：

```bash
uv run pytest tests/integration/test_review_agent.py
```

完整设计见 [首版实现方案](doc/原理图评审器件手册Agent首版实现方案.md)。
框架测试验证流程与证据归属；真实问题的答案效果仍需使用实际器件代码和手册评测。

单文档重建不会影响其他文档：

```bash
curl -X POST http://127.0.0.1:8001/v1/documents/<document_id>/reindex
```

ES 模板文件位于 `deployment/elasticsearch/index-template.json`。当前 `datasheet_agent`
账号没有 `manage_index_templates` 集群权限，服务会告警并用同一 mapping 直接创建版本索引；
生产环境应由 ES 管理员预先安装模板。

问答只接受本次上下文中的 `chunk_id` 引用；源数值和单位必须出现在引用证据中，
派生值必须携带公式与输入量。无证据、型号/版本冲突或结构化输出无法校验时返回低置信度拒答。

## Evidence、目录与章节读取

读接口只依赖 PostgreSQL 和本地 `chunks.jsonl` 产物，不依赖 MinerU、Elasticsearch 或
LLM 的可用性。三者共享同一个 `artifact_version`（`chunks.jsonl` 的 SHA-256 内容指纹
前 16 位）；产物变化后旧分页游标返回 `409`。读取路径通过 PostgreSQL 持久 chunk 目录
（chunk 字节偏移 + 章节树）定位，不为单个 evidence 请求全库扫描。

```bash
# 完整证据：原文、条件、脚注、表格上下文、页码与 bbox、章节定位、文档元数据
curl 'http://127.0.0.1:8001/v1/evidence/<chunk_id>?expected_document_id=<document_id>'

# 章节目录：稳定 section_id、层级、页范围与元素统计（text/table/image/...）
curl 'http://127.0.0.1:8001/v1/documents/<document_id>/outline?limit=100'

# 分页读取章节内容块（跳过 heading 块，标题由 section 元数据承载）
curl -X POST http://127.0.0.1:8001/v1/documents/<document_id>/sections:read \
  -H 'Content-Type: application/json' \
  -d '{
    "section_ids": ["sec-..."],
    "element_types": ["table"],
    "limit": 50
  }'
```

行为约定：

- `expected_document_id` 可选，用于隔离验证；不匹配返回 `404`。
- 章节按阅读顺序归并：同一章节跨页合并为一个 section，同名不同章节保持独立，
  首个标题之前的内容归入合成的前言 section（`(preamble)`）。
- 表格行的 evidence 附带完整表格上下文（表名、列头、脚注、行号与总行数），
  连续表格行跨页续表也会合并；超过 `max_table_rows`（默认 200）时居中截断并标记
  `truncated`。
- 分页游标绑定 `document_id`、`artifact_version` 和查询条件；文档产物变化或查询
  条件改变时返回 `409`，非法游标返回 `422`。
- 未知 ID 返回 `404`，文档尚无 chunks 产物返回 `409`；响应不暴露服务器本地路径。
- 章节 section 的 `element_counts` 不含 heading 块，与 `sections:read` 返回的
  内容块口径一致。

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

对 `agent/chat.py` 运行真实模型评测（直接调用 Agent 与 MCP，可记录工具证据）：

```bash
uv run datasheet-agent-evaluate-chat --split tuning --report reports/agent/tuning.json
# 完成 tuning 并冻结提示词/配置后，再运行独立 test
uv run datasheet-agent-evaluate-chat --split test --report reports/agent/test.json
```

每题使用独立消息上下文，仅提供原始问题和已入库的 `document_id`，不向 Agent 提供标准答案
或黄金证据。JSON/Markdown 报告逐题保存最终答案、工具轨迹、实际取回的证据、耗时、错误和
现有 LLM Judge 的判定。裁判仅使用答案明确引用的 chunk_id 或章节对应的工具证据。
默认并发 2、单题 Agent 超时 600 秒，支持 `--case-ids` 小范围检查。
`runnable=false` 明确列为跳过，Agent/裁判失败计入全量通过率分母。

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
读接口（Evidence/目录/章节）已具备工程能力，但尚未经过黄金集人工终审；
`sections:read` 的表格块按行返回（行文本 + 列头 + 行号），不重建整表 Markdown。
MCP 工具契约保留，Agent 已替换为简易工具调用实现。2026-10-10 的真实模型评测见
`reports/agent/summary.md`：选定 tuning 基线 16/19 通过；冻结 test 在两题裁判补跑后
12/13 通过，首次运行全量通过率为 76.9%。提示词实验通过率下降，未采用。
同模型裁判与黄金集人工终审限制仍在。检索与旧问答质量指标仍未
达到冻结门槛，见实施计划阶段 4、5。

## MinerU 4.0 接入

服务使用 MinerU 4.x V1 API，默认配置：

```env
DATASHEET_MINERU_URL=http://10.233.179.130:7000
DATASHEET_MINERU_HEALTH_PATH=/v1/health
DATASHEET_MINERU_TIER=advanced
DATASHEET_MINERU_OCR_MODE=auto
```

`TIER` 支持 `flash/basic/standard/advanced`，`OCR_MODE` 支持 `auto/txt/ocr`。
API Key 可选；当前服务匿名访问，无需配置 `DATASHEET_MINERU_API_KEY`。
旧 backend、effort、language、parse_method 配置已删除。

入库执行上传、创建全页解析任务、轮询和 ZIP 下载；`mineru_task_id` 对应新版 `job_id`。
产物保存为 `markdown.md`、`middle_json.json`、`structured_content.json` 和 `images/`。
分块直接读取 structured content，表格 HTML 从新版 middle JSON 补充，保留合并单元格。
PDF 坐标从 0～1 按页面尺寸换算为 points；API/MCP 产物类型为 `structured_content`。
新入库必须有完整的新版结构产物，不回退为纯 Markdown。

解析查询与下载遇到瞬时网络错误、408/429 或常见 5xx 时，对同一个 GET 最多尝试三次，
退避 0.5/1 秒；404 保留原有作业丢失处理。创建作业请求不做网络层自动重试。
若创建请求已发送但响应丢失，作业标记 `submission_unknown` 并停止自动/手动盲目重提；
需先在 MinerU 核对远端作业再恢复，避免重复解析。已知 `mineru_task_id` 的查询/下载失败，
重试沿用原作业。该保护尚不能自动恢复“创建成功但未收到 ID”的远端关联。

MCP 的 `search_evidence` 仅公布已实现的查询、limit、mode 和 rerank，不再公布预留的
filters/cursor；章节读取仍支持 element_types 与分页，空字符串 cursor 视为首页。
依赖旧预留字段的客户端应移除这些参数。更新后执行 `uv run datasheet-agent-mcp-export --check`
核对契约，`uv run pytest tests/unit/test_mineru_recovery.py tests/normalization/test_table_groups.py`
验证网络恢复和表格上下文；数据库验证方式见下节。

本次部署使用新的 PostgreSQL 数据库、文件目录和 Elasticsearch 索引，从原始 PDF 重新入库。
不迁移旧 SQLite 数据；旧数据库、运行产物、`dataset/`、评测集和历史报告不删除。
启动只做幂等建表，不自动清理数据；resources 独立脚本不在本次升级范围内。

## PostgreSQL 与数据库测试

服务仅支持 PostgreSQL，不再读取 `DATASHEET_DATABASE_PATH`。配置
`DATASHEET_DATABASE_URL` 后启动；缺失时启动报错，不回退到 SQLite。元数据和章节目录
使用同一个连接池，原 PDF 和解析文件仍保存在 `DATASHEET_STORAGE_ROOT` 下。

数据库测试需要真实 PostgreSQL，测试用户须能创建 schema。可启动隔离测试容器：

```bash
docker run -d --name datasheet-agent-test-postgres \
  -e POSTGRES_PASSWORD=datasheet-test-only -e POSTGRES_DB=datasheet_test \
  -p 127.0.0.1:54329:5432 \
  -v datasheet-agent-test-postgres:/var/lib/postgresql/data postgres:17.11
```

每个测试创建独立 schema，
结束时仅删除该 schema；不清理已有业务表。

```bash
DATASHEET_TEST_DATABASE_URL=postgresql://postgres:datasheet-test-only@127.0.0.1:54329/datasheet_test uv run pytest
uv run ruff check src tests
uv run mypy
```

## 单手册显式chunk ID验证（独立开关）

原外部90题仍使用 `datasheet-agent-evaluate-chat`，不切换其他Agent实现。
默认 `DATASHEET_REQUIRE_CHUNK_IDS=0` 保留原提示词；启用为1时，仅增加事实结论必须附
工具原始chunk ID的输出要求，页码/章节不能替代ID；未找到项不附无关引用。
不调整参数、Min/Typ/Max、工况范围或Gold。

```bash
DATASHEET_REQUIRE_CHUNK_IDS=1 uv run datasheet-agent-evaluate-chat \
  --golden dataset/external/datasheet-rag/eval_golden.yaml --split test \
  --report reports/agent/single90-explicit-ids-new.json
```

启用时Judge证据只按已存在ID绑定；`chunk_id_contract`单列完整ID、未知ID和缺失情况。
裁判原始verdict与引用契约验收应分别报告，不能把空引用池的pass当作引用链通过。
本轮保留旧章名兼容作为关闭开关时的历史复现行为，不扩大页码匹配。

Judge仅补充原有JSON Schema字段类型提示和实际校验错误反馈，不更改评分维度、阈值、参考答案。
新提示词/代码哈希须单独记录，不能将其分数混入开关关闭的基线。

`DATASHEET_SINGLE_PARAM_GUARD=1`为独立查证约束实验：只答题目点名的数值属性，先核表头默认条件及同参数条件行，
2026-12-11的source-context-v2继续补核表格脚注，并区分“指定手册的系列事实”与“订货后缀特有性能尚未确认”；
不改写型号或假定后缀只表示包装。该显式配置的提示词指纹已变化，对比必须分别记录版本，旧90题成绩保持冻结。
不将候选数值作为确认检索的必需前提；对未提供/不适用字段不得按器件类别或框图推成零。
默认关闭，不变更原90提示词；该实验不含任何型号、题号或目标答案值，须另记提示词哈希。

## 相邻修订章节层级修复

对同主题、相邻整数编号章节，仅当MinerU字体级别使后章被嵌入前章时校正为平级，
例如revision V章节不再继承revision Y祖先。保留标题原文，不猜修订号，也不改变数值文本。
旧索引不会因git更新自动变化，需在独立命名空间重新归一化/重索引；已有PDF与MinerU产物可直接复用。
完整90题报告的旧分数保持不变，修复后的单题影子验证单独存档，不混算成新的90题成绩。
