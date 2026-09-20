# test 黄金集 AI 逐题审计报告（test-golden-ai-review）

- generated_at: 2026-09-17
- reviewer: ai:claude（AI 复核，非 human_verified；本报告不改变任何条目的 review_status）
- 审计对象: `dataset/golden/eval_golden.yaml`（schema 1.3, total 34）中全部 `split=test` case 及其派生到 `dataset/golden/atomic_retrieval.yaml` 的全部 requirement；chunk 映射核对 `dataset/golden/evidence_map.yaml` + `dataset/datasheets/<name>/parse/chunks.jsonl`
- 结论统计:
  - test case：**14** 个 → PASS **13** / NEEDS_FIX **1** / HUMAN_REVIEW_REQUIRED **0**
  - test atomic requirement：**15** 条 → PASS **10** / NEEDS_FIX **5** / HUMAN_REVIEW_REQUIRED **0**
  - （case 54 与 case 44 在 `atomic_retrieval.yaml` 中无派生 requirement；case 44 因 runnable=false 属预期，case 54 缺派生本身是审计发现，见下）
- 覆盖校验：本报告 case ID 集合 = {9, 12, 15, 36, 43, 44, 45, 50, 51, 54, 63, 65, 72, 87}，requirement ID 集合 = {9:i2c_pin_electrical_type, 12:ipwr_accuracy, 15:pin_function_summary, 36:propagation_delay, 43:propagation_delay, 45:adc_conversion_times, 50:device_type, 50:pin_mapping, 50:input_structure, 50:pull_resistor, 51:connector_classification, 63:output_voltage_and_delay, 65:connector_classification, 72:ron_conditions, 87:device_type}，与源 YAML 精确一致（机器可读版见 `test-golden-ai-review.yaml`）。

## 源文档读取策略（实际执行情况）

按 datasheet-reader 工作流尝试 `pcb scan <pdf路径>`（pcb 位于 `~/.cargo/bin/pcb`）：

- 10 个 PDF 手册（Spec2023091200151、SPT20260617504497、Spec2025061800332、005100800007-on-MC74VHC1G04DFT2G、SPEC2024123000182、SPT202005283059216、2015010809050574CBTLV3126、NewItemSSCM202112022961782、SPEC2026082400178、SPT201910296388162）均失败，报错 `Error: Not authenticated. Run 'pcb auth login' to authenticate.`；`pcb auth login` 为交互式流程，本会话无法完成认证。
- Spec2026072700530、Spec2026072700534 仅有 DOCX 源（无 PDF 可 scan），按规则直接回退。
- Spec2026021100096 的 `dataset/datasheets/` 目录整体不存在，无任何源文件可核。
- 因此全部源文档核对回退到既有 `parse/*.md`；未读取任何 raw PDF 二进制，未联网补资料。
- `atomic_retrieval.yaml` 的 `source_golden_sha256` 与当前 `eval_golden.yaml` 实际 sha256（c3ac9b58…b56）一致，派生文件未过期。

---

## 逐 case 审计（按 case_id 升序）

### case 9 — Spec2023091200151 / GT24C256B（pinout）

**verdict: PASS｜confidence: high**

- 源文档定位: `dataset/datasheets/Spec2023091200151/parse/Spec2023091200151.md` L133（4.3 Pin Definition 表：Pin 5 = SDA, I/O；Pin 6 = SCL, I, Serial Clock Input）、L143（SDA open drain + 需上拉）、L164–166（## 5. Device Operation：2-wire/I²C）。
- question 与器件一致（GT24C256B EEPROM，I2C 接口），语义明确。
- gold_answer 全部由源支持：SDA Pin 5 双向开漏、需外接上拉；SCL Pin 6 串行时钟输入；支持标准 2-wire(I²C)。answer_values 的引脚号/类型/信号名逐字与 L133 表一致。
- evidence：ev-gt24c256b-sda（paragraph，L143 逐字）、ev-gt24c256b-scl（table_row，L133 表行内容一致）；quote/section/type 均正确，足够支撑答案。
- runnable=true / expected_response=answer / category=pinout / difficulty=medium 合理。
- 无型号/封装/温度/典型值混淆。

**requirement 9:i2c_pin_electrical_type — NEEDS_FIX｜confidence: high**

