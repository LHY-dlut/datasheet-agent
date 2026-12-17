# 新默认配置下的正式基线（2026-12-07 18:12）

目的：严格提示词设为默认、结构化入库、当前代码（`3081a75`）下，确认 90/90 与 citation 3.8 可复现。

## 配置

| 项 | 值 |
|---|---|
| run_type | `rerun_agent` |
| 金标 | `2026-12-04-corrected`（`golden_sha256` 已写入报告） |
| 代码 | `3081a75`（报告含 `git_commit`/`normalizer_sha`/`code_fingerprint`） |
| 提示词 | **严格（默认开启）**，报告 `strict_answer=true`，`prompt_sha256` 为生效提示词 |
| 解析 | MinerU 4.0.2 结构化产物（36/37），ADS131M04 仍 `pdftotext` |
| 入库 | `structured_content + middle_json`（页码/bbox） |
| 并发 | 2，分块 6 题，块间 60s |
| 服务 | 8001 已重启，加载新提示词 |

## 结果

| 指标 | 值 |
|---|---:|
| pass / partial / fail | **90 / 0 / 0（100%）** |
| citation 均值 | **3.811**（分布 73×4、17×3） |
| semantic | 3.989 |
| numeric / unit / qualifier / condition | 4.000 / 4.000 / 3.984 / 4.000 |

分类：condition 14/14、parameter 62/62、pinout 5/5、refusal 9/9。

## 与严格提示词对照轮比较

| 轮次 | 提示词 | pass | citation | 4 分题 |
|---|---|---:|---:|---:|
| B（默认提示词） | 旧 | 90 | 3.500 | 45 |
| 严格提示词对照 | 严格 | 90 | 3.844 | 76 |
| **本轮（默认已切严格）** | 严格 | **90** | **3.811** | 73 |

差异 0.033，落在裁判同答案重判的波动范围内（历史观测 ±0.07），可认为**复现成立**。

## 结论

1. 新默认配置下 90/90 可复现，citation 稳定在 3.8 左右（对比旧提示词 3.50）。
2. 严格提示词没有掉分，四类全过；拒答 9/9。
3. 报告已记录生效提示词及其 sha，后续可以直接按 `prompt_sha256` 比对是否同一口径。

## 补充：法官证据窗口 20 → 24

90 题里只有 2 题引用数超过 20（case 9 共 29 条、case 76 共 25 条）。同答案复判：

| case | 窗口 20 | 窗口 24 |
|---|---|---|
| 9 | pass / citation 4 | pass / citation 4 |
| 76 | pass / citation 3 | pass / **citation 4** |

窗口对引用数 ≤20 的题目 payload 完全不变，因此把默认上限从 20 提到 24（`DATASHEET_JUDGE_EVIDENCE_LIMIT` 可覆盖），
并在报告里记录 `judge_evidence_limit`。本基线是在 20 下跑的；按 24 重算，整体 citation 约 3.811 → 3.822。

## 限制

- 单轮；g090 首次因超时/限流失败，重试后 pass。
- 索引来自混合解析批次（31 份 12-04、6 份 12-07），解析非确定性仍存在。
- ADS131M04 走 `pdftotext`，其 1 道题不参与表格/结构化收益评估。
- 裁判为同族模型，存在自偏好风险。

## 产物

- 报告：`external-final-2026-12-07.json` / `.md`
- 分块原始结果：`runtime/chunks-final-2026-12-07/`
