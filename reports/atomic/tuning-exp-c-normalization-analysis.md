# Exp C — retrieval_text / query normalization 消融分析（对比 Exp B）

生成时间：2026-09-16
实验类型：atomic tuning 消融（retrieval_text / query 双侧符号与空白归一）
数据源：`reports/atomic/tuning-exp-c-normalization.json`（index `datasheet-agent-chunks-v2`，source index version = **v2/exp-c-normalization**）
对照：`reports/atomic/tuning-exp-b-hybrid-fusion040.json`（Exp B，使用同一 rerank 配置、未归一化索引）

## 1. 实验目的与配置

Exp B（`RERANK_TOP_N=50` + `RERANK_RAW_RANK_WEIGHT=0.40` 的 reciprocal-rank 融合）把 hybrid+rerank 的
Success@10 拉到 0.8929（25/28），但 Evidence hit@10=0.8929 距门槛 0.90 仍差一个 anchor，且 13/23/64 三题在
rerank 后仍失败。Exp B 诊断结论（`tuning-exp-b-remaining-diagnosis.md`）指出三题共病根为 **LaTeX/Unicode 符号与
数字-单位错配**，推荐做双侧归一。

Exp C 即实施该归一：检索侧 `retrieval_text` 追加 Search aliases（下标符号、µ/θ、数字空格折叠、术语别名）写入
`retrieval_terms` keyword 字段；查询侧对同类符号/空白做对称归一。25 个 atomic 文档 chunks 重生并 reindex，
chunk_id / chunk_count 零漂移。

| 项 | Exp B | Exp C |
| --- | --- | --- |
| 服务环境 | production | production |
| 索引名 | datasheet-agent-chunks-v2 | datasheet-agent-chunks-v2 |
| 索引 alias | datasheet-agent-chunks-v2-build | datasheet-agent-chunks-v2-build |
| RERANK_TOP_N | 50 | 50 |
| RERANK_RAW_RANK_WEIGHT | 0.40 | 0.40 |
| **retrieval normal aliases** | **无** | **有**（index+query 双侧）|
| 端口 | 8001 | 8001 |
| --split | tuning | tuning |
| --modes | hybrid | hybrid |
| --candidate-limit | 50 | 50 |
| Failures | 0 | 0 |

> Exp B 与 Exp C 的 rerank 配置完全相同，唯一差异是 retrieval_text/query normalization —— 单变量消融成立。

## 2. 运行与状态确认

- 优雅停止旧服务（pidfile 305855）→ 8001 释放。
- 以同等隔离配置重启（uv pid **441396**，子进程 441413），pidfile 复用 `/tmp/datasheet-agent-v2-build.pid`，
  日志 `/tmp/datasheet-agent-v2-exp-c.log`。
- 进程环境确认注入：`ENVIRONMENT=production`、`INDEX_NAME=datasheet-agent-chunks-v2`、
  `INDEX_ALIAS=datasheet-agent-chunks-v2-build`、`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`。
  `/health` 全部 healthy（environment=production）。
- 按 atomic 顺序对 25 个唯一 `document_id` 逐个调用 `POST /v1/documents/{id}/reindex`（202 异步），轮询
  `GET /v1/documents/{id}` 至 `ready`，全部 25 个成功（114.6s），无 failed。
- 重索引后 ES 校验：
  - `datasheet-agent-chunks-v2` count = **7957**（chunk_id / count 零漂移）✓
  - mapping 含 `retrieval_terms`（keyword）与 `retrieval_text` ✓
  - `datasheet-agent-chunks-v2-build` → 仅指 v2 ✓；生产 `datasheet-agent-chunks-current` → 仍仅指 v1 ✓
  - 抽查 case23 gold（chunk-71a12727…）：`retrieval_text` 已含 `Search aliases: 125 | 25 | 48 | 2.083 | PDMAX | P_DMAX | maximum power dissipation`（数字空格折叠 + 术语别名）✓
  - 抽查 case64 gold（chunk-96c60d2… V_IL_MR / 081ecc4… V_IH_MR 等）：`retrieval_terms` 已含 `vil` / `vih` / `vol` / `voh` / `rpu` / `tpw` / `μs`，`retrieval_text` 含展开描述（`Input Threshold Voltage High/Low for MR`）✓