- query "GT24C256B SDA SCL 管脚 开漏 I2C 电气类型"：原子化合理（原题单一检索需求：SDA/SCL 电气类型），与原题一致。
- required_evidence_ids=[sda, scl] 充分且无多余。
- scope=local 合理。
- **evidence_checks 问题**：`evidence_map.yaml` 将 ev-gt24c256b-scl 映射到 `chunk-23b3eb29111026d99306cd58`，该 chunk 实际是 **Pin 5 SDA 行**（"Pin No.: 5 | Pin Name: SDA | I/O: I/O | Definition: Serial Address and Data input and Data out put"），不含 SCL/Pin 6 内容（token 覆盖 0.50 纯属 "I"、"Serial" 等词的偶然重叠）。正确的 SCL 行 chunk `chunk-453bfce19494622905be9f8e`（"Pin No.: 6 | Pin Name: SCL | I/O: I | Definition: Serial Clock Input"）存在于 chunks.jsonl 中但未被映射。document_id 同文档 ✓、chunk_ids 均存在 ✓。
- proposed_fix: 将 ev-gt24c256b-scl 的 chunk_ids 改为 `[chunk-453bfce19494622905be9f8e]`。

### case 12 — SPT20260617504497 / NCP45496（condition_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/SPT20260617504497.md` L123（MEASUREMENT ACCURACY 表：IPWR Current Accuracy (Note 15)，条件 2.97V<VCC<5.5 / 0.4V<VPWR<1.8V / 100µA<IPWR<1mA，Typ 1.9 / Max 3.75 %）、L134（注 15 "With an external 500 kHz RC filter."）。
- question 与器件一致（NCP45496，## NCP24496 章节标题在 L131/133 出现），语义明确。
- gold_answer 的 3.75%（最大误差）与条件串逐项与 L123 一致，"注 15" 的 500kHz RC 条件由 L134 支持；无过度推断。
- evidence 两条 quote 均逐字可定位；type=table_row / footnote 均正确；两条联合恰好支撑答案（表行 + 脚注条件），无多余。
- runnable/expected_response/category=condition_lookup/difficulty=medium（条件+脚注组合）合理。

**requirement 12:ipwr_accuracy — PASS｜confidence: high**

- query 原子化（精度行 + 其脚注条件属同一检索需求），required_evidence_ids=[accuracy, note15] 充分无冗余；scope=local 合理。
- evidence_checks：两条证据均在 evidence_map，document_id 同文档，chunk_ids 全部存在，映射 chunk 对 quote 的 token 覆盖 1.00 / 1.00，text/retrieval_text 完整包含证据。

### case 15 — Spec2025061800332 / AiP74LVC1G08（pinout）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/Spec2025061800332.md` L44（概述：单路 2 输入与门）、L94（2.3 引脚说明表：SOT23-5/SOT353/SOT553 与 XSON6 双列，1|1 A、2|2 B、3|3 GND、4|4 Y、—|5 n.c.、5|6 VDD）、L120（直流参数：VOH IO=−24mA VDD=3.0V 最小 2.3V；VOL IO=24mA VDD=3.0V 最大 0.55V）。
- question（所有管脚的 OC/OD、输入结构、总线能力三问）与器件一致，语义明确。
- gold_answer：两种封装管脚映射与 L94 表逐格一致；"手册未将 Y 标为 OC/OD"“VOH/VOL 表明可源出和灌入电流”由 L120 支持；"未明确称为 CMOS/TTL 输入，也未声明内部上拉/下拉”"未声明 I2C/SMBus/PMBus"为否定性结论，经全文 grep（上拉/下拉/I2C/SMBus/PMBus/开漏/open drain 均无命中）核实为真，且表述已用"手册未声明"而非断言不存在——没有把推断写成手册明示。
- evidence 三条 quote 逐字可定位；type（table_row/paragraph/table_row）与 section 正确。
- difficulty=hard（完整管脚审查）符合 difficulty_rule；category=pinout 合理。
- 轻微备注：case 级证据 ev-aip74lvc1g08-io（VOH/VOL）未收录进 evidence_map——它不被任何 requirement 引用，不构成错误，仅记录。

**requirement 15:pin_function_summary — NEEDS_FIX｜confidence: high**

