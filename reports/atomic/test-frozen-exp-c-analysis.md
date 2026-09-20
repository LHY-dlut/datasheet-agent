# Frozen Exp C — Test Split 一次性独立评测分析报告

- 评测类型：一次性独立 **test** 评测（冻结配置，非调参）
- 生成时间：2026-09-17T04:23:40Z
- 评测对象：`dataset/golden/atomic_retrieval.yaml`，仅 `--split test`
- 服务端：隔离服务 `http://127.0.0.1:8001`（Exp C，PID 441396/441413）
- Index version：`v2/frozen-exp-c-test`

**Gate 结论：❌ 未通过**（test hybrid+rerank EH@10 = 0.733 < 目标 0.90）

---

## 1. 执行命令（真实命令，仅运行一次）

```bash
.venv/bin/datasheet-agent-evaluate \
  --golden dataset/golden/eval_golden.yaml \
  --atomic dataset/golden/atomic_retrieval.yaml \
  --evidence-map dataset/golden/evidence_map.yaml \
  --online-url http://127.0.0.1:8001 \
  --split test \
  --modes hybrid \
  --candidate-limit 50 \
  --rerank \
  --concurrency 1 \
  --index-version v2/frozen-exp-c-test \
  --report-json reports/atomic/test-frozen-exp-c.json \
  --report-markdown reports/atomic/test-frozen-exp-c.md
```

- 冻结参数：`hybrid`、`candidate-limit=50`、`rerank=true`（`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`）、concurrency=1、query+index normalization。
- 未调用 `/v1/ask`（atomic 评测仅走 `/v1/search` 的 retrieve+rerank，不含 answer 链路）。
- 报告产物：`reports/atomic/test-frozen-exp-c.json`、`reports/atomic/test-frozen-exp-c.md`、本分析文件。

### 前置一致性确认（全部一致，无需停止）
- PID：`441396`（uv run datasheet-agent）、`441413`（python datasheet-agent）均在。
- env：`DATASHEET_ELASTICSEARCH_INDEX_NAME=datasheet-agent-chunks-v2`、`INDEX_ALIAS=datasheet-agent-chunks-v2-build`、`RERANK_TOP_N=50`、`RERANK_RAW_RANK_WEIGHT=0.40`。
- aliases：`datasheet-agent-chunks-v2-build → datasheet-agent-chunks-v2`；`datasheet-agent-chunks-current → datasheet-agent-chunks-v1`。
- ES v2 文档数 = **7957**（`_count` 返回 7957）。

> 注：health 端点的 LLM 服务显示 unhealthy（ReadTimeout）。atomic 检索评测不经过 /v1/ask，ES/embedding/rerank 均 healthy，不影响本评测有效性。

---

## 2. 整体指标汇总（15 个 test requirement）

| 指标 | hybrid (raw) | hybrid+rerank（部署口径） |
| --- | ---: | ---: |
| Evidence hit@5 | 0.600 | 0.567 |
| Evidence hit@10 | 0.600 | **0.733** |
| Evidence hit@20 | 0.633 | 0.767 |
| Requirement success@5 | 0.467 | 0.333 |
| Requirement success@10 | 0.467 | 0.667 |
| Requirement success@20 | 0.467 | 0.667 |
| Chunk recall@10 | 0.502 | 0.558 |
| Chunk recall@20 | 0.612 | 0.702 |
| MRR | 0.663 | 0.597 |
| nDCG@10 | 0.500 | 0.480 |

样例数：**15**（test split requirement；tuning split 0）。

- raw 与 rerank 对比：rerank 提升 EH@10（0.600→0.733）与 RS@10（0.467→0.667），但 EH@5/RS@5/MRR/nDCG 小幅下降——rerank 把部分命中从 top-5 推到 6–10。
- 失败 requirement 由 raw 的 8 个减为 rerank 的 5 个（15/50:device_type、63:output_voltage_and_delay 由 rerank 修复/提升）。

---

## 3. 失败 requirement 明细（hybrid+rerank：RS@10=0，共 5 个）

