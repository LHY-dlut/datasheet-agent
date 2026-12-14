# Datasheet Agent 20 题评测结果分析与溯源报告

日期：2026-12-03  
范围：单手册 3 题 + 多手册 17 题（共 20 题）  
定位：合并原 `ANALYSIS.md` 与 `TRACEABILITY.md`，作为本阶段唯一汇总分析报告。  
原两份文件已合并到本文件，不再单独维护。

---

## 0. 结论摘要

1. **单手册 3/3 全 pass，但样本只有 3 题且都是 pinout/负向问题，不能外推。**
2. **多手册 10 pass / 5 partial / 2 fail，表面通过率 58.8%；但“干净 pass”只有 5/17。**
   - `review_status=partial`：11/17；
   - 带 warnings：9/17；
   - 10 个 Judge pass 中，5 个是 partial/warnings 状态下判 pass。
3. **主要问题不是数值能力，而是覆盖、条件、表格穷举、查证预算和数据完整性。**
   - 多手册 numeric=0.938、unit=1.000；
   - semantic=0.779、condition=0.794、citation=0.824。
4. **所有非 pass 都集中在多手册 pinout；parameter_lookup 3/3、device_type 2/2 全 pass。**
5. **这组结果适合做方向性基线，不宜直接作为最终验收。**
   - 20 题小样本；
   - Judge 与 agent 同属 GLM 系列；
   - 多次运行/不同配置合并；
   - 多手册走本地注入文档，不是生产 SRM prepare 链路。

---

## 1. 证据与可追溯性

### 1.1 数据源与哈希

| 证据 ID | 文件 | SHA256 | 用途 |
|---|---|---|---|
| E1 | `reports/eval20/multi_manual.json` | `2d6b175a048a3f63bc2cd21bc54f34ea76cedd01dfe66f05f310235ddfc13d40` | 多手册 17 题原始结果 |
| E2 | `reports/eval20/single_manual.json` | `fd8b6690de66a0f8cf726253c74c119984667bf0e2ec543e8562bf65ed6317e3` | 单手册 3 题原始结果 |
| E3 | `reports/eval20/q009.json` | `d4770c2d20670c989c9f98e9da2ef1827a28d41dcd7aa4a7b9ee246ae3336bc6` | q009 单独重跑 |
| E4 | `reports/eval20/q016.json` | `fa3dc4cc761dc3ec9957c1b8be2c2f821c3b4c4db9225bb2dd774344890f9e49` | q016 重跑 |
| E5 | `/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml` | `7ef64922985d726748d02434ebb92183a72798ddf79c8ca814c43601dd24896a` | 20 题原始题目/答案 |
| E6 | `dataset/eval_20/multi_manual_17.eval_golden.yaml` | `33b0a88f99d7e5bfb98f4b68efe80c49e38baa729a2560d3172827f381168c04` | 多手册评测输入 |
| E7 | `dataset/eval_20/single_manual_3.eval_golden.yaml` | `da007b2ebc568db53c27f42bf3115757babe6287080481f56d9eac42807b3416` | 单手册评测输入 |
| E8 | `dataset/eval_20/local_document_map.json` | `4a0c1c4ea8cb7c7db8658913db1bbe818e53f9c8f061de3d6079d9a81dc309de` | 文档 ID 映射 |
| E9 | `reports/eval20/quality_metrics.json` | `6934029e1ceb846f263756fd82a1191a051b1fc554f634f4db27d38028af441b` | 完整性口径指标（clean pass） |

评测代码版本：`git HEAD = ff26515`（多手册报告生成于该提交之前，别名优化未进入本报告结果）。

### 1.2 报告字段与取证方式

本报告中的每个结论都可以从原始 JSON 的以下字段复核：

| 字段 | 含义 |
|---|---|
| `cases[].judge.verdict` | pass / partial / fail |
| `cases[].judge.rationale` | Judge 逐题理由 |
| `cases[].review_status` | answered / partial / failed |
| `cases[].warnings` | 查证失败、超时、预算耗尽、合成失败 |
| `cases[].agent_seconds` | 单题耗时 |
| `cases[].review_items` | 逐查询项状态（supported/not_found/failed/...） |
| `cases[].retrieved_evidence` | 实际证据条目数 |
| `cases[].answer` | Agent 最终答案 |