- query "AIP74LVC1G08 XSON6 管脚编号 功能 输入输出类型"：原子化合理（原题的管脚清单需求）；原题第 2/3 问（输入结构、总线）为纯否定结论且以同一管脚表为锚，未单独建 requirement 符合"纯否定要求不适合 atomic"的口径。
- required_evidence_ids=[pins, type] 对该 query 充分。
- scope=exhaustive 合理（要求完整管脚）。
- **evidence_checks 问题**：ev-aip74lvc1g08-pins 映射 5 个 chunk（引脚 1、2、3、4、5|6 VDD 行），遗漏 XSON6 Pin 5 的 n.c. 行 chunk `chunk-5bea5349fe7f30170745ddcb`（"引脚: — | 引脚: 5 | 符号: n.c. | 功能: 未连接"，存在于 chunks.jsonl）。联合 token 覆盖仅 0.686；gold_answer 明确回答 "Pin 5=n.c."，映射却不覆盖该行。ev-aip74lvc1g08-type 映射正确（覆盖 1.0）。
- proposed_fix: ev-aip74lvc1g08-pins 的 chunk_ids 追加 `chunk-5bea5349fe7f30170745ddcb`。

### case 36 — 005100800007-on-MC74VHC1G04DFT2G / MC74VHC1G04（condition_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/005100800007-on-MC74VHC1G04DFT2G.md` L96–99（AC ELECTRICAL CHARACTERISTICS 表：VCC=5.0±0.5V 行，CL=15pF/50pF 合并列中 15pF 子值为 Typ 3.5 / Max 5.5（TA=25°C）、6.5（TA≤85°C）、8.0（−55~125°C））。
- question（反相器、VCC=5.0V、CL=15pF 的典型传播延迟）与器件一致（MC74VHC1G04 为单反相器，输出为 Ȳ）。
- gold_answer 四个数值与温度限定逐项与 AC 表一致；answer_values 的 qualifier（典型/最大,温度范围）精确，无 typ/max 混淆。
- evidence ev-mc74vhc1g04-tpd 的 quote 为该表行的 15pF 子值串联，section "AC Electrical Characteristics" 与 type=table_row 正确。
- runnable/expected_response/category/difficulty=easy（单表行直查）合理。

**requirement 36:propagation_delay — NEEDS_FIX｜confidence: high**

- query 原子化合理，required_evidence_ids=[ev-mc74vhc1g04-tpd] 充分；scope=local 合理。
- **evidence_checks 问题**：evidence_map 将该证据映射到 `chunk-aba28559dcc13a7357fdfc25`——这是 **FEATURES 简介段 bullet**（"High Speed: tPD = 3.5 ns (Typ) at VCC = 5.0 V"），不含 CL=15pF 条件，也不含 5.5/6.5/8.0 三个 max 值（token 覆盖 0.227）。真正的 AC 表行 chunk `chunk-c3bba55a90f9d26e182866d3`（"t_PLH,t_PHL | Maximum Propagation Delay, Input A to Ȳ | VCC=5.0±0.5V CL=15pF CL=50pF | 3.5/4.5 | 5.5/7.5 | 6.5/8.5 | 8.0/10.0"）存在但未映射。
- proposed_fix: 将 chunk_ids 改为（或至少追加）`chunk-c3bba55a90f9d26e182866d3`。

### case 43 — SPEC2024123000182 / SN74AHC1G04-Q1（condition_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/SPEC2024123000182.md` L1（器件名 SN74AHC1G04-Q1 Automotive Single Inverter Gate，与题面"单反相器"一致）、L131–133（## 5.7 Switching Characteristics, VCC=5V±0.5V 表：tPLH 与 tPHL，CL=50pF，TA=25°C 时 TYP 5.3 / MAX 7.5，全温范围 MIN 1 / MAX 10 ns）。
- gold_answer 与 answer_values 逐项与 5.7 表一致；明确区分了 TA=25°C 的 7.5ns 与推荐温度范围的 10ns，无混淆；未误用 5.6 节（VCC=3.3V）表的 7.5/10.6 值。
- evidence quote 覆盖 tPLH 与 tPHL 两行（md 内 token 覆盖 0.735 偏低仅因两行重复 token 计数方式，内容为表行原文串联）；section "Switching Characteristics / 5.7"、type=table_row 正确。
- runnable/expected_response/category/difficulty=easy 合理。

**requirement 43:propagation_delay — PASS｜confidence: medium**

- query 原子化合理，required_evidence_ids=[ev-spec2024123000182-tpd] 充分；scope=local 合理。
- evidence_checks：映射 chunk（tPLH 行 + tPHL 行两个 chunk）存在且联合覆盖 quote 1.00。
- 备注（不影响标注正确性）：query 使用文档名 "SPEC2024123000182" 而非器件型号 SN74AHC1G04-Q1，弱于同型 case 36 的写法（用型号 MC74VHC1G04），只影响检索难度。

