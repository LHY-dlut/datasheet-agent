# 引用回放与定向补判（冻结基线之上，不重跑 Agent）

日期：2026-12-04
基线：`reports/agent/frozen-2026-12-04/`（tag `baseline-single-90-2026-12-04`）
输入：已保存的 90 题答案、工具调用与证据；不调用 Agent，只重算"引用选择"并补判。
脚本：`dataset/external/datasheet-rag/replay_citations.py`、`rejudge_evidence_fix.py`

## 1. 诊断：证据在三处被漏掉

### 1.1 后到的残缺记录覆盖了完整证据

`collected_evidence()` 用 `dict[chunk_id]` 累积证据，同一条 chunk 被多个工具返回时**后写覆盖**。
`read_document_sections` 返回的 block 只有 `content`、没有 `section_title`，会把
`get_evidence` 已经填好的章节名冲掉。

实测：11 道非通过题共 47 条证据缺 `section_title`；修复合并逻辑后降到 37 条
（例如 g038 由 15 条降到 10 条、g050 由 6 条降到 3 条）。

### 1.2 引用匹配只认"完整章节路径"

评测器原规则：`chunk_id in answer or 完整 section_title in answer`。
但答案写的是短名，例如：

- 答案：`5.6 Electrical Characteristics`
- 证据：`OPAx591 85V ... > 5.6 Electrical Characteristics (continued)`

全路径永远不可能出现在答案里，于是这条证据被判"未引用"，裁判拿不到它。

### 1.3 表行 chunk 的章节信息在部分工具载荷里缺失

`get_evidence` 返回的 `section_title` 是完整路径，`read_document_sections` 的 block 不带标题，
合并时被覆盖（同 1.1）。表行本身在 ES 里有正确的 `heading_path`
（`... > 5.6 Electrical Characteristics (continued)`），是**载荷层**丢的，不是解析层丢的。

## 2. 修复

| 位置 | 改动 |
|---|---|
| `evaluation/agent.py` | `_merge_evidence()`：同 chunk 合并时保留非空 `section_title`/`page` 与更长文本，不再后写覆盖 |
| `evaluation/agent.py` | `cites_evidence()`：chunk_id、完整路径、任一短章节名（去掉 `(continued)`）三选一命中即算引用 |
| 单测 | `tests/unit` 全绿（57 项） |

## 3. 回放结果（11 道非通过题）

| case | 证据数 | 缺章节名 原→修 | 被引用 | gold 证据覆盖 |
|---:|---:|---|---:|---:|
| 17 | 14 | 0→0 | 10 | 2/3 |
| 28 | 16 | 0→0 | 6 | 3/3 |
| 32 | 10 | 0→0 | 4 | 3/4 |
| 33 | 27 | 0→0 | 25 | 25/27 |
| 34 | 37 | 15→10 | 10 | 2/2 |
| 46 | 30 | 6→3 | 9 | 9/27 |
| 48 | 21 | 6→6 | 8 | 7/15 |
| 51 | 15 | 0→0 | 10 | 2/3 |
| 57 | 19 | 0→0 | 2 | —（金标已改） |
| 62 | 15 | 0→0 | 9 | 9/15 |
| 84 | 55 | 20→18 | 0 | 拒答题，无 gold 数值 |

合计缺章节名 47 → 37；gold 证据被引用 62/99。

## 4. 定向补判（只换证据选择，答案不重生成）

| case | 原判定 | 补判 | citation 原→新 |
|---:|---|---|---|
| 17 | partial | pass | 2→4 |
| 28 | partial | pass | 2→4 |
| 32 | partial | pass | 2→3 |
| 33 | partial | pass（重试后） | 2→3 |
| 34 | partial | pass | 2→3 |
| 46 | partial | pass | 2→4 |
| 48 | partial | pass | 2→3 |
| 51 | partial | pass | 2→3 |
| 57 | fail | pass | 2→3 |
| 62 | partial | pass | 2→4 |
| 84 | partial | pass | 2→3 |

11/11 全部转为 pass。明细：`reports/agent/rejudge-evidence-fix.json`。

## 5. 这个结果不能直接当最终分

1. **只换了证据选择，答案没重生成**：正式分应以修复后的完整 90 题重跑为准。
2. **g052 / g055 的 Min/Typ 问题仍然存在**：答案里的 `Min 2 / Typ 2`、`Min 8.8 / Typ 8.8`
   是 MinerU 表格 `colspan` 展开造成的（源 HTML 为 `<td></td><td colspan="2">8.8</td>`，
   空 MIN 与 TYP 被合并），normalizer 把数值重复填进两列。
   补判后裁判接受了它——**这说明"引用修好"会让错误规格看起来更有依据**，不能当作事实修正。
3. **裁判不稳定**：case 23、33 都出现过 JSON 校验失败，重试后才出结果。

## 6. 下一步

1. **先修表格列属性**：`expand_html_table()` 目前对 `colspan` 逐列复制值；应改为
   "只填一列"（有 TYP 列时填 TYP，否则填跨度末列），或用 MinerU 的
   `middle_json/structured_content` 的 bbox 还原真实列位。前者是启发式，后者更可靠但需要重新解析。
2. 重索引 37 份（chunk 会变），再完整重跑 90 题。
3. 验收：事实 / 条件 / 引用 / 耗时四项一起看；不预设 90/90。
