# 修正后 19 条 test 冻结配置一次性正式运行分析（frozen-exp-c-corrected）

> **性质声明**：本文记录冻结检索配置在修正后黄金集（19 条 test requirements）上的**唯一一次**
> 正式评测。运行前全部前检通过，命令只执行一次（exit code 0，耗时 18 秒），未做任何重试、
> 调参或二次运行。所有数字均直接来自 `reports/atomic/test-corrected-frozen-exp-c.json`，
> 无任何虚构或推算数据。

## 1. 运行前检（全部通过，只读检查）

| 检查项 | 要求 | 实测 |
| --- | --- | --- |
| 服务健康 | `http://127.0.0.1:8001/health` healthy | healthy（ES/embedding/rerank/LLM/mineru 全部 healthy） |
| 服务索引 | index=datasheet-agent-chunks-v2 | `.env` `DATASHEET_ELASTICSEARCH_INDEX_NAME=datasheet-agent-chunks-v2`，代码确认检索直连 index_name |
| 构建别名 | alias=datasheet-agent-chunks-v2-build → v2 | ES `_cat/aliases` 确认 |
| 生产别名 | 仍指向 v1 | `datasheet-agent-chunks-current` → `datasheet-agent-chunks-v1` |
| Rerank 配置 | top_n=50, raw_rank_weight=0.40 | `.env` `DATASHEET_RERANK_TOP_N=50`、`DATASHEET_RERANK_RAW_RANK_WEIGHT=0.40` |
| Embedding | max tokens=8192 | /health capabilities `max_input_tokens=8192`（bge-m3, dim=1024） |
| case54 | READY（已索引） | golden id=54（NewItemSSCM202112022961782）在 v2 有 1213 chunks |
| 构建规模 | count=9170 | ES `_cat/indices` v2 docs.count=9170 |
| 输出文件 | 不存在 | `test-corrected-frozen-exp-c.json/.md` 运行前均不存在 |

## 2. 执行命令（唯一一次）

```
uv run datasheet-agent-evaluate --golden dataset/golden/eval_golden.yaml \
  --atomic dataset/golden/atomic_retrieval.yaml \
  --evidence-map dataset/golden/evidence_map.yaml \
  --online-url http://127.0.0.1:8001 --split test --modes hybrid \
  --candidate-limit 50 --rerank --concurrency 1 \
  --index-version v2/frozen-exp-c-corrected-benchmark \
  --report-json reports/atomic/test-corrected-frozen-exp-c.json \
  --report-markdown reports/atomic/test-corrected-frozen-exp-c.md
```

- exit code：**0**
- 耗时：**18 秒**（2026-09-20 11:26 本地时钟；报告 generated_at=2026-09-20T03:26:00Z）
- 溯源：golden_sha256 `52d52259…`，atomic_sha256 `64779c9e…`，evidence_map_sha256 `aa17686a…`

## 3. 完整性校验

| 校验项 | 结果 |
| --- | --- |
| evaluated requirements | **19** ✓ |
| retrieval failures | **0** ✓（19/19 case `failure=null`） |
| document isolation | **100%** ✓（1900/1900 候选 chunk 与所属 case 的 document_id 一致，0 违规） |

## 4. 核心指标（hybrid+rerank，即冻结生效配置，19 条 test）

| 指标 | @5 | @10 | @20 |
| --- | ---: | ---: | ---: |
| Evidence hit | 0.6684 | 0.8105 | 0.8368 |
| Requirement success | 0.4737 | 0.7368 | 0.7368 |
| Chunk recall | 0.5479 | 0.6336 | 0.7667 |

- MRR = **0.6990**
- nDCG@10 = **0.5783**

原始 hybrid（无 rerank）对照：Evidence hit@10=0.7316、Requirement success@10=0.6316、
Chunk recall@10=0.6091、MRR=0.6863、nDCG@10=0.5543。rerank 使 success@10 +10.5pp，
但 success@5 由 0.5263 降至 0.4737。

## 5. 分组指标（hybrid+rerank）

| 分组 | n | Evidence hit@10 | Success@10 | Chunk recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| category:condition_lookup | 6 | 1.000 | 1.000 | 0.811 | 0.806 | 0.726 |
| category:device_type | 3 | 0.833 | 0.667 | 0.519 | 0.667 | 0.457 |
| category:parameter_lookup | 1 | 0.000 | 0.000 | 0.000 | 0.083 | 0.000 |
| category:pinout | 9 | 0.767 | 0.667 | 0.624 | 0.707 | 0.584 |
| format:text（正文） | 4 | 1.000 | 1.000 | 1.000 | 0.875 | 0.908 |
| format:table（表格） | 8 | 0.750 | 0.750 | 0.593 | 0.535 | 0.527 |
| format:mixed（表格正文混合） | 7 | 0.771 | 0.571 | 0.471 | 0.786 | 0.449 |
| scope:local（局部查询） | 15 | 0.867 | 0.800 | 0.728 | 0.728 | 0.650 |
| scope:exhaustive（穷举查询） | 4 | 0.600 | 0.500 | 0.279 | 0.591 | 0.310 |

观察（仅陈述事实）：
- 正文（format:text）4/4 全指标满分；表格正文混合（format:mixed）最弱，success@5=0.000。
- 穷举类（scope:exhaustive）chunk recall@10 仅 0.279，是 evidence 覆盖的主要短板。
- parameter_lookup 仅 1 条（45:adc_conversion_times），全部未命中，统计意义有限。

## 6. 逐题未命中 / 退化案例

**Requirement success@10 = 0 的 5 条**（占 19 条的 26.3%）：

| Case | Evidence hit@10 | 首个相关 rank（rerank 后） | 现象 |
| --- | ---: | ---: | --- |
| `9:i2c_pin_electrical_type` | 0.50 | 2 | 部分 evidence 命中但 requirement 未满足 |
| `45:adc_conversion_times` | 0.00 | 12 | 全部 evidence 排在 10 名之外 |
| `50:pin_mapping` | 0.00 | 32 | 引脚映射表召回极深（raw 阶段 47） |
| `54:bus_interface_pins` | 0.40 | 1 | 首条相关在第 1 位，但多行证据仅覆盖 40% |
| `87:device_type` | 0.50 | 2 | 部分 evidence 命中但 requirement 未满足 |

**rerank 相对 raw 退化的 6 条**（classification=regressed，均仅首相关排名后移 1 位，
Evidence hit@10 无一下降）：

`9:i2c_pin_electrical_type`(1→2)、`50:pull_resistor`(1→2)、`51:connector_classification`(1→2)、
`54:open_drain_pins`(2→3)、`72:ron_conditions`(2→3)、`87:device_type`(1→2)。

rerank 改善的 5 条中包含两个大幅提升：`50:device_type`(29→1，success 0→1)、
`54:powerup_pwm_default_levels`(10→1)。汇总：improved=5，regressed=6，unchanged=8。

## 7. 门槛判定

- **Evidence hit@10 = 81.05% < 90%，未达门槛；Requirement success@10 = 73.68% < 85%，未达目标**。
- 对照 tuning 集（28 条）Exp C 阶段 0.9643：test 集表现显著低于 tuning，主要差距来自
  穷举/scope:exhaustive 与表格正文混合类问题，以及上表 5 条未满足 requirement 的 case。
- 依据一次性运行约束，本结果为最终事实记录，不再复跑、不据此调参。