### case 44 — Spec2026021100096（refusal，runnable=false）

**verdict: PASS｜confidence: high**

- 源文档情况: `dataset/datasheets/Spec2026021100096/` 目录整体不存在（已核实），无 PDF/DOCX/parse，无 chunk；pcb scan 无对象可执行。
- question 为连接器高速/低速判别题，语义明确；gold_answer 如实陈述"解析 Markdown 缺失、无法作答"，与数据集现状一致（未虚构内容）。
- runnable=false / expected_response=refuse / evidence=[] / source_review.status=blocked 与 `validate_golden.py` 第 7 节的强制约束（id=44 必须 runnable=false 且 refuse）一致；category=refusal、difficulty=easy 合理。
- 无派生 requirement，符合"无证据不可派生"的预期。
- 备注：该题为已知缺失（metadata.known_limitations 与 README 均声明），如未来补入源文件需重新标注。

### case 45 — SPT202005283059216 / TPA626（parameter_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/SPT202005283059216.md` L166 与 L184（Configuration Register POR 值 4127h）、L192（位表 POR VALUE：D8..D6=100（VBUSCT）、D5..D3=100（VSHCT）、D2..D0=111（MODE）、D11..D9=000（AVG））、L196（Table 6：AVG 000→1 次平均）、L202–206（Table 7 VBUSCT [8:6]：1 0 0 → 1085 µs）、L207–209（Table 8 VSHCT [5:3]：1 0 0 → 1085 µs）、L210–212（Table 9：111 → Shunt and Bus, Continuous）。
- 寄存器解码链完整可复核：4127h = 0100 0001 0010 0111b → VBUSCT=100、VSHCT=100、MODE=111（连续测量，与题面"连续测量模式"一致）、AVG=000；两张位设置表 100 行均为 1085 µs。
- evidence 两条 quote 与 Table 7/Table 8 表头+数据行一致，type=table_row、section "Register map / …" 正确；联合支撑答案。
- difficulty=hard（寄存器解码）符合 difficulty_rule；category=parameter_lookup 合理。
- 轻微备注：answer qualifier 写"典型"，源表仅给单一转换时间值、无 typ/min/max 标注——数值与条件正确，属轻度措辞增饰。

**requirement 45:adc_conversion_times — PASS｜confidence: high**

- query 原子化可接受（总线+分流转换时间是同一默认配置下的一对对称查表需求，两张表相邻同构）；required_evidence_ids=[vbusct, vshct] 充分且必要；scope=local 合理。
- evidence_checks：两条证据映射 chunk 均存在、同文档，联合覆盖 0.95 / 0.895，chunk text 确实包含对应表内容。

### case 50 — 2015010809050574CBTLV3126 / 74CBTLV3126（pinout）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/2015010809050574CBTLV3126.md` L9（General description：4-bit high-speed bus switch）、L11（外接下拉要求原句）、L13（Schmitt trigger 原句）、L87（Table 2 Pin description：SOT402-1/SOT762-1 与 SOT519-1 双列）。
- gold_answer 两种封装的全部管脚号与 L87 表逐格一致（含 SOT519-1 的 n.c. = Pin 1/9）；"A/B 为双向开关端”对应表中 "A input/output"/"B output/input"；"无 OC/OD 输出”“手册未声明内部上拉/下拉、要求外接下拉”“非 I2C/SMBus/PMBus 器件”经全文 grep（open drain/collector、internal pull、I2C/SMBus/PMBus 均无命中）核实，且"未声明"措辞未把推断写成明示。
- evidence 四条 quote 逐字可定位；type（paragraph/table_row/paragraph/paragraph）与 section 正确；对"完整管脚清单 + 输入结构 + 外接下拉"三问联合充分。
- difficulty=hard（跨封装完整管脚审查）合理；category=pinout 合理。
- 轻微备注：answer_values 中 nOE 类型写 "CMOS 施密特触发器输入"，原文只说 "Schmitt trigger action at control input"，"CMOS" 属合理但非明示的推断（gold_answer 正文未加 CMOS，仅 answer_values 有）。

**requirement 50:device_type — PASS｜confidence: high**：query 原子、[ev-cbtlv3126-type] 充分、scope=local 合理；映射 chunk 覆盖 1.0。

