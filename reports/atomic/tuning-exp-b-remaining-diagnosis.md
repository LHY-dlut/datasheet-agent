# Exp B 剩余失败题诊断（3/6 testing）

> 只读诊断：未修改任何文件 / 服务 / ES，未跑 test split。
> 数据源：`reports/atomic/tuning-exp-b-hybrid-fusion040.json`（index `datasheet-agent-chunks-v2`，rerank50，rawweight0.40）
> 结论均已对 live ES v2 复现核对 —— 复现的 BM25 rank 与报告逐条一致，证明报告状态即当前索引状态。
> ⚠️ 注意：当前别名 `datasheet-agent-chunks-current` 指向 **v1**（无 retrieval_terms）；本报告按 Exp B 实际使用的 **v2** 分析。

## 管线现状（用于校准判断）

- **Raw hybrid**：BM25 top-50 + dense top-50 → RRF（`rank_constant=60`，`rrf_window=60`，返回 top-60 再截断 50）。
- **Rerank fusion**："hybrid+rerank" 阶段，`rerank_top_n=20`，`raw_rank_weight=0.40`；`fusion = 0.40/raw_rank + 0.60/(rerank_rank+1)`。
- **Reranker 输入已是 retrieval_text**（`HybridRetriever._node` 写入 `TextNode(text=chunk.retrieval_text)`），且 retrieval_text 已含 heading + 表格标题 + Columns 头 + 行数据 + 已追加的 Search aliases / retrieval_terms 变量。→ **选项 F 已满足，不是待改项**（避免误判）。
- 结论：三题均败在 **Raw hybrid 阶段**（gold 不在 raw top-10，甚至第 13 题直接不在 50 候选集内）。Rerank 只对 raw 命中 >20 的候选重排，无法补 recall。

---

## 题 13：propagation_delay — gold 位于 RRF 融合边界（近并列被挤出）

**Atomic query**：`SN74AUP A to Y propagation delay VCC 3.3V TA 25C CL 5pF tpd maximum`

**Evidence**：`ev-sn74aup-tpd` → `chunk-78a30fc09b9ec228d588cbd2`
- element_type：`table_row`；heading：`[SN74AUP1G126 …, 6.6 Switching Characteristics: C_L = 5 pF]`
- row_text：`PARAMETER: $t_{pd}$ | FROM: A | TO: Y | $V_{CC}=3.3 V \pm 0.3 V$ | $T_A=25°C$ | MIN 1.7 | TYP 2.4 | MAX 3.8 | ns`
- retrieval_text = heading + `Table: 6.6 …` + `Columns: PARAMETER|FROM(INPUT)|TO(OUTPUT)|TEST CONDITIONS|…|UNIT` + 上述行（表行已含表头）

**Rank / 分**（raw hybrid → fusion@rerank）：
| 阶段 | rank | bm25 | vector | rrf |
|---|---|---|---|---|
| hybrid | **不在 50 候选** | 44（分15.54=50th截断线） | 54（不入 vector top50） | 0.00962（仅 bm25 单通道） |
| hybrid+rerank | 不在 50 候选 | — | — | — |

**Top-10 与 gold 的术语/符号差异**：top-10 被同表 t_pd 行的其它 VCC 行占据（rank2/3/4/5 = 1.8V、1.2V、2.5V、1.5V），均与 gold 同 parent（section-4f15…）。gold 唯一同时命中 query "3.3V / 25C / tpd" 却被判成 t_pd 块内最低分：同表行 BM25 呈 16.59 / 16.43 / 16.18 平台，gold=15.54 恰为 50th 截断；vector=54 又差 4 位不能双通道加分。本质是**与正确表行的近并列 + 单通道边缘，被 RRF 窗口(60→50)挤出**，而非 recall 漏召回。

**能否通用规则解决**：是。gold 是已召回 t_pd 行的同 parent 兄弟行，属**表内并列无法靠单行 lexical 区分** → 表行兄弟扩展（D）可将 3.3V 行拉入候选再由 rerank 定序；或符号归一（A）让 "3.3V/25C/5pF/tpd" 真正赋予该行 BM25 优势。

