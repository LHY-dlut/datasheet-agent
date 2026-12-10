# 器件手册问答服务：十二月改动交付说明

本次交付基于团队develop集成解析、证据问答、评测改进，以及yj参数抽取和器件手册解读Skill。
只整理最终代码、对应回归测试和本说明；个人笔记、模型密钥、原始手册、历史运行轨迹不随新增提交交付。
原团队基线已有文件是否保留，由团队另行决定，不通过本次整理批量删除。

## 模块与优化策略

| 模块 | 问题与改动 | 代码位置 | 取舍 |
|---|---|---|---|
| 解析与入库 | 支持PDF/DOCX；解析状态及幂等GET有限恢复；结构化产物用于页码和原文定位；表格空列、跨列、组条件及标题层级修复 | `src/datasheet_agent/adapters/mineru.py`、`ingestion/`、`normalization/`、`reading/` | 提交结果未知不盲目重提；旧文档需要重归一化和索引才会使用新分块，不能只更新源码就声称旧数据已修好 |
| 单册问答与引用 | 收紧回答范围；可选显式chunk ID和工况约束；保留真实原文及文档归属 | `agent/chat.py`、`agent/tool_input.py`、`mcp/` | 原Chat入口保留；严格回答默认开启，ID强制及单参数额外约束仍是独立可选开关 |
| 复杂问题与多册 | 字段DAG、独立子图、请求内原文缓存、有界并行、真实截止时间、完成结果保留；程序先生成比较，模型归纳失败时可交付 | `agent/field_models.py`、`field_workflow.py`、`evidence_cache.py`、`review*.py` | 新字段图/多册规划默认关闭；跨册推导要求型号、单位与工况明确，不把未知项强行填全 |
| 评测 | 实验类型及版本指纹；真实ID证据收集、章节兼容；Judge窗口多册轮取；失败状态与原始输出片段审计 | `evaluation/agent.py`、`judge.py`、`models.py`及测试 | 重判不冒充重跑Agent；不同模型、语料、Gold不直接归因比较；不得覆盖公司金标 |
| 参数抽取 | yj提供定位、分域抽取、归一化、参数比较、事实缓存；本项目补自定义规格缓存隔离、关停终态及真实引文校验 | `extraction/`、`api/parameters.py`、`main.py`、`mcp/` | 主实现归属yj；保留原算法，未把其整个仓库和私有配置一并导入；硬终止后的任务恢复未实现 |
| 解读Skill | 上传/物料代码两种入口；局部问答、章节读取、参数抽取、多册比较四类工作流；REST调用和内置API reference | `.agents/skills/datasheet-reader/` | Harness对接REST，不要求配置MCP；参数抽取直接复用yj接口，不在Skill复制算法 |

参数抽取细节见[原作者说明](../参数抽取实现合入说明--yj.md)和[集成验证](../参数抽取集成验证.md)。
MCP仍供现有调用方使用；新增一个参数抽取工具后共9个，接口契约见`doc/mcp-tools.yaml`。
Skill与MCP是两种调用入口，不应因Skill改用REST而删除旧MCP能力。

## 已有评测结果与结论

以下是已有运行记录的摘要，不是本次整理后重新跑出的公司验收结果。

| 验证 | 结果 | 可得结论 |
|---|---|---|
| 历史公司外部单册90题 | 90/90通过，原模型和原解析输入 | 属于历史结果，不能要求换模型、换语料后天然复现相同分数 |
| GPT外部90题，正确Chat入口 | 85 pass / 4 partial / 1 fail；引用合同检查覆盖全部90题 | 后续章节修复只做单题影子验证，未覆盖重写90题正式分数 |
| 内部固定49题诊断 | 21/24/4 → 26/20/3；空Judge证据池26→0；引用均分3.020→3.633/4 | 证据漏送得到改善；资料及参考尚有争议，75候选不能作为正式全集通过率 |
| 固定复杂12题，旧/新字段工作流 | 检查项29/37→36/37；耗时中位145.214→48.461秒；MCP调用150→75 | 开发集内拆解与复用有效；对照组是旧字段工作流，不是原Chat，不泛化宣称所有复杂问答均提速 |
| 固定多册12题 | 检查项53/53→50/53；耗时中位63.460→54.560秒 | 速度有改善，质量有回退，新多册规划保持默认关闭 |
| q017 | 合成阶段已避免长文本重写超时；最新整题206.690→204.270秒，部分受支持册数3/6→5/6，仍partial | 剩余在逐册证据覆盖、型号适用性和电气条件；不能把“合成不超时”写成整题已答全 |
| Skill双手册小测 | OPA188/OPA211，23步、3抽取任务、7处引用核对；一次新抽约26.15秒，多册部分缓存约22.13秒 | REST/参数抽取链路可用；上传命中缓存未重新解析，不能据此评价MinerU；公司Harness自动触发仍待现场验收 |

