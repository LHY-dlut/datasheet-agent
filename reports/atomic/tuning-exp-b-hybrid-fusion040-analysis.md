# Exp B — hybrid rerank 与 raw rank reciprocal-rank 融合（raw weight=0.40）消融分析

生成时间：2026-09-16
实验类型：atomic tuning 消融（单变量）
消融参数：`DATASHEET_RERANK_RAW_RANK_WEIGHT`：baseline/exp-a = 0（纯 rerank 顺序）→ Exp B = 0.40
继承配置：`DATASHEET_RERANK_TOP_N=50`（同 Exp A）

## 1. 实验目的与配置

baseline 的 rerank 阶段（bge-reranker-v2-m3）按纯 reranker 得分顺序返回结果。Exp B 在 reranker 返回的候选上，把 **raw rank（检索原始位次）** 与 **rerank 位次** 按 reciprocal-rank 做融合：

```
fusion_score = raw_weight / raw_rank + (1 - raw_weight) / (rerank_rank + 1)
```

当 raw_weight=0.40 时，raw 检索位次占 40% 权重、reranker 相对顺序占 60%，意图是在不做大改动的前提下，把「reranker 排序偏差导致证据被推出 top-10」的 case 拉回命中窗口。本实验只跑 tuning split、只跑 hybrid 模式。

| 项 | baseline | Exp A | Exp B |
| --- | --- | --- | --- |
| 服务环境 | production | production | production |
| 索引名 | datasheet-agent-chunks-v2 | datasheet-agent-chunks-v2 | datasheet-agent-chunks-v2 |
| 索引 alias | datasheet-agent-chunks-v2-build | datasheet-agent-chunks-v2-build | datasheet-agent-chunks-v2-build |
| RERANK_TOP_N | 10 | 50 | **50** |
| RERANK_RAW_RANK_WEIGHT | 0 | 0 | **0.40** |
| 端口 | 8001 | 8001 | 8001 |
| --split | tuning | tuning | tuning |
| --modes | bm25,vector,hybrid | bm25,vector,hybrid | **hybrid** |
| --candidate-limit | 50 | 50 | 50 |

> 注：Exp B 只跑 hybrid，故下表指标对比仅在 hybrid / hybrid+rerank 两个 stage 展开；baseline 与 Exp A 均取各自的 hybrid 系 stage。融合只作用于 rerank 后处理阶段，因此三个 run 的 raw（未 rerank）hybrid 指标完全一致，可作为对照基线确认实验隔离。

## 2. 运行与状态确认

- 优雅停止原服务（pidfile 260557）→ 8001 释放。
- 以隔离配置重启（pid 305855/305860），日志 `/tmp/datasheet-agent-v2-exp-b.log`，pidfile 更新为 `/tmp/datasheet-agent-v2-build.pid`。
- 运行进程环境确认：`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`、索引/alias/端口均正确注入。
- `/health` 返回 `healthy`（environment=production；mineru / elasticsearch / embedding / rerank / llm 均 healthy）。
- ES alias 状态确认：
  - `datasheet-agent-chunks-v2-build` → `datasheet-agent-chunks-v2` ✓
  - `datasheet-agent-chunks-current` → `datasheet-agent-chunks-v1` ✓
  - `datasheet-agent-chunks-v2` count = **7957** ✓
  - `datasheet-agent-chunks-v2` 仅挂 build alias，无生产 alias 泄漏 ✓
- 评估报告：`Failures: 0`（评估执行过程无失败/报错）；未切生产 alias、未改代码/数据/ES 内容、未跑 test split、未调用 /v1/ask。

## 3. 指标对比（hybrid + hybrid+rerank）

### 3.1 hybrid（raw，未 rerank）——三个 run 完全一致（隔离性验证）

| 指标 | baseline | Exp A | Exp B |
| --- | ---: | ---: | ---: |
| Evidence hit@10 | 0.7679 | 0.7679 | 0.7679 |
| Requirement success@10 | 0.7500 | 0.7500 | 0.7500 |
| MRR | 0.3632 | 0.3632 | 0.3632 |

> raw 阶段无任何差异，证明 raw 检索、candidate、索引一致，融合改动只生效于 rerank 后处理。

### 3.2 hybrid+rerank（核心对比）

| 指标 | baseline | Exp A | Exp B | B−A delta (B−baseline) |
| --- | ---: | ---: | ---: | ---: |
| Evidence hit@5 | 0.7321 | 0.7321 | **0.7679** | **+0.0358** |
| Evidence hit@10 | 0.8393 | 0.8393 | **0.8929** | **+0.0536** |
| Evidence hit@20 | 0.8393 | 0.8393 | **0.8929** | **+0.0536** |
| Requirement success@5 | 0.7143 | 0.7143 | **0.7500** | **+0.0357** |
| Requirement success@10 | 0.8214 | 0.8214 | **0.8929** | **+0.0715** |
| Requirement success@20 | 0.8214 | 0.8214 | **0.8929** | **+0.0715** |
| Chunk recall@10 | 0.8214 | 0.8214 | **0.8512** | **+0.0298** |
| Chunk recall@20 | 0.8214 | 0.8214 | **0.8750** | **+0.0536** |
| MRR | 0.4994 | 0.5031 | **0.4888** | **−0.0106** |
| nDCG@10 | 0.5734 | 0.5734 | **0.5714** | −0.0020 |