## 3. 指标对比（hybrid raw 与 hybrid+rerank）

### 3.1 hybrid（raw，未 rerank）——normalization 对召回层的直接影响

| 指标 | Exp B | Exp C | Δ |
| --- | ---: | ---: | ---: |
| Evidence hit@5/10/20 | 0.589 / 0.768 / 0.875 | 0.750 / 0.839 / 0.946 | +0.161 / +0.071 / +0.071 |
| Requirement success@5/10/20 | 0.571 / 0.750 / 0.857 | 0.750 / 0.821 / 0.929 | +0.179 / +0.071 / +0.072 |
| Chunk recall@10/20 | 0.750 / 0.809 | 0.814 / 0.923 | +0.064 / +0.114 |
| MRR | 0.3632 | 0.4697 | **+0.1065** |
| nDCG@10 | 0.4484 | 0.5469 | **+0.0985** |

> Exp B 的 raw hybrid 与 baseline/Exp A 完全一致（0.7679），是"融合只影响 rerank"的对照基线；Exp C 的 raw 阶段
> **全面、显著抬升**（EH@10 +0.071、MRR +0.107）——证明 normalization 直接修好了 raw 召回，而非仅靠 rerank 兜底。

### 3.2 hybrid+rerank（端到端冻结口径）

| 指标 | Exp B | Exp C | Δ |
| --- | ---: | ---: | ---: |
| Evidence hit@5 | 0.768 | 0.768 | 0.000 |
| Evidence hit@10 | 0.893 | **0.964** | **+0.071** |
| Evidence hit@20 | 0.893 | **1.000** | +0.107 |
| Requirement success@5 | 0.750 | 0.750 | 0.000 |
| Requirement success@10 | 0.893 | **0.964** | **+0.071** |
| Requirement success@20 | 0.893 | **1.000** | +0.107 |
| Chunk recall@10 | 0.851 | **0.923** | +0.072 |
| Chunk recall@20 | 0.875 | **0.957** | +0.082 |
| MRR | 0.4888 | **0.5727** | **+0.0839** |
| nDCG@10 | 0.5714 | **0.6507** | **+0.0793** |

**要点：**
- @10 / @20 的 Evidence hit 与 Success 全线大幅上升，且 **@20 全部达到 1.000**（27/28 → 28/28 双满，仅 64 在 @10 失败）。
- 与 Exp B 相反的是：Exp C 在拉高 @10 命中率的同时，**MRR 与 nDCG 不降反升**（+0.084 / +0.079）——归一化把证据本身的
  排序质量整体抬升，不存在 Exp B 那种"用 top-1 精度换 @10 命中"的换位成本。
- raw 阶段 MRR（0.363→0.470）与 nDCG10（0.448→0.547）同样上行，说明 q 侧/index 侧归一让 lexical(BM25)+dense 双通道同时受益。

## 4. 逐题 success gains / losses（hybrid+rerank success@10，Exp B → Exp C）

| 方向 | case | Exp B | Exp C | 说明 |
| --- | --- | ---: | ---: | --- |
| **GAIN (+1)** | `13:propagation_delay` | 失败 (0) | **成功 (1)** | gold 从"不在 50 候选"进入候选（raw rank 11），rerank 拉进 top-3 |
| **GAIN (+1)** | `23:maximum_power_dissipation` | 失败 (0) | **成功 (1)** | 数字空格/符号归一（125°C/48°C/2.083W），raw rank 19→5，rerank→3 |
| **LOSS** | — | — | — | 无 success 退化 |