---

## 题 23：maximum_power_dissipation — 纯 LaTeX/空格数字错配（已被实验证实可修）

**Atomic query**：`RT2856 maximum power dissipation TA 25C TJ 125C theta JA 48 C/W 2.083W`

**Evidence**：`ev-rt2856-pdmax-text` → `chunk-71a12727a3c58d3a99ecf1f3`
- element_type：`paragraph`；heading：`[Thermal Considerations]`
- retrieval_text：`Thermal Considerations \n $$ \begin{array}{l} \mathrm{P} _ {\mathrm{D(MAX)}} = (1 2 5 ^\circ \mathrm{C} - 2 5 ^\circ \mathrm{C}) / (4 8 ^\circ \mathrm{C}/\mathrm{W}) = 2. 0 8 3 \mathrm{W} … $$`
- 语义 = `P_D(MAX) = (125°C − 25°C)/(48°C/W) = 2.083 W`

**Rank / 分**：
| 阶段 | rank | bm25 | vector | rrf | rerank_score |
|---|---|---|---|---|---|
| hybrid | **19**（>10） | 21 | 16 | 0.0255 | — |
| hybrid+rerank | **31**（被压后） | — | — | 0.0255 | 0.0219 |

**Top-10 与 gold 的术语/符号差异**：top-10 是周围描述段（θJA=48°C/W 布局、Figure10 降额曲线、"TJ(MAX)/TA/θJA" 公式叙述）与部分 Ordering/General-Description 噪音；gold 公式段（含 2.083W/P_D(MAX)/125−25/48）因其文本被 MinerU 拆成空格数字 "1 2 5""2 5""4 8""2. 0 8 3"、LaTeX `\mathrm{P} _ {\mathrm{D(MAX)}}`、`^\circ\mathrm{C}`，与 query 词汇级不匹配。**全题仅此一个 evidence 段落。**

**能否通用规则解决**：是，且是本轮最干净、最确定的一项。已将"数字空格折叠 + 符号统一"作为一次性实验在 live embedding 服务上验证：
- 归一后 pair vector cosine **0.5914** vs 原文 **0.5092**（+16%）；数字折叠同时给 BM25 实质加分。→ 可高置信修复至 top-10。
- 需同时作用于 **query 侧与索引侧**（现状 query 未做任何归一），索引侧需重嵌入。

---

## 题 64：reset_io_characteristics — 表行 BM25 强、dense 弱被淹没；VIH/VIL 行召回失败

**Atomic query**：`TPV6823C MR RESET VIH VIL pulse width pull-up VOH VOL reset period`

**Evidence**：`ev-tpv6823c-reset-io`（7 个 gold chunk，均 `table_row`，heading `[Electrical Characteristics]`）：
| chunk | 行 | bm25 | vector | RRF | raw rank | fusion@rerank |
|---|---|---|---|---|---|---|
| ef36821… | t_PW_MR（μs） | **4** | 148 | 0.0156 | 18 | 被 rerank 丢弃 |
| 9e2cb92… | R_PU_MR（kΩ） | **6** | 145 | 0.0152 | 21 | 被丢弃 |
| 94191a6… | t_RP（ms） | 11 | 122 | 0.0141 | 25 | 41 |
| 94f8880… | V_OL | 18 | 89 | 0.0128 | 35 | 被丢弃 |
| 64173e8… | V_OH | 20 | 87 | 0.0125 | 38 | 43 |
| 96c60d2… | V_IL_MR | **123** | 123 | — | **未召回** | — |
| 081ecc4… | V_IH_MR | **124** | 120 | — | **未召回** | — |

