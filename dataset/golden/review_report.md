# 黄金集复核报告 (review_report.md)

本报告对应 `dataset/golden/eval_golden.yaml` 中的 34 道题，逐题给出核验结论与风险。
除明确标记 `human_verified` 的题目外，结论均基于 AI 与解析 Markdown 比对，仍需人工终审。

## 1. 汇总统计

| 项目                   | 数值 |
| ---------------------- | ---: |
| 总题数                 |   34 |
| `split = tuning`       |   20 |
| `split = test`         |   14 |
| `runnable = false`     |    2 |
| `category = condition_lookup` |   14 |
| `category = parameter_lookup` |    2 |
| `category = calculation`       |    5 |
| `category = device_type`      |    6 |
| `category = pinout`           |    5 |
| `category = refusal`          |    2 |
| `difficulty = easy`           |   11 |
| `difficulty = medium`         |   18 |
| `difficulty = hard`           |    5 |
| `data_source = Generated`     |   21 |
| `data_source = Trajectory`    |   13 |
| 数据手册覆盖           |   27 |

注：`id=44` (Spec2026021100096) 与 `id=32` (TDA21490 PWM 错误前提) 均归类为 `refusal`。

## 2. 来源手册分布

| 手册                       | 题数 | split            |
| -------------------------- | ---: | ---------------- |
| SPEC2025111900060          |    4 | tuning           |
| Spec2026030900056          |    1 | tuning           |
| 20160818023428littelfuse_fuse_501_datasheet | 1 | tuning |
| SPEC2021060400162          |    2 | tuning           |
| SPEC2023041800171          |    1 | tuning           |
| MX25L4006EM1I-12G_MXIC     |    1 | tuning           |
| Spec2025092900174          |    1 | tuning           |
| SPEC2026050800146          |    1 | tuning           |
| SPEC2023022200027          |    2 | tuning           |
| SPEC2024092400170          |    2 | tuning           |
| Spec2024030700136          |    1 | tuning           |
| SPT202105247875849         |    1 | tuning           |
| SPEC2025112800104          |    1 | tuning           |
| SPEC2022060200146          |    1 | tuning           |
| Spec2023091200151          |    1 | test             |
| Spec2025061800332          |    1 | test             |
| SPT20260617504497          |    1 | test             |
| 005100800007-on-MC74VHC1G04DFT2G | 1 | test |
| SPEC2024123000182          |    1 | test             |
| Spec2026021100096          |    1 | test (runnable=false) |
| SPT202005283059216         |    1 | test             |
| 2015010809050574CBTLV3126  |    2 | test             |
| Spec2026072700530          |    1 | test             |
| NewItemSSCM202112022961782 |    1 | test             |
| SPEC2026082400178          |    1 | test             |
| Spec2026072700534          |    1 | test             |
| SPT201910296388162         |    1 | test             |

每一本手册下所有题都落在同一 split，未出现跨集合泄漏。

## 3. 可运行状态

| runnable | 数量 | 说明                                                |
| -------- | ---: | --------------------------------------------------- |
| true     |   32 | 已完成 AI 核验，可在评测管线中启用                  |
| false    |    2 | `id=44` 缺手册；`id=54` 缺少支持完整答案的证据      |

## 4. 逐题复核结论

> 格式：`<id> (<split>/<category>) — 结论 / 风险`

### 4.1 Tuning 题

- **1 (tuning / condition_lookup)** — SPEC2025111900060（TPV6823C）：静态电流表两行直接定位；已补 min/typ/max 与 WDI/MR 未连接条件；风险低。
- **4 (tuning / condition_lookup)** — Spec2026030900056（XPA5991）：Quiescent current + RDS_ON 两行均在 113 行附近；风险低。
- **7 (tuning / calculation)** — 501 保险丝：温度降额公式 `I = (0.80)(0.85) I_RAT = (0.68) I_RAT` 在第 70 行原文；派生 10.2A 正确；风险低。
- **8 (tuning / condition_lookup)** — RT2856：高/低侧 R_DS(ON) 在 Internal MOSFET 表中可见；原 answer 未列 max 已补；条件列中“负载 6A”与表无关已说明。
- **13 (tuning / condition_lookup)** — SN74AUP1G126：CL=5pF 段表行 `1.7/2.4/3.8` 一致；风险低。
- **14 (tuning / device_type)** — TPV6823C 描述段明确为 supervisory circuit；风险低。
- **16 (tuning / calculation)** — MX25L4006E：I_CC1=12mA @86MHz（Table 6），VCC=3.3V 派生 P=39.6mW；公式已写入 derivation；风险低。
- **22 (tuning / condition_lookup)** — TPA6270X：Quiescent Current, Power-Down 2/20 µA 在 142 行 Power Supply 表；条件 25°C/3.3V 见 124 行；风险低。
- **23 (tuning / calculation)** — RT2856：原文显式给出 P_D(MAX)=2.083W 公式与结果（401-403 行）；风险低。
- **29 (tuning / parameter_lookup)** — TPS56C231：JEDEC RNN 18 pins 表 RθJA=49.9、RθJB=11.3（119 行）；风险低。
- **30 (tuning / condition_lookup)** — SGM2534：过压钳位表 + Absolute Max 都已定位；风险低。
- **32 (tuning / refusal)** — 问题询问 TDA21490，但所给手册及 21kΩ/10kΩ 参数属于 FDMF5076；已按文档型号不匹配规范为拒答。
- **42 (tuning / condition_lookup)** — TPV6823C：功耗为派生 (5V × 6µA)；已加 derivation。
- **46 (tuning / calculation)** — SGM2534：I_OL 与 Fast-Trip 1.6× 系数在同表可见；6A 派生正确。
- **49 (tuning / condition_lookup)** — TPS7A8400A：V_DO 110mV typ/180mV max + V_n 4.4µV_RMS 都在 220 行表；原 answer 缺 max 已补全。
- **70 (tuning / device_type)** — XPC2448：描述段明确定义为 synchronous step-down；C_OUT_MIN=88µF/典型 188µF 在表 1–3；风险低。
- **76 (tuning / device_type)** — 314/324 系列：ceramic body 描述在 MD 中；额定电流范围 0.375A–40A 已写入。
- **33 (tuning / calculation)** — TDA21490：A_CS 4.8/5/5.2 mV/A；派生 V(IOUT−REFIN)=150mV 正确；条件列已在 evidence 注明。
- **64 (tuning / pinout)** — TPV6823C：MR/RESET 全部参数均在 134 行单条表行可定位；风险低。
- **78 (tuning / condition_lookup)** — TDA21490：t_FLT_DELY = 10 cycles min + 三周期清除条款在表 + 描述段；与原 answer 一致。

