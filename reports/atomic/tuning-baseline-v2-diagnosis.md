# Tuning Baseline v2 — 只读诊断（hybrid+rerank 顽固失败 & 全 mode rerank 回归）

- 数据源：`reports/atomic/tuning-baseline-v2.json`（schema 1.2，candidate_limit=50，index `datasheet-agent-chunks-v2`）
- Gold 证据：`dataset/golden/atomic_retrieval.yaml` + `dataset/golden/evidence_map.yaml` + `dataset/datasheets/<doc>/parse/chunks.jsonl`
- 运行态参数（`.env`，只读）：`bm25_top_k=50`、`vector_top_k=50`、`rrf_window=60`、`rrf_rank_constant=60`、`rerank_top_n=20`、`qa_context_top_n=6`、`ES_RRF_SUPPORTED=false`（应用层 Python RRF 融合）
- 本诊断 **纯只读**：未改动任何代码/数据/ES，未运行 test split，未调用 /v1/ask。
- 生成时间：2026-09-16

> 指标定义（`src/datasheet_agent/evaluation/atomic.py`）：
> - `evidence_hit@k`：每个 required-evidence 内是否有 ≥1 个 gold chunk 进入 top-k（逐证据取平均）。
> - `requirement_success@k`：**所有** required evidence 都各有 ≥1 个 gold chunk 进入 top-k（AND 语义）。
> - 14:device_type 需 2 个证据（ev-type 标题 + ev-desc 描述）同时进 top10；64:reset_io 需 1 个证据（7 个 gold 行中任一进 top10）。

---

## 0. 全局结论（TL;DR）

- `hybrid+rerank` 的 Requirement Success@10 = 0.821（23/28），未达标 4 题 = **14 / 23 / 30 / 64**。
  - 其中只有 **30:maximum_input_voltage** 是从 raw「命中」被 rerank 打落（真正的 rerank 回归且翻转成功→失败）。
  - 14 / 23 / 64 在 raw 阶段（bm25/hybrid）就已经 `success@10=0`，根因在**召回/融合**而非 rerank 本身；rerank 只是未能挽救。
- 全 mode 84 个比较中 **regressed=27**，分布：**仅首名次变差（仍保持 success@10）= 18**，**成功→失败 = 2**，**raw 已失败（回归但不致失败）= 7**。
- 仅有的 2 个「raw 命中 @10 但 rerank 掉出 @10」= **30:maximum_input_voltage**（bm25 与 hybrid）。这是唯一能由 rerank 侧修复的硬回归。
- 根因可归结为三条独立杠杆：**A=B23/30/64 的 rerank 边界（top_n=20 且强裁决丢弃 raw Top-10 命中）**；**B=64 的 RRF 等权融合稀释强通道（bm25 的 EC 行被 vector 噪音淹没）**；**C=23/30/64 的符号/LaTeX 渲染与 query 术语错位**。

---

## 1. 聚焦 4 个 hybrid+rerank 顽固失败（逐题判定）

| # | Case | raw (hybrid) | hybrid+rerank | 判定 | 根因 |
|---|------|------|------|------|------|
| 1 | 14:device_type | gold @5(ev-type 标题), @28(ev-desc 描述)；success=0（只 1/2 证据进 top10） | gold @5 仅 desc；ev-type 标题被彻底剔除出 top20；success=0 | **B（rerank/多证据判定）** | 需要 2 个证据同时进 top10；rerank top20 被同文档叙事块占满（19/20 为同一手册的 Overview/Manual Reset/Watchdog 等），`ev-type`（裸标题 “Low-Voltage Supervisory Circuit with Watchdog and Manual Reset”）被裁决丢弃 |
| 2 | 23:maximum_power_dissipation | gold @19（bm25@21 / vector@16） | gold 掉出 top20 | **A（召回）+ D（LaTeX/数字公式）** | gold 为公式块 `P_D(MAX) = (125℃−25℃)/(48℃/W) = 2.083 W for WQFN-14AL`，raw 任一模式均不在 top10；rerank_top_n=20 直接弃置；cross-encoder 把同节**散文** “Thermal Considerations”（rrk #3/#5/#17）排在公式块之上，公式 LaTeX 渲染与 query 的 `TA 25C TJ 125C theta JA 48 C/W 2.083W` 错位 |
| 3 | 30:maximum_input_voltage | gold @4（bm25@2 / vector@13）→ **raw SUCCESS** | gold **掉出 entire top20** → **FAIL** | **B（纯 rerank 回归）** | gold = ABSOLUTE MAXIMUM RATINGS 的 “Supply Voltage Range VIN −0.3V to 20V … (Transient OUT −0.3V to VIN+0.3V)”；raw @4 命中且 2 个**模式**（bm25/hybrid）都命中，却被 cross-encoder 从 rerank top20 整体剔除；query 出现“22V”与 gold “20V”错位，且该表格行文本有空格伪影（`. . -0.3V to 20V`）；rerank 顶部被 IN/Power Supply/RECOMMENDED/EC 表占满 |
| 4 | 64:reset_io_characteristics | gold @18,…,@38（bm25@4,6,11,18,20 但 vector 全部缺失）→ success=0 | gold 掉出 top20 | **C/A（RRF 融合稀释）** | 7 个 gold reset-IO 行在 **bm25 alone 是 @4（success）**；但 vector top50 **一条都没召回**，等权 RRF（k=60）让强通道 bm25 的精确命中被 vector 噪音淹没：gold EC 行 rrf 仅 1/(60+4)=0.0156，排到 hybrid raw @18，随后被 rerank_top_n=20 丢弃 |