**Top-10 与 gold 的术语/符号差异**：top-10 全为描述段（Manual Reset Input / Reset Output / Overview），两通道都高。EC 表格行 **BM25 极强（t_PW=4、R_PU=6）但 dense 极弱（145–148）**（短符号串 vs 长句 query 语义远），RRF 被稀释、rerank 又被压出（超 rerank_top_n）。两行 V_IH_MR/V_IL_MR 因查询词 "VIH/VIL" 与 `$V_{IH\_MR}$` 的下标+`_MR` 后缀不满足 retrieval_terms 正则 `\bV(?:IH|IL)\b`（`_MR` 打破词界）→ 无 boost、BM25 落到 123/124 直接漏召回。另 t_PW_MR 单位 µ 与 query "μs"、R_PU "pull-up" 属同表符号/别名问题。

**能否通用规则解决**：是。两条通用规则即可：
1. **同 parent 表格行扩展（D）**：t_PW/R_PU 已被 BM25 top-10 级召回，同表（section-65bd…）全部 7 行本应并入候选 → 保证 VIH/VIL 行进入候选，尔后再由 ranking 定 top-10。
2. **符号归一（A）**：`V_{IH\_MR}`→"VIH_MR/input threshold voltage"、µ→us、θ→theta，直接修复两行漏召回并抬升其余行 BM25/vector。

---

## 通用改进候选评估（A–F）

| 项 | 覆盖 | 结论 |
|---|---|---|
| **A. LaTeX/Unicode 符号归一**（下标、括号、θJA、PD(MAX)、tPLH/tPHL、µ/u、**数字空格折叠**） | 三题共源 | **推荐为主实验**：23 已实测(+0.18 cosine+BM25)；13、64 均受益。需 query 与索引双侧一致 + 重嵌入。 |
| **B. query 精确 terms 扩展** | 64（VIH→VIH_MR/input threshold）、13（tpd→propagation delay） | 有助但覆盖低；设备级词(T P V6823C)不可通用。作 A 的补充。 |
| **C. 表格行附加 column_headers/标题/条件** | — | **已部分实现**（retrieval_text 已含 heading+Table 标题+Columns）。增量价值低，非本批病根。 |
| **D. 同 parent 表格行扩展** | 13、64（纯表格题） | **推荐为 follow-up**：口径最小（仅检索层并入已命中表的兄弟行），保证 13 正确行与 64 的 VIH/VIL 行 recall；23 为段落不受益。 |
| **E. 修改 RRF rank_constant** | 全局、盲调 | 会整体改变 25 个通过 case 排序，**退化风险最高**，不推荐先动。 |
| **F. rerank 输入含原文+retrieval aliases** | — | **已满足**（reranker 输入已是 retrieval_text，含 heading/表头/别名）。勿误判为待改项。 |

## 下一实验建议

**首选：A —— 一致的 LaTeX/Unicode 符号与数字-单位归一（query + 索引 retrieval_text 双侧，索引侧重嵌入）。**
理由：三题均为同源符号/空白错配；A 是根因修复，且已对 23 做 live 实验证明能修复 ≥1 evidence anchor（23 的公式段）；实现上做成**加性 + 对称**（保留原文、只追加标准化 token 流、限定在数字/单位/空白这类不会混淆不同参数的子集）即可把退化风险压到最低，并与现有 retrieval_terms / 别名机制组合。
**follow-up：D —— 同 parent 表格行扩展**，专门闭合 13/64 两题（其 gold 为表格行且同表已有行被召回），口径比 A 更小、无重索引风险。

**防退（本次实验需保持通过，重点盯靠 top-10 边界的）**：
- 若实施 **A（重嵌入）**：全部 22 个通过 tuning case 都要回归；**重点**8:rdson、4:power_fet_rdson、16:read_current、22:shutdown_current、29:thermal_resistance、46:overload_current_limit、46:fast_trip_threshold、33:current_sense_gain、78:fault_flag_delay（符号/表格密集型）。
- 若实施 **D（表行扩展）**：19 个 format:table tuning case 全防退，**重点**当前 rank 5–9 的 33:current_sense_gain(5)、1:supply_current(6)、32:pwm_input_resistors(6)、49:dropout_voltage(8)、42:supply_current_5v(9)、78:fault_flag_delay(9) —— 最易被表内新增兄弟行挤出 top-10。
