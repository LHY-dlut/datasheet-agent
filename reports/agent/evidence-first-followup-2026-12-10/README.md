# 章节证据复用与并行缺项修复：实施及验证记录

日期：2026-12-10开始，2026-12-11恢复联调。基于GitHub最新交付`f3b5de4`继续优化复杂字段图和多册查证。
**当前完成本地实现及303项回归，AutoDL已恢复基础服务；真实24题及q017准备运行，不发布尚未实测的通过率或提速结论。**
原模型评测保留在[上一轮统一对照](../workflow-convergence-2026-12-09/README.md)。

## 问题、代码与处理

| 已确认的问题 | 本轮改动 | 代码/验证 |
|---|---|---|
| 章节API返回真实chunk正文，但字段校验只承认get_evidence；多册汇总也只收该工具，导致重复补读或引用失效 | 用统一原文读取契约接收get_evidence及read_document_sections；检索摘要、错误结果和其他文档不进入完整证据池 | `agent/evidence_cache.py:raw_read_rows`、`field_workflow.py:evidence_registry`、`review.py:register_evidence`；新增正文/归属/旧Review与新计划路径测试 |
| 章节原文不能供后续组复用，章节请求也未缓存 | 组间共享真实读取消息；请求内缓存增加章节读取，key包含工具名、文档与cursor等读取参数 | `evidence_cache.py:read_once`、`field_workflow.py:run_group`；并发缓存、游标隔离与依赖组共读测试 |
| 串行有一次repair，分组并行直接结束；前置漏答可阻塞整个依赖分支 | 分组完成后最多补查一轮failed/not_found及其被阻塞分支；继承已读正文、实际已用额度和总截止时间，不重做已完成字段 | `field_workflow.py:investigate_fields/_investigate_groups`；漏项恢复、前置解锁、重复失败终止与无剩余额度测试 |
| 多册同层合并过粗，功能/管脚/电气表混成一大组 | 同册同依赖就绪条件下按evidence_group组织，必要前置优先，然后优先能覆盖更多必答项的组；结果仍按原计划顺序展示 | `field_workflow.py:_investigate_groups`；真实依赖和不同章节分组测试 |
| 额度按字段分配易挤占后续组，小组只剩2次工具额度时又预扣1次，不能在提交前完成检索→正文读取 | 在既有总额内为后续证据组保留基本读取和提交机会，再按字段权重分配余量；2～3次工具额度的小组不再预扣补读格 | 同文件及`tests/integration/test_review_frontiers.py`；6次工具/9次模型额度内完成3组的受控回归 |

最初新增章节回归在旧实现出现4处失败，证实登记、补读、最终引用池和缓存问题；
并行缺项回归也在旧路径复现一次漏答后直接结束。修复后针对性验证通过。
这些是可复现的工程缺陷；它们各自解释多少历史漏答，仍需真实运行轨迹与评测确认。

2026-12-11补充P2：区间上下限必须属于同一文档和目标型号；范围类别同时校验来源问题、事实、条件与比较scope，禁止将绝对最大额定值混入推荐工作范围。否定表达“not absolute maximum”保留原有正确处理。新增3项边界回归；参数抽取算法未动。

## 保持的边界与取舍

- 参数抽取实现、解析/归一化、索引、Gold、公开API模型和第三方依赖均未修改。
- 原Chat入口保持；字段图和新多册规划继续默认关闭，评测显式启用，未直接部署公司环境。
- 章节`truncated=true`表示仍有后续分页，不等于本页已返回块的content被截断；只认可实际返回的块，不宣称整章完整。
- 原文仍由真实读取接口提供；不能把search摘要或模型自行填写的文本升级为引用。
- 缓存仅在一次请求内，按工具和读取参数隔离；不共享兄弟模型的自由推断，不新增跨请求结果缓存。
- 补查最多一轮，继承原有预算；真实歧义不会仅因补查而变为已证实。未完成项继续列出。
- 分组更细可能增加模型提交轮次；最低额度分配也可能减少首组可用余量。是否改善多册覆盖，要与时延和调用数一起验证。
- 本轮不提高240秒等评测时限、不提高费用上限、不重置历史账本，也不为q017删除必答项或修改参考追分。

## 本地验证与环境

项目仍使用Python 3.10+和uv，沿用`pyproject.toml`与`uv.lock`，没有新增项目依赖。
环境变量、模型密钥和服务地址按根README配置，不能硬编码。

```bash
uv sync --frozen
uv run pytest tests/integration/test_section_evidence_reuse.py tests/integration/test_parallel_field_repair.py tests/integration/test_review_frontiers.py
uv run ruff check src tests
uv run mypy
uv run python deployment/export_skill_openapi.py --check
```

本次扩大回归还覆盖单册字段图、多册预算/合成、引用与Judge、规范化、Skill客户端等无数据库用例。
最终检查结果见[验证摘要](validation.json)。未运行的真实数据库和实时模型测试不算通过。

## 模型恢复后的固定验证

1. 核对新SSH、GPU、磁盘上旧资料和服务状态；保留旧应用、解析产物与索引，不自动重解析。
2. 复用上一轮24题及q017冻结输入、参考v1.1、模型、输出上限及预算；确认手册SHA/块数与原锁一致。
3. 全部候选结果使用同一已提交源码；保留原始失败，不拼接中间高分。
4. 对照字段覆盖、引用可追溯、数值与工况、重复读取、工具/模型调用和时延；服务answered与Judge结果分开。
5. q017仍只对同6册就绪资料比较，第7份缺件单列；M11标称/Max歧义、C12正则漏认均按原规则留分另注。

待评测前保留的历史基线：

| 范围 | 上一轮结果 | 本轮真实结果 |
|---|---|---|
| 复杂12题 | 字段36/37；中位48.461秒；MCP75次 | 待真实运行 |
| 多册12题 | 字段50/53；中位54.560秒；模型134次 | 待真实运行 |
| q017 | Judge partial；数值1/4、限定符0/4、条件1/4；至少1支持项的册数5/6 | 待真实运行 |

历史对照不是本轮新跑的before臂。若只复用它与新结果比较，需注明日期/负载变化与单次生成波动，
不能把所有差值归因到一个补丁。

## 开源参考

继续复用现有LangGraph与asyncio，没有迁移框架：
[LangGraph orchestrator-worker](https://docs.langchain.com/oss/python/langgraph/workflows-agents)、
[LlamaIndex子问题与数据源绑定](https://github.com/run-llama/llama_index/blob/main/llama-index-core/llama_index/core/query_engine/sub_question_query_engine.py)、
[Haystack异步Pipeline](https://docs.haystack.deepset.ai/docs/3.3/pipelines)。
这些提供编排模式；本项目追加文档归属、真实正文引用、必答项和失败保留约束，不直接过滤失败子问题。