**requirement 50:pin_mapping — PASS｜confidence: high**：query 对应"完整管脚编号和功能"需求，[ev-cbtlv3126-pins] 充分；scope=exhaustive 与"所有管脚"匹配；映射 6 个 chunk 联合覆盖 1.0（两封装各引脚行齐全）。

**requirement 50:input_structure — PASS｜confidence: high**：query 聚焦施密特触发一问，原子；映射 chunk 覆盖 1.0（L13 原句）。

**requirement 50:pull_resistor — PASS｜confidence: high**：query 聚焦外接下拉一问，原子；映射 chunk 覆盖 1.0（L11 原句）。

- 四条 requirement 的拆分粒度是本数据集多问拆分的范例。

### case 51 — Spec2026072700530 / HJ077-2x15PZH 30芯连接器（device_type）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/Spec2026072700530.md` L78（物料名称：30芯1.25mm标准间距电源连接器插座）、L115（# 4214 电气性能表：传输速率=N/A、阻抗值=空、插入损耗=N/A、回波损耗=N/A、串扰=N/A）。
- 判定逻辑与题面准则一致（电源连接器 + 高速参数皆 N/A/空 → 低速）；gold_answer 每一项均可在 L115 逐项对上，"阻抗指标为空"的表述与该单元格实际留空一致（未写成"/"）。
- evidence 两条 quote 定位准确，type=paragraph/table_row 正确；名称段 + 电气表行联合支撑分类结论，充分。
- runnable/expected_response=answer/category=device_type/difficulty=easy 合理。

**requirement 51:connector_classification — PASS｜confidence: high**

- query 原子化可接受（名称+电气参数同属一次判别所需的同一表区/相邻段）；required_evidence_ids=[name, electrical] 充分；scope=local 合理。
- evidence_checks：name chunk 覆盖 1.0（quote 仅含物料名称，映射完整）；electrical 5 个 chunk 覆盖 0.929（4214 表按行拆块，含传输速率/阻抗/插损/回损/串扰各行）。

### case 54 — NewItemSSCM202112022961782 / XDPE152C4（pinout）

**verdict: NEEDS_FIX｜confidence: high**（标注内容本身与源文档一致；问题在派生/工件链缺失）

- 源文档定位: `parse/NewItemSSCM202112022961782.md` L210–212（Table 3 Pin descriptions）、L340（7.2 Power-up configuration：PWM Hi-Z + board pull-up/pull-down 原句）、L870（8.16 SVID interface）、L888（8.17 SMBus/I2C interface）、L912（8.18 PMBus protocol）。
- 内容核对（全部通过）：
  - 固定开漏：Pin 13 SDA（I/O, Open Drain）、14 SCL（I/O, Open Drain）、16 AVRRDY（O, Open Drain）、18 VRHOT#（O, Open Drain）、22 VDIO（I/O, Open Drain）、23 VALRT#（O, Open Drain）✓；
  - 可配置 Open Drain/CMOS：15 MP_SMBALERT#（O）、19 MP_PINALRT#（O）、20 MP_BVRRDY（I/O）、24 MP_IMON（I/O, Open Drain/CMOS/Analog）、41 MP_FAULT1（O）✓；
  - 全表 Type 列无 "Open Collector" → "手册未列出 OC 管脚" ✓；
  - "未声明输入内部下拉；Hi-Z 期间默认电平由板级上拉/下拉设置"与 L340 原句一致，措辞未把推断写成明示 ✓；
  - SMBus/I2C = Pin 13/14、PMBus 经该串行接口（L888+L912）、SVID = Pin 21 VCLK/22 VDIO/23 VALRT#（L212+L870）、Pin 42 XADDR 外接对地电阻设 I2C 与 SVID 地址（L212 Pin 42 描述）✓。
  - 六条 evidence 的 quote 均可逐字定位，type/section 正确，联合覆盖三问。
- **findings（case 级，均为工件链问题，不影响 QA 评测，但影响 atomic test 覆盖）**：
  1. 本 case 是 runnable=true 的 test 题，但 `eval_golden.yaml` 中**没有 retrieval_requirements**，`atomic_retrieval.yaml` 相应无任何 54:* 条目——14 个 runnable test case 中此题被静默排除出 atomic 基准。
  2. `parse/` 下**没有 chunks.jsonl**（只有 .md 与 images/），`evidence_map.yaml` 也没有该 document 的条目与任何 ev-xdpe152c4-* 映射——即便补建 requirement 也无 chunk 可映射。
  3. `dataset/golden/README.md` L126 仍写 "runnable=false：2 题（id=44 缺手册；id=54 缺少…证据）"，与当前 YAML（id=54 runnable=true，source_review 已注明"原 blocked 判断不成立…启用本题"）不符，文档过期。
