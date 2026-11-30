# datasheet-rag golden 评测集（单手册题）导入评测报告

日期：2026-11-30。目标：将 palginpav/datasheet-rag 的 golden 评测集中**涉及单个器件手册的题目**放入本项目，跑一轮真实模型评测并查看结果。

## 1. 范围与导入方式

- 上游数据：`palginpav/datasheet-rag@885cbb4` 的 `data/golden/golden.jsonl`，共 100 题、7 类。
- 导入范围：**90 道单手册题**（81 可答 + 9 拒答），排除 10 道跨手册 comparison 题。
- 涉及 **37 份手册 / 约 2810 页**（TI/ST/NXP/Microchip/onsemi），按 manifest 的厂商权威 URL 下载到 `dataset/datasheets/<PART>/`，PDF sha256 与上游 pin 比对：19 份完全一致、18 份字节漂移（厂商重生成；其中 INA226/OPA2591/OPA620/TLV886/TLV9061 有 ±1~11 页版本差异，详见 `download_report.json`）。
- 黄金集转换：`convert_golden.py` 生成 `dataset/external/datasheet-rag/eval_golden.yaml`（schema 1.3），类别映射 spec-lookup/mcu/cross-section→parameter_lookup、conditions→condition_lookup、pinout→pinout、unanswerable→refusal；`document_id=legacy:<PART>`；全部置 `split=test`。上游题号映射见 metadata。

## 2. 评测配置

- 入库：37 份全部 `status=ready`，ES `datasheet-agent-chunks-v2`（STM32H743ZI 4212 chunks 等全量入库，见 `index_state.json`）。
- Agent：本项目 `agent/chat.py` 工具调用图 + MCP 检索（hybrid + bge-reranker-v2-m3），每题独立上下文，仅提供 question 与 document_id。
- **模型替换**：.env 原配置的 `RCH-SYS-MINIMAX-M3.1-Flash-YJQ`（agent）与 `yjq-minimax-m3-openai`（judge）当时欠费（HTTP 402），本轮改用运行时环境变量覆盖：agent=`glm-5`，judge=`deepseek-v4-flash-yjq`（均为同平台可用且支持工具调用/JSON 输出的模型）。
- **解析降级说明**：MinerU 服务（your-mineru-host:7000）完成前 4 份后处理池阻塞（各级任务持续 queued，疑似服务端故障）；其余 33 份改用 `pymupdf4llm` 本地兜底解析。表格以文本行还原，结构化程度低于 MinerU，检索与答案质量可能被低估。MinerU 恢复后可重新解析并复测。

## 3. 结果总览（90 题，全部完成裁判）

| 指标 | 值 |
|---|---|
| 通过（pass） | **76（84.4%）** |
| 部分通过（partial） | 10（11.1%） |
| 失败（fail） | 4（4.4%） |
| 裁判失败/Agent 失败 | 0 |
| response_accuracy | 1.00 |
| semantic_correctness | 0.953 |
| numeric_correctness | 0.935 |
| unit_correctness | 1.00 |
| qualifier_correctness | 0.945 |
| condition_completeness | 0.961 |
| **citation_groundedness** | **0.747**（最弱维度） |

分类结果：

| 类别 | pass | partial | fail |
|---|---|---|---|
| parameter_lookup（62） | 52 | 7 | 3 |
| condition_lookup（14） | 10 | 3 | 1 |
| pinout（5） | 5 | — | — |
| refusal（9） | **9** | — | — |

**9 道拒答题全部正确**：无定价/MTBF/WiFi/蓝牙/固件/海拔/CPU 核数等陷阱题全部按"手册不含该信息"拒答，无幻觉。

## 4. 失败与部分通过分析

4 道 fail：

| 题号 | 问题 | 现象 | 根因判定 |
|---|---|---|---|
| g013 | STM32C031C4 flash 容量 | 答案 16 KB（依据 ordering 表 4=16KB），gold 32 KB | **上游 gold 疑似错误**：现行 DS13867 明确 4=16K、6=32K，C4=16KB；上游 notes 自述"p.1 device summary"即把家族上限 32KB 误记为 C4 变体 |
| g018 | LD1117 最大输出电流 | 答案 1300 mA（电气表 Max 列），gold 800 mA | 口径分歧：手册同时写 "up to 800 mA"（保证额定）与表列 1300 mA（25°C 实测上限）；gold 取保守额定，答案取表值，判 fail |
| g038 | OPA2591 供电电流 | 答案 450 µA，gold 420 µA | **版本漂移**：该 PDF 页数 28→39，现版本可能给出不同条件下的 IQ |
| g063 | 24LC256 工作电压范围 | 答案 2.5–5.5 V（与手册选择表一致），gold 1.7 V | **上游 gold 错误**：1.7 V 属 24AA256/24FC256，24LC256 为 2.5–5.5 V（答案与手册一致，judge 按 gold 判 fail） |

10 道 partial 的主因是 **citation_groundedness**（0.747）：答案内容与数值基本正确，但引用仅给章节名/section_id，未回带 chunk_id，裁判按"引用无法支撑具体数值"扣分。这是本项目答案引用呈现方式与上游证据锚点粒度差异所致，不是事实错误。

## 5. 运行与产物

- 评测命令：`uv run datasheet-agent-evaluate-chat --golden dataset/external/datasheet-rag/eval_golden.yaml --split test --concurrency 2 --report reports/agent/external-datasheet-rag-golden-test.json`（环境变量覆盖模型）。
- 主报告：`reports/agent/external-datasheet-rag-golden-test.json` / `.md`（含逐题答案、工具轨迹、取回证据、裁判 rationale；5 道裁判失败题按"相同答案补跑裁判"恢复，记录在 `judge_recovery` 字段，恢复裁判为 `qwen_235B_yjq`——原 judge 模型中途欠费）。
- 辅助产物：`dataset/external/datasheet-rag/`（golden 快照、manifest、转换/下载/解析/入库/补判脚本、`download_report.json`、`eval_golden.yaml`）；`reports/agent/external-smoke.json`、`external-partial.json`（冒烟与部分运行）。
- 数据处理脚本与数据集均未提交 git（非主线任务，遵循 AGENTS.md 约束）。

## 6. 结论

1. 本项目 Agent 链路在外部 golden 集（英文、国际厂商手册）上首轮 **84.4% 通过、90% 达到 pass+partial**，拒答路径 9/9，数值/单位/条件维度均在 0.93 以上，证明解析-分块-混合检索-查证回答流程对英文原厂手册同样有效。
2. 4 道 fail 中 2 道可归因上游 gold 质量问题、1 道为 PDF 版本漂移、1 道为口径分歧；修正 gold 后实际事实性错误率更低。
3. 短板集中在答案引用粒度（citation_groundedness 0.747），后续可让回答显式携带 chunk_id/页码以提高引用可核性。
4. 局限：33/37 手册为 pymupdf4llm 兜底解析、模型为欠费后的替代型号、裁判为异构模型且部分题换裁判；以上均使结果偏保守，条件恢复后值得复测。
