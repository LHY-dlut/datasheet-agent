# 内部gold20拆分单册：当前49题诊断回归

已重新运行相同49题：**{'partial': 20, 'pass': 26, 'fail': 3}**；最终Agent异常0，Judge异常0。
这是75道候选题中资料具备的49道诊断，**正式75题评测未完成，正式通过率不计算**。
9道参考争议仍单列，26道缺件/关键证据不足未运行，原参考未改。49题只覆盖20道父题中的13道，另7道没有任何就绪子题，见scope-audit.json。

## 固定范围与运行方式

- 复用原Chat入口，当前代码`cceb9e86404fba252b671512a9f2e314910664c5`；ID输出约束和单参数/默认条件查证开关均为1，与外90完整评测同一prompt `e0802678db71d3f12fe4dae08dd811556a212dc3f3c8d842c2c89fc8fd17ea95`。
- Agent/Judge均gpt-6.2-sol，输出8192，温度使用官方默认1，concurrency=4，timeout=600，recursion_limit=40；Judge证据窗口24、每块3000字符，Responses兼容层保留文本/角色/Schema校验。原中间轮concurrency=2，耗时不当作单变量因果对照。
- 当前Agent和MCP均使用同一源码；8008原批35题、8009补件14题，PG元数据由原库只读快照复制、原8003/8004服务保留。现有ES索引仅查询，原PDF/解析/chunks字节不变。**不宣称内部语料已应用新归一化重建，也不把外37的重解析、表格清理或标题修复算作本轮收益。**
- 付费调用前完成全部PDF/Markdown/middle_json/structured/chunks文件字节锁和35个文档记录的真实MCP检索→ID→原文/归属核验；结束重复校验。35个跨索引文档记录对应34份不同PDF。新服务不再展示未实现的search filters字段，空outline游标按未提供处理；预检无LLM调用。文件/索引数量不变，没有解析、归一化或重索引操作。
- 题干、Gold、参考引文不变；source_yaml_sha256=`ce2ebba0d7560028a998595b3b0f1d57e526c04e36749be2e7007e3c1e39c8cc`，candidate_sha256=`32bcfddce660749c42b95bd5264ba4e1fa7f3485b0fefec33c2d9f14677a6612`。输入全部仍blocked/unreviewed，显式诊断调用evaluate_case，不冒充人工审核通过。
- 源gold20的上述SHA为Windows原始CRLF字节；Git LF版本SHA为eee7d1c551a0e94827d1705a89b2b2dda45a381d0d45fbe9807df59d157e099d。已验证当前源码工作树与历史源文件raw完全相同，LF归一化内容也与Git对象完全相同，详见source-gold-audit.json。

## 对比结果（不可混淆三种实验）

| 范围 | 历史原始作答 | 本轮新Agent+Judge | Judge选证空池：历史→本轮 | 引用分均值/4：历史→本轮 |
|---|---|---|---|---|
| 全部49诊断 | {'partial': 24, 'pass': 21, 'fail': 4} | {'partial': 20, 'pass': 26, 'fail': 3} | 26→0 | 3.020→3.633 |
| 未预先隔离40（仍未终审） | {'partial': 18, 'pass': 20, 'fail': 2} | {'partial': 14, 'pass': 24, 'fail': 2} | 22→0 | 3.125→3.700 |
| 参考争议9 | {'partial': 6, 'fail': 2, 'pass': 1} | {'pass': 2, 'partial': 6, 'fail': 1} | 4→0 | 2.556→3.333 |

