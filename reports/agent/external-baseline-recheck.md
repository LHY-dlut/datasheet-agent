# 外部单手册 90 题：旧基线复核与新基线口径

日期：2026-12-04
范围：`dataset/external/datasheet-rag/`（上游 `palginpav/datasheet-rag@885cbb4` 的 90 道单手册题）
性质：复核记录，不含新评测结果；新基线结果见同日 `external-datasheet-rag-mineru-baseline.md`

## 1. 为什么要复核

旧基线（2026-11-30，commit 9c26089）跑过完整 90 题，但存在四类不可直接继承的问题：

1. **解析不统一**：4 份 MinerU + 33 份 pymupdf4llm 兜底，未验证"全部 advanced"。
2. **模型/裁判换过**：agent 为 GLM_5，judge 为 deepseek-v4-flash-yjq，5 题裁判失败后补跑；
   后续提交只把脚本默认值改成 GLM_5.3 / GLM_5，没有对应的第二轮 90 题报告。
3. **原始痕迹缺失**：完整答案/工具轨迹 JSON、旧解析与索引状态、PDF 语料都不在仓库里，
   旧结论无法逐条审计（本次已用新语料重建）。
4. **报告本身有错**：见下表。

## 2. 旧报告勘误

| 位置 | 旧写法 | 事实 |
|---|---|---|
| 分析报告 §1、README | 19 份 sha 一致、18 份漂移 | `download_report.json` 实为 **18 一致 / 19 漂移** |
| 分析报告 §6 | "90% 达到 pass+partial" | 76+10=86，**95.6%** |
| 分析报告 §6 | "4 道 fail 均非系统问题" | g018 是口径分歧、g038 是版本漂移，属系统需处理的问题；仅 g013/g063 为上游金标错 |
| 分析报告 §4 | partial 主因是 citation_groundedness | 成立但不完整：g027/g009/g051 属于补充内容自相矛盾或越界 |

判定分布核对：逐题表 90 行 = 76 pass / 10 partial / 4 fail，与报告一致。

## 3. 14 道非通过题逐题复核

| case | 外部题号 | 手册 | 旧判定 | 现象 | 归因 | 本次处理 |
|---:|---|---|---|---|---|---|
| 1 | g001 | OPA2993 | partial | 主值 ±250 µV 正确；典型值未被引用支撑，且加了无依据的 Min 限定 | 引用粒度 + 限定词 | 新基线复测 |
| 9 | g009 | NCP1117 | partial | 压差正确，但补充了多处无证据细节 | 过度补充 | 新基线复测 |
| 13 | g013 | STM32C031C4 | fail | 答 16 KB，gold 32 KB | **上游金标错**（4=16KB，6=32KB） | 金标改 16 KB |
| 18 | g018 | LD1117 | fail | 答 1300 mA（表列 25 °C 最大值），gold 800 mA | 口径分歧（两种说法手册都有） | 金标加注双口径，保留 800 mA 主值 |
| 25 | g027 | OPA188 | partial | 主范围正确，补充说明引入矛盾的 4.5 V 下限 | 自相矛盾（真实质量问题） | 新基线复测 |
| 28 | g030 | STM32C5A3ZG | partial | 数值正确，引用只有章节标题、无容量数据 | 引用粒度 | 新基线复测 |
| 34 | g038 | OPA2591 | fail | 答 450 µA，gold 420 µA | **PDF 版本漂移**（28→39 页，新表 IQ=450 typ/550 max） | 金标改 450 µA typ |
| 40 | g044 | MCP4725 | partial | 结论正确，无 evidence id/引文 | 引用粒度 | 新基线复测 |
| 45 | g049 | LM4040 | partial | 电压档位正确，核心列表引用弱 | 引用粒度 | 新基线复测 |
| 47 | g051 | MCP9700 | partial | ±1 °C 正确，补充了无依据的表值 | 过度补充 | 新基线复测 |
| 54 | g058 | OPA2993 | partial | 32 V 正确，引用错配 + 输入级细节无依据 | 引用错配 + 过度补充 | 新基线复测 |
| 59 | g063 | 24LC256 | fail | 答 2.5–5.5 V，gold 1.7 V | **上游金标错**（1.7 V 属 24AA/24FC） | 金标改 2.5–5.5 V |
| 63 | g067 | MCP3421 | partial | 内容正确（含 PGA 条件），无引用 | 引用粒度 | 新基线复测 |
| 75 | g085 | OPA2993 | partial | 语义正确，机理细节未被引用支撑 | 引用粒度 | 新基线复测 |

归因汇总：**金标/版本 4 道**（g013、g018、g038、g063）、**答案卫生 3 道**（g009、g027、g051）、
**引用 7 道**（g001、g030、g044、g049、g058、g067、g085）。引用问题占一半，是单手册主线的主要短板。

### 3.1 本轮新发现的金标争议

| case | 外部题号 | 手册 | 现象 | 处理 |
|---:|---|---|---|---|
| 57 | g061 | OPA620 | 手册表 6.3 推荐工作范围 2.5–5.5 V，正文另写 "specified over 2.7–5.5 V"；上游 gold 取 2.7 | 加注双口径，主值改为 2.5–5.5 V；运行后单独复判为 pass |

金标修正明细见 [gold_corrections.md](../../dataset/external/datasheet-rag/gold_corrections.md)。

## 4. 语料与解析口径（本次统一）

- **原件**：按上游 manifest 的厂商 URL 重新下载，37 份；sha 比对 18 一致 / 19 漂移
  （厂商重生成）。本次统一使用**当前厂商版本**，逐份 sha/页数记录在 `download_report.json`，
  不再混用旧缓存。
- **解析**：MinerU 4.0.2，`tier=advanced`，`ocr_mode=auto`；失败即报错，不降级
  （`prepare_corpus.py --require-mineru`）。
- **入库**：`legacy:<PART>` → PostgreSQL → 切块/嵌入 → ES `datasheet-agent-chunks-v2`。
- **已知限制**：MinerU 的 ZIP 只保留 `markdown.md` 与图片，legacy 入库丢失页码，
  检索结果 `page=null`，回答只能按章节定位（旧基线同样如此）。
- **MinerU 故障与最终口径**：2026-12-04 调度器三次卡死（作业长期 queued、`started_at=null`），
  并行提交必挂、串行稳定。最终 **36/37 为 MinerU advanced**；ADS131M04 整篇与分段（1–55/56–105）
  都会打挂 worker，只有 1 道题（g059，pass），改用 `pdftotext -layout` 兜底并在此标注。

## 5. 入口修复

| 文件 | 问题 | 修复 |
|---|---|---|
| `run_eval.sh` | `ROOT=../..` 实际指向 `dataset/`，后续相对路径全错 | 改为 `../../..` |
| `prepare_corpus.py` | MinerU 失败静默降级 pymupdf，报告无法区分 | 新增 `--require-mineru`，并输出 `PARSE_RESULT part=… parser=…` |
| `import_and_index.py` | 硬编码 `uv run`，uv 缓存不可写时直接失败 | 优先用同解释器目录的 console script，回退 uv |
| `run_eval.sh` | 未启用严格解析 | 预检改为 `--require-mineru` |

未改 `rejudge_failed.py`：只有出现裁判失败时才需要，届时按当前引用规则同步。