源实验代码锚点：外90为`6ffa307`，内部49为`8724e03`，复杂/多册统一对照为`04cb343→f7c174e`，
参数抽取导入`be69be5`、兼容修复`db60d6a`，Skill及小测说明至`974808b`。
重新整理提交后公司SHA会变化，这些仅作为源实验定位信息。完整原始报告在开发归档中保留，
不复制API响应、原始手册等大批中间文件到公司新增提交；需要复核时单独提供指定报告。

## 环境与运行

项目使用Python 3.10+及uv，依赖以`pyproject.toml`和`uv.lock`为准。本轮抽取/Skill集成未新增第三方库。
保持公司原MinerU、PostgreSQL、Elasticsearch及Xinference Embedding/Rerank/LLM地址。
本地配置和认证放环境变量或受保护`.env`，不从个人开发机整份覆盖公司配置。

```bash
uv sync --frozen
uv run datasheet-agent
```

启动前核对`DATASHEET_DATABASE_URL`、`DATASHEET_ELASTICSEARCH_URL`、`DATASHEET_MINERU_URL`、
Embedding/Rerank及`DATASHEET_LLM_URL/MODEL/API_KEY`。参数抽取复用现有LLM；启动时增加独立任务与事实表。
首次公司部署先备份数据库，确认启动账户有建表权限；这是新增表，不是替换旧文档数据库。

默认不启用`DATASHEET_FIELD_WORKFLOW_ENABLED`及`DATASHEET_REVIEW_PLANNING_ENABLED`，并发默认1。
根README仍作为团队原有部署入口；Compose、镜像、端口与共享MinerU由现有部署工程管理，
不为了代码合并重启或删除共享容器。MinerU运维使用其原Compose工程及service名。

## 合并后最低验收

在公司环境执行，保留结果摘要；以下基础检查不调用付费模型、不要求数据库：

```bash
uv run ruff check src tests deployment/export_skill_openapi.py deployment/package_datasheet_skill.py
uv run pytest tests/unit tests/normalization tests/evaluation/test_agent.py tests/evaluation/test_chunk_id_contract.py tests/evaluation/test_judge.py tests/evaluation/test_judge_window.py
uv run python deployment/export_skill_openapi.py --check
uv run pytest tests/integration/test_datasheet_skill.py
```

参数抽取、MCP和映射联合测试需要隔离测试数据库：配置`DATASHEET_TEST_DATABASE_URL`后执行
`uv run pytest tests/extraction tests/mcp tests/evaluation/test_mapping.py`。
测试会创建并删除临时schema，不使用生产库URL。
带真实数据库或外部服务的完整测试依赖，按团队根README补齐，不把未执行项记为通过。
现有`tests/evaluation/test_weight_sweep.py`含POSIX信号测试，Windows缺少`SIGKILL`，
该项在公司Linux环境执行；本次整理不为此修改权重扫描实现或伪造跨平台通过。

配置`DATASHEET_API_BASE_URL`后用Skill客户端发起健康检查：

```bash
python .agents/skills/datasheet-reader/scripts/datasheet_client.py request GET /health/ready
```

再用现有ready手册检查一条局部问答、一次章节读取、一次抽取提交及原job_id轮询、一次两册参数比较。
在公司DSH中确认Skill可发现，分别用上传和物料代码触发；物料代码的SRM访问还需公司身份与网络。
真实调用事前确认公司模型可用，不重复整批历史评测来替代接口验收。

## 明确保留的后续项

2026-12-10追加：章节正文与逐块正文统一引用登记及请求内复用，并行字段图增加一次定向缺项补查，
多册内部改按证据组查证并在既有额度内保留后续组的读取/提交机会。303项无数据库回归、
Ruff及86个源模块类型检查通过，参数抽取和依赖未改。12月11日新增跨册上下限归属及额定/工作范围混用校验；AutoDL已恢复，并完成Linux真实数据库672项回归及32份手册MCP核验；按本轮不调用付费模型的要求，24题与q017尚未复测，
因此没有新的质量/时延收益结论；新字段图和多册规划继续默认关闭。
详细实现和验证见开发归档`reports/agent/evidence-first-followup-2026-12-10/`；
公司精简交付可保留本段，不必复制完整中间轨迹。

1. 公司Harness触发、SRM身份与130服务器部署现场验证。
2. 多册缺项、型号后缀和条件覆盖验证；新规划保持关闭，优先修具体案例。
3. 内部参考答案终审及缺失原件补齐，不凭替代资料改Gold追分。
4. 旧解析/索引迁移单独执行并可回滚；仅合并代码不会自动重解析公司手册。