| Case | Document | Category/Scope/Format | Evidence（gold chunks 在候选中的排名） |
| --- | --- | --- | --- |
| `9:i2c_pin_electrical_type` | Spec2023091200151（GT24C256B） | pinout/local/mixed | ev-gt24c256b-sda @2；ev-gt24c256b-scl MISS(>50) |
| `36:propagation_delay` | 005100800007-on-MC74VHC1G04DFT2G | condition_lookup/local/table | ev-mc74vhc1g04-tpd MISS(>50)（raw 与 rerank 均未进 top-50） |
| `45:adc_conversion_times` | SPT202005283059216（TPA626） | parameter_lookup/local/table | ev-tpa626-vbusct @26；ev-tpa626-vshct @12（均 > @10） |
| `50:pin_mapping` | 2015010809050574CBTLV3126 | pinout/exhaustive/table | ev-cbtlv3126-pins 6 chunk，仅 2 个进 top-50（其余 MISS>50） |
| `87:device_type` | SPT201910296388162（CPLD） | device_type/local/mixed | ev-cpld-title @2；ev-cpld-abbr MISS(>50) |

### raw 阶段（hybrid，RS@10=0）额外失败的 3 个（被 rerank 修复）
| Case | Evidence gold 排名（raw → rerank） |
| --- | --- |
| `15:pin_function_summary` | pins: @7/13/14/3/4 + type @40 → rerank 全部进 top-20（type@1） |
| `50:device_type` | cbtlv3126-type @29 → rerank @1 |
| `63:output_voltage_and_delay` | voh@1 + tpd@29 → rerank tpd@10 |

> “gold ranks”= 各 required evidence 对应 gold chunk 在 retrieve/rerank 候选列表中的位置（>50 表示未进 candidate-limit=50 的候选，@1 表示首位）。失败模式集中在：表格式证据定位（`format:table` 组 EH@10=0.500/RS10=0.500）、多证据/穷举型需求需全部证据都命中 top-10（`scope:exhaustive` 组 RS10=0.000）。

---

## 4. failures 与文档隔离检查

- **运行 failures = 0**：15 个 case 均无 API/运行异常（JSON `cases` 中 `failure` 均为空，报告头部 `Failures: 0`）。
- **文档隔离 ✓**：逐 case 校验，所有 stage 的 returned candidates 的 `document_id` 均等于该 sample 的 `document_id`（评估器本身在 `runner.py` 中按 `document_id == sample.document_id` 过滤），无跨文档串扰。
- 数据完整性（`source_versions`）：golden/atomic/evidence_map 的 sha256 已记录在 JSON 中，本次运行未改动任何黄金集、evidence map、chunks。

---

## 5. Gate 判定

- 判定准则：**hybrid+rerank EH@10 ≥ 0.90**。
- test 实测 EH@10 = **0.733**，远低于 0.90。
- **判定：❌ 未通过（FAIL）**。

---

## 6. 与 tuning Exp C 的泛化差距（仅对比，绝不据 test 调参/修复）

| 指标 | tuning 28 (exp-c) | test 15 (frozen) | Δ |
| --- | ---: | ---: | ---: |
| hybrid+rerank EH@10 | 0.964 | 0.733 | **−0.231** |
| hybrid+rerank RS@10 | 0.964 | 0.667 | −0.297 |
| hybrid+rerank EH@20 | 1.000 | 0.767 | −0.233 |
| hybrid raw EH@10 | 0.839 | 0.600 | −0.239 |

- test 集（15 个 requirement，多为 pinout/table/穷举型）与 tuning 集（28 个，偏 condition_lookup/calculation）分布差异大，冻结 Exp C 参数存在明显**泛化差距**。
- 基于单个 15 样例 test 集的 zero-shot 泛化提示配置对 test 分布欠拟合，但样例数小，统计置信度有限。
- **按要求：本次为一次性独立评测，未对 test 结果做任何调参，也未实施任何修复。**

---

## 7. 结论摘要

- 样例数：test = 15，tuning = 0；failures = 0；文档隔离通过。
- Gate（hybrid+rerank EH@10 ≥ 0.90）：**0.733 → 未通过**。
- 产物：`reports/atomic/test-frozen-exp-c.json`、`reports/atomic/test-frozen-exp-c.md`、本文件 `reports/atomic/test-frozen-exp-c-analysis.md`。