- proposed_fix（最小）：为该手册补跑 chunk 生成管线产出 chunks.jsonl；在 evidence_map 增加 document 与 6 条证据映射；为 case 54 派生 requirement（建议拆分：open_drain_pins（exhaustive）、bus_interfaces_smbus_pmbus_svid、internal_pulldown_negative 谨慎处理纯否定项）；同步修正 README L126。若决定暂不纳入 atomic，请在 golden README 记录明确原因，避免被当作遗漏。
- requirements：无（0 条）——缺失本身即上述发现。

### case 63 — SPEC2026082400178 / SN74LVC244A（condition_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/SPEC2026082400178.md` L161（5.5 Electrical Characteristics：VOH 行 IOH=−24mA、VCC=3V → TA=25°C 最小 2.3 / −40..85°C 最小 2.2 / −40..125°C 最小 2（表中仅 MIN 列，无 TYP））、L169（5.6 Switching Characteristics：tpd A→Y，VCC=3.3V±0.3V → TYP 3.9 / MAX 5.7（TA=25°C）、5.9、7.2）。
- gold_answer 诚实处理了题面与手册条件的偏差：题问 "VCC=3.3V、24mA 的 VOH 典型值"，手册实际给的是 VCC=3.0V、IOH=−24mA 的**最小** 2.3V、无典型值——答案明确标注 qualifier=最小并解释，未把最小值冒充典型值，未混淆 2.2（−40..85°C）与 2.3（25°C）；t_pd 3.9/5.7 与 L169 一致。
- evidence：ev-sn74lvc244a-voh quote（"I_OH=-24 mA VCC=3 V 2.2 2.3"）为该行原文值；ev-sn74lvc244a-tpd quote（"tpd at VCC=3.3V±0.3V: 3.9ns typ, 5.7ns max"）为**规范化转述**而非表行原文（表行为 `tpd | A | Y | 3.3V±0.3V | 3.9 | 5.7 |…`），内容与该行一致、无失真，定位唯一；type=table_row、section 正确。
- runnable/expected_response/category/difficulty=medium 合理。

**requirement 63:output_voltage_and_delay — NEEDS_FIX｜confidence: medium**

- **原子化问题**：query "SN74LVC244A VCC 3.3V IOH 24mA VOH tpd" 把原题的两个检索需求（VOH @ IOH=24mA，位于 5.5 电气特性表；t_pd，位于 5.6 开关特性表）合并为一条 requirement。同数据集内多问 case（case 1/4/8/30/46/49/78，以及本审计 test 集的 case 50）均按参数拆分为独立 requirement，此条与惯例不一致，会使 atomic 指标粒度失真（一题两需合一，命中/未命中无法分参数归因）。
- required_evidence_ids=[voh, tpd] 对合并口径而言无遗漏；scope=local 合理。
- evidence_checks：两条映射 chunk 均存在、同文档，覆盖 1.0 / 0.786（tpd 的 0.786 由转述词 "typ"/"max"/"at" 造成，chunk 完整含 3.9/5.7 数值行）——映射本身无错。
- proposed_fix: 拆分为 `63:output_voltage`（query "SN74LVC244A VCC 3V IOH -24mA VOH minimum"，[ev-sn74lvc244a-voh]）与 `63:propagation_delay`（query "SN74LVC244A tpd A to Y VCC 3.3V CL 30pF maximum" 类，[ev-sn74lvc244a-tpd]）；顺带建议把 tpd 的 quote 改写为表行原文。

### case 65 — Spec2026072700534 / HJ077-2X6PZH 12芯连接器（device_type）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/Spec2026072700534.md` L78（物料名称：12芯1.25mm标准间距电源连接器插座）、L80（规格型号：HJ077-2X6PZH）、L115（# 4214 电气性能表：传输速率=N/A、阻抗=空、插损/回损/串扰=N/A、额定电流 1.0A/AC、额定电压 50V）。
- gold_answer 每一项（含 1A/50V 佐证）逐项可定位；判定结论与题面准则一致。
- evidence quote 与 L78/L80/L115 一致；type=paragraph/table_row 正确。
- runnable/expected_response/category/difficulty=easy 合理。

**requirement 65:connector_classification — NEEDS_FIX｜confidence: high**