### 1.1 逐题细证

**Case 14:device_type**
- query：`TPV6823C device type supervisory circuit watchdog manual reset`；gold = ev-type(`chunk-35d2…`=标题 `Low-Voltage Supervisory Circuit with Watchdog and Manual Reset`) + ev-desc(`chunk-0982…`=`The TPV6823C is a supervisory circuit that monitors power supply voltage levels…`)。
- raw bm25：gold @7（仅 ev-type）；raw hybrid：ev-type @5、ev-desc @28 → 只 1/2 进 top10 → success=0。
- hybrid+rerank top20：仅 desc @5；**ev-type 标题不在 top20**（被 19 条同文档叙事块挤出）。
- 结论：多证据 success 口径下，rerank 对“裸标题型证据”裁决力弱，两证据无法同时在 top10。

**Case 23:maximum_power_dissipation**
- query：`RT2856 maximum power dissipation TA 25C TJ 125C theta JA 48 C/W 2.083W`；gold = `chunk-71a1…`（LaTeX 公式）。
- raw：bm25@21 / vector@16 / hybrid@19 → 全部不在 top10。rerank top5 为 General Description / Oscillator / Thermal Considerations(散文) — 同节散文替代了公式块。
- 结论：召回（公式块未进 raw top10）+ LaTeX/数值符号错位。

**Case 30:maximum_input_voltage**
- query：`SGM2534 maximum continuous input supply voltage range transient 22V`；gold = `chunk-4efd…`（ABSOLUTE MAXIMUM RATINGS 的 “Supply Voltage Range VIN −0.3V to 20V … Transient”）。
- raw bm25@2（**命中 top2**）、raw hybrid@4（**命中**）→ raw success=1；**rerank 后 gold 完全消失于 top20** → success=0。
- 这是唯一两个“raw 命中→rerank 丢出 top10”的 case，也是全部 27 条回归中唯一的 bm25 `成功→失败`（另一条是它的 hybrid）。

**Case 64:reset_io_characteristics**
- query：`TPV6823C MR RESET VIH VIL pulse width pull-up VOH VOL reset period`；gold = 7 个 EC 表行（VOH、VOL、VIH/VIL(MR)、t_PW_MR、R_PU_MR、t_RP）。
- bm25 alone：gold first **@4**（VOH 等行）→ **bm25 success=1**；bm25+rerank 保留到 @10（仍 success）。
- hybrid：vector 全miss → RRF 等权把 EC 行稀释到 @18+，gold 掉出 top10，rerank 随后丢弃。
- 结论：**hybrid+rerank 反而输给 bm25 alone** — 融合召回问题，典型“hybrid < 单通道最优”。

---

## 2. 全 mode 27 条 rerank 回归统计与分类

Top-10 级回归判定（每条比较独立）：
- **仅首名次变差、仍 Success@10（无害）/ 18 条**：`4:quiescent_current`(bm25)、`4:power_fet_rdson`(bm25)、`29:thermal_resistance`(bm25,hybrid)、`32:pwm_input_resistors`(bm25)、`42:supply_current_5v`(bm25)、`46:overload_current_limit`(bm25,vector,hybrid)、`33:current_sense_gain`(bm25)、`64:reset_io`(bm25)、`78:fault_flag_delay`(bm25)、`16:read_current`(vector,hybrid)、`16:supply_voltage`(vector)、`76:fuse_material_and_rating`(vector,hybrid)、`22:shutdown_current`(hybrid)。这些是 rerank 把 Top-1/Top-2 微调降序，不影响达标。
- **成功→失败 / 2 条**：`30:maximum_input_voltage`（bm25：raw@2→∅；hybrid：raw@4→∅）。**这是重中之重的修复目标。**
- **raw 已失败、rerank 仍失败（非 rerank 所致）/ 7 条**：`14:device_type`(bm25,vector)、`23:max_power_dissipation`(bm25,vector,hybrid)、`30:max_input_voltage`(vector raw@13)、`64:reset_io`(hybrid)。rubber 边界上它们共同点是 **gold 未在 raw top10**（14 vector 的 desc @3 算例外——是多证据口径所致，见 1.1）。