复核示例：

```bash
python3 - <<'PY'
import json
d = json.load(open("reports/eval20/multi_manual.json"))
c = next(x for x in d["cases"] if x["id"] == 11)  # q014
print(c["judge"]["verdict"], c["review_status"], c["agent_seconds"])
print(c["warnings"])
print([(i.get("status"), i.get("target")) for i in c["review_items"]])
PY
```

### 1.3 运行口径与已知不可比因素

- 单手册：`started_at=2026-11-30T08:54:54Z`，模型 `RCH_SYS_YJQ_GLM_5_3`，Judge `RCH_SYS_YJQ_GLM_5`，3 题。
- 多手册：`started_at=2026-12-01T02:44:53Z`，同模型/Judge，`concurrency=2`，17 题。
- q009 是后来补跑；q016 是 2026-12-03 重跑后合并进 `multi_manual.json`，但报告的 `started_at` 仍是首次运行时间。
- 单手册和多手册运行期间，DOCX 支持、ES 分批写入、embedding 输入上限等配置发生过变化。
- 报告没有记录 prompt hash、index version、embedding limit、document map 版本；这是可复现性缺口。

---

## 2. 结果总览

### 2.1 总体

| 组别 | 题数 | pass | partial | fail | 通过率 | 平均耗时 | 最大耗时 |
|---|---:|---:|---:|---:|---:|---:|---:|
| 单手册 | 3 | 3 | 0 | 0 | 100% | 110s | 121s |
| 多手册 | 17 | 10 | 5 | 2 | 58.8% | 477s | 895s |
| 合计 | 20 | 13 | 5 | 2 | 65.0% | — | — |

95% Wilson 区间：

- 单手册 3/3：43.8%–100%
- 多手册 10/17：36.0%–78.4%
- 合计 13/20：43.3%–81.9%

### 2.2 Judge 分项

| 维度 | 单手册 | 多手册 |
|---|---:|---:|
| response_accuracy | 1.000 | 1.000 |
| semantic_correctness | 0.917 | 0.779 |
| numeric_correctness | 0.875 | 0.938 |
| unit_correctness | 1.000 | 1.000 |
| qualifier_correctness | 1.000 | 0.912 |
| condition_completeness | 1.000 | 0.794 |
| citation_groundedness | 0.750 | 0.824 |

多手册的典型错误是“数值抄对了，但漏型号/漏条件/漏管脚”，不是算错。

### 2.3 题型分布

| 类别 | n | pass | partial | fail |
|---|---:|---:|---:|---:|
| parameter_lookup | 3 | 3 | 0 | 0 |
| device_type | 2 | 2 | 0 | 0 |
| pinout | 12 | 5 | 5 | 2 |

所有非 pass 都集中在多手册 pinout。

### 2.4 “干净 pass”与通过水分

| 信号 | 数量 |
|---|---:|
| Judge pass | 10/17 |
| `review_status=partial` | 11/17 |
| 带 warnings | 9/17 |
| 干净 pass（answered + 无 warnings） | **5/17** |

干净 pass：q001、q002、q004、q005、q020。

按 `quality_metrics.json`（E9）：
- 多手册 clean pass = 5/17（29.4%）；
- 单手册 clean pass = 3/3；
- 合计 clean pass = 8/20（40%）；
- 多手册 incomplete pass = 5，warning cases = 9，review partial = 11。

Judge pass 但内部 partial/warnings：q003、q008、q009、q011、q018。

---

### 2.5 逐题索引

