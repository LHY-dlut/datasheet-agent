# Datasheet Agent 20 题评测汇总

日期：2026-12-01  
模型：agent=`RCH_SYS_YJQ_GLM_5_3`，judge=`RCH_SYS_YJQ_GLM_5`  
执行顺序：**先单手册 3 题，再多手册 17 题**  
详细流程说明：[EVALUATION_PROCESS.md](../../dataset/eval_20/EVALUATION_PROCESS.md)

## 1. 结论

| 组别 | 题数 | pass | partial | fail | 通过率 |
|---|---:|---:|---:|---:|---:|
| 单手册 | 3 | 3 | 0 | 0 | **100%** |
| 多手册 | 17 | 10 | 5 | 2 | **58.8%** |
| **合计** | **20** | **13** | **5** | **2** | **65.0%** |

- 单手册全部通过，包括“手册中没有答案”的拒答类问题，未发现编造。
- 多手册数值准确率较高（0.938），主要失分在覆盖完整性和条件完整性，而不是算错数。
- q009 的 4 份 DOCX 在补充 DOCX 入库后已单独跑通，判定 pass。

## 2. 逐题结果

| 组别 | 题号 | 类型 | 结果 | Agent 耗时 | 备注 |
|---|---|---|---:|---:|---|
| 单手册 | q006 | pinout | pass | 121s | 3 个 pin 类型/信号名正确 |
| 单手册 | q007 | pinout | pass | 99s | 正确指出三项振荡器参数均未提供 |
| 单手册 | q012 | pinout | pass | 112s | 正确判断文档是封装图、无引脚映射 |
| 多手册 | q001 | parameter_lookup | pass | 191s | 5 份 LDO，最小输出电容正确 |
| 多手册 | q002 | parameter_lookup | pass | 174s | 4 份 MOSFET，Vgs(th)max 正确 |
| 多手册 | q003 | pinout | pass | 496s | 4 份手册，Y 脚 VOH_min 正确 |
| 多手册 | q004 | pinout | pass | 818s | 7 份手册，pin 映射正确 |
| 多手册 | q005 | parameter_lookup | pass | 165s | 保险丝额定电流/材质正确 |
| 多手册 | q008 | device_type | pass | 190s | 晶振参数/类型判定正确 |
| 多手册 | q009 | device_type | pass | 224s | 4 份 DOCX，连接器类型/无 VOH 正确（review 内部 status=partial，Judge pass） |
| 多手册 | q010 | pinout | partial | 895s | 多份手册查证超时，S25FL512S 数据缺失 |
| 多手册 | q011 | pinout | pass | 879s | 7 份电平转换器，阈值正确 |
| 多手册 | q013 | pinout | partial | 261s | TI 的 DIR 上拉/下拉输入管脚问题未答 |
| 多手册 | q014 | pinout | fail | 746s | 三态管脚清单 3/5 器件缺失或答错 |
| 多手册 | q015 | pinout | fail | 183s | pin 1 分类错误：答 c，参考为 e |
| 多手册 | q016 | pinout | partial | 665s | 补齐缺失 PDF 后 3 份手册可用；2 份查证失败，1 份产出部分正确结论 |
| 多手册 | q017 | pinout | partial | 895s | 漏掉 3 个 3PEAK 型号 |
| 多手册 | q018 | pinout | pass | 490s | NC7SV126 复位判定正确 |
| 多手册 | q019 | pinout | partial | 326s | BSO301SP 引脚定义缺失，Min/Typ 写反 |
| 多手册 | q020 | pinout | pass | 509s | 6 个器件 VIL(max) 与引脚号正确 |

## 3. Judge 分项指标

| 维度 | 单手册 | 多手册 |
|---|---:|---:|
| response_accuracy | 1.000 | 0.941 |
| semantic_correctness | 0.917 | 0.779 |
| numeric_correctness | 0.875 | **0.938** |
| unit_correctness | 1.000 | 1.000 |
| qualifier_correctness | 1.000 | 0.912 |
| condition_completeness | 1.000 | 0.794 |
| citation_groundedness | 0.750 | 0.824 |

解读：

- 单手册样本只有 3 题，不能做统计显著性结论。
- 多手册的短板是 **semantic / condition / citation**，对应“漏型号、漏条件、引用覆盖不足”。
- 多手册 numeric 0.938 说明模型读表/算数能力不是主要瓶颈。

## 4. 失败与部分通过原因

### partial

- **q010**：7 份手册，多份查证超时（895s），答案合成失败，只保留部分手册结果；S25FL512S 数据缺失。
- **q013**：Nexperia 部分正确；TI 手册的两个 DIR 上拉/下拉输入管脚问题未回答。
- **q017**：7 份手册，漏掉 3 个 3PEAK 型号的独立范围/VOL。
- **q019**：3 个 P 沟道 MOSFET 的 Vgs(th) 正确，但 BSO301SP 的 H 引脚定义缺失，SI4413 的 Min/Typ 写反。
- **q016**：重跑后 partial；N9=TEN 识别正确，但漏 Micron/WA 系列，且把条件性内部下拉直接定为 b 类。

