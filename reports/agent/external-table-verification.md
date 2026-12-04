# 表格列属性抽样核对（9 例）

日期：2026-12-04
方法：把归一化输入（MinerU markdown）与 PDF 原文（`pdftotext -layout`）并排摘出，人工比对 Min/Typ/Max。
脚本：`runtime/verify_tables.py`，原始摘录 `runtime/table-check.md`。

## 结论

| case | 手册 | 参数 | markdown（修复后） | PDF 原文 | 结论 |
|---:|---|---|---|---|---|
| 48 | OPA188 | GBW 2 MHz | TYP: 2，MIN 空 | Features: "Gain bandwidth: 2 MHz" | 一致 |
| 51 | OPA188 | 噪声 8.8 nV/√Hz | TYP: 8.8，MIN 空 | "Input voltage noise density f = 1 kHz … 8.8 nV/√Hz"；Features "Low noise: 8.8 nV/√Hz" | 一致 |
| 34 | OPA2591 | IQ 450/550 µA | TYP 450 / MAX 550 | Features "Low quiescent current: 450µA"；表列 550 max | 一致 |
| 57 | OPA620 | 供电 2.5–5.5 V | MIN 2.5 / MAX 5.5 | Features "Supply range: 2.5V to 5.5V"；正文 "2.5V to 5.5V" | 一致 |
| 28 | STM32C5A3ZG | SRAM 256 KB | 表列 256（colspan=7） | "256-Kbyte SRAM including 128-Kbyte with ECC" | 一致 |
| 32 | OPA620 | 压摆率 190 V/µs | TYP 190 | "High slew rate: 190V/µs"；表 SR 行 190 | 一致 |
| 33 | OPA2591 | 压摆率 100 V/µs | TYP 100 | "High slew rate: 100V/µs" | 一致 |
| 46 | TPS63020 | 输出电流 2 A / 4 A | 表列 2 A（boost）/4 A（switches） | 手册同时给 2 A 输出与 4 A 开关限流 | 一致 |
| 62 | THVD1450 | 禁用电流 <1 µA | TYP <1 µA | 手册电气表 <1 µA（DE/RE 禁用） | 一致 |

未发现修复后仍有"同一数值同时写入 Min 与 Typ"的情况；g052/g055 的假 Min 已消失。

## 修复的已知边界

`expand_html_table()` 现在的规则是：跨列**数值**只落一列，TYP 在跨度内就落 TYP，否则落末列。
这意味着：

- "空 MIN + TYP 值"（MinerU 最常见的合并形态）→ 正确落到 TYP；
- 如果原表是"MIN 有值、TYP 为空"且被合并成跨列，则会被误落到 TYP；
- 三列（MIN..MAX）跨列的单值，统一落 TYP，可能与原表意图不同。

抽样 9 例未命中这两种反例，但**未做全量逐行核验**。要彻底消除歧义，需要保留 MinerU 的
`middle_json/structured_content`（含 bbox），按真实列位还原，而不是靠 colspan 启发式。

## 与兜底解析的关系

ADS131M04 走 `pdftotext`（MinerU worker 卡死），**不经过 `tables.py`**，本次修复对它无效。
它只有 1 道题（g059），已在 `parse_manifest.json` 标记为 `parser=pdftotext`，
统计时应单列，不参与"表格修复收益"的评估。