- **Success@10 gains = 2，losses = 0** → 25/28 → **27/28 = 0.964**（Exp B 25/28 = 0.893）。
- Exp B 的 3 个失败 case 中 **13、23 被 normalization 修复**；64 在 rerank 口径仍未翻（见 §6）。

## 5. 逐题 Evidence gains / losses（hit@10）

### 5.1 hybrid+rerank 阶段（end-to-end 口径）

Evidence hit@10 为逐 case 对 required_evidence_ids 命中比例后平均。

| 方向 | case | anchor delta | 说明 |
| --- | --- | ---: | --- |
| **GAIN** | `13:propagation_delay` | 0→1.0 | 唯一 anchor 由 top-10 外进入 rerank top-3 |
| **GAIN** | `23:maximum_power_dissipation` | 0→1.0 | 唯一公式段 anchor，符号/数字归一后 raw+rerank 均 ≤10 |
| **LOSS** | — | 0 | 无 anchor 损失 |

- **hybrid+rerank Evidence 加和 25.00/28 → 27.00/28（+2.0），losses = 0。**

### 5.2 raw hybrid 阶段（normalization 直接证据）

| 方向 | case | anchor delta | 说明 |
| --- | --- | ---: | --- |
| **GAIN** | `23:maximum_power_dissipation` | 0→1.0 | 公式段 raw 召回修复 |
| **GAIN** | `64:reset_io_characteristics` | 0→1.0 | `vih`/`vil`/`vol`/`voh` 等 aliases 让 V_IH_MR/V_IL_MR 行进入 raw top-10 |
| **LOSS** | — | 0 | 无 |

- **raw Evidence 加和 21.50/28 → 23.50/28（+2.0），losses = 0。**
- 这条最直观地证明 normalization 修好了 raw 召回（23 与 64 各 +1 个 anchor），而 64 的 +1 暴露了一个新的 rerank 阶段问题（见 §6）。

## 6. 重点 case gold ranks：13 / 23 / 64

`raw rank` = hybrid raw first_relevant_rank；`rerank rank` = hybrid+rerank first_relevant_rank；None = top-10 内未命中。

| case | Exp B raw | Exp B rerank | Exp C raw | Exp C rerank | 结论 |
| --- | ---: | ---: | ---: | ---: | --- |
| `13:propagation_delay` | 不在 50 候选 | None（失败） | **11** | **3（成功）** | 归一让 gold 进入候选，rerank 拉到 top-3 |
| `23:maximum_power_dissipation` | 19 | 31（失败） | **5** | **3（成功）** | 数字折叠根治（125°C − 25°C）/（48°C/W）= 2.083W |
| `64:reset_io_characteristics` | 18 | 41（失败） | **8（raw 成功）** | **17（rerank 失败）** | raw 已修复，但 rerank+融合将其推回 top-10 外 |

**解读：**
- **13 与 23 是 normalization 的确定性收益**。13 的 gold 行此前因符号错配连 raw 50 候选都进不去，归一后 raw rank 11、
  rerank 被语义排序提至 3；23 的公式段（空格数字 `1 2 5` / `2. 0 8 3`）折叠后 BM25 直接命中，raw rank 5、rerank 3，
  两个 Exp B 顽固失败 case 一并翻案。**这两题同时补足 Exp B 缺的那 1 个 anchor，把 Evidence hit@10 从 0.893 顶到 0.964。**
- **64 是唯一遗留：normalization 修好了 raw，却曝出 rerank 阶段的排序伤害**。raw 阶段 7 个 gold chunk 中 V_IH_MR/V_IL_MR/MR
  行通过 aliases 全部进入 top-10（first rank 8，raw success=1.0，vs Exp B raw rank 18 失败）；但 hybrid+rerank 阶段
  `raw_rank_weight=0.40` 的 reciprocal-rank 融合 + reranker 把证据行压到 first rank 17（>10），导致 rerank 口径下该题
  仍失败。这是「召回已解决、排序未解决」的边界 case：gold 在 raw 已达标，问题是融合/reranker 对表格多列行证据的排序偏差，
  与导致 Exp B 失败的召回问题已是两回事。
