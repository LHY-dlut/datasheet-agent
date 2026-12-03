# 器件手册问答验证 · 2026-12-04

**冻结版 `43ddaf7` 完成 17 份公开手册的重新解析和 17 道多手册题的逐题核算。** 8 题有就绪手册，实际执行 Agent 和 Judge，得到 **1 pass、7 partial**。其余 **9 题因没有就绪手册跳过**。以原题为固定分母，通过 1/17；以实际执行为分母，通过 1/8。唯一完整通过的是 q015。公司 SRM 原始语料的生产通过率仍待实测。

随后完成 3 道单手册原题的核销，其中 q012 使用新版公开封装图纸实际执行，冻结原判为 `partial`；q006、q007 缺可用资料。两组合计按 **20 道原题**核算，9 题有模型答案，11 题缺件跳过。单册的两道跳过题记录在报告的 `skipped_ids`。跨组原判为 1 pass、8 partial，各组运行版本和可用资料不同。后续独立裁判、HTTP 连通性与 q017 配置对照均单列。公开语料累计 **18 份 PDF、798 页、11,503 个分块**。交付版 `662bbb1` 的测试为 569 passed、4 deselected、1 warning，耗时 38.37 秒。[多手册逐题结果](multi-manual.json) · [单手册逐题结果](single-manual.json) · [交付配置与指纹](release-build-info.json) · [交付版测试日志](tests.txt)

## 冻结环境与资料范围

| 项目 | 冻结记录 |
|---|---|
| 源码与验证 | 多手册冻结提交 `43ddaf7`。选定的测试集 549 项通过，4 项未选择，耗时 37.33 秒。[冻结配置与指纹](build-info.json) · [冻结版测试日志](frozen-tests.txt) |
| 解析与索引 | 新存储中用 MinerU 4.0.12 advanced、LMDeploy 0.17.0 TurboMind 解析。17/17 份文档为 `ready`，共 627 页、7,798 个分块；Embedding 为 BGE-M3，重排为 bge-reranker-v2-m3 |
| 调用设置 | Agent 和 Judge 均为 `gpt-6.2-sol`，一次运行一道题，每题最多并行查两份手册，请求时限 300 秒，跨册合成预留 30 秒。沿用现有 LangGraph、pypdf、MinerU 和 BGE 链路 |
| 输入与分母 | 测试集来自历史 3 单册 + 17 多册的 gold。本组只计 17 道多册题，原附件在各题中共出现 72 次，映射后为 70 个“题目—物理文档”组合，其中 25 个就绪、45 个缺件。同一手册跨题会重复计入组合数 |
| 手册来源 | 使用官网公开版本，逐份核对源文件和上传文件的 SHA-256。q004、q010 的两个 MXIC 订货号各自保留，但都映射到同一个公开 PDF。该文件空密码解密后以 136 页入库，上传文件哈希与官网下载文件分别记录 |

本地多手册 runner 注入上述就绪文档，再执行真实的检索、查证、引用回填和汇总。生产 SRM 的鉴权、候选覆盖、下载和首次入库耗时需另行验证。

[固定 20 题核销清单](coverage-summary.json)将跳过题与实际执行题分别记录，配置实验和裁判补核不重复计题。

测试命令为 `pytest --tb=short -k "not live_reasoning_separation"`。排除的 4 项是可选的真实模型
`reasoning_split` 探测，使用固定的 `max_tokens` / `reasoning_content` 契约；本轮 GPT 链路另以实际问答与
Judge 调用验证，未将这些探测算作通过。记录中的 1 项 warning 为 LangChain MCP beta 提示。

下面的“解析”取自 MinerU 文件任务的 `parse.duration_ms`，“到就绪”包含该次入库的解析产物校验、分块、向量化与索引。q012 单列首轮和恢复耗时，二者的测量起点不同。[17 份冻结入库记录](ingestion.json) · [q012 首次入库](frozen-single-ingestion-attempt1.json) · [q012 恢复入库](single-ingestion.json) · [厂商来源与版本](source-manifest.json)

| 手册 | 页 / 分块 | MinerU 解析秒 | 到就绪秒 |
|---|---:|---:|---:|
| BSO301SP | 9 / 146 | 8.918 | 12.063 |
| MX25L51245G（解密后入库） | 136 / 1,247 | 132.537 | 153.822 |
| S25FL512S | 167 / 2,580 | 178.925 | 217.332 |
| Lattice Package Diagrams 8.8 | 171 / 3,705 | 224.759（首次任务） | 46.105（恢复起至就绪，新增解析提交 0 次） |

## 300 秒冻结运行

“有支持项”按至少有一项 `supported` 的就绪文档计，仅说明该手册产出过有引用的结论。表内时间为 Agent 墙钟时间，不含 Judge。

