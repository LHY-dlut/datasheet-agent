# 夜间修复、同源重解析与外部90题回归

**入口审计更正**：本目录跑的是 `chat.py` 自由文本Agent，没有经过项目现有的Review结构化chunk ID校验链路。
因此，以下数据仅是Chat配置诊断，不能作为用户更新后的Review措施验收。详见[入口审计](ENTRYPOINT_AUDIT.md)。

本轮尚未完成90题：状态 `stopped_for_inspection`，已完成尝试 66/90；判定 {'pass': 63, 'partial': 1, 'fail': 1}。不计算正式新通过率，不能据此宣称提升。
上一轮修复引用供证后的对照为 **87 pass / 0 partial / 3 fail**，属于固定答案重判；原GLM历史90/90报告保留。

## 修复及原因

| 模块 | 修复 | 原因与取舍 |
|---|---|---|
| adapters/mineru.py、ingestion/service.py | 同一GET最多3次，退避0.5/1秒；创建响应丢失记录submission_unknown并阻止盲目重提 | ReadError不应导致重复解析；不承诺远端exactly-once或未知作业自动对账 |
| mcp/inputs.py、mcp/server.py、doc/mcp-tools.yaml | 工具不公布未实现filters/cursor；章节空cursor读首页；同步导出契约 | 降低工具参数误导；依赖旧预留字段的客户端需要移除参数 |
| normalization/service.py | 电气表整行重复的无数字文本分组转为参数检索上下文，保留原表及后续行号 | 至少含两个Min/Typ/Max列才启用；避免OFFSET VOLTAGE成为伪值，普通枚举和数字行保留 |
| agent/chat.py | 通用提示词核对默认条件、区分室温/全温、不推导缺失字段为0 | 针对工况/拒答边界，不硬编码型号、题号、数值；收益由真实回归确认 |
| tests | 新增查询恢复、重复提交保护、分组上下文、MCP契约与空游标测试；更新旧上传接口假服务 | 不通过修改业务Gold掩盖错误；历史34题fixture缺失明确跳过 |