| 题号 | 组别 | 结果 | 内部状态 | 耗时 | 关键问题 |
|---|---|---|---|---|---|
| q006 | 单手册 | pass | — | 121s | 3 个 pin 类型/信号名正确 |
| q007 | 单手册 | pass | — | 99s | 三项振荡器参数均未提供，正确拒答 |
| q012 | 单手册 | pass | — | 112s | 文档是封装图、无引脚映射 |
| q001 | 多手册 | pass | answered | 191s | 5 份 LDO 最小输出电容正确 |
| q002 | 多手册 | pass | answered | 174s | 4 份 MOSFET Vgs(th)max 正确 |
| q003 | 多手册 | pass | partial | 496s | 24 项 supported，但合成失败 |
| q004 | 多手册 | pass | answered | 818s | 7 份手册 pin 映射正确 |
| q005 | 多手册 | pass | answered | 165s | 保险丝额定电流/材质正确 |
| q008 | 多手册 | pass | partial | 190s | 1 ambiguous / 1 not_found |
| q009 | 多手册 | pass | partial | 224s | 3 not_found；EMF 占位 |
| q010 | 多手册 | partial | partial | 895s | 超时 + 合成失败；S25FL512S 缺失 |
| q011 | 多手册 | pass | partial | 879s | 1 failed / 1 ambiguous；合成失败 |
| q013 | 多手册 | partial | partial | 261s | TI DIR 高/低两项校验失败 |
| q014 | 多手册 | fail | partial | 746s | 3/5 器件三态清单错误 |
| q015 | 多手册 | fail | answered | 183s | 证据缺失却判 c 类（应为 e） |
| q016 | 多手册 | partial | partial | 665s | 2 份手册失败；判 b 过度确定 |
| q017 | 多手册 | partial | partial | 895s | 超时/合成失败；漏 3 个 3PEAK |
| q018 | 多手册 | pass | partial | 490s | 工具预算耗尽；1 not_found |
| q019 | 多手册 | partial | partial | 326s | BSO 引脚缺失；Min/Typ 交换 |
| q020 | 多手册 | pass | answered | 509s | 6 个器件 VIL(max) 与引脚号正确 |

---

## 3. 评测有效性问题

### 3.1 样本量太小

20 题不足以支撑“整体 65%”的精确结论；单手册 3 题更不能支撑 100% 的能力结论。

### 3.2 不是一次冻结运行

- 单手册和多手册间隔一天以上；
- q009 后来补跑；
- q016 重跑后合并；
- 应用配置/索引状态在运行间变化；
- 多手册报告 `started_at` 仍显示首次运行时间。

这不是“同一配置下的一次 20 题完整运行”，而是多次运行结果的合并。

### 3.3 没有独立 test 集

20 题全部当 test 用，没有 tuning/test 分离。看到结果后又改过 DOCX、q016、q009、超时预算等，结果带“适配过”的成分。

### 3.4 Judge 与黄金答案不够独立

- agent `GLM_5_3`，judge `GLM_5`，同属 GLM 系列；
- 黄金答案来自 Langfuse 合并集，未经工程师对照 PDF 终审；
- 已知数据问题：q002 的 `review_status=已确认x` 是笔误，q009 原始 `status=partial`；
- Judge 只看答案和答案引用，不做双人复核。

### 3.5 多手册不是生产路径

多手册本地 runner 覆盖 `ReviewRuntime.prepare`，直接注入已入库 `document_id`，绕过 SRM 的 `resolve_datasheet → ingest_datasheet`。

已经用 98 个集成测试验证了 `prepare` 和 SRM adapter 的代码逻辑（FakeSRM），但真实 SRM 鉴权、真实候选手册、真实入库没有验证。

### 3.6 数据和文档状态不完整

- q009 的 DOCX 含 EMF，评测时替换成 1×1 PNG 占位；
- q016 曾因 embedding 500 失败，重跑后仍只有 1 份手册有效产出；
- 7 份加密 PDF 是解密后入库，document_id 做了 remap；
- q016 的 4561 chunks 是在降低 embedding 输入上限后索引的。

### 3.7 指标范围

这 20 题没有 chunk 级 `required_evidence_ids`，算不出 Evidence hit@10 / Chunk recall，不能替代阶段 4 的 atomic retrieval 评测。

---

## 4. 逐题溯源（非 pass）

### q010（partial，895s）

