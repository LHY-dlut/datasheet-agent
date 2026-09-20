# Exp A — RERANK_TOP_N=50 消融分析（对照 baseline）

生成时间：2026-09-16
实验类型：atomic tuning 消融（单变量）
消融参数：`DATASHEET_RERANK_TOP_N`：baseline=10（默认）→ Exp A=50
其余全部与 baseline 一致。

## 1. 实验目的与配置

在 baseline（`tuning-baseline-v2.json`）基础上，仅把服务端 rerank 返回候选数 `RERANK_TOP_N` 从默认 10 提高到 50，验证能否把落在 top-10 窗口之外的相关 chunk 拉回命中窗口，从而提升检索/成功指标。

| 项 | baseline | Exp A |
| --- | --- | --- |
| 服务环境 | production | production |
| 索引名 | datasheet-agent-chunks-v2 | datasheet-agent-chunks-v2 |
| 索引 alias | datasheet-agent-chunks-v2-build | datasheet-agent-chunks-v2-build |
| RERANK_TOP_N | 10（默认） | **50** |
| 端口 | 8001 | 8001 |
| --split | tuning | tuning |
| --modes | bm25,vector,hybrid | bm25,vector,hybrid |
| --rerank | ✓ | ✓ |
| --candidate-limit | 50 | 50 |
| --concurrency | 2 | 2 |
| --index-version | datasheet-agent-chunks-v2 | datasheet-agent-chunks-v2:rerank50 |

## 2. 运行与状态确认

- 优雅停止原服务（pidfile 211032）→ 8001 释放。
- 以隔离配置重启（pid 260557/260561），日志 `/tmp/datasheet-agent-v2-exp-a.log`，pidfile 更新为 `/tmp/datasheet-agent-v2-build.pid`。
- `/health` 返回 `healthy`（environment=production；mineru / elasticsearch / embedding / rerank 均 healthy）。
- ES alias 状态确认：
  - `datasheet-agent-chunks-v2-build` → `datasheet-agent-chunks-v2` ✓
  - `datasheet-agent-chunks-current` → `datasheet-agent-chunks-v1` ✓
  - `datasheet-agent-chunks-v2` count = **7957** ✓
- 未切换生产 alias、未改代码/数据/ES 内容、未跑 test split、未调用 /v1/ask。服务保持 Exp A 配置运行。

## 3. 按 stage 的指标 delta（Exp A − baseline）

相关性指标（@5/@10/@20 固定 cutoff）**全部无变化**；仅 MRR 因窗口外 chunk 暴露产生微小上升。

| stage | Evidence Hit@10 | Req Success@10 | Chunk Recall@10 | MRR | nDCG@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| bm25 | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 |
| bm25+rerank | +0.0000 | +0.0000 | +0.0000 | **+0.0029** | +0.0000 |
| vector | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 |
| vector+rerank | +0.0000 | +0.0000 | +0.0000 | **+0.0026** | +0.0000 |
| hybrid | +0.0000 | +0.0000 | +0.0000 | +0.0000 | +0.0000 |
| hybrid+rerank | +0.0000 | +0.0000 | +0.0000 | **+0.0037** | +0.0000 |

> 注：MRR 的上升来自少数 case 的 `first_relevant_rank` 从 `None`（baseline top-10 内找不到，MRR 计 0）变为 21~35（exp 能看到窗口外相关 chunk，MRR 计 1/21~1/35）。这些 chunk 仍排在 10 名之外，因此所有 @10 相关性指标不变。

## 4. 按 mode 的 improved / regressed / unchanged 统计

以每个 case 的 rerank 后 `requirement_success_at_10` 与 `first_relevant_rank` 对比 baseline：

| mode | improved | regressed | unchanged |
| --- | ---: | ---: | ---: |
| bm25 | 0 | 0 | 28 |
| vector | 0 | 0 | 28 |
| hybrid | 0 | 0 | 28 |

三个 mode 下 84 个 case 全部 unchanged；**无任何 improved，也无任何 regressed**（success@10 全未变化，且 top-10 内 rank 也未变化）。

## 5. 重点 case 分析：14 / 23 / 30 / 64

case_id 前缀对应：14=device_type，23=maximum_power_dissipation，30=overvoltage_clamp & maximum_input_voltage，64=reset_io_characteristics。

**bm25：**

| case | base_raw | exp_raw | base_rr | exp_rr | base_succ | exp_succ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14:device_type | 7 | 7 | 8 | 8 | ✗ | ✗ |
| 23:maximum_power_dissipation | 21 | 21 | None | 31 | ✗ | ✗ |
| 30:overvoltage_clamp | 1 | 1 | 1 | 1 | ✓ | ✓ |
| 30:maximum_input_voltage | 2 | 2 | None | 21 | ✗ | ✗ |
| 64:reset_io_characteristics | 4 | 4 | 10 | 10 | ✓ | ✓ |