| 原题 | 原附件数 | 就绪 / 预期物理文档 | 有支持项 | Agent 状态 | Judge | 秒 | 对照结果 |
|---|---:|---:|---:|---|---|---:|---|
| q004 | 7 | 2/6 | 2 | answered | partial | 53.109 | 已报告的引脚对应关系正确，有四份物理文档缺件 |
| q010 | 7 | 2/6 | 2 | partial | partial | 100.625 | 已回答点名 S25FL512S 的输入类型、门限、最小脉宽；裁判截断及题目范围见下节 |
| q011 | 7 | 6/7 | 6 | partial | partial | 179.478 | 六册有结论，仍有型号缺件和适用性问题 |
| q013 | 2 | 1/2 | 1 | answered | partial | 63.227 | TI 的 DIR 条件判断正确，缺 Nexperia 74LVT2245PW |
| q014 | 5 | 4/5 | 4 | partial | partial | 105.866 | ADT75 已就绪，缺 CT75MMR；已读手册中仍漏一项告警输出，另有后缀适用性问题 |
| q015 | 2 | 2/2 | 2 | answered | pass | 50.313 | 两型号的 S 输入分类与 gold 一致，无警告 |
| q017 | 7 | 6/7 | 4 | partial | partial | 295.110 | TI、Diodes 两册查证超时，合成超时后保留逐册正文，另缺一份 3PEAK 手册 |
| q019 | 3 | 2/3 | 2 | partial | partial | 80.647 | 两份有参数结论，BSO301SP H 引脚仍未答全，缺 NCE30P25S |

q001、q002、q003、q005、q008、q009、q016、q018、q020 共九题没有就绪手册，报告保留各题缺件及跳过原因。上述题目没有产生模型答案或 Judge 判分。q013、q004 的 `answered` 描述的是实际注入的手册；原题完成度还要对照预期手册数和 Judge。

## q017 的超时与答案完整性

各行均有六份就绪手册，金标预期七份。并发数表示一道题内可同时查证的手册数。

| 版本与设置 | Agent 秒 | 有支持项 / 就绪手册 | Judge | 观察 |
|---|---:|---:|---|---|
| 早期，300 秒、并发 1 | 265.069 | 0/6 | fail | 六册均报告查证超时 |
| 早期，300 秒、并发 2 | 287.348 | 3/6 | partial | 三册超时；比串行多覆盖三册，同时墙钟增加 22.279 秒 |
| 调整查证与结果提交预算后，300 秒、并发 1 | 266.285 | 0/6 | fail | 有查证或本册结果提交超时，未得到可校验的支持项 |
| 冻结版，300 秒、并发 2 | 295.110 | 4/6 | partial | 两册查证超时，跨册合成超时后回退 |
| 冻结版，900 秒、并发 2 | 371.251 | 6/6 | partial | 六册均有支持项，无查证或合成超时，仅有一项缺件警告 |
| 300 秒、并发 3、合成开启、预留 60 秒 | 296.640 | 6/6 | partial | 无整册查证超时。跨册合成超时，保留逐册正文 |
| 300 秒、并发 3、合成关闭 | 204.801 | 6/6 | partial | 无超时。TPT29617X-S 手册的“电平转换器件”项引用校验失败，其他查询项仍有支持；另缺一份手册 |

同一冻结版本下，较长时限的一次运行多花 **76.141 秒**，恢复了 TI、Diodes 两册的实质回答。仍缺 `TPT29617A-VS1R-S`，其余两个 3PEAK 后缀不能替代。Judge 还指出 Diodes 的 PCN 别名适用性结论前后不一致，部分测试条件、EN 内部上拉与默认使能说明遗漏。**六份就绪手册都给出过证据，仍未完整答对原题。** [300 秒冻结结果](multi-manual.json) · [900 秒对照](q017-900-seconds.json)

并发 3 的两次观察中，关闭合成后少用 **91.839 秒**。关闭时会把原合成预留交给查证，并省去跨册模型调用，两次均只测一次。直接输出这轮仍有一项引用校验失败。追踪中 `mcp.search_evidence` 另有 4 次 `ReadingError`，对应工具对保留参数 `filters` / `cursor` 的未实现分支。错误类别能定位契约问题，现有记录不足以证明它导致了这一项引用校验失败。[并发 3 开启合成](q017-three-documents.json) · [并发 3 直接输出](q017-direct-results.json) · [阶段追踪](trace-events.jsonl)