按 mode 汇总：

| mode | 回归总 | 仅名次变差（无害） | 成功→失败 | raw 已失败 |
|------|:---:|:---:|:---:|:---:|
| bm25 | 12 | 9 | 1（30） | 2（14,23） |
| vector | 7 | 4 | 0 | 3（14,23,30） |
| hybrid | 8 | 5 | 1（30） | 2（23,64） |
| **合计** | **27** | **18** | **2** | **7** |

全部 84 条比较里，**“raw gold 在 top10 但 rerank 掉出 top10” 严格命中只有 2 条，都是 30:maximum_input_voltage**（见 `_analysis ./reports` 中 raw@10→rr@10 交叉表）。

---

## 3. 根因归纳（A/B/C/D）

- **A 召回问题（gold 未进 raw top10）**：23（全模式 raw rank 16–21）、30-vector（13）、64-hybrid（RRF 稀释后 18+）。
- **B rerank 问题（gold 进 raw 但被裁决丢弃）**：30（bm25@2/hybrid@4 被整段剔除，唯一 success→fail）、14（ev-type 裸标题被叙事块挤出，多证据不同步）。
- **C 映射/分块/融合语义问题**：
  - 64：RRF 等权融合稀释强通道（vector 全 miss 时 hybrid 反而劣于 bm25 alone）。
  - 23：gold 公式块与同节散文块竞争，chunk 粒度使“证据所在节”进了 top10（rrk#3 为同节散文）但“证据本身块”未进。
- **D query 与证据术语不匹配**：
  - 30：query “22V” vs gold “20V” / “VIN+0.3V (Transient)”；表格文本空格伪影。
  - 23：query 数值/单位 vs LaTeX `P_D(MAX)`/`^\circ C`/`C/W` 渲染错位。
  - 64：query `VIH VIL pulse width pull-up VOH VOL` 在 head 检索中部分命中（bm25 强），但 vector 无法匹配表格行符号。

---

## 4. 最小可验证优化建议（针对顽固失败题）

> 约束：不得针对 test，不得改 gold 迎合结果。以下全部基于基线 JSON 内已有 gold raw/rerank 行为推导。

### 4.1 rerank 策略（对应 A/B — 直击 30、缓解 23/64/14）
1. **保护 raw Top-10 精确命中不被 rerank 剔除**：rerank 输出若 `< rerank_top_n` 不够，或某 raw @1–10 的精确命中 chunk 未进入最终 top10，则按其 raw 序保底插入（score 融合 `λ·rerank + (1−λ)·rrf`，或“exact-token 命中者保底 @10 内”）。直接修复 **30（bm25/hybrid）**，并保证 **23/64** 不再因 top_n=20 边界漏出。
2. **提高 `rerank_top_n` 20→50（与 candidate_limit 对齐）**：让 cross-encoder 裁决范围覆盖完整 raw 池，避免 23 raw@19/64 raw@18 这类边界位置被“先砍池再裁决”意外丢弃。可配合分数差阈值，仅当强候选替换时才接受降序。

### 4.2 BM25/vector/RRF 候选参数（对应 C — 直击 64，缓解 23/30）
3. **RRF 权重改进**：`rank_constant` 60→10–20（提高 bm25 强命中的 RRF 得分），或对“仅在 bm25 命中的表格行”给融合增益，避免 vector 全 miss 时 hybrid 稀释 bm25 的精确 EC 行（64）。**关键是让 `hybrid ≥ max(bm25, vector)`**——目前 64 违反了这一点。
4. `vector_top_k`/`num_candidates`(300→更高) 仅在有收益处验证：64 的 vector 目前 top50 一条 gold 召回，需确认是否纯嵌入/分块问题而非候选不够。

### 4.3 query 规范化 / 精确字段 / 分块（对应 D — 直击 23、30、64）
5. **渲染归一化**：检索/重排前将 `P_D(MAX)`、`^\circ C`、`θ`、`/W`、单位等 LaTeX/Unicode 展开为可匹配文本，并压平表格行空格伪影（`. . .`）→ 让 query 数值命中 gold 公式块（23）、`20V` 命中（30）、`VIH/VIL/VOH/VOL` 命中（64）。
6. **同表/同节扩展**：对 EC 表格行 chunk，将表头/表名（“Electrical Characteristics”“ABSOLUTE MAXIMUM RATINGS”）作为检索/重排加强字段；64/30 的 gold 行在 bm25 强但整块语义弱，表级聚合可拉高其可见性。

