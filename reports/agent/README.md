# 单手册评测：实验登记与对比规则

[多手册与独立子图试验](parallel-evidence-pilot/README.md)记录了原题 q015、q017 的串行和并发2对照、
真实单册字段子图诊断及历史17题的评分范围。
[原理图评审场景复测](schematic-review-followup/README.md)记录 q011 的子图预算修复、q017 的并发3容量对照及固定答案重判，
并附17题的资料覆盖清单。
[多手册合成验证](multi-manual-comparison-validation/README.md)记录 q017 合成超时复现、固定逐册结果回放和真实复测。
[24题工作流对照](workflow-comparison-24/README.md)包含12道多册、12道复杂单册的新题和3个长合成压力场景。
[按册任务与证据组收敛对照](workflow-convergence-2026-12-09/README.md)已完成24题和q017的50条统一版本记录。
12道复杂题预设字段29/37→36/37，中位145.214→48.461秒；剩1项为等价表述漏匹配，原自动分保留。
多册53/53→50/53，q017 Judge仍partial且电气数值覆盖未改善。新多册计划默认关闭，不把应用状态当Judge通过率。

## 字段工作流开发试验

[两轮同6题小样](internal-fields-pilot-2026-12-09/README.md)：原选中6题为1/3/2，
V1为2/1/3，V2为3/1/2（pass/partial/fail）。V2落实经业务确认的输入结构未知兜底规则，
保留带限定条件的来源事实；SN74分类转pass，但DS25复位题仍有partial→fail退步，TPW适用性未确认。
开发样本不是独立测试集，当前默认关闭、质量准入未通过；没有替换下方全90/49成绩。
独立字段/证据组子图及多册任务分派现已实现；图证据读取与完整业务质量仍需继续验证。

## 当前完整验证：原单手册流程 + 显式引用契约

[2026-12-09完整90题验证](single90-checked-2026-12-09/README.md)：**85 pass / 4 partial / 1 fail**，
90题均完成Agent与Judge，执行异常0；81道正向题均有有效原始chunk ID，全部90题引用契约有效。
先冻结4题小样再跑86题，小样原判定（含fail）未替换。使用原Chat工作流，未迁移Review；
两个新增输出约束显式开启并记录哈希，不能与原公司GLM90/90直接作差。

第66题发现同主题修订章节祖先污染，已在后续独立修复与影子单题验证中通过；
**没有据此把上述完整结果改成86pass**。源码/参数/语料、坏例及修复证据见该报告目录。

## 内部gold20拆分：当前49题诊断回归

[2026-12-09内部49题完整当前后端诊断](internal49-current-2026-12-09/README.md)：
**26 pass / 20 partial / 3 fail**，历史原始同49题为21/24/4；7题partial转pass、2题pass转partial，未择优重判。
空证据池26→0，49题引用ID均有效，引用均分3.020→3.633/4，最终Agent/Judge异常0。
保留“新Agent+旧MCP”的中间轮27/19/3；其47次工具错误在完整新MCP轮降为2次，不拼接两轮答案或分数。

源20题拆分共75候选，当前49题只覆盖13道父题；9题预先隔离参考争议，另26题缺原件或关键证据。
全部历史参考仍未终审，**不发布正式75题通过率**，也不把内部成绩并入外90。
题目/参考/原PDF/解析及索引保持冻结，Agent与MCP使用当前源码；没有重新解析或重索引，新增归一化改动不能算作本轮内部收益。

以下历史实验约定中的默认值和语料状态按当时报告解释。当前源码严格回答默认开启，Judge窗口24；
当前两轮验证明确开启ID和单参数约束并留存prompt哈希，新结构化语料不能套用下方旧legacy的page=null结论。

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

## 对比时必须固定的变量

同一组对比里，以下必须一致，否则只能并列展示、不能作差：

1. `gold_version`；
2. Agent 提示词（`DATASHEET_STRICT_ANSWER` 默认关闭，`=1` 开启严格模式）；
3. 解析器与档位（见 `dataset/external/datasheet-rag/parse_manifest.json`）；
4. 归一化代码（报告里的 `normalizer_sha`）；
5. 裁判模型与代码（`judge_model` / `judge_code_sha`）；
6. 索引产物版本（重建索引后 chunk id 会变）。

## 子集拆分

全量报告需同时给出以下子集的指标，避免把不同来源的收益混在一起：

- **金标修改子集**：`gold_modified_ids`（5 题）；
- **兜底解析子集**：ADS131M04（1 题，`parser=pdftotext`，不受 `tables.py` 修复影响）；
- **表格类子集**：题目依赖电气参数表的 case；
- **legacy-md 子集**：全部外部集样本当前都是 legacy 导入、`page=null`，迁移 MinerU 结构化产物后再拆。

## 当前已知偏差

- 裁判窗口最多 20 条证据、每条 3000 字符，引用多的题会被截断（报告中 `judge_evidence_dropped`）。
- 拒答题正确但通常没有可引用证据，citation 低分属预期。
- 裁判偶发 JSON/Schema 失败，重试后通过；失败类型与原始输出已记录在 `judge_error`。
- 裁判对同一答案的 citation 有 ±1 波动（同答案重判 18/90 题差 1 分），
  两组实验的 citation 均值差 <0.1 时不应下"变好/变差"的结论。