**配置选择。** 发布代码的默认值为文档并发 1、合成开启。本次发布环境的 HTTP 服务采用并发 2、合成开启、预留 30 秒。需要比较跨册极值、识别同型号矛盾、生成汇总答案时保留合成。逐型号提取或由调用方消费结构化结果时，可以在独立服务配置 `DATASHEET_REVIEW_DOCUMENT_CONCURRENCY=3`、`DATASHEET_REVIEW_SYNTHESIS_ENABLED=false`，从 `items[].evidence_ids` 取每个结论的原文。该选择按进程生效，逐册正文不会额外归纳跨册极值、冲突或统一出处。300 秒为本次实验时限，各类问题须分别核对容量、延迟和答案完整度。

## q010 的裁判边界

保留机器结果 **`partial`、`response_correct=true`**。原题点名 S25FL512S，要求 pin 3 的方向、输入门限、最小低脉宽、输入边沿要求和上电复位有效电平。已引用的公开版手册第 160、47、12、35 和 40 页共同支持 G 版本 pin 3 为低有效 RESET# 输入、相应通用 VIH/VIL，以及 tRP 最小 200 ns。gold 汇总了更多厂商；缺少 Micron、GigaDevice、Winbond、Dosilicon 四份手册，仍计入原题覆盖。

Judge 认为引用未明确支持“RESET# 在 tPU 结束时仍有效，器件保持复位”。核对实际答复，Agent 引用了第 40 页注 19 的 **`chunk-69e0272529f48299e93faae2`**，该注释明确支持这项判断。同页 **`chunk-d3dbc13238b261ba7522d3e9`** 给出 RESET# 拉高至 CS# 可拉低的 tRH 最小值 50 ns。该题共引用 **23** 条，Judge 可见 **20** 条，恰好未看到这两条。此处记录为裁判输入截断偏差。

第 38 页表 10 的 2.4 ns 是通用 AC 测量条件。原题询问 RESET# 专用上升、下降要求，Agent 作答未查到专用规格并区分了两者。gold 还列出 tPU 上电等待、tRS 再次拉低前的建立时间、tRPH 复位到片选的等待时间。这些数值有助于设计完整时序，题干所问范围更窄。若据此设计实际波形，还应检查第 40 页注 20 对 tRP、tRH 与 tRPH 的联合限制。上述复核适用于本次公开版，其 SHA-256 与原 SRM 手册不同。本轮按既有口径保留整组原始评分。

## 与历史基线的关系

历史 20 题中，单手册 3/3 通过，多手册 10/17 通过、5/17 部分通过、2/17 失败。多手册中，同时 Judge 通过、Agent 为 `answered` 且无警告的有 5/17。单册只有三题；q008 的谐振类型、q009 的连接器 VOH 在 gold 中本来就未给定，定向查证后说明未记载也可以正确回答。[历史评测报告](../EVALUATION_REPORT.md)

在历史结果上重放新的正文回退逻辑，q010 阅读者可见的目标手册标签从 3/7 变为 7/7，q017 从 4/7 变为 7/7。两题仍为 `partial`；回放复用了原有逐项结论，没有新增参数事实。历史使用 GLM 系列 Agent/Judge，本轮使用公开件和不同模型，资料、代码、时限也不同。比较算法质量应固定同一手册版本、黄金集、模型和查证预算。

## 单手册 q012 与交付版复核

q012 的输入是 Lattice 171 页机械封装图册 8.8，哈希异于 SRM 原件。第 170 页没有 PDF 内容流或注释，MinerU 的 structured 页记录为空列表，middle 页只有页号。此前校验要求每页显式存在 `blocks`，因而在 MinerU 已成功解析后拒绝了产物。`4f9c1cf` 仅在源 PDF 哈希正确、两份产物与原件页序和页数匹配、同位 structured 页与原 PDF 页均证实空白时兼容该形态；ZIP 与原始 JSON 保留。恢复复用首次任务，未重新提交解析。[首次入库失败](frozen-single-ingestion-attempt1.json) · [同任务恢复](single-ingestion.json)

q012 Agent 用 56.140 秒完成对六个问题的回答，明确封装图不足以判断指定球位。冻结 Judge 判 `partial`，理由涉及答案中页码引用的支持度。修正单册评测对显式页码与实际工具证据的关联后，第一次独立复核设 `max_retries=0`，未取得有效评分。按标准 `max_retries=4` 再调用一次 `evaluate`，内部进行了 3 次 HTTP 请求，29.806 秒后首次取得有效复核结果 `pass`。前后答案 SHA-256 均为 `e2f86023b22167e53ebdf6924c1028ff1aed599e5031c2ebe8cd8db0116ba24d`。复核重新提交的是同一份答案，修正了页码与证据的关联。结果说明裁判在该次复核接受了回答，冻结原判保留。[首次独立复核](q012-judge-recheck-attempt1.json) · [标准重试复核](q012-judge-recheck-standard.json)