**要点：**
- @5 / @10 / @20 的 Evidence hit 与 Success 全线上升，是三个配置里唯一显著拉高相关性指标的改动。
- 代价是 **MRR 下降 0.0106**（0.4994→0.4888）与 nDCG@10 微降 0.002：融合牺牲了少量 top-1 精度，换取 top-10 命中率的大幅提升——对本项目阈值口径（@10）是净正向的换位。
- Exp A（仅加大 top_n）对 hybrid+rerank 的 MMR 仅 +0.0037、@10 全不变；Exp B 是真正的质量杠杆。

## 4. Success@10 gains / losses

以 baseline 的 hybrid+rerank 为基准，逐 case 对比 Success@10：

| 方向 | case | baseline | Exp B | 说明 |
| --- | --- | ---: | ---: | --- |
| **GAIN (+1)** | `14:device_type` | 失败 (0) | **成功 (1)** | evidence 从 0.50→1.00（第二个 anchor 被拉回 top-10）|
| **GAIN (+1)** | `30:maximum_input_voltage` | 失败 (0) | **成功 (1)** | rerank 位次 None→7，被拉回 top-10 |
| **LOSS** | — | — | — | 无任何 success 退化 |

- **Success@10 gains = 2，losses = 0** → 25/28 = 0.8929（baseline 23/28 = 0.8214）。
- 相对 Exp A 同样净增 2 个成功 case（Exp A 与 baseline 同为 23/28）。

## 5. Evidence anchor gains / losses

Evidence hit@10 是逐 case 对 required_evidence_ids 求命中比例后平均（baseline 总加和 23.50/28 = 0.8393）。

| 方向 | case | anchor delta | 说明 |
| --- | --- | ---: | --- |
| **GAIN** | `14:device_type` | **+0.5** | 第二个 required anchor 由 top-10 外被融合拉回 |
| **GAIN** | `30:maximum_input_voltage` | **+1.0** | 唯一 anchor 由 top-10 外（None）被拉回至 rank 7 |
| **LOSS** | — | 0 | 无 anchor 损失 |

- **Evidence anchor 总加和 23.50 → 25.00（+1.5），losses = 0**。

## 6. 重点 case 排名：14 / 23 / 30 / 64 / 70

前缀对应：14=device_type，23=maximum_power_dissipation，30=overvoltage_clamp / maximum_input_voltage，64=reset_io_characteristics，70=device_type / output_capacitance。

表中 `rerank rank` 为 hybrid+rerank 的 first_relevant_rank（None = top-10 内未找到任何证据）；succ=Requirement success@10，hit=Evidence hit@10。

| case | run | raw rank | raw succ/hit | rerank rank | rerank succ/hit |
| --- | --- | ---: | ---: | ---: | ---: |
| `14:device_type` | baseline | 5 | 0 / 0.50 | 5 | 0 / 0.50 |
| | Exp A | 5 | 0 / 0.50 | 5 | 0 / 0.50 |
| | **Exp B** | 5 | 0 / 0.50 | **5** | **1 / 1.00** ✓ |
| `23:maximum_power_dissipation` | baseline | 19 | 0 / 0.00 | None | 0 / 0.00 |
| | Exp A | 19 | 0 / 0.00 | 31 | 0 / 0.00 |
| | **Exp B** | 19 | 0 / 0.00 | **31** | 0 / 0.00 ✗ |
| `30:overvoltage_clamp` | baseline | 1 | 1 / 1.00 | 1 | 1 / 1.00 |
| | Exp A | 1 | 1 / 1.00 | 1 | 1 / 1.00 |
| | **Exp B** | 1 | 1 / 1.00 | **1** | 1 / 1.00 ✓ |
| `30:maximum_input_voltage` | baseline | 4 | 1 / 1.00 | None | 0 / 0.00 |
| | Exp A | 4 | 1 / 1.00 | 23 | 0 / 0.00 |
| | **Exp B** | 4 | 1 / 1.00 | **7** | **1 / 1.00** ✓ |
| `64:reset_io_characteristics` | baseline | 18 | 0 / 0.00 | None | 0 / 0.00 |
| | Exp A | 18 | 0 / 0.00 | 35 | 0 / 0.00 |
| | **Exp B** | 18 | 0 / 0.00 | **41** | 0 / 0.00 ✗ |
| `70:device_type` | baseline | 1 | 1 / 1.00 | 1 | 1 / 1.00 |
| | Exp A | 1 | 1 / 1.00 | 1 | 1 / 1.00 |
| | **Exp B** | 1 | 1 / 1.00 | **1** | 1 / 1.00 ✓ |
| `70:output_capacitance` | baseline | 43 | 0 / 0.00 | 6 | 1 / 1.00 |
| | Exp A | 43 | 0 / 0.00 | 6 | 1 / 1.00 |
| | **Exp B** | 43 | 0 / 0.00 | **9** | 1 / 1.00 ✓ |

