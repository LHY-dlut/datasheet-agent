# 单手册 golden 集 gold 修正记录

日期：2026-12-04
对象：`eval_golden.yaml`（上游 `palginpav/datasheet-rag@885cbb4` 的 90 道单手册题）
目的：把两轮评测中判定为 gold 本身有问题的题在数据层修正/标注，使分数反映系统能力而非标注误差。

## 修正清单

| 上游题号 | case id | 手册 | 原 gold | 修正后 | 类型 | 依据 |
|---|---:|---|---|---|---|---|
| g013 | 13 | STM32C031C4 | 32 KB | 16 KB（ordering code 4；32 KB 是 code 6） | 上游 gold 错误 | 器件汇总表 `_C4` 列 = 16 KB、`_C6` = 32 KB |
| g018 | 18 | LD1117 | 800 mA | 800 mA（保证值）；1300 mA 为 25 °C 表列最大值 | 口径分歧，加注不换值 | Description 写 "up to 800 mA"，电气表 Max 列 1300 mA |
| g038 | 34 | OPA2591 | 420 µA | 450 µA typ / 550 µA max | PDF 版本漂移 | 新版 39 页电气表 IQ = 450 typ、550 max |
| g061 | 57 | OPA620 | 2.7–5.5 V | 2.5–5.5 V 工作范围；2.7–5.5 V 为 specified | 口径分歧，加注并改主值 | 表 6.3 推荐工作条件 2.5–5.5 V；正文 "specified over 2.7–5.5 V" |
| g063 | 59 | 24LC256 | 1.7–5.5 V | 2.5–5.5 V | 上游 gold 错误 | 选型表 24LC256 行 = 2.5–5.5 V（1.7 V 属 24AA/24FC） |

## 处理原则

1. **只在证据明确时改 `gold_answer`**（g013、g038、g061、g063）。
2. **证据双向成立时加注不换值或保留双口径**（g018、g061），并在 `source_review.notes` 写明。
3. 所有改动只写入 `source_review.notes` 与 `gold_answer`，不新增 schema 字段，
   保证 `load_golden_dataset` 仍按 schema 1.3 校验通过。
4. 修改均可回溯：本文件 + YAML 中 `GOLD CORRECTED/ANNOTATED on 2026-12-04` 标记。

## 对评测口径的影响

- **运行前已修正**：g013、g018、g038、g063 —— 12-04 基线直接按修正后 gold 判定。
- **运行后修正**：g061 —— 主报告里该题按旧 gold 判 fail，修正后单独复判为 pass
  （`reports/agent/external-case57-recheck.json`）；基线汇总按修正后口径计 80/90。
- 与上游 `golden.jsonl` 相比，本项目有 5 处答案差异，对比上游 84.4% 基线时需单列。