另一次 `POST /v1/ask` 对已入库 q012 手册的公开件检查返回 HTTP 200，耗时 44.532 秒，共 52 条追踪事件。该调用不计入 Judge 分数。q006 只有厂商 7 页短版，缺题干指定引脚的功能映射。q007 缺 Realtek Rev 1.7 的可核验原手册。单册固定分母 3，实际执行 1，原判 0/3 通过。[HTTP 结果](http-smoke.json) · [单册原始评分与跳过原因](single-manual.json)

## 实现位置与剩余边界

| 改动 | 位置与提交 | 使用时应关注 |
|---|---|---|
| 逐册分配时间、预留交卷、直接返回 | [评审编排](../../../src/datasheet_agent/agent/review.py)，`53ff555`、`d207067`、`ea3adf9` | 单册查证未完成、整册缺失与合成失败分别披露；直接模式仍校验引用 |
| 检索与有出处的图表补读 | [规范化](../../../src/datasheet_agent/normalization/service.py)、[图框文字](../../../src/datasheet_agent/normalization/pdf_figure_text.py)、[MCP](../../../src/datasheet_agent/mcp/server.py)，`5eb1969`、`5bf53e4`、`43ddaf7` | pypdf 可读安全坐标范围内的原生字串。纯位图端子、图形连线或跨块列头仍需原页核验；单个相邻字段或相似边框不足以推断映射。[S25 订货码图实证](s25-native-text.json) |
| 空白页、缺件与可追溯的 Judge 证据 | [空白页校验](../../../src/datasheet_agent/normalization/artifacts.py)、[本地 runner](../../../dataset/eval_20/run_multi_manual_local.py)、[Judge](../../../src/datasheet_agent/evaluation/judge.py)、[单册页码引用](../../../src/datasheet_agent/evaluation/agent.py)，`a2ccd4f`、`930dfa4`、`488369e`、`4f9c1cf`、`662bbb1` | 保留原始附件分母，按就绪物理手册去重。同一厂家 PCN 别名的语义适用性仍需业务核对。Judge 可见引文上限 20，应独立审计因截断产生的争议 |

## 复核与产物

1. 在干净的 `develop` 工作区执行 `git pull --ff-only`。要复现这里的冻结实现，另建工作区检出 `43ddaf7`。按根目录 README 用 uv 安装锁定依赖，并配置 PostgreSQL、Elasticsearch、MinerU、Embedding、Rerank 和 LLM。[本地安装与运行](../../../README.md#本地安装与运行) · [多手册时间分配与表格补读](../../../README.md#多手册时间分配与表格补读)
2. 在仓库根目录运行 `uv run --frozen python dataset/eval_20/validate_eval20.py`，核对单手册 3 题、多手册 17 题、418 条参考证据。准备好公司的原件与对应的文档 ID 映射后，使用 runner 的 `--dry-run` 检查文档就绪情况，正式运行时指定新的报告路径。组内数字 ID 与原题号不同，例如 q010 为 8、q017 为 14。[分组映射](../../../dataset/eval_20/GROUPING.md) · [本地多手册 runner](../../../dataset/eval_20/run_multi_manual_local.py)
3. 用公司环境向 `POST /v1/datasheet-agent/ask` 提交原题，核对 SRM 真实候选、文档准备、逐册查证和汇总。分别测量首次入库与缓存命中，按报告的 `trace_id` 或 HTTP 的 `X-Request-ID` 导出追踪。[阶段追溯](../../../README.md#阶段追溯)

升级代码不会自动更新已经就绪的索引。已有 MinerU 4 原生产物的文档可通过
`POST /v1/documents/{document_id}/reindex` 重新规范化和索引；仅有旧 Markdown 或需要更换解析版本时，
先备份，再按部署说明在独立数据库、目录和索引中重新入库。[AutoDL 环境与复核](../../../deployment/autodl/README.md)

已归档的阶段 JSONL 可以离线导出 HTML，无需连接本轮服务器：

```bash
uv run datasheet-agent-trace \
  --trace-file reports/eval20/2026-12-04-autodl/trace-events.jsonl \
  --request-id <从逐题JSON读取的trace_id> --output runtime/question-trace.html
```

追溯早期预算改动时，分别查看 [串行原版](before-budget-c1.json)、[并发 2 原版](before-budget-c2.json) 与 [调整后的串行运行](after-budget-c1.json)。判断某题是否改善了事实覆盖时，可对照 [仅重放输出的结果](historical-render-replay.json)、[原附件盘点](original-corpus-inventory.json) 及该题的 `trace_id`。生产 SRM 验证仍需公司的实际连接和原件。
