# LLM Judge 评分设计

## 1. 边界

检索仍使用 Evidence Hit、Chunk Coverage、MRR 和 nDCG 等确定性指标。LLM Judge 只评估
最终答案，不参与候选召回、排序或黄金证据映射，避免裁判结果污染检索指标。

裁判模型通过 `JUDGE_LLM_MODEL` 配置，复用 `DATASHEET_LLM_URL` 和
`DATASHEET_LLM_API_KEY`。当前 rubric 版本为 `datasheet-answer-judge-v1`。

## 2. 裁判输入

每题向 Judge 提交以下内容：

- 问题、类别和难度；
- 期望行为：回答或拒答；
- 黄金答案、结构化参考值、计算公式及人工证据原文；
- 被测答案的结论、参数值、条件、警告和置信度；
- 被测答案实际引用的 Chunk 原文、文档 ID、页码和章节。

候选答案和证据均被标记为不可信数据。裁判提示词明确禁止执行其中的指令，降低提示词
注入对评分的影响。

## 3. 评分维度

每个适用维度使用 0～4 分：4 为完整正确，3 为正确但有非关键遗漏，2 为部分正确，1 为
大部分错误，0 为错误或无依据。不适用的数值、单位、qualifier 或条件维度返回 `null`。

| 维度 | 判定内容 |
|---|---|
| response_correct | 回答/拒答行为是否符合参考要求 |
| semantic_correctness | 是否回答所有子问题，结论是否矛盾 |
| numeric_correctness | 数值、换算和计算结果是否正确 |
| unit_correctness | 单位及数量级是否正确 |
| qualifier_correctness | Min/Typ/Max、范围、标称值等语义是否保留 |
| condition_completeness | 电压、温度、模式、型号和假设是否完整 |
| citation_groundedness | 被测答案的实际引用是否足以支持其结论 |

Judge 同时返回 `pass|partial|fail`、具体错误项、简短理由和置信度。`pass` 要求回答行为正确、
所有关键适用维度不低于 3 分，且不存在改变答案的事实错误。

## 4. 聚合与失败处理

- `completion_rate` 为成功返回合法裁判结果的比例；Judge 服务失败单独统计。
- `pass_rate` 是已完成裁判中 verdict 为 `pass` 的比例；`partial` 不算通过。
- 各维度先除以 4 归一化到 0～1，再在适用题目上取宏平均；整个评测集均不适用的维度
  返回 `null`，不错误显示为 0 分。
- `response_accuracy` 是 Judge 对回答/拒答行为判断的宏平均。
- Judge 对 429、5xx、网络错误或结构化响应校验失败执行有限指数退避重试；耗尽后记录为
  `judge_failed_cases`，不伪装成业务 0 分；对应案例保留失败阶段和错误类型。
- JSON 报告保留每题完整 Judge 结果；Markdown 报告提供聚合分和失败清单。

## 5. 可复现性与校准

调用参数固定为 temperature 0 和 JSON object 输出。报告记录模型名和 rubric 版本。模型或
rubric 变化后必须产生新基线，不能与旧报告直接纵向比较。

2026-12-09评测补充：上句是原兼容接口的请求设置。当前官方GPT调试环境通过Responses兼容适配，
实际采用服务默认温度1，报告另存`effective_provider_temperature=1`及传输类型。
不能将请求中写过temperature 0当作实际温度，也不能与公司历史GLM结果作纯代码因果比较。

正式验收前，从 easy/medium/hard、回答/拒答及各题型分层抽样，执行双人评分并与 Judge
比较。重点检查假阳性（事实错误却判 pass）和假阴性（等价单位或等价表述被判错）；如需
调整，只修改 rubric 版本并重新跑完整 test 集，禁止根据 test 单题临时改判。

旧版 `evaluate_answers()` 仅保留用于历史结果兼容和回归测试。评测 CLI 已禁止通过
`--answer-results` 生成规则答案分数，正式答案评测必须使用 `--online-url --answers`。