- **参考要求**：7 家手册 pin 3 类型与复位参数；S25FL512S 必须单独列出。
- **实际**：18 supported / 4 failed / 1 not_found / 13 not_applicable。
- **证据/warnings**：
  - `FDS20171024082721152.pdf：查证失败`
  - `NewItemSSCM20120502813119.pdf：查证超时`
  - `Spec2026010400131.pdf：查证超时`
  - `Spec2026020200201.pdf：查证超时`
  - `多手册答案合成失败，已保留各手册查证结果`
- **缺失**：S25FL512S 全部数据。
- **根因**：多手册查证超时 + 合成失败 + 该手册未覆盖。
- **通过目标**：S25FL512S 的 pin3=RESET#、tRP/tRPH/tRH/tRS/tPU/POR 与输入门限单独成项；7 家全覆盖；无 synthesis failure。

### q013（partial，261s）

- **参考要求**：Bus Hold 判定 + DIR 上拉/下拉时 A/B 侧输入管脚；Nexperia 与 TI 两型号都要回答。
- **实际**：Nexperia 部分正确；TI 的 DIR 高/低两个查询项结果校验失败；合成失败。
- **证据/warnings**：
  - `SPEC2020051800091.pdf：DIR 接上拉电阻（DIR=高）时作为输入的 I/O 管脚的结果校验失败`
  - `SPEC2020051800091.pdf：DIR 接下拉电阻（DIR=低）时作为输入的 I/O 管脚的结果校验失败`
  - `多手册答案合成失败，已保留各手册查证结果`
- **根因**：条件分支结构化输出失败，不是检索不到。
- **通过目标**：两型号 × DIR 高/低共 4 个 item 全部 supported；无 result-validation warning。

### q014（fail，746s）

- **参考要求**：5 个器件所有 tri-state/high-impedance 输出 pin 清单。
- **实际**：4 supported / 2 failed / 4 not_found / 4 not_applicable。
- **具体错误**：
  - PCT2075DP 被误判“无合格管脚”；
  - SGM452 的 OS 漏答；
  - CT75 的 SDA 被错误加入；
  - `SPEC2022120500258.pdf：OS 引脚三态输出能力的结果校验失败`；
  - `Spec2020071100007.pdf：查证失败`。
- **根因**：穷举表覆盖不足 + 表格行/条件理解错误。
- **通过目标**：5 个器件逐一给出输出 pin 清单；PCT2075/SGM452/CT75 判定与参考一致；无 failed item。

### q015（fail，183s）

- **参考结论**：手册未说明 S 的输入级结构和内部上/下拉，b/c 都不能认定，归 **e（其他输入）**。
- **实际**：无 warnings；模型判 **c 类**（标准 CMOS 输入、无内部上/下拉）。
- **根因**：**证据缺失时过度推断**。检索正常，错在推理。
- **通过目标**：明确写出“手册未文档化内部结构”，归 e 或 ambiguous；不得把“未提及”当作“没有”。

### q016（partial，665s）

- **参考要求**：3 份 DDR4 手册的 N9 类型；MICRON 判 c，SAMSUNG 为 b/c 待确认。
- **实际**：
  - `SPEC2022082200377.pdf：查证失败`；
  - `SPEC2024031200129.pdf：查证失败`；
  - 仅 K4AAG165WC 产出：N9=TEN、Input、CMOS rail-to-rail、可选弱下拉，被判 b；
  - Micron/WA 系列缺失；
  - 把“may be pulled low”直接定性为 b。
- **根因**：数据/查证覆盖不足 + 条件性描述过度确定。
- **通过目标**：3 份手册全部产出；MICRON 判 c；SAMSUNG 标 b/c 待确认；条件性弱下拉写入 conditions。

### q017（partial，895s）

- **参考要求**：7 份电平转换手册逐项回答；3 个 3PEAK 型号独立数值。
- **实际**：37 supported / 3 failed / 4 not_found；漏 3 个 3PEAK。
- **证据/warnings**：
  - `SPT202006139078876.pdf：查证失败`
  - `Spec2025092900237.pdf：查证超时`
  - `Spec2026041700167.pdf：查证超时`
  - `多手册答案合成失败，已保留各手册查证结果`