沿用现有HTTPX、FastMCP和归一化链路，未新增依赖。HTTPX内置传输重试仅覆盖连接错误/连接超时，
因此在现有客户端小范围补充幂等GET的读取错误与临时HTTP状态处理，见 [HTTPX官方实现说明](https://github.com/encode/httpx/blob/master/docs/advanced/transports.md)。

## 验证与重解析

- 代码提交 `63292960870dbd7124fc8e1fad1d67010ba6928b`；实际导入10个关键模块与Git字节一致（换行差异单独记录）。
- 完整自动测试 **569 passed / 1 skipped / 4 deselected**，Ruff和mypy（71个源码模块）通过。跳过原因：历史34题金标未随仓库发布；未执行4项实时推理测试。
- 同一旧解析产物的独立归一化对照：37份，移除180条分组伪参数，其他行数值文本变更0，新增数值行0；旧产物未改写。
- 重新解析 **37份 / 2828页**，advanced整篇串行；37个新Provider job，上传PDF字节与上一轮全部一致；独立PG、存储和ES，解析结束后冻结索引。
- 新chunks **38432**；带页码 **38432**，带bbox **38432**；MD与旧产物字节相同 0/37份。
- 服务解析时长合计 **2829.389秒**，上传至ready观察耗时合计 **3484.797秒**。两者范围不同，不能混称模型推理时间。
- OPA2993默认/特殊共模、OPA188室温/全温值做定向行核验。页码/bbox覆盖属于可追溯性，不是全册语义准确率；详见parse-quality.json。

## 实际变化、未解决项与中断恢复

- 原失败题1：本轮正确回答默认工况±0.25mV，并保留表头条件，Judge为pass。原失败题88：明确CPU核心数不适用/未提供，不推导为数值0，Judge为pass。这是定向病例验证，不等同于全量提升。
- 题49仍为fail：新答案已同时给出510µA默认条件与600µA全温条件，引用/条件维度均为4；Judge认为主结论先写600不符合510 Gold。题干未限定温度，业务默认口径待确认，原判与Gold保留；见case49-scope-review.json。
- 题21为partial：拒答MTBF数值语义正确，但无引用被判citation=0。上轮相近的无引用拒答曾判pass/citation=4。两次答案字节不同，不能声称已证明同输入随机性；需要明确拒答引用与检索覆盖规则，不能随意引用目录证明全文不存在；见case21-refusal-review.json。
- 同PDF重复解析的文本并非完全一致；NCP1117曲线估读值出现约54/53等差异。遮蔽图像链接/空白后仍有变化，最低词元集合相似度0.81145；这是复现风险诊断，不是语义准确率。所有曲线、表格尚未逐图/逐行人工终审。
- 初次运行：64题执行尝试，63题判定为61pass/1partial/1fail，另1题Agent被准入保护阻断、26题未启动。私有原始results.json完整保留。
- 原63个已完成判定全部复用，包括partial/fail；从题62的4条成功工具消息恢复，无需重新执行已完成工具调用。恢复逻辑3项离线测试通过，真实消息往返校验一致。
- 串行恢复后：65题判定为63pass/1partial/1fail；题62与64新增pass，题65已生成答案但Judge未完成，另24题未运行。65个已有判定后续不因追分而重判。恢复时并发上限1，原阶段2，延迟统计需区分阶段。
- 当前外部API调用环境发生连接中断且未取得usage，随后准入保护阻止重试；不是器件参数回答错误，也不能据此断言官方平台额度耗尽。恢复计划保留题65答案，仅补Judge，再执行24题首次Agent/Judge。
- 最新组合结果为 `results-resume1.json`，原63个判定与初段逐字段一致（recovery-proof.json）；两份报告不要简单相加。当前不能报告新的90题通过率，`comparison.json` 的正式after.metrics为null。

## 评测口径

截至首次恢复，66个已回答题的同题子集延迟如下。它们尚非完整90题，且恢复阶段串行，不能据此声称整体提速或作单变量归因。

| 指标 | 上轮GPT同66题 | 本轮同66题 |
|---|---:|---:|
| Agent中位耗时 | 28.397s | 31.753s |
| Agent P95（nearest rank） | 56.111s | 59.860s |
| AI消息次数 | 270 | 281 |
| 工具调用次数 | 216 | 228 |

当前观察到更多条件核验调用与一定延迟增加，未出现600秒超时；这是质量约束的成本，不能只报告定向题改善而隐藏调用开销。
题62包含首次中断与续跑的累计活跃耗时；等待授权时间不混入单题耗时。原始统计见latency-subset.json。

Gold SHA固定 `8d35bb898177d62ca40fb0b9f4a03c7e8949b204b708d17ff8cfbc9ad5f5cd3e`；
Agent/Judge同为GPT，Judge Responses、8192输出上限、24条证据窗口与上一轮一致。
新提示词、工具契约、分组归一化和新解析产物是变化项，因此只能报告端到端变化，不能将差值全部归因于某一模块。
内部9例参考争议未覆盖Gold，缺原件/版本/业务口径仍待审；本报告不冒充正式内部75题评测。
`response_accuracy` 仅表示应答/拒答行为是否符合参考要求，不等于数值正确率或总通过率。
本轮先跑历史失败题1/49/88，再跑其余全部题；90题名单、Gold和统计分母未减少，未挑选重判直到pass。

## 环境与运行

环境搭建、环境变量、uv依赖、MinerU/PG/ES配置见仓库根README；API Key只通过环境变量提供。
运行环境Python3.12，MinerU4.0.12，bge-m3与bge-reranker-v2-m3使用现有服务。
必须先用独立数据库/索引/存储完成37份解析并冻结SHA，再运行评测，禁止边入库边跑90题。

```bash
uv sync --frozen
uv run ruff check src tests
uv run mypy
DATASHEET_TEST_DATABASE_URL=postgresql://... uv run pytest -k 'not live_reasoning_separation'
uv run datasheet-agent-mcp-export --check
uv run datasheet-agent-evaluate-chat --help
```

本轮原生上传得到doc-SHA标识；评测先验证Gold的legacy身份，再按corpus-lock.json映射，通过GoldenCase.model_copy仅更新document_id路由，问题与答案不改。
普通CLI默认legacy标识；不能直接套旧run_eval.sh冒充本轮结构化入库、GPT/Responses及参数口径。
部署包装与账号配置为仅本地材料；正式报告保留输入/代码/产物指纹、模型参数、路由表、逐题消息和中断恢复证据，API Key不入库。

逐题外显消息/工具调用/供证及失败状态在 `results-resume1.json` 与初段results.json中保留；comparison.json不作为另一个新实验。
公开trace仅去除提供商不透明的加密推理状态/推理内部字段，不改问题、回答、工具结果或判分；精确续跑使用未脱敏私有原件。
publication-manifest.json分别记录私有原件SHA、公开文件SHA和移除字段，recovery-proof中的原件哈希不能直接与公开派生文件混比。
未完成项保留90题分母，不通过改Gold、隐藏失败或挑选重判冒充全量提升。