### 4.4 不应做
- 不改 gold、不针对某 test 题调参、不以“仅这台手册”的方式硬编码（如把 30 的答案写死）。
- 单纯调 `rrf_rank_constant` 或 `rerank_top_n` 无保护地放大，可能打翻 16/46/76/29 等仅名次回归的题。

---

## 5. 建议的首轮 tuning 消融实验（≤3）

三者互相独立，分别作用 rerank 边界 / 融合召回 / 术语归一：

### Exp A — Rerank 保底融合 + top_n 对齐（最高优先级）
| 项 | 内容 |
|---|---|
| 改动 | ① `rerank_top_n` 20→50；② 对 raw Top-10 的精确命中 chunk 采用保底融合（`final = α·rerank + (1−α)·rrf`，或 exact-hit 保底 @10）；③ 可选：仅对 hybrid rerank，保留 raw 主排序。 |
| 预期影响 | 修复 30（bm25+hybrid success→fail）；23/64 因 top_n 边界漏出概率大降；14 两证据重进 top10 概率上升。 |
| 风险 | 保底过强会让少量低质 exact-token 噪音进 top10；需 score 差阈值；可能使 16/46/76/29 首名次进一步降序（但仍在 success）。 |
| 应比较逐题 | **必须验证的翻转题**：`30:max_input_voltage`(bm25,hybrid,vector)；**缓解题**：`23:max_power_dissipation`(3 mode)、`64:reset_io`(hybrid,bm25)、`14:device_type`(hybrid,vector,bm25)；**回归防退**：16:read_current、46:overload、76:fuse、29:thermal、32:pwm、42:supply5v、78:fault_delay 仅名次组。 |

### Exp B — RRF 融合重权（让 hybrid ≥ 单通道最优）
| 项 | 内容 |
|---|---|
| 改动 | `rrf_rank_constant` 60→10–20，或对 bm25-only/表格行融合增益；验证 `bm25`@4 的 64 行在 hybrid 不再被稀释到 @18。 |
| 预期影响 | 修复 64（hybrid 劣于 bm25 alone）；23 hybrid、30 hybrid 的 raw recall 提升。 |
| 风险 | vector 单一救场题（22 shutdown、32 pwm、42 supply5v、49 dropout/output_noise、70 output_cap、78 fault_delay 的 vector/vector+rerank 成功）可能因 bm25 权重过高被拉低首名次。 |
| 应比较逐题 | `64:reset_io`(hybrid vs bm25@4)、`30`(hybrid)、`23`(hybrid)；**回归防退**：22/32/42/49/70/78 的 vector 及 vector+rerank 保持 success；rank-only 组 29/46/76 不得翻车。 |

### Exp C — 符号/LaTeX 渲染归一 + 精确关键词前置于融合前
| 项 | 内容 |
|---|---|
| 改动 | 检索与重排输入侧统一渲染（`P_D(MAX)`/`^\circ C`/`C/W`/`θ`/`μA` 等展开）；对含 query 精确 token（如 `20V/22V`、`VIH/VIL/VOH/VOL`、`reset period`、`2.083W`）的 chunk 在 RRF 前给小幅先验加分。 |
| 预期影响 | 直击 D 类错位：23 公式块 raw recall↑；30 的 `20V` 命中更稳；64 的符号行召回在 vector 通道也恢复。 |
| 风险 | 归一化改动影响全库检索分；需小步先验避免污染语义相近的 76(fuse)/14(desc) 题。 |
| 应比较逐题 | `23`(3 mode)、`30`(3 mode)、`64`(3 mode)；**回归防退**：76:fuse_material_and_rating（0.375A/40A 术语）、14:device_type、49、70 保持不受先验干扰。 |

---

### 建议执行顺序
1. **先跑 Exp A**（rerank 保底 + top_n=50）——投入最小、直接修复唯一 success→fail 的 30，且对 23/64/14 有正向外溢。判定标准：30 在 bm25/hybrid+rerank 重新进入 success@10，且 rank-only 16/46/76/29 不翻车。
2. **再跑 Exp B**（RRF 重权）——单独观察能不能让 `hybrid ≥ max(bm25,vector)`，目标 64 从 hybrid 失败恢复。
3. **Exp C**（渲染归一/先验）与 B 可并行，专注 23/64/30 的 D 类错位。