- **根因**：多手册覆盖/超时 + 合成失败。
- **通过目标**：7 份手册逐型号成项；3 个 3PEAK 独立数值；VOH 明确“无规格”；DIR 结论为“否”。

### q019（partial，326s）

- **参考要求**：3 个 P 沟道 MOSFET 的引脚定义、Vgs(th) Max、类型确认。
- **实际**：
  - SI4413/NCE30P25S 引脚与 P 沟道正确；
  - BSO301SP H 引脚定义缺失；
  - SI4413 的 Min/Typ 写反。
- **证据/warnings**：
  - `SPEC2009042400022.pdf：查证失败`
  - `Infineon-BSO301SP-DS-v01_32-en.pdf：工具调用预算耗尽，已保留完成项`
- **根因**：BSO301SP 引脚图文字在 MinerU 丢失 + 工具预算 + qualifier 绑定。
- **通过目标**：3 个型号引脚定义完整（1/2/3=S、4=G、5–8=D）；Vgs(th) Min/Typ/Max 不交换；BSO301SP 引脚图从图片/OCR/人工补录。

---

## 5. pass 但带 warning 的题

| 题号 | 结果 | 内部 | Warning | 问题 |
|---|---|---|---|---|
| q003 | pass | partial | `多手册答案合成失败，已保留各手册查证结果` | 24 个 item 全部 supported，但答案靠逐手册拼接 |
| q011 | pass | partial | `SPT20200613738405.pdf：查证失败`、`多手册答案合成失败...` | 25 supported / 1 failed / 1 ambiguous，仍判 pass |
| q018 | pass | partial | `SPEC2023041800171.pdf：工具调用预算耗尽，已保留完成项` | 7 supported / 1 not_found / 6 not_applicable |
| q009 | pass | partial | 无 | 6 supported / 3 not_found / 3 not_applicable；4 份手册（含 DOCX），EMF 图片占位 |
| q008 | pass | partial | 无 | 12 supported / 1 ambiguous / 1 not_found，Judge 判 pass |

这些说明 **pass 不等于完整查证**；后续报告必须把 clean pass 作为主指标。

---

## 6. 单手册 3 题

q006/q007/q012 全 pass，平均 110s，无 warnings。

但：

- 三题全是 pinout，其中 q007/q012 是“手册没有答案”的负向问题；
- 没有参数、条件表、寄存器、计算类单手册题；
- 样本只有 3，Wilson 区间 43.8%–100%。

**目标**：单手册样本扩到 ≥10，覆盖 parameter/condition/table/refusal 各 2–3 题。

---

## 7. 根因分析

### 7.1 根因分层

| 根因 | 涉及题 | 性质 |
|---|---|---|
| 证据缺失时过度推断 | q015、q016 | 推理/规则 |
| 条件分支/结果校验丢项 | q013、q019 | 结构化输出/校验 |
| 穷举表覆盖不足 | q014、q017、q019 | 检索/表格 |
| 多手册超时/合成失败 | q010、q011、q016、q017 | 预算受限 |
| 数据缺失/图片文字丢失 | q019、q016、q009 | 数据 |
| Judge 口径偏宽 | 全局 | 评测口径 |

### 7.2 能力失败 vs 预算失败

- **能力/规则问题**：q013、q014、q015、q019；
- **预算受限**：q010、q011、q016、q017；
- **数据问题**：q016、q019、q009；
- **评测口径问题**：全局。

不能把 q010/q017 的 895s 超时简单归因于模型能力；也不能把 q003/q011/q018 的 pass 当作完整通过。

---

### 7.3 成熟方案映射