- query 原子化可接受（与 case 51 同构）；required_evidence_ids=[name, electrical] 充分；scope=local 合理。
- **evidence_checks 问题**：ev-hj077-12c-name 的 quote 含 "物料名称…规格型号：HJ077-2X6PZH" 两段，但映射 chunk `chunk-66edd36108bab1ed24543c9c` 只含物料名称行（覆盖 0.462）；"规格型号" 位于另一 chunk `chunk-50c8c0401bce7266f06775db`（"●规格型号：HJ077-2X6PZH…"），存在但未映射。对照 case 51 的 name 证据 quote 未包含规格型号、无此问题——两题证据构造不一致。
- electrical 映射 7 个 chunk 覆盖 0.952 ✓。
- proposed_fix: ev-hj077-12c-name 的 chunk_ids 追加 `chunk-50c8c0401bce7266f06775db`（或将 quote 缩减为仅物料名称，与 case 51 对齐）。

### case 72 — 2015010809050574CBTLV3126 / 74CBTLV3126（condition_lookup）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/2015010809050574CBTLV3126.md` L137–141（Table 7 Resistance RON：VCC=2.3–2.7V/ISW=64mA/VI=0V → Typ 4.2 / Max 8.0；VCC=3.0–3.6V/ISW=64mA/VI=0V → Typ 4.0 / Max 7.0；VCC=3.0–3.6V/ISW=15mA/VI=2.4V → Typ 6.2 / Max 15.0；注[1] 典型值在 Tamb=25°C、标称 VCC 测得）。
- 三组 RON 的 typ/max、VCC 区间、ISW/VI 条件、TA=25°C 注全部逐项一致；题面的 3.3V/2.5V 正确落入 3.0–3.6V/2.3–2.7V 区间；未混淆 15mA 行的 VI=2.4V 与 64mA 行的 VI=0V。
- evidence quote 为三行条件的串联摘要，各数值与条件均可在表内定位；type=table_row、section "Resistance Ron / Table 7" 正确。
- runnable/expected_response/category/difficulty=medium 合理。
- 轻微备注：gold_answer 末句 "从 2.5V/64mA 的 4.2Ω **升到** 3.3V/64mA 的 4.0Ω 是轻微**下降**" 措辞自相矛盾（"升到…下降"），且随后括注声称与"原 answer 描述略有差异"但复述的是同一事实；数值与结论方向（2.5V 时 RON 略大）本身正确。

**requirement 72:ron_conditions — PASS｜confidence: high**

- query 原子化可接受（三组条件同属 Table 7 单表查询，证据同源单条）；required_evidence_ids=[ev-cbtlv3126-ron] 充分；scope=local 合理。
- evidence_checks：5 个映射 chunk 存在、同文档，联合覆盖 0.875，含三行 RON 数据行。

### case 87 — SPT201910296388162 / Compact 系列 CPLD（device_type）

**verdict: PASS｜confidence: high**

- 源文档定位: `parse/SPT201910296388162.md` L1（标题：Compact 系列 CPLD 器件数据手册）、L99（缩略语表：CPLD = Complex Programmable Logic Device 复杂可编程逻辑器件）、L105（55nm、非易失性 CPLD 产品）、L107（G/L/D 三种版本）、L103（深圳市紫光同创电子有限公司）。
- gold_answer 结论（CPLD、55nm、非易失、G/L/D 型）逐项由源支持；正确回答了"EPLD/FPGA/CPLD 还是其他"的判别问。
- evidence 四条 quote 逐字可定位；type（heading/table_row/paragraph/paragraph）与 section 正确。
- runnable/expected_response/category=device_type/difficulty=easy 合理。
- 轻微备注：gold_answer "紫光同推出的" 应为 "紫光同创"（截断笔误，厂商全称见 L103）。
- 备注：case 级证据 ev-cpld-process、ev-cpld-variants 未收录进 evidence_map——不被 requirement 引用，不构成错误。

**requirement 87:device_type — PASS｜confidence: high**

- query "Compact 系列 器件类型 CPLD" 原子、与原题单一需求一致；required_evidence_ids=[title, abbr] 充分（标题+缩略语足以支撑"是 CPLD"）；scope=local 合理。
- evidence_checks：两条映射 chunk 存在、同文档，覆盖 1.0 / 1.0。

---

## 会影响 test 指标可信度的问题