### 4.2 Test 题

- **9 (test / pinout)** — GT24C256B：SDA Pin Description 明文 “open drain output”；Pin Definition 表确认 SDA Pin 5、SCL Pin 6；风险低。
- **15 (test / pinout)** — AiP74LVC1G08：Pin Description 表无 OC/OD 标记；功能表与概述指向 CMOS 推挽输出；风险低。
- **12 (test / condition_lookup)** — NCP45496：IPWR Current Accuracy 行 (3.75% max) + Note 15 在 123/134 行；风险低。
- **36 (test / condition_lookup)** — MC74VHC1G04DFT2G：tpd 3.5ns @VCC=5.0V 在 Features 首条；max 6.5ns 已补全。
- **43 (test / condition_lookup)** — SN74LVC1G125：tPLH/tPHL 5.3/7.5/1/10 ns 在 5.7 节表；风险低。
- **44 (test / refusal, runnable=false)** — Spec2026021100096：datasheets/ 不存在该目录；按缺失手册规范为拒答，blocked。
- **45 (test / parameter_lookup)** — TPA626：人工复核确认默认 4127h → VBUSCT=100/VSHCT=100、AVG=000、MODE=111；两路转换时间均为典型 1085µs。难度标记为 hard。
- **50 (test / pinout)** — 74CBTLV3126：标题段描述为 4-bit high-speed bus switch；与原 answer 一致。
- **51 (test / device_type)** — HJ077 30-pin：物料段明文 N/A 与 /；判低速。
- **54 (test / pinout, runnable=false)** — XDPE152C4D：OD 引脚列表依赖原 ref_context，解析 Markdown 未直接支持完整清单与内部下拉结论；已标 blocked，等待人工对照 PDF 补证。
- **63 (test / condition_lookup)** — SN74LVC244A：VOH 2.3V 实为最小值（手册未给 typ），tpd 3.9/5.7 与原 answer 一致；已校正 qualifier=最小。
- **65 (test / device_type)** — HJ077 12-pin：物料段标 N/A；判低速。
- **72 (test / condition_lookup)** — 74CBTLV3126：3 个 RON 行（3.3V/64mA、3.3V/15mA、2.5V/64mA）已在 resistance table；风险低。
- **87 (test / device_type)** — Compact CPLD：标题与缩略语表（CPLD=Complex Programmable Logic Device）一致；风险低。

## 5. 已知风险与待人工复核项

1. **证据页码字段全部 null**：原生文档总页数已通过 `document_page_count` 标注（24 份 PDF 为 622 页、2 份 DOCX 为 30 页），但 MinerU 当前未产出可靠的证据页码，待阶段 3 解析产物补齐后回填 `evidence.page`。
2. **id=54 输入内部下拉**：XDPE152C4D 的解析 Markdown 暂未找到对“输入管脚内部下拉电阻”的明文描述；若评测发现答案被严格要求，需手工补查 PDF。
3. **id=32 拒答说明**：TDA21490 PWM 的 21kΩ/10kΩ 来自 FDMF5076；若团队未来补入 FDMF5076 解析，则需重新评估本题。
4. **id=44 缺手册**：datasheets/Spec2026021100096 整个目录缺失，原始 ref_contexts 来自其他渠道。阶段 2 PDF 入库后需重新评估 runnable 状态。
5. **数值表行的最小/典型/最大分布**：所有数值题已显式分清 min/typ/max 与单位，但部分原 answer 在此口径上不够严谨（如 id=63 VOH 被当 typ 实为 min），已在 evidence 与 answer_values 中纠正。
6. **多页长表截断**：部分 Markdown 表在 2000 行以上（如 TPS7A8400A 的所有典型曲线），本次只核验问题涉及的电气特性行；若后续追加题目涉及曲线图，证据粒度需重新评估。

## 6. 仍存在的限制

- 部分证据 quote 含 MinerU 解析留下的 LaTeX 公式（如 `$V_{CC}$`、条件符号等），空白归一化可定位但视觉上不像连贯中文；这是解析侧问题，不影响定位。
- 计算题 `derivation.formula` 仅写入手册显式给出的公式或最小派生公式；不包含所有中间代数变换。
- 评测脚本消费 `answer_values` 时建议把 `qualifier` 视为可选项：原 answer 出现 typ-only 时规范化为 typ，max/min 缺失时按原 answer 不补全，但与原 answer 偏离的口径已在 evidence 中显式说明。