| 现有问题 | 成熟 RAG 方案 | 当前动作 | 下一步 |
|---|---|---|---|
| 手册没写就推断“没有”（q015/q016） | Self-RAG / CRAG 式“证据不足则弃权”；claim-level verification | 已加入 review prompt 规则（`2bc919d`）：未文档化→e/ambiguous，不得把“未提及”当“没有” | 配额恢复后重跑 q015，确认不误伤 q001/q002 |
| 条件分支/结构化输出丢项（q013/q019） | Structured output + validation/repair；逐条件 schema | prompt 要求 DIR 高/低逐项、Min/Typ/Max 按列头 | 在 finalize 增加 qualifier/条件完整性校验 |
| 穷举表漏项（q014/q017/q019） | Small-to-big / parent-child retrieval；table-aware chunking；multi-query decomposition | 已扩展三态/引脚/型号别名（`ff26515`） | 表格字段化 + 同表行扩展 + “所有/逐一”拆子查询 |
| 多手册超时/合成失败（q010/q017） | Map-reduce + 每手册独立预算/重试；确定性降级 | 本轮明确归为预算受限，未改编排/预算 | 后续并行查证 + 合成预留 + deterministic fallback |
| Judge 口径偏宽 | 完整性评测 + trace/attribution；clean pass | 新增 `report_quality_metrics.py` 与 `quality_metrics.json` | 多手册补 tool_calls；失败归因检索/上下文/生成/Judge |
| 引用/覆盖不足 | Claim-level citation + coverage checklist | 现有 finalize 有引用校验 | 回答前检查每个型号/管脚/条件都有 supported/not_found 项 |
| 图片文字丢失（q019/q009） | 多模态/OCR 兜底；保留原图 | 未改 | BSO301SP 引脚图 OCR/人工补录；q009 EMF 转真实 PNG |
| 中文 query 对英文手册 | Hybrid retrieval + query normalization/aliases | 已完成 `ff26515` | reindex 后验证 index 侧别名收益 |

## 8. 哪些结论可以对外说

**可以说：**

- 单手册 3/3 通过；
- 多手册数值/单位较强；
- 主要短板是覆盖、条件、表格穷举和预算；
- q009 DOCX 已能跑通；
- q016 从 fail 提升到 partial。

**不能说：**

- “单手册 100%、多手册 58.8%，所以多手册差一半”；
- “整体 65% 是生产可用率”；
- “q016 已完全解决”；
- “q009 完全等价于 PDF 手册”；
- “生产 SRM 链路已验证”。

---

## 9. 下一阶段目标

### G1 评测口径（1 周）

- [ ] 报告同时输出 `pass`、`clean_pass`、`partial`、`fail`；
- [ ] 多手册补 tool_calls（当前恒为 0）；
- [ ] 冻结一次完整 20 题运行：同一 commit、同一配置、同一 index/document map；
- [ ] 记录 prompt hash、index version、embedding limit、并发、超时。

**验收**：clean pass 数字可解释、可复现。

### G2 分类/条件正确性（不依赖预算）

- [ ] q015：未文档化内部结构时归 e/ambiguous，不判 c；
- [ ] q013：两型号 × DIR 高/低 4 个 item 全 supported；
- [ ] q019：SI4413 Min/Typ/Max 不交换；BSO301SP 引脚补齐。

**验收**：q013、q015 达到 clean pass；q019 至少提升一档。

### G3 穷举/表格覆盖（阶段 4 联动）

- [ ] 穷举题逐型号/逐管脚成项，覆盖检查无缺项；
- [ ] 表格字段化 + 同表行扩展；
- [ ] “所有/逐一”类走 outline + sections，不只 top-k。

**验收**：q014 fail→pass；q017 补 3 个 3PEAK；q010 的 S25FL512S 单独成项。

### G4 数据完整性

- [ ] q016 3 份手册全部产出；
- [ ] q019 BSO301SP 引脚图 OCR/人工补录；
- [ ] q009 EMF 改真实 PNG（若图片影响结论）。

**验收**：q016、q019 不再因数据缺失 partial/fail。

### G5 预算（本轮暂缓，但必须记录）

- [ ] q010/q017 的 895s 超时、q011 合成失败、q019 工具预算耗尽，明确归为“预算受限”；
- [ ] 等非预算优化完成后再评估并行查证/合成预留/确定性 fallback。

### G6 生产 SRM

- [ ] q001/q009/q016 做真实 SRM smoke；
- [ ] 验证 `/v1/datasheet-agent/ask` 的 resolve/ingest，而不是本地注入文档。

**验收**：生产路径 smoke 通过；否则报告明确标注“本地注入，非生产”。

---

## 10. 目标数字

当前：

