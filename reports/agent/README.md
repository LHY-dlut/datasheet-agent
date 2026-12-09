# 外部单手册评测：实验登记与对比规则

## 入口必须先对齐

结构化查证措施由 `agent/review.py` 实现；使用 `datasheet-agent-evaluate-review`，
Judge从查询项的结构化ID读取已校验原文。单手册是输入范围，不等于改用自由文本Chat实现。
`evaluate-chat` 及其页码/章节文本匹配仅为旧路径对照；[此前入口选错的更正](external90-repair-2026-12-09/ENTRYPOINT_AUDIT.md)。
后续报告登记 `agent_path` 和 `citation_binding`，不得混为同一Agent的升级成绩。

## 2026-12-09 夜间修复回归（未完成90题）

[修复、重新解析与实际评测报告](external90-repair-2026-12-09/README.md)：
相同37份/2828页PDF已全部advanced整篇重解析，代码6329296；目前65题有判定，
63 pass / 1 partial / 1 fail。另1题已有答案待Judge、24题未运行，受外部调用准入保护中断。
新90题正式通过率尚不可用，不能用65题子集替代全量。恢复阶段保留全部已有判定，
包括partial/fail；最新组合文件以该目录delivery-index.json为准，两阶段例数不要相加。

## 当前引用关联口径

Agent提示词允许按页码或章节定位，评测器同时支持：明确`chunk_id`、完整/叶子章节标题、
`§7.5`/`Section 7.5`/`第7.5节`，以及`p.13`/`page 13`/`第13页`等明确页码。
短页码范围最多展开20页，避免整册引用将全部检索候选自动变成引用；管脚号、裸`P2`、
电压、表号和没有“页”后缀的“第4脚”均不算页码。

必须先按单册`document_id`限定实际工具返回的证据池。页码和章节是定位候选范围，
`cited_evidence_ids`不表示这些块已逐条证实答案；新增`citation_match_reasons`记录匹配依据，
实际入Judge的仍以`judge_evidence_ids`及截断统计为准。禁止从金标、数据库或原PDF补入Agent
未见正文来提高引用分数。多手册不能只按页码归属，必须先分文档或使用明确来源ID。

调试本逻辑时保存原答案/工具轨迹，使用`rejudge_only`，不重新生成答案；原始报告不可覆盖。
只认`chunk_id`或完整章节文字会漏掉符合现有提示词的页码/章节号引用；修复这类供证不代表
Agent回答质量提升。拒答无明确引用应单列，不将其与可答题空证据池混算。

本节为当前行为；以下历史实验中的配置应按各轮报告解释。

本目录同时存在多轮实验，**不同 `run_type` 的分数不能直接比较**。每次运行会在同目录
追加一行 `runs.jsonl`（report / run_type / gold_version / git_commit / model / cases），
完整报告里也写入了这些字段。

## run_type 约定

| run_type | 含义 | 允许的结论 |
|---|---|---|
| `original_eval` | 首次完整评测（冻结基线） | 只能作为"改动前"参照 |
| `rejudge_only` | 答案不变，只重算证据选择/重跑裁判 | 只能说明"选证/裁判"影响，不能说明模型或解析变好 |
| `rerun_agent` | 重新跑 Agent（解析/索引/提示词任一变化） | 与同 `gold_version` 的 `original_eval` 对比 |
| `gold_modified` | 金标改动后重跑 | 必须同时报告"金标修改带来的分数变化" |

## 已登记实验

| 实验 | run_type | 金标版本 | 代码 | 说明 |
|---|---|---|---|---|
| `frozen-2026-12-04/` | original_eval | 2026-11-30（上游原样） | 9615505 | 90 题冻结基线：80 pass / 10 partial / 0 fail（含 g061 修标后复判） |
| `rejudge-evidence-fix.json` | rejudge_only | 2026-12-04-corrected | 0da9390 前后 | 11 道非通过题只换证据选择：11/11 转 pass；**不作正式分** |
| `external-targeted-validation.md` | rerun_agent | 2026-12-04-corrected | 454827a 前后 | 选证 + 表格修复后定向重跑 11 题：11/11 pass |
| `external-datasheet-rag-mineru-v2.json` | rerun_agent | 2026-12-04-corrected | 2528557 | 选证+表格修复后全量：87 pass / 3 partial / 0 fail；citation 3.578 |
| `external-structured-2026-12-07.json` | rerun_agent | 2026-12-04-corrected | bc0c97a | 结构化索引迁移 A 轮：90 pass / 0 partial；citation 3.533；元数据不全（`started_at` 为合并脚本默认值） |
| `external-structured-2026-12-07-b.json` | rerun_agent | 2026-12-04-corrected | bc0c97a | 结构化索引迁移 B 轮（独立重复）：90 pass / 0 partial；citation 3.500；同答案重判仍 90/90 |
| `external-structured-2026-12-07-strict.json` | rerun_agent | 2026-12-04-corrected | ff27458 | 严格提示词（同索引单变量）：90 pass / 0 partial；citation 3.844（+0.344）；篇幅 −13%；保持 opt-in（`=1` 开启） |
| `external90-repair-2026-12-09/` | rerun_agent | 2026-12-04-corrected | 6329296 | fresh37完成，65题判定63/1/1，1待Judge+24未运行；保留中断与恢复证据，**不是新的全量正式分** |

## 对比时必须固定的变量

同一组对比里，以下必须一致，否则只能并列展示、不能作差：

1. `gold_version`；
2. Agent 提示词及其哈希（严格模式现为默认；`DATASHEET_STRICT_ANSWER=0`仅关闭后缀，历史严格后缀须检出对应commit或使用原报告快照，不能靠该开关复现所有旧版本）；
3. 解析器与档位（见 `dataset/external/datasheet-rag/parse_manifest.json`）；
4. 归一化代码（报告里的 `normalizer_sha`）；
5. 裁判模型与代码（`judge_model` / `judge_code_sha`）；
6. 索引产物版本（重建索引后 chunk id 会变）。

## 子集拆分

全量报告需同时给出以下子集的指标，避免把不同来源的收益混在一起：

- **金标修改子集**：`gold_modified_ids`（5 题）；
- **兜底解析子集**：ADS131M04（1 题，`parser=pdftotext`，不受 `tables.py` 修复影响）；
- **表格类子集**：题目依赖电气参数表的 case；
- **legacy-md 子集**：按实际产物链路区分，不能仅根据`legacy:`标识判断。历史迁移轮为36份结构化、ADS131M04仍兜底；新重建语料需另记解析版本和产物指纹，不与旧语料混称相同输入。

## 当前已知偏差

- 裁判窗口默认24条（`DATASHEET_JUDGE_EVIDENCE_LIMIT`可配置），每条3000字符，引用多的题会被截断（报告中`judge_evidence_dropped`）；审计必须与真实请求使用同一上限。
- 拒答题正确但通常没有可引用证据，citation 低分属预期。
- 裁判偶发 JSON/Schema 失败，重试后通过；失败类型与原始输出已记录在 `judge_error`。
- 裁判对同一答案的 citation 有 ±1 波动（同答案重判 18/90 题差 1 分），
  两组实验的 citation 均值差 <0.1 时不应下"变好/变差"的结论。