**解读：**
- `30:maximum_input_voltage` 是 Exp B 最关键的修复点：baseline/Exp A 的**纯 rerank 把原本 raw 在 rank 4 的成功证据推到了 top-10 之外**（Not Found），导致该 case 从成功退化为失败；raw-rank 融合（0.40）把它拉回 rank 7，恢复成功。这是「reranker 排序偏差伤害既有命中」的一例，融合对此类 case 直接止损。
- `14:device_type` 在 baseline 下只命中 1/2 个 anchor（第二个 anchor 在 top-10 外），融合把第二个 anchor 拉回窗口，0.50→1.00 翻转成功。
- `23:maximum_power_dissipation`、`64:reset_io_characteristics` 在三个 run 中均为**失败**：raw rank 分别为 19 / 18，rerank 后仍落在 31 / 41 位（均 >10）。raw 阶段证据位次就过于靠后，融合只能微调、无法跨过 @10 窗口 —— 这是「raw 召回/candidate 阶段」的固有短板，非 rerank 窗口问题。
- `70:output_capacitance` 三 run 均靠 rerank 从 raw 43 拉到 ≤10 成功；Exp B 下位次 6→9 仍 ≤10，无损。
- `70:device_type`、`30:overvoltage_clamp` 本就 rank 1，三 run 稳定成功。

## 7. 门槛判定（0.90 / 0.85）

门槛来源（`doc/器件手册问答服务实施计划.md` / `doc/器件手册Agent项目需求分析与方案设计.md §18.3`）：
- 知识库检索 **Evidence hit@10 ≥ 0.90**；
- 端到端/成功口径 **Requirement success@10 ≥ 0.85**。

取 Exp B 最佳 stage（hybrid+rerank）：

| 口径 | Exp B | baseline | 门槛 | 判定 |
| --- | ---: | ---: | ---: | --- |
| Evidence hit@10 | **0.8929** | 0.8393 | 0.90 | ✗ 未达（差 0.0071，即多命中 1 个 evidence anchor 即过线）|
| Requirement success@10 | **0.8929** | 0.8214 | 0.85 | ✓ **达成** |

**结论：**
- **Success@10 达标**（0.8929 ≥ 0.85），且较 baseline 大幅拉升 +0.0715。
- **Evidence hit@10 未达 0.90**（0.8929），距离门槛仅差一个 evidence anchor 的命中量（25.0/28，需 25.2/28）。这是 Exp B 目前唯一未达标项，且已非常接近。

## 8. Failures 与文档隔离

- 评估执行 `Failures: 0`（无评估器/请求错误）。
- Exp B hybrid+rerank 下 success@10=0 的失败 case（共 3 个，distinct document）：
  - `13:propagation_delay` → `legacy:SPEC2023041800171`
  - `23:maximum_power_dissipation` → `legacy:SPEC2021060400162`
  - `64:reset_io_characteristics` → `legacy:SPEC2025111900060`
- 三者分属不同文档，**无跨文档串扰/证据污染**；全部为单文档内的检索未命中（证据 raw 位次 18–43、rerank 后仍 >10）。失败口径与「是否达到 0.90/0.85」判定相互独立、无隔离性问题。

## 9. 结论与建议

1. **raw-rank reciprocal 融合（weight=0.40）是迄今最有效的单变量改动**：hybrid+rerank 的 Success@10 0.8214→0.8929（+0.0715）、Evidence hit@10 0.8393→0.8929（+0.0536），@5/@10/@20 全线提升，且 Success 口径**已跨过 0.85 门槛**。
2. **零代价翻案，无退化**：相对 baseline，Success@10 净 +2、losses=0；Evidence anchor 净 +1.5、losses=0。融合避免了纯 rerank 把 raw 高位证据（如 30:maximum_input_voltage 的 rank 4）推出 top-10 的伤害。
3. **唯一短板是 MRR 小幅回落（−0.0106）与 nDCG@10 微降**：融合把排序权重部分从「reranker 独裁」转给 raw 位次，略牺牲 top-1/整体精度而换取 @10 命中 —— 对本项目阈值口径是正收益换位。若后续更看重端到端 top-1 精度，可把 weight 下调（如 0.25–0.30）试探精度/命中平衡点。
4. **Evidence hit@10 距 0.90 仅一步之遥**：当前差一个 anchor 命中。下一步建议在 Exp B 基础上**放宽 `--candidate-limit`（50→100/150）**，把 raw 18–43 位的证据（23/64）纳入候选再做融合，有机会一次性补足这 1 个 anchor 并逼近 0.90。
5. **Raw 召回仍是天花板**：23 / 64 这类 raw 位次 18–43 的证据，无论 rerank 窗口还是融合权重都无法跨过 @10 —— 需在 candidate 召回阶段（top_k / num_candidates / 查询改写）继续消融。

> 服务当前保持 Exp B 配置运行（RERANK_TOP_N=50，RERANK_RAW_RANK_WEIGHT=0.40，端口 8001）。