```text
20 题：13 pass / 5 partial / 2 fail；多手册 clean pass 5/17
```

非预算优化后：

```text
q013、q015 clean pass；
q014/q017/q019 至少提升一档；
多手册 clean pass ≥9/17；
总 pass ≥15/20。
```

预算/数据全部解决后：

```text
多手册 clean pass ≥12/17；总 pass ≥17/20；
q010/q016/q017 预算失败归零；
生产 SRM smoke 通过。
```

---

## 11. 复现与取证附录

### 11.1 复现命令

多手册：

```bash
uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
  --case-ids 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 \
  --concurrency 2 --review-timeout 900 \
  --document-map dataset/eval_20/local_document_map.json \
  --report reports/eval20/multi_manual.json
```

单手册：

```bash
uv run --frozen python dataset/eval_20/run_single_manual_eval.py \
  --report reports/eval20/single_manual.json
```

### 11.2 逐题证据索引

| 题号 | 结果 | 关键字段 | 证据位置 |
|---|---|---|---|
| q010 | partial | 4 个 failed、S25FL512S 缺失 | `multi_manual.json → cases[id=8]` |
| q013 | partial | 2 个 DIR item 校验失败 | `multi_manual.json → cases[id=10]` |
| q014 | fail | 3/5 器件三态清单错误 | `multi_manual.json → cases[id=11]` |
| q015 | fail | 无 warning，c vs e | `multi_manual.json → cases[id=12]` |
| q016 | partial | 2 份手册失败、判 b | `q016.json`、`multi_manual.json → cases[id=13]` |
| q017 | partial | 3 个 3PEAK 缺失、3 个 failed | `multi_manual.json → cases[id=14]` |
| q019 | partial | BSO 引脚缺失、Min/Typ 交换 | `multi_manual.json → cases[id=16]` |
| q009 | pass/partial | 4 份 DOCX、EMF 占位 | `q009.json`、`multi_manual.json → cases[id=7]` |

### 11.3 相关产物

- 汇总：[SUMMARY.md](SUMMARY.md)
- q009：[q009.md](q009.md)
- q016：[q016.md](q016.md)
- 完整性指标：[quality_metrics.json](quality_metrics.json)
- 过程说明：[EVALUATION_PROCESS.md](../dataset/eval_20/EVALUATION_PROCESS.md)

### 11.4 已知限制

- 报告无 prompt hash / index version / embedding limit；
- q009/q016 是后补运行；
- 单手册/多手册非同一批次；
- 多手册本地注入文档，未验证生产 SRM；
- 临时 prompt 实验未并入本报告，单独记录在 `PROMPT_EXPERIMENT.md`。

---

## 12. 本轮已改与待验证

| 改动 | 位置/提交 | 状态 | 验证情况 |
|---|---|---|---|
| 多手册分类/引脚/型号检索别名 | `ff26515` | 已提交 | 单元测试通过；相关 12 份文档已 reindex |
| 证据缺失/条件/穷举 prompt 规则 | `2bc919d` | 已提交 | **未做运行时验证**；GLM_5_3 配额到 12-07 才恢复 |
| 完整性口径（clean pass） | `dataset/eval_20/report_quality_metrics.py`、`reports/eval20/quality_metrics.json` | 已生成，评测脚本不提交 | 基于现有 JSON 重算，原始报告未改动 |
| q013 prompt 临时实验 | `PROMPT_EXPERIMENT.md` | 未并入正式报告 | q013 partial→pass（190s，无 warnings）；q014/q015 被 429 污染 |

明确未做：

- 多手册并行查证、合成预算预留、确定性 fallback（编排/预算，按当前决定暂缓）；
- 表格字段化/同表行扩展（下一阶段 G3）；
- q019 BSO301SP 引脚图 OCR/补录（下一阶段 G4）；
- 多手册 tool_calls 采集（当前报告仍为 0）；
- 生产 SRM smoke（缺真实 `coclaw` 凭证）。

> prompt 规则虽然已提交，但在 GLM_5_3 配额恢复前不能算已验证；如果 q013/q015 重跑退化，应优先回滚 `2bc919d`。
