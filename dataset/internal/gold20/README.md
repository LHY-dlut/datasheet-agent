# 内部 gold20 逐册候选与首轮评测

将已有 gold20 的逐手册参考答案整理为单册候选，保留原20题用于后续多手册验收。
当前固定来源为 `dataset/sche_review_traj/langfuse_questions_selected_20_answers.yaml`。
源文件不修改，不调用LLM生成答案，不下载或重新解析公司原件。

## 当前产物与边界

- `manual_candidates.yaml`：20个父题、75个父题—文件组合、61个不同文件哈希。
- `manual_candidates.inventory.json`：按候选记录资料状态；未提供文件目录时是unknown，不是not_found。
- 每题只继承本册的 `answer` 和原文引用，父题跨册汇总不充当子题金标。
- 同父题相同文件哈希只保留一题，保留全部适用型号和附件路径；相同文件参考答案冲突时停止并提示。
- **75道都是候选，不是已审核、已就绪或已跑过的gold。** 不通过缺省规则推断人工审核。
  没有引文的原记录仍保留并标记；不能用其他手册引文填空，也不因难评而从分母删除。
- 题干保留父题查询字段和分支，移除仅用于选册的物料代码前缀；q010点名S25FL512S、q018点名NC7SV126
  的范围冲突由 `scope_rules.json` 显式改写，以本册源元数据中的目标型号为准。
  每题记录 `question_scope_edits` 和改写原因，元数据保留规则SHA；原问题保存在parents中。
  这只是修正题干范围，不代表原件、金标和应答行为已经审核。
- q016等答案描述“MD缺行”时，需要核对原件与当前解析产物。解析漏字不等于原手册未提供。
- 4个组合为DOCX，不能误算成75份PDF；PDF/DOCX都需核对原文件SHA和本环境入库ID。

## 离线生成与校验

在仓库根目录，用项目uv环境执行：

```bash
uv run --frozen python dataset/internal/gold20/prepare.py
uv run --frozen python dataset/internal/gold20/prepare.py --check
uv run --frozen python dataset/internal/gold20/run_single.py > runtime/internal75-readiness.json
uv run --frozen python dataset/internal/gold20/coverage.py --output runtime/internal75-coverage.html
```

默认没有网络或模型调用。候选生成是确定性的；`--check` 检查源集/候选是否漂移。
规则中的原文本必须恰好命中一次，否则停止生成，避免源题更新后静默错改。
给定真实资料根目录可以校验附件文件是否存在、SHA是否相同：

```bash
uv run --frozen python dataset/internal/gold20/prepare.py --documents-root /path/to/export-root
```

根目录应包含 `answer_artifacts/documents/...` 的原相对路径；不匹配的源文件记hash_mismatch。
仍需另行确认解析与索引ready，源文件存在不等于知识库可用。

## 显式审核与真实运行

将审核记录保存到未跟踪的 `runtime/internal75-reviews.json`，以完整child_id为键。
每项要求审核后的独立题干、题型、应答/拒答行为、审核人/时间和备注。参考格式：
还必须显式填写 `review_status=ai_verified` 或 `human_verified`。助手核对只能记为AI审核，不能自动升级为人工审核。

```json
{
  "实际的child_id": {
    "question": "仅查该手册的目标型号，查询指定参数及完整条件分支。",
    "category": "parameter_lookup",
    "expected_response": "answer",
    "review_status": "ai_verified",
    "reviewed_by": "填写实际审核人",
    "reviewed_at": "填写实际审核时间",
    "notes": "记录题干适用性与原件、逐册答案的核对结论"
  }
}
```

候选缺引文时不能批准。审核不是把所有expected_response写answer：明确无规格的题可refuse，
条件不适用、型号不匹配和资料缺失要分别核查；实际资料缺失由运行就绪状态处理，不能改成合理拒答。
现有schema 1.3的legacy标签仅用于验证；运行时沿用已存在的doc内容寻址ID，复用chat图与Judge，
不会替单册题走SRM选择流程，也不会把gold/参考引文交给Agent。

```bash
# 仅探测已审核题的入库状态，不调用模型
uv run --frozen python dataset/internal/gold20/run_single.py \
  --reviews runtime/internal75-reviews.json --probe --base-url http://127.0.0.1:8001

# 仅在公司批准的模型端点和配额可用时执行；报告必须使用新路径
uv run --frozen python dataset/internal/gold20/run_single.py \
  --reviews runtime/internal75-reviews.json --run --base-url http://127.0.0.1:8001 \
  --report reports/internal/single75-first.json
```

如果实际入库ID不同，传 `--document-map runtime/internal75-document-map.json`，内容为
`{"原doc-ID": "实际doc-ID"}`。采用公开替代版时必须另记版本和来源，不能声称复现公司原件。
默认串行、单题300秒；无已审核且ready的题时不构建模型图、不调用Judge。
未审核/未就绪题以明确未运行状态保留在75题固定分母。不要把运行完成率、人工审核率和Judge通过率混为一谈。
报告包含源集/候选/审核哈希、实际模型和代码指纹，不覆盖旧报告。
报告逐题保留实际source_review，并统计AI/人工审核数；包含AI审核题的运行标记为
`exploratory_ai_reviewed`，不能作为已经人工终审的正式内部基线。

用 `coverage.py --report reports/internal/single75-first.json` 可将同一父题的逐册结果聚合成离线覆盖表；
缺少报告时显示“未评测”，不会伪造多手册覆盖或宣称聚合正确。它是覆盖诊断，不是在线多册推理。
覆盖页要求报告中的候选文件SHA与当前文件一致；题干或拆分规则变更后，旧成绩不能挂到新候选上。

## 后续验收

先审核代表性题并做冒烟，再冻结完整内部单册集。核对内容、单位、Min/Typ/Max、条件、引用、
合理拒答与技术失败，之后再回到原20父题检查多册覆盖、遗漏披露、比较/冲突与合成超时。
离线gold拆分不等于在线Agent自动拆解MVP已完成。

本轮同时修复通用评测器“实际24/30条但审计只记20条”的问题，并将失败处理测试改为自包含样本。
Judge错误区分HTTP、传输、Schema与JSON错误，HTTP错误保留脱敏后的状态/响应摘要，并按实际请求次数记录重试。
裁判提示词明确置信度为0到1的数字；Schema重试反馈具体校验字段与类型，不把high等标签擅自转换成分数。
可运行以下无真实模型测试：

```bash
uv run --frozen pytest tests/evaluation/test_internal_split.py tests/evaluation/test_agent.py tests/evaluation/test_judge_window.py
```
