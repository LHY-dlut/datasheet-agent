# 2026-12-11：广覆盖回归、问题修复与部署验收

**基础知识库和REST Skill已有真实链路验证；多册查证覆盖改善，但跨册推导和内部参考仍有未收敛项。不能写成“全部题目通过、公司已经上线”。** 本报告记录正向、回退和失败结果，不拼接不同版本的高分。

主要功能验证锚点`19ccc7a`；基本问答分类补丁`6910468`，完整49题已重测；交付工具锚点`d61efd0`。本目录有组件等价审计，不把不同源码运行记录拼装成一次同版运行。参数提取算法保持同事yj实现，没有改写其抽取规则。本轮费用授权由用户从累计90美元调整为模型费用无上限，历史账本及未知用量预留均保留。

## 1. 评测范围与固定项

| 范围 | 题量/来源 | 口径 |
|---|---|---|
| 外部单册回归 | 90题、37份手册；上游[palginpav/datasheet-rag](https://github.com/palginpav/datasheet-rag)单册子集 | 原修订Gold和语料锁不变；81可答、9拒答。是反复使用的开发回归集，不代表未知问题100% |
| 内部单册诊断 | gold20拆分的75候选中，已有原样运行条件的49题 | 原参考不改；40普通待审、9已标争议分别统计。不是正式75题全量验收 |
| 已有工作流回归 | 复杂单册12、多册12及q017 | 沿用原v1.1字段规则及原Gold；服务status、字段命中和Judge判定分开 |
| 新题组合验证 | 12复杂单册＋12多册，3份官方手册 | 新构造并按原件核对的AI参考，未获公司人工终审；C104为已知表格bug回归，不冒充盲测 |
| Skill | 标准库客户端真实REST调用、任务轮询、抽取、问答、引用及跨册拒绝 | 不等于公司DeepSeek Harness自然语言触发已验证 |
| PDF重解析 | TMP235/TMP236、SN74LVC2T45、TCA9617B，共86页 | 新数据库/索引/存储，advanced整篇新任务；不覆盖冻结回归输入 |

除修复前后的代码/提示词/阶段预算分配外，Gold、PDF/块内容、模型及裁判规则保持对应实验记录所示版本。模型是GPT-6.2 Sol；官方接口经临时适配使用默认温度1，Judge沿用既有Responses适配。不能将此成绩与公司原GLM的90/90直接算作代码增减分。

提示词profile有明确变化：旧guard指纹`e0802678…`，source-context-v2指纹`b8f28aee…`；默认关闭的guard开关不被本报告静默改为开启。MCP补充已有原文的真实章节定位和脚注属于证据传递修复，不是重解析或改Gold。

常规多册最终评测走完整生产主图，原175＋23秒总额仍为198秒，但可将提前完成查证的余量给必需推导；q017总额仍240秒。旧分段脚本的阶段分配与此不同，差异已保留，不能把全部效果单独归因于一个补丁。

## 2. 主要结果

| 验证 | 修复前/参考 | 本轮固定版本 | 判断 |
|---|---|---|---|
| 外部90严格Judge | 87 pass / 3 partial / 0 fail | **85 pass / 4 partial / 1 fail**；Agent/Judge执行异常均0 | 未获得严格总分提升，必须保留回退；见下一节具体原因 |
| 内部49原参考 | 25 pass / 19 partial / 5 fail | 19ccc7a为25/21/3；**分类补齐后完整复测28 pass / 21 partial / 0 fail**，执行异常0 | 原参考没改；仍有21 partial，不能称内部质量全部达标 |
| 复杂单册12 | 字段36/37；中位53.178秒；97模型/64工具调用 | **36/37**；中位48.800秒；89模型/51工具；12 answered | 保持覆盖并减少调用；不是12/12 Judge正确率 |
| 多册12、并发3 | 51/53；10 answered、2 partial；中位61.663秒 | **51/53**；12 answered；中位65.305秒；139→147模型、122→108工具 | 状态更完整，字段未涨、时间略升；不能只拿answered宣称质量提升 |
| 多册12、配置并发6 | 同一源码、模型、参考及198秒总上限，配置对照 | **53/53**；11 answered、1 partial；中位52.383秒 | 是配置实验，不是源码默认已改；跨册新增判断正则仍有未命中 |
| 新24题组合 | 首轮21 pass / 2 partial / 1 fail | **21 pass / 3 partial / 0 fail**；复杂12题均pass | M101从fail变partial；M101/M107/M110仍需审查，不称全部解决 |
| Linux工程回归 | 主要功能739、分类740项分别通过 | **最终完整752 passed / 1 skipped / 4实时项未执行，57.10秒** | 包含740工程及12交付工具用例；不是模型准确率 |
| PDF/Skill | 初验发现两行Max错归Typ | 最终重解析恢复Max；最终REST Skill **29步/29链路检查通过** | 发现抽取参数归属错误，语义验收未全通过，不能把链路检查当抽取精度 |

字段统计完全复用原v1.1规则，没有为本轮改正则追分。复杂题的1项未命中、新增跨册判断的正则与实际结论仍须原文核验，原分不翻。单次生成及共享负载存在波动，中位时延不作为公司环境SLA承诺。

### q017：查证改善，尚未全部完成

| 项目 | 修复前 | 当前并发3 | 同代码并发6 |
|---|---:|---:|---:|
| 总耗时 | 205.522秒 | 205.521秒 | **158.509秒** |
| 原始Item状态 | 14 supported / 33 failed / 19 ambiguous | 40 supported / 12 failed / 1 ambiguous / 1 not_found | **62 supported / 2 failed / 2 not_found** |
| 模型/工具调用 | 54 / 33 | 32 / 30 | 40 / 42 |
| 同Gold重判 | partial | partial | partial |
| 数值 / 限定符 / 条件（0—4） | 1 / 0 / 1 | 2 / 4 / 2 | **4 / 4 / 2** |

模型计划分别展开66、54、66项，Item数不能直接当固定题目准确率；原题、6份就绪资料和原Gold未改。同一24条、逐册轮取的裁判窗口重判，引用得分均3/4，语义均2/4；数值改善不等于整题通过。

并发6剩余4项是：NCA9617A和TPT29617X的VOH本轮未找到；TPT29617X输入/输出引脚列表的引用未通过完整正文校验。第7份原题资料仍未就绪。未删除这些项，也没有把开漏高电平不保证等问题强行改成已证实。

选择：保留默认并发3；若公司模型网关允许，应在预留配额时段灰度并发6。它在相同240秒内给每册更多可用窗口，代价是瞬时模型请求更集中。**这与MinerU的PDF解析并发是两件事，不能把大PDF解析也改成6路。**

## 3. 回退与未解决问题

外部90的严格失败case49给了OPA188全温、高电压工况的600µA，引用及工况真实；Gold期望默认室温的510µA。它是默认工况选择与参考口径差异，不能直接算作数字捏造，也不能因此把原fail抹掉。
另外包含正确拒答因没有引用而扣分、SRAM总量正确但未补ECC子区等问题。原问题未要求ECC、拒答能否免citation、未指定温度如何解释max，属于需要统一的业务/评测约定；本次没有改Gold或放宽Judge来换pass。

内部49仍有未收敛问题。19ccc7a下40普通待审题为23/15/2、9争议题为2/6/1；补丁6910468下分别为**25/15/0、3/6/0**。不含条件与引用的核心维度检查从34/49到37/49，这不是完整正确率。两道输入分类题53/54从fail变pass，明确归题设e且注明结构未知；CT75MMR的SDA是否应计入三态仍在争议子集，最终partial，不能仅据它从fail变partial就宣称物理判定已正确。

基本分类增量只在明确输入分类意图时注入既有规则，90题触发数为0、基础prompt指纹不变；高级PLAN/FIELD提示词逐字相同，KB/解析/读取/抽取组件源码相同。见[classification-equivalence.json](classification-equivalence.json)。外部90和高级图保留19ccc7a的原始实跑锚点，此为等价审计，不伪装为6910468重新全测。

M101是带符号上限与多电源端约束的共同供电问题，逐册数值已查对，但推导尚未完整；M107/M110涉及控制端功能、供电参考和内部上拉证据。当前是有界推导，不是通用电气代数/原理图合规引擎。继续把18秒超时一概拉大或增加Agent层不能自动解决符号约束和事实适用性。

## 4. 已确认的缺陷、通用修改与代码

| 缺陷 | 修改 | 位置 |
|---|---|---|
| 旧表格修复是否丢失不清楚 | 对7个版本用同一HTML回放，确认bd15127只落一列等成果一直存在；保留旧默认，不重新复制数值 | 历史复现见上一份[模板验收](../leader-format-fresh-pdf-2026-12-11/README.md) |
| 跨列单值实际Max却启发式归Typ | 把存量列审计的唯一行/列定位迁成共用函数，原PDF可唯一定位且目标在原colspan内才校正 | `normalization/pdf_columns.py`、`tables.py`、`service.py`；Poppler系统依赖写入Dockerfile |
| 检索返回空章节ID，原文已存在却不能直接定位 | 批量用同版本阅读目录绑定真实章节，不借用normalizer.parent_id、不重建ES | `reading/service.py:locate_sections`、`mcp/server.py:search_evidence_tool` |
| 表格脚注在REST有、MCP丢失；Judge也看不到 | get/section读取分别保留footnotes；注册、合并和Judge载荷继续传递。正文content/quote不拼造 | `mcp/models.py/server.py`、`domain/models.py`、`agent/review_models.py/review.py`、`evaluation/agent.py/judge.py`；契约同步 |
| 合并长查询导致不同参数召回互相稀释 | 每字段原子查询，每批最多8；定位阶段跳过昂贵rerank，再批量读真实章节。补查仍用原检索/Rerank | `field_workflow.py:seed_plan_reads`；预算包含这些调用，记录atomic_queries/has_more/遗漏章节 |
| 同册多组反复模型循环，后组窗口耗尽 | 预读后按册提交全部字段；首轮禁止新检索并留至少半个剩余窗口，只给缺项补查一次 | `field_workflow.py:investigate_seeded_plan/investigate_fields`；原12工具/16模型等总额不提高 |
| 查证子图丢失原分类规则和条件定义 | 原样传original_question，明确仅作规则；本册仍仅完成assigned requests，DocScope与字段校验不变 | `review.py:check_planned_document` |
| 用户已给DIR等工况被错误当未知前置 | 计划说明区分已知工况与未知依赖；复用LangChain的有限Schema反馈修正，保留原步数与deadline | `field_workflow.py:PLAN_PROMPT/make_field_runtime` |
| 推导不获余量，原题假设也在边界丢失 | 传原题约束，短连续操作数引用；显式区间仍Decimal算，复杂推导可借请求余量且最多45秒，不延长总SLA | `review.py:aggregate_planned`、`review_derivation.py`；`deployment/evaluate_workflow_case.py`走完整图 |
| 基本入口未用已有输入结构分类规则 | 将既有规则提到共用模块，动态只对明确输入分类任务注入；非分类普通参数问答提示词不变 | `agent/source_policy.py`、`chat.py:requires_input_classification_policy`；新集成测试覆盖跨请求隔离 |
| 公司清理交付可能漏Docker系统依赖 | 复用旧六组工具，补Dockerfile、README、当前评测器及最终报告白名单，继续排除个人笔记/认证/原PDF | `deployment/curate_company_delivery.py`及专门测试 |

原文缓存、字段依赖、一次补查继续使用已有LangGraph实现，没有切换框架。参考[LangGraph工作流模式](https://docs.langchain.com/oss/python/langgraph/workflows-agents)与[LlamaIndex子问题绑定数据源](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/query_engine/sub_question_query_engine.py)的机制；未照搬其失败过滤。表格定位参考[Docling cell matching](https://docling-project.github.io/docling/reference/pipeline_options/)的结构与内容对齐思想，实际复用原Poppler审计，没有引入Docling模型。

## 5. 解析质量与Skill验收边界

最终源码另在新库实际重解析3册，端到端观测分别40.502、56.794、50.528秒；739项工程检查的源码与本轮解析源码对应。三册页数25/35/26、分块395/462/261，所有块有物理页码及bbox。两行已知500µA/1000pF均在真实入库结果中恢复Max；这是针对性质量验证，不是全表100%语义正确率。

TCA9617B与已有内部源SHA相同，不能称未见手册；24新题也是新组合而非独立第三方盲测。原PDF、解析ZIP/JSON/MD/chunks和完整轨迹保存在本地忽略目录及远端数据盘，不把整本厂商手册/个人材料上传Git。

仍有图表估读0.2V与显式正文400mV冲突、缺原生文字或行锚不唯一时无法可靠恢复列位、全中文/多层表头等未全面覆盖问题。最高档MinerU和页码覆盖都不能保证数值语义全对；现有修复不会把所有未知跨列值一律改Max。

Skill标准库客户端真实跑通上传去重、章节分页、两份新资料的参数任务、单/多册REST问答和引用归属/跨册拒绝，最终29步/29检查通过（前轮30/30，引用条数不同）。这是HTTP、终态和引用校验结果，不是参数语义正确率。

**扩展样本发现参数抽取未通过项**：SN74LVC2T45的正确供电事实1.65–5.5V已经抽到，同时将另一条`VI / Input voltage / 0–5.5V`也标为`supply_voltage_operating`。后者引文是真实输入电压行，数值没被编造，但绑定到了错误的参数键。错误行真实chunk为`chunk-059f4edaf18cf9a0b0efe5f5`、物理第5页；正确VCCA/VCCB供电在第4页。引用存在、任务completed均不能排除此类错误。

按用户先前“参数算法暂不改”的边界，本次保留同事源码并交付反例，未偷偷删错误fact或改成pass。建议同事补参数定义＋原符号/名称＋管脚角色/章节的一致性校验，冲突标ambiguous且不进入自动比较；不要把所有VI/VIN一律排除，部分电源器件确用这些符号表示供电。调整算法版本后重新做缓存失效与多器件族回归。仅增强Prompt是更快的方案，但不能代替此绑定校验。

因此当前允许验证/展示有源参数结果，不建议在未复核前将异步抽取事实直接用于自动电气规则判断。模板/29标准参数未在本轮做全集精度验收；主要算法仍归yj。

Skill的参数专项参考已增加消费前的参数键/符号/管脚角色核查，不修改后端fact或缓存。用上述真实错误返回做一次固定结果消费回放，模型将VCCA接受、VI列为待复核，见[消费回放](skill-consumer-replay.json)。这只是一个反例的规则验证，不是重新抽取、不是公司DSH实测，也不代表后端错误已经修好。

**入口须分清**：REST `/v1/ask`是基本Chat接口，Skill按leader要求调用REST；复杂/多册图通过现有LangGraph/Python入口验证，默认开关未自动全面启用。本轮未验证公司DSH触发、SRM授权和130真实部署，不能说已在这些入口全量落地。

## 6. 复现、环境与交付

Python3.10+、uv管理；无新增Python包。Docker增加Poppler，裸机Ubuntu安装`poppler-utils`，本轮实测22.02.0。只取原文坐标时使用-i忽略图片，避免向工作目录导出图像，见[官方发行版手册](https://manpages.debian.org/bookworm/poppler-utils/pdftohtml.1.en.html)。Docker镜像构建仍需公司CI/机器确认，本轮完整工程测试在Linux真实PG执行。

```bash
uv sync --frozen
uv run pytest -k 'not live_reasoning_separation'
uv run ruff check src tests deployment/evaluate_workflow_case.py deployment/curate_company_delivery.py
uv run mypy
uv run datasheet-agent-mcp-export --check
uv run python deployment/export_skill_openapi.py --check
```

完整测试需独立测试PG，设置DATASHEET_TEST_DATABASE_URL；不要继承生产服务变量干扰默认配置用例。真实模型评测需已有MCP服务、模型与冻结文档，不能在运行中重解析/切索引。输入/源码/提示词/Gold/解析版本指纹见本目录JSON；完整原始记录本地留存，公开摘要不含凭据或个人材料。

部署及公司合并补充见[上线验证与变更补充](../../../doc/合并交接/2026-12-11-公司上线验证与变更补充.md)。历史.env已停止跟踪且本地保留；旧Git历史中的真实认证配置仍需核对并轮换，不能认为删除当前文件就消除了历史内容。

本次没有把工程测试、服务answered、字段正则命中和Judge pass混为一个数。最终结果摘要、逐题扣分、配置对照、解析收据和Skill语义反例都保留在本目录；完整原始模型轨迹本地备份。

## 费用与归档

本轮新增请求按用量回执及既有保守计费规则估算55.6685美元，另有未返回usage的2.0408美元保守占用；不是平台实际账单，覆盖本夜全部开发尝试与最终评测，历史账本/未知预留未清空。详见[cost-summary.json](cost-summary.json)。
原37份冻结PDF/MD/JSON/chunks、最终3份原件与解析包、全部实验原始轨迹均已本地备份并核SHA；个人经历/临时计划、连接配置、密钥和完整中间材料不上传Git。