### fail

- **q014**：三态管脚清单在 3/5 器件上缺失或答错（PCT2075 被误判无合格管脚、SGM452 OS 漏答、CT75 SDA 误加）。
- **q015**：pin 1 判为 c 类（CMOS 标准输入、无内部上下拉），但手册未说明内部结构，参考要求判 e；属于过度推断。

## 5. 数据与实现说明

### 题目与分组

- 源：`langfuse_questions_selected_20_answers_merged.yaml`
- 分组：`document_answers` 去重后手册数 1 → 单手册（3 题）；≥2 → 多手册（17 题）。
- 61 份附件：57 PDF + 4 DOCX（q009）；目录名与文件 SHA-256 全部一致。
- `document_id = doc-<sha256[:32]>`。

### 入库

- PDF：上传 → MinerU 解析 → 结构化切块 → Embedding → ES。
- DOCX：`f8129a5` 起支持；MinerU 使用 Word MIME 且不传 `page_range`；保留 `source.docx`。
- 7 份加密 PDF 用空密码解密后入库。
- q009 的 3 份 DOCX 含 EMF 图片，MinerU 4.0.2 不支持；评测脚本替换为 1×1 PNG 占位后解析，文本/表格保留。
- q016 的 372 页 PDF 曾因 embedding HTTP 500 失败：一个 24k 字符的代码/表格块触发 Xinference 限制。应用以 `DATASHEET_EMBEDDING_MAX_INPUT_TOKENS=4096` 重启并 reindex；同时 ES bulk 改为每 250 个 chunk 分批写入（提交 `8ca8adf`），文档已 ready。

### 两条评测链路

- **单手册**：chat Agent 注入单个 `document_id`，`evaluate_case` 收集工具调用/证据，Judge 评分。
- **多手册**：review Agent 的 `prepare → investigate → aggregate → finalize`；因 SRM 鉴权不可用，本地 runner 直接注入已入库文档，其余图逻辑不变。

## 6. 复现命令

前提：`.env` 已配置；PostgreSQL、Elasticsearch、8001、MinerU、Embedding、Rerank、LLM 可用。

```bash
# 一键：校验 → 启动 8001 → 等就绪 → 上传全部 PDF/DOCX → 单手册 → 多手册
INGEST=1 INGEST_GROUP=all bash dataset/eval_20/run_eval_with_app.sh
```

已有服务时只跑评测：

```bash
python3 dataset/eval_20/validate_eval20.py

uv run --frozen python dataset/eval_20/run_single_manual_eval.py \
  --report reports/eval20/single_manual.json

uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
  --report reports/eval20/multi_manual.json \
  --document-map dataset/eval_20/local_document_map.json \
  --concurrency 1 --review-timeout 1200
```

说明：

- `local_document_map.json` 汇总了加密 PDF 与 q009 DOCX 的 `original -> actual` document_id 映射。
- 多手册当前默认 `MULTI_RUNNER=local`；生产 SRM 路径可用 `MULTI_RUNNER=http`，但需要 `coclaw` 凭证。

## 7. 限制与注意事项

1. **Judge 是模型裁判**：agent/judge 同为 GLM 系列，黄金答案未经工程师 PDF 终审；结论是方向性基线，不是最终验收。
2. **多手册生产路径未验证**：本地 runner 绕过 SRM `prepare`，`investigate/aggregate/finalize` 与原图一致，但没有验证 SRM 解析链路。
3. **q016 仍不完整**：PDF 已 reindex 到 ready，但 2 份手册 review 查证失败，结果只覆盖 1 份有效手册，判 partial。
4. **q009 图片是占位**：EMF 被替换为 1×1 PNG，文字/表格保留；依赖图片像素的结论不适用。
5. **工具次数 0**：多手册报告的工具次数是统计缺口，不是没调用工具；应用日志有 2000+ 次 `/mcp` 请求。
6. **超时敏感**：q010/q017 接近 900s 预算；重跑时建议 `--concurrency 1 --review-timeout 1200`。
7. **安全**：`.env` 已被 Git 跟踪且含真实密钥，建议移出跟踪并轮换；本次未提交 `.env` 或评测数据。

## 8. 产物

- **汇总分析与溯源：[EVALUATION_REPORT.md](EVALUATION_REPORT.md)**
- 单手册：[single_manual.md](single_manual.md) / [single_manual.json](single_manual.json)
- 多手册：[multi_manual.md](multi_manual.md) / [multi_manual.json](multi_manual.json)
- q009：[q009.md](q009.md) / [q009.json](q009.json)
- q016：[q016.md](q016.md) / [q016.json](q016.json)
- 全过程说明：[EVALUATION_PROCESS.md](../../dataset/eval_20/EVALUATION_PROCESS.md)
- 分组说明：[GROUPING.md](../../dataset/eval_20/GROUPING.md)
