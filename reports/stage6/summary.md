# 阶段 6 最终评测摘要

评测日期：2026-09-10

## 配置

- 黄金集：34 题，32 题 runnable；独立 test 中 12 题 runnable。
- 索引：25 份黄金集手册，7,915 个 Chunk。
- 检索：Hybrid（BM25 + bge-m3）+ bge-reranker-v2-m3，候选 50，Rerank 保留 20。
- 生成模型：yjq-minimax-m3-openai，问答上下文 Top 6。
- Judge：yjq-minimax-m3-openai，rubric `datasheet-answer-judge-v1`。

## 检索结果

| 数据集 | Evidence Hit@5 | Hit@10 | 保留上限 Hit | Chunk Coverage@10 | MRR | nDCG@10 |
|---|---:|---:|---:|---:|---:|---:|
| tuning | 0.500 | 0.575 | 0.725（Top 20） | 0.575 | 0.388 | 0.389 |
| test | 0.333 | 0.458 | 0.583（Top 20） | 0.339 | 0.328 | 0.282 |

检索过程无调用失败，但 test Evidence Hit@10 未达到 0.90 验收门槛。

## 答案 Judge 结果

| 指标 | 结果 |
|---|---:|
| Judge completion | 12/12（1.000） |
| Pass / Partial / Fail | 4 / 0 / 8 |
| Pass rate | 0.333 |
| Semantic correctness | 0.396 |
| Numeric correctness | 0.464 |
| Unit correctness | 1.000 |
| Qualifier correctness | 0.750 |
| Condition completeness | 0.531 |
| Citation groundedness | 0.375 |

通过案例：9、12、43、87。失败案例：15、36、45、50、51、63、65、72。

## 延迟

| 阶段 | P50 | P95 |
|---|---:|---:|
| Hybrid | 387 ms | 473 ms |
| Hybrid + Rerank | 515 ms | 744 ms |
| Answer | 9.4 s | 71.8 s |
| Judge | 8.0 s | 17.7 s |

## 主要缺口

- 复杂管脚审查和“无某特性”的问题需要更完整的证据集合，当前 Top 20 仍会漏召回。
- 旧 Markdown 表格缺少 `<th>` 时，首条数据行可能被当成列头；MinerU/OCR 还存在
  `5.50.4` 等条件粘连，影响跨行条件归属和数值判断。
- 同一生成模型在复杂问题上有长推理、无最终 JSON 或偶发拒答，导致 id=36、45、63 等
  案例不稳定；id=45 单独烟测可正确回答两个 1085 μs，但本批次输出失败。
- 生成与 Judge 使用同一模型符合当前配置要求，但不是独立裁判，存在相关偏差风险；更换
  Judge 模型后必须按相同 rubric 重新建立基线。

结论：阶段 2～6 工程闭环已完成，当前质量指标未达到一期验收门槛。