**vector：**

| case | base_raw | exp_raw | base_rr | exp_rr | base_succ | exp_succ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14:device_type | 3 | 3 | 5 | 5 | ✗ | ✗ |
| 23:maximum_power_dissipation | 16 | 16 | None | 29 | ✗ | ✗ |
| 30:overvoltage_clamp | 1 | 1 | 1 | 1 | ✓ | ✓ |
| 30:maximum_input_voltage | 13 | 13 | None | 27 | ✗ | ✗ |
| 64:reset_io_characteristics | None | None | None | None | ✗ | ✗ |

**hybrid：**

| case | base_raw | exp_raw | base_rr | exp_rr | base_succ | exp_succ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 14:device_type | 5 | 5 | 5 | 5 | ✗ | ✗ |
| 23:maximum_power_dissipation | 19 | 19 | None | 31 | ✗ | ✗ |
| 30:overvoltage_clamp | 1 | 1 | 1 | 1 | ✓ | ✓ |
| 30:maximum_input_voltage | 4 | 4 | None | 23 | ✗ | ✗ |
| 64:reset_io_characteristics | 18 | 18 | None | 35 | ✗ | ✗ |

**解读：**
- `30:overvoltage_clamp` 与 `64:reset_io_characteristics`（bm25 下）本就命中，未受影响，依然稳定。
- `30:maximum_input_voltage`、`23:maximum_power_dissipation`（以及 hybrid 下的 64）在 baseline 的 top-10 内**找不到**证据（base_rr=None，success=False）；Exp A 虽让相关 chunk 暴露到 21~35 位，但**仍远在 @10 窗口之外**，success 依旧 False。即：提高 rerank_top_n **只改变了可见性，没有改变命中窗口**。
- 没有任何 case 从失败翻转为成功（improved=0），也没有任何 case 从成功退化为失败。

## 6. 新增退化 case

**无。** 三个 mode、84 个 case 对比 baseline 与 Exp A，`requirement_success_at_10`、`evidence_hit_at_10`、`chunk_recall_at_10`、`ndcg_at_10` 全为 0 差异；唯一的 7 处差异全是 `first_relevant_rank` 从 None 变为 21~35，均为**暴露而非退化**。Exp A 对既有正确命中零伤害。

## 7. 门槛判定（0.90 / 0.85）

门槛来源（`doc/器件手册问答服务实施计划.md` / `doc/器件手册Agent项目需求分析与方案设计.md §18.3`）：
- 知识库检索 **Evidence hit@10 ≥ 0.90**；
- 端到端/成功口径 ≥ **0.85**。

取 Exp A 最佳 stage（hybrid+rerank，baseline 与 exp 一致）：

| 口径 | 值 | 门槛 | 判定 |
| --- | ---: | ---: | ---: |
| Evidence hit@10（hybrid+rerank） | 0.8393 | 0.90 | ✗ 未达 |
| Requirement success@10（hybrid+rerank） | 0.8214 | 0.85 | ✗ 未达 |
| Evidence hit@10（bm25+rerank） | 0.8036 | 0.90 | ✗ 未达 |
| Evidence hit@10（vector+rerank） | 0.8393 | 0.90 | ✗ 未达 |

**结论：未达到 0.90 / 0.85 门槛。** Exp A（RERANK_TOP_N=50）与 baseline 相同，均落在门槛之下；该参数改动对质量指标无实质影响。

## 8. 结论与建议

1. **RERANK_TOP_N 对相关性指标无影响**：@5/@10/@20 全是固定 cut-off，把返回量从 10 提到 50 不会改变 top-10 内是否命中，只改变窗口外 chunk 的可见性（并带来极小的 MRR 上升）。
2. **零退化、零改进**：84 个 case 全 unchanged；提高 rerank_top_n 既没有帮助也没有伤害已命中的 case。
3. **关键瓶颈在别处**：失败 case（23/30:maximum_input_voltage/64 等）的相关 chunk 在 raw 检索阶段就排到 16~21 位，rerank 后仍在 21~35 位。问题源于**候选召回与 rerank 排序本身**（raw top-50 内证据位次靠后），而非 rerank 返回窗口大小。需要把 `--candidate-limit`（50）一并扩大、或改进 raw 检索/rerank 模型权重，而不是只调 rerank_top_n。
4. **下一步建议消融**：`--candidate-limit`（如 100/200）——配合 top_n 提升，确认是否有证据在 50~200 位之间未被召回；以及 rerank 阈值/推理侧（bge-reranker 权重）而非仅返回窗口。

> 服务目前保持 Exp A 配置运行（RERANK_TOP_N=50，端口 8001）。
