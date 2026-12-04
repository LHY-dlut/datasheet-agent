# 引用回放与定向补判（冻结基线之上，不重跑 Agent）

日期：2026-12-04（16:40 修订）
基线：`reports/agent/frozen-2026-12-04/`（tag `baseline-single-90-2026-12-04`）
输入：已保存的 90 题答案、工具调用与证据；不调用 Agent，只重算"引用选择"并补判。
脚本：`dataset/external/datasheet-rag/replay_citations.py`、`rejudge_evidence_fix.py`

## 1. 事实核对（修正前一版归因）

以 g061（case 57，OPA620 供电范围）为例，逐条核对冻结 JSON：

| 说法 | 核对结果 |
|---|---|
| `retrieved_evidence` 只有 get 过的 2 条 | 错，实际 19 条（3 次 search 的命中 + 2 条完整读取） |
| 只有 search、没 get 的证据不能送裁判 | 错，搜索摘要同样进证据池、也能被选中 |
| Agent 没 get 到 §8.3.1 正文 | 错，`chunk-2f66cd90…` 就是该段完整正文 |
| 短章节名与完整层级路径匹配失败 | **对，这是本题的直接缺陷** |
| 引用 2 分靠其它维度补偿后综合 pass | 错，pass 要求每个适用维度 ≥3；本题引用 2 分未达门槛，原判 fail |

本题真实链路：

```text
search_evidence 3 次（30 条命中，有重复）
  → get_evidence 完整读取 2 块
  → 按 chunk_id 合并，retrieved_evidence = 19 条
  → 按 chunk_id / 章节全路径 / 短名 / 页码选证
  → 旧规则选中 2 条，两个完整读取块都被漏掉
  → 法官只看到"只有标题、没有原文"的块，判引用 2 分
```

被漏掉的两块：

- `chunk-2f66cd90ec73b3ceaa4aabc9`：specified 2.7–5.5 V、工作范围 2.5–5.5 V（完整正文）；
- `chunk-99a692342e08a7487882e57e`：推荐工作条件表 Min 2.5 V / Max 5.5 V。

## 2. 根因（按代码路径）

1. **同 chunk 后写覆盖**：`collected_evidence()` 以 `chunk_id` 为键，后到的记录覆盖先到的。
   搜索先给短标题 `8.3.1 Operating Voltage`；`get_evidence` 补读正文时把标题升级为
   `OPAx620 … > 8.3.1 Operating Voltage`。最终只剩完整路径。
2. **答案写的是短名**：`§8.3.1 *Operating Voltage*`，既不含完整路径，还带 Markdown 强调符。
   旧匹配只做"完整标题子串"，于是完整正文被排除；另一条只有标题、没有正文的块反而被选中。
3. **结果**：Agent 认真补读了原文，评测却把补读的内容漏送了——分数低不是"没查到"，是"查到了没送进去"。

> 前一版把根因写成"`read_document_sections` 的 block 缺标题导致覆盖"，这只在部分题成立
> （g038/g050 确有 15/6 条缺标题）；g061 的直接原因是 `get_evidence` 把短标题升级成完整路径。

## 3. 修复

| 位置 | 改动 |
|---|---|
| `domain/models.py` | `Evidence` 增加 `section_leaf`（叶子章节名）与 `source`（来源工具） |
| `evaluation/agent.py` | 合并时保留**完整路径 + 叶子名**，正文取更长的一份，来源保留首个非空 |
| `evaluation/agent.py` | `normalize_citation_text` 去掉空白、`*`/`_`/`` ` ``/`§`，再匹配 |
| `evaluation/agent.py` | `cites_evidence`：chunk_id、完整路径、叶子名、`(continued)` 归一后的任一段 |
| `evaluation/agent.py` | 报告新增 `cited_evidence_ids`、`retrieved_evidence_count`、`cited_evidence_count`、`judge_evidence_ids`、`judge_evidence_dropped`、`judge_evidence_text_truncated` |

法官侧的真实约束（`judge.py`）：**最多 20 条证据、每条正文截断 3000 字符**，现在也写进报告。

## 4. 回放结果（11 道非通过题）

| case | 证据 | 缺标题 原→修 | 被引用 原→新 | 法官截断 |
|---:|---:|---|---|---|
| 17 | 14 | 0→0 | 7→10 | 0 |
| 28 | 16 | 0→0 | 4→6 | 0 |
| 32 | 10 | 0→0 | 4→4 | 0 |
| 33 | 27 | 0→0 | 18→25 | **丢 5 条** |
| 34 | 37 | 15→10 | 5→10 | 0 |
| 46 | 30 | 6→3 | 3→9 | 0 |
| 48 | 21 | 6→6 | 6→8 | 0 |
| 51 | 15 | 0→0 | 6→10 | 0 |
| 57 | 19 | 0→0 | **2→6** | 0 |
| 62 | 15 | 0→0 | 7→9 | 0 |
| 84 | 55 | 20→18 | 0→0 | 0 |

合计缺标题 47 → 37；g061 的两块完整正文现已选中。

## 5. 定向补判（只换证据选择，答案不重生成）

11/11 转为 pass（明细 `rejudge-evidence-fix.json`）。这条结论只说明"选证修复有效"，
不代表答案本身已经重新生成或事实已复核。

## 6. 不能当最终分的理由

1. 答案未重生成；正式分要等修复后的完整 90 题重跑。
2. g052/g055 的 Min/Typ 是解析层 `colspan` 问题，已在 `normalization/tables.py` 修复并重建索引，
   重跑后才能确认答案不再出现假 Min。
3. 法官输出不稳定（g025、g037 出现过 JSON 校验失败），需要容错重试。
4. 法官窗口 20 条：g037 这类引用多的题会被截断，报告已记录丢了多少条。

## 7. 下一步

1. 全量 90 题重跑（agent + judge），与冻结基线逐题对比：事实 / 条件 / 引用 / 耗时四项分开。
2. 重跑时保留 `cited_evidence_ids` 与 `judge_evidence_ids`，用于审计"取到但没送"的题。
3. 拒答题（如 g094）单独统计：拒答正确但无 cite 属预期，不应计入引用缺陷。
