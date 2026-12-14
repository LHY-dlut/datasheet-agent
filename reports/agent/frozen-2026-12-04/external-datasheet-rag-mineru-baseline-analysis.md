# 外部单手册 90 题基线（MinerU advanced 重解析）

日期：2026-12-04
数据集：`dataset/external/datasheet-rag/eval_golden.yaml`（上游 `palginpav/datasheet-rag@885cbb4` 的 90 道单手册题：81 可答 + 9 拒答）
模型：agent `RCH_SYS_YJQ_GLM_5_3`，judge `RCH_SYS_YJQ_GLM_5`
报告：`reports/agent/external-datasheet-rag-mineru-baseline.json` / `.md`（本文件为人工汇总）

## 1. 结果

| 指标 | 值 |
|---|---|
| 通过（pass） | **80 / 90（88.9%）** |
| 部分通过（partial） | 10（11.1%） |
| 失败（fail） | 0 |
| 拒答 | 8 pass + 1 partial（g094 拒答正确但补了无关参数） |
| 单题耗时 | 中位数 26.4 s，最长 143.6 s |
| 整轮耗时 | 约 65 分钟（concurrency=2） |

维度均值（1–4 分）：

| 维度 | 分数 |
|---|---:|
| semantic_correctness | 3.989 |
| numeric_correctness | 3.958 |
| unit_correctness | 4.000 |
| qualifier_correctness | 3.922 |
| condition_completeness | 3.940 |
| **citation_groundedness** | **3.244** |

分类：

| 类别 | 题数 | pass | partial |
|---|---:|---:|---:|
| parameter_lookup | 62 | 55 | 7 |
| condition_lookup | 14 | 12 | 2 |
| pinout | 5 | 5 | 0 |
| refusal | 9 | 8 | 1 |

> 口径说明：主报告原始判定为 78 pass / 10 partial / 1 fail / 1 error。case 23（g025，裁判 JSON 校验失败）按相同答案补跑裁判后 pass；
> case 57（g061，金标口径修正后）单独复判 pass（`external-case57-recheck.json`）。上表为两次修正后的口径，原始值同时保留在 JSON 的 `judge_recovery` 与复判报告中。

## 2. 最关键的结论：10 道 partial 全部是引用问题，不是知识问题

10 道 partial（g017、g030、g036、g037、g038、g050、g052、g055、g066、g094）**semantic 全部为 4 分、citation 全部为 2 分**。
裁判理由高度一致：答案数值、单位、Typ/Max、条件都对，但"引用的 chunk 里没有这句话"。

根因有三层：

1. **回答层**：Agent 的引用写的是章节名/`sec-xxx` 章节 ID，而非工具返回的 `chunk_id`；裁判按"答案里明确引用的 chunk"取证，自然对不上。
2. **入库层**：legacy 入库只保留 MinerU 的 `markdown.md`，丢了页码，检索结果 `page=null`，回答无法给页码。
3. **表格层**：MinerU 的 HTML 表格存在 `colspan` 合并空单元格的情况（如空 MIN 与 TYP 合并），normalizer 展开后会把 TYP 值复制成 MIN，产生"编造的 Min"（g055 即因此被判 partial）。

这三层都不影响"答对"，但都会持续压低 citation 分。按当前数据，**修好引用链路后这 10 道大概率全部转 pass**。

## 3. 金标争议（5 道，已记录）

| 题号 | 手册 | 原 gold | 处理 | 依据 |
|---|---|---|---|---|
| g013 | STM32C031C4 | 32 KB | 改 16 KB | 器件汇总表 `_C4` 列 = 16 KB |
| g018 | LD1117 | 800 mA | 加注 1300 mA@25 °C | 手册两种口径并存 |
| g038 | OPA2591 | 420 µA | 改 450 µA typ / 550 µA max | 新版 39 页电气表 |
| g061 | OPA620 | 2.7–5.5 V | 加注 2.5 V 工作范围 | 表 6.3 推荐工作 2.5 V，2.7 V 为 specified |
| g063 | 24LC256 | 1.7–5.5 V | 改 2.5–5.5 V | 选型表 24LC256 行 |

明细见 [gold_corrections.md](../../dataset/external/datasheet-rag/gold_corrections.md)。

## 4. 与旧基线对比（不可直接相加）

| 项 | 旧基线（11-30） | 本基线（12-04） |
|---|---|---|
| 解析 | 4 份 MinerU + 33 份 pymupdf | 36 份 MinerU advanced + 1 份 pdftotext |
| agent / judge | GLM_5 / deepseek-v4-flash（后补判换模型） | GLM_5_3 / GLM_5 |
| pass / partial / fail | 76 / 10 / 4（84.4%） | 80 / 10 / 0（88.9%） |
| citation 均值 | 0.747（0–1 口径） | 3.244 / 4（≈0.81） |
| gold 修正 | 0 | 5 |

模型和解析方式都变了，**两版分数只作方向参考**；可比的结论是"citation 仍是最弱维度"这一点在两版中一致。

## 5. 已知限制

1. **ADS131M04 用 pdftotext 兜底**：该 PDF 两次把 MinerU worker 打挂（整篇、分 1–55/56–105 页都挂），只有 1 道题（g059），本轮 pass；其余 36 份均为 MinerU advanced。
2. **`page=null`**：legacy 入库不保留页码，回答只能按章节定位。
3. **裁判同族**：agent 与 judge 同属 GLM 系列，存在自偏好风险；90 题单轮、无人工复核。
4. **原件版本**：19/37 份厂商 PDF 与上游 pin 的 sha 不同，统一使用当前版本并逐份记录。
5. **解析口径**：本轮 37 份都是整篇提交（MinerU 4.0.2 单文件上限 1000 页，最大 357 页）。
   `SKILL.md` 已同步到 4.0.2 协议；从本轮之后 `prepare_corpus.py` 默认按 100 页分段
   （`--chunk-pages`），用于规避 worker 卡死，分段只影响传输与重试粒度，不影响文本顺序。

## 6. 下一步（只针对单手册）

1. **引用链路改造（最高优先）**：回答必须携带 `chunk_id`（可加页码占位），judge 侧不再靠章节名匹配；预期直接把 10 道 partial 转 pass。
2. **修 colspan 假 MIN**：normalizer 展开表格时，跨列单元格只落一列（按表头位置），避免把 TYP 复制成 MIN。
3. **补页码**：legacy 入库时把 MinerU 的 `structured_content.json`/page 信息一起存，检索证据带页码。
4. 以上三项做完并复测 ≥ 90% pass 后，再开多手册 M1（10 道 comparison，2 手册/题，闭集）。