历史仅补Judge的40题结果为{'partial': 17, 'pass': 21, 'fail': 2}，run_type=rejudge_only；它未生成新Agent答案，不能冒充本次优化前的同条件A/B控制组。
另保留新Agent接旧MCP的49题中间轮：{'pass': 27, 'partial': 19, 'fail': 3}，49题ID合同有效，但36题发生工具拒绝后纠错，不能当完整最新版后端验收。当前完整新后端另起实验、全部49题首次执行，不拼接旧答案或挑选高分。原件见old-backend-agent-only-results.json。
中间轮共47次工具错误（35次非空过滤器、10次空游标等、2次非空无效游标）；当前完整后端2次，均为模型构造无效游标后的有效拒绝，不能取消游标归属/版本校验来追求零错误。
相对历史原始判定：7题partial→pass，2题pass→partial，1题fail→partial，3题fail仍fail，其他原判不变。3道fail和2道退步的独立说明见latest-case-audit.json。
本轮ID合同有效49/49；未知ID题号[]。内部历史expected_response全按answer假设，正确拒答如无ID也会触发合同不合格，需要独立复核标签，不能据此强配无关引用。
Agent耗时中位数：历史61.804s→本轮45.751s；本轮P95为106.929s。服务负载/模型随机性未做同步控制，不把观察到的时间差归为纯提示词因果效果。

本轮是一轮历史对照迁移诊断，包含提示词、ID选证与Judge兼容性等组合变化，并有模型随机性；不能分摊各模块的因果收益。Gold争议修订必须另版本、另实验，不能在本轮中途改分。
有效ID只证明标识与工具原文对应，不证明每个结论或附带条件都被支撑；仍须看Judge各维度与源文。

## 后续优化边界

1. 先审清“题干必答字段、必要适用条件、可选补充”三者范围。Max问题不能机械要求未问的Min；EN是否属于输入侧应明确。原分数保留，规则修订另版本。
2. 对型号/封装/订货选项先做适用性核验，再收集各必答参数及工况的证据；不要仅从通用封装图确定型号特有引脚，也不要无依据忽略后缀差异。
3. 两道q015结构分类题需要直接的分类依据。TTL/CMOS驱动兼容性不等价输入级结构；端点漏电限制不等价整个输入范围的结构保证。显式ID及默认工况约束未解决此类推理问题。
4. 补26题原件或关键证据，完成历史参考的人工终审后，才建立正式75题基线。跨手册聚合与复杂子图能力不由本批结果证明。

后续涉及的模块应分开处理：agent/chat.py保留通用ID约束，但先区分单参数与同册多字段请求、列清必答字段再核验；retrieval层仅在确认相应字段未召回时补同参数/引脚/工况检索；内部数据参考先绑定文档版本、修订可审计记录；evaluation/judge.py如需收紧“只评题干要求与必要条件”的规则，应新rubric/新实验，不重写本轮评分。不需要为此迁移Review或先实现多手册大框架。

逐项来源风险与本轮独立审查见source-risk-audit.json；其中既有Agent缺口，也有Gold/题干/版本不一致，不应全部归因于同一模块。
新增TPT29548来源复核见tpt29548-source-review.json：当前绑定PDF的第20页订购表只列TS5R/QF8R，文字层未见TS5R-S；第6/8/9页VIL单位为V，与中间轮Judge要求说明mA印刷错误不符。-S原附件与当前官网替代件SHA不同，此新风险只标注、不在看过分数后改9/40的冻结分组。

## 记录与复现

完整trace见results.json，逐题历史/新判与分数见cases.csv，未通过与合同异常见bad-cases.json，固定题干/参考见frozen-selected-input.json，原文指纹见corpus-lock.json。公开trace仅剥离提供商不透明推理状态，私有原件与双SHA保留。

依赖与服务配置沿用根README：`uv sync --frozen`；PG/ES、MCP、Embedding/Rerank及模型服务需可达，密钥只用环境变量。未新增依赖或修改生产代码。
实际诊断包装保存在忽略目录local-notes/deployment/run-internal49-current.py；它先校验冻结输入/源码/语料，再从历史参考构造blocked GoldenCase并显式调用evaluation.agent.evaluate_case。该包装不作为正式75题CLI绕过审核的入口。
原外90的85/4/1结果保持不变，不能把内部样本混入外部成绩。