- 文档隔离：Exp C hybrid+rerank 唯一失败 case 为 `64`（doc `legacy:SPEC2025111900060`）；该文档下其余 4 个 tuning case
  （1:supply_current、14:device_type、70:device_type、70:output_capacitance）均成功，**无跨文档串扰/证据污染**；Failures = 0。

## 7. Failures 与文档隔离复核

- 评估执行 **Failures = 0**（无评估器/请求错误；report `tuning-exp-c-normalization.json` 与 `.md` 一致）。
- hybrid+rerank success@10=0 的唯一 case：`64:reset_io_characteristics` → `legacy:SPEC2025111900060`。
- Exp B 的 3 个失败（13→SPEC2023041800171、23→SPEC2021060400162、64→SPEC2025111900060）中 13、23 已修复；
  三个 document 相互独立，无跨文档污染。

## 8. Tuning gate 判定（0.90 / 0.85）

门槛口径（`doc/器件手册问答服务实施计划.md` / `doc/器件手册Agent项目需求分析与方案设计.md §18.3`）：
- 知识库检索 **Evidence hit@10 ≥ 0.90**
- 端到端/成功口径 **Requirement success@10 ≥ 0.85**

取冻结口径 hybrid+rerank（RERANK_TOP_N=50、RAW_RANK_WEIGHT=0.40 + normalization）：

| 口径 | Exp C | Exp B | 门槛 | 判定 |
| --- | ---: | ---: | ---: | --- |
| Evidence hit@10 | **0.964** | 0.893 | 0.90 | ✅ **达成**（+0.064）|
| Requirement success@10 | **0.964** | 0.893 | 0.85 | ✅ **达成**（+0.114）|

**✅ TUNING GATE 通过** —— 两门槛均达标（EH@10=0.964 ≥ 0.90，RS@10=0.964 ≥ 0.85），且 MRR/nDCG 同步上行、零失败执行、无文档污染。

## 9. 结论与建议

1. **normalization 是 Exp C 的质量主升力**：与 Exp B 同配置但仅加双侧 retrieval_text/query 归一，raw hybrid 的
   EH@10 +0.071 / MRR +0.107、hybrid+rerank 的 EH@10 **0.893→0.964**、RS@10 **0.893→0.964**、@20 双满 1.000，
   且 MRR(0.489→0.573) 与 nDCG10(0.571→0.651) 不降反升 —— 无 Exp B 那种精度/命中换位成本。
2. **Exp B 的 3 个失败题一次性修好 2 个（13、23）**，根因（符号/数字错配）被命中；原差 1 个 anchor 的 EV@10 门槛被补足。
3. **建议冻结的 tuning 配置**：`hybrid + bge-reranker-v2-m3`、`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`、
   queryside + index-side normalization（v2 索引，alias `datasheet-agent-chunks-v2-build`）。
4. **64:reset_io_characteristics 作为已知边界记录**：raw 召回已修复（V_IH_MR/V_IL_MR aliases 生效、raw rank 8），
   但 rerank 融合把该表格多行证据压回 top-10 外（rerank rank 17）——属 rerank 排序阶段问题，非召回问题。已按指令不做
   下一轮优化，仅诊断留存；后续若需处理，可优先评估对该类多证据表格降低 raw_rank_weight 或扩展 rerank_top_n，与已冻结配置无冲突。
5. 全程未改动源码 / 黄金集 / evidence map / chunks 内容（reindex 以确定性 normalizer 重写 chunks 且与重生结果零漂移）、
   未重建 v1、未切生产 `current` alias（仍指 v1）、未跑 test split、未调用 /v1/ask。

> 服务当前保持 Exp C 配置运行（production，v2 + v2-build alias，RERANK_TOP_N=50，RERANK_RAW_RANK_WEIGHT=0.40）。
> 报告：`reports/atomic/tuning-exp-c-normalization.json` / `.md` / 本分析 `.md`。