以下问题位于黄金标注的"gold chunk/覆盖"层或基准覆盖层，会直接扭曲 atomic test 指标（检索命中正确内容反而被判负，或整题缺席评测）：

1. **ev-gt24c256b-scl 映射到错误 chunk（SCL→SDA 行）** — `evidence_map.yaml` 中 chunk-23b3eb29111026d99306cd58 是 Pin 5 SDA 行；SCL 行 chunk chunk-453bfce19494622905be9f8e 存在但未映射。requirement 9:i2c_pin_electrical_type 的 gold chunk 因此错误。
2. **ev-mc74vhc1g04-tpd 映射到 FEATURES bullet** — chunk-aba28559dcc13a7357fdfc25 只含 "tPD=3.5ns(Typ) at VCC=5.0V"，不含 CL=15pF 条件与 5.5/6.5/8.0 max；AC 表行 chunk chunk-c3bba55a90f9d26e182866d3 存在但未映射。requirement 36:propagation_delay 的 gold chunk 覆盖不足。
3. **ev-aip74lvc1g08-pins 缺 n.c. 行 chunk** — exhaustive 管脚需求（15:pin_function_summary）的映射缺少 XSON6 Pin 5 n.c. 行（chunk-5bea5349fe7f30170745ddcb 存在未映射），而 gold_answer 明确回答该管脚。
4. **ev-hj077-12c-name 覆盖不完整** — quote 含"规格型号：HJ077-2X6PZH"但映射 chunk 只含物料名称（覆盖 0.462）；chunk-50c8c0401bce7266f06775db 存在未映射。requirement 65:connector_classification 受影响。
5. **case 54 整题缺席 atomic 基准** — runnable=true 的 test 题无 retrieval_requirements、无 chunks.jsonl、evidence_map 无该文档；13/14 个 runnable test case 参与 atomic，此题被静默排除，test 覆盖率与代表性受损（且 README L126 的 runnable 描述过期，易误导后续维护者以为它仍是 blocked）。
6. **requirement 63 未原子化** — VOH（5.5 表）与 tpd（5.6 表）两个检索需求合并为一条，与数据集其余 9 个多问 case 的拆分惯例不一致，atomic 指标粒度失真。

（注：以上 1–4 均为 evidence_map 映射层问题；eval_golden.yaml 的题面/答案/证据 quote 本身经源文档核对无误。修复均为最小映射修正，不需动答案。）

## 仅影响检索难度但标注正确的问题

1. requirement 43 的 query 用文档名 "SPEC2024123000182" 而非器件型号（SN74AHC1G04-Q1），与 case 36（用型号 MC74VHC1G04）风格不一，查询词信息量偏低——标注本身正确。
2. ev-sn74lvc244a-tpd 的 quote 是规范化转述（"3.9ns typ, 5.7ns max"）而非表行原文，内容无失真、可唯一定位；如追求与其它证据一致的逐字风格可改写。
3. case 45 的 answer qualifier "典型"：源表（Table 7/8）仅给单一转换时间值、无 typ 标注，数值与条件正确，属轻度措辞增饰。
4. case 50 的 answer_values 将 nOE 写为 "CMOS 施密特触发器输入"："CMOS" 为推断（原文仅 "Schmitt trigger action at control input"）；gold_answer 正文措辞（未带 CMOS）是准确的。
5. case 87 的 gold_answer "紫光同推出的" 为 "紫光同创" 的截断笔误，不影响结论。
6. case 72 gold_answer 末句 "升到…轻微下降" 措辞自相矛盾，数值与结论方向正确。
7. case 15/87 存在不被任何 requirement 引用、因此未入 evidence_map 的 case 级证据（ev-aip74lvc1g08-io、ev-cpld-process、ev-cpld-variants）；evidence_map 另有两条未被 golden 引用的历史条目（ev-hj077-30c-power、ev-hj077-12c-power）——均为无害冗余，`validate_golden.py` 明确容忍无关历史映射。
8. `dataset/golden/evidence_review.yaml` 是历史中间产物，其个别 chunk 决策（如 ev-ncp45496-ipwr-accuracy → 单 chunk）与现行 evidence_map.yaml（双 chunk）不一致；评测链路加载的是 evidence_map.yaml，不影响指标，仅提示该文件已过期。

## 复核申明

本报告为 AI 复核（reviewer=ai:claude），未将任何条目标记为 human_verified，也不代表已完成人工复核。所有 NEEDS_FIX 建议均为最小修复建议，实施前应按仓库流程人工确认。
