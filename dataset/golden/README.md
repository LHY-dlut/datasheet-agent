# 器件手册问答黄金评测集 (eval_golden.yaml)

## 1. 用途

本目录是器件手册问答服务（datasheet_agent）一期阶段 1 评测黄金集的产物。
用于：

- 检索召回评测（Recall@5/10/50、MRR、nDCG@10）；
- 答案生成评测（数值、单位、min/typ/max、测试条件、引用、拒答）；
- 模型调参（tuning）与回归测试（test）。

黄金集当前共 **34 道题**，覆盖 6 大题型和 27 份手册，且按 `datasheet_name` 整体拆分到 `tuning` / `test` 两集合。24 份 PDF 和 2 份 DOCX 共 652 页。

## 2. 文件清单

```
dataset/golden/
├── eval_golden.yaml     # 黄金集主体（schema 1.3；原题及 retrieval_requirements）
├── atomic_retrieval.yaml # 由人工确认 requirement 确定性派生的检索调参集
├── evidence_review.yaml # AI 复核后的 evidence -> chunk 决策
├── evidence_map.yaml    # 绑定当前 Chunk 与文件指纹的运行时真值
├── README.md            # 本文件
├── review_report.md     # 逐题复核结论与风险汇总
└── validate_golden.py   # 原题一致性、拆分、状态和证据锚点校验
```

## 3. 选择规则

1. **规模**：从现有 87 道题中选取 30–40 道代表题，最终选定 34 道。
2. **类型覆盖**：必须同时覆盖 `parameter_lookup`、`condition_lookup`、`pinout`、`device_type`、`calculation`、`refusal` 六类。
3. **难度覆盖**：每题使用 `easy`、`medium`、`hard` 标记检索与推理复杂度。
4. **来源继承**：`data_source` 必须逐 ID 继承原始评测集，`Generated` 表示 AI 合成，`Trajectory` 表示真实轨迹。
5. **可追溯性**：每条可运行 evidence 必须通过解析 Markdown 的文本锚点校验；HTML 表格会先去标签并规范化公式展示。证据仍需人工对照 PDF 终审。
6. **文档页数**：每条题目必须携带 `document_page_count`；PDF 从元数据统计，DOCX 从保存时的文档属性统计，源文件缺失时为 `null`。
7. **拆分互斥**：同一 `datasheet_name` 下的所有题目必须落在同一 `split`，禁止跨集合泄漏。`document_id` 使用 `legacy:<datasheet_name>`。
8. **缺失手册**：对 `Spec2026021100096` 等缺失解析的题，强制标 `runnable=false`，绝不静默跳过或猜测答案。
9. **拒答题规范**：若原始 `ref_contexts` 存在错误前提（例如把另一型号的参数写到本型号上），或解析 Markdown 不足以支持答案，则将该题规范为 `refusal` 并在 `source_review.notes` 说明。

## 4. 题型分类口径

| category           | 定义                                                                   |
| ------------------ | ---------------------------------------------------------------------- |
| `parameter_lookup` | 简单参数查找（如典型值/极值表中的某一格），无完整测试条件列       |
| `condition_lookup` | 在明确测试条件下查询参数值（温度、VCC、负载、输入/输出状态等）       |
| `pinout`           | 管脚类型与功能识别（OD/OC、CMOS 输入、内部上拉/下拉、总线接口等）   |
| `device_type`      | 器件大类判定（连接器速度等级、是否 LDO/CPLD/电源监控、陶瓷保险丝等） |
| `calculation`      | 必须在手册数据基础上做派生计算（典型功耗、热阻、热降额、限流电阻等） |
| `refusal`          | 证据缺失 / 错误前提 / 手册不在，应返回拒答                            |

难度分级：

| difficulty | 定义 |
| ---------- | ---- |
| `easy` | 单处证据直接查询或直接分类，无需数据转换 |
| `medium` | 多条件、多参数、简单计算或多处证据组合 |
| `hard` | 寄存器/位域解码、跨表多跳推理或完整管脚审查 |

## 5. Schema

顶层字段：

| 字段            | 含义                                                |
| --------------- | --------------------------------------------------- |
| `schema_version` | 当前 schema 版本，固定 `"1.3"`                     |
| `metadata`      | 生成信息、规模、规则、状态图例、已知限制            |
| `cases`         | 题目数组，每项遵循下表                              |

每条 case 字段：

| 字段                | 含义                                                                            |
| ------------------- | ------------------------------------------------------------------------------- |
| `id`                | 沿用 `dataset/eval_datas.yaml` 中的原题 ID                                     |
| `difficulty`        | `easy`、`medium` 或 `hard`                                                      |
| `data_source`       | 原题来源：`Generated`（AI 合成）或 `Trajectory`（真实轨迹）                    |
| `datasheet_name`     | 与原题一致                                                                      |
| `material_code`     | SRM 物料代码（来自评测导出表，按 datasheet 名对齐）；无对应记录时缺省              |
| `document_page_count`     | 原生 PDF 或 DOCX 的总页数；源文件缺失时为 `null`                              |
| `document_id`       | 使用 `legacy:<datasheet_name>`                                                  |
| `split`             | `tuning` 或 `test`                                                              |
| `category`          | 六种枚举之一                                                                    |
| `runnable`          | `true` 或 `false`，缺失手册 / blocked 时设为 `false`                            |
| `question`          | 原题 query（中文）                                                              |
| `gold_answer`       | 经核验后的标准答案                                                              |
| `expected_response` | `answer` 或 `refuse`                                                            |
| `answer_values`     | 结构化数值数组（数值题才有；含 `name`/`values`）                               |
| `derivation`        | 计算题给出 `formula`/`inputs`/`result`                                         |
| `evidence`          | 数组，每项含 `evidence_id`/`page`/`type`/`section`/`quote`                      |
| `retrieval_requirements` | 可选原子检索需求：`requirement_id`/`query`/`required_evidence_ids`/`scope`/`review_status`；不替代原题 |
| `source_review`     | `status` (`ai_verified`/`human_verified`/`blocked`) + `notes`                    |

## 6. 关键约定

### 6.1 文档总页数与证据页码

`document_page_count` 是原生文档总页数。PDF 通过 `pdfinfo` 统计；DOCX 读取生成应用保存在 `docProps/app.xml` 中的 `Pages` 属性。当前 24 份 PDF 为 622 页、2 份 DOCX 为 30 页，合计 652 页。它不表示答案证据所在页。

MinerU 解析 Markdown 当前未携带可靠页码定位，因此 `evidence.page` 字段对所有题一律写 `null`。  
**严禁**根据目录、章节顺序或 PDF 文字位置猜测页码。后续若 MinerU 产出 `middle.json` / `content_list.json` 后再补齐。

### 6.2 `quote` 必须可定位

`evidence.quote` 是从解析 Markdown 整理出的证据文本。由于原 Markdown 的 HTML 表格把单行拆在多个标签中，校验器会先去除标签、规范化 Unicode/公式表示，再检查证据中的文本锚点。  
这不是字节级定位。阶段 3 的稳定 `chunk_id` 保存在独立 `evidence_map.yaml`，不覆盖人工
可读的 quote；跨行表证据可对应多个 Chunk。

### 6.3 AI 复核 ≠ 人工复核

`source_review.status` 支持 `ai_verified`、`human_verified` 或 `blocked`。  
AI 复核仅代表 `quote` 与解析 Markdown 在文本层面一致；只有明确由工程师确认的题目才标记 `human_verified`。

### 6.4 必须人工复核清单

下列项目仍需至少一名工程师对照 PDF 完成人工复核：

- 所有 `answer_values` 的 `qualifier` 标注（min/typ/max）是否与手册表格严格对应；
- `calculation` 题的派生公式与代入量；
- `refusal` 题的拒答理由是否覆盖所有可能解析；
- `expected_response=refuse` 的题在 pipeline 触发时是否走拒答分支而非猜测回答；
- 缺失手册 `Spec2026021100096` 在阶段 2 后是否补齐原文与解析；
- 页码字段在补齐 `middle.json` 后能否完整填回。

## 7. 拆分统计（运行时按 YAML 实际统计）

- `tuning`：20 题
- `test`：14 题
- 总数：34 题
- `runnable=false`：2 题（id=16 手册未给出显式功耗数值、答案只能派生计算；id=44 缺手册）
- id=54 已于 2026-09-20 补齐 chunks、evidence 映射与 retrieval_requirements 并启用，不计入 `runnable=false`
- 难度：easy 11 题、medium 18 题、hard 5 题
- 来源：Generated 21 题、Trajectory 13 题
- 原生文档：24 份 PDF（622 页）、2 份 DOCX（30 页）、1 份缺失；可分页文档合计 652 页

## 8. 使用建议

1. `eval_golden.yaml` 可直接被评测脚本读取为输入；运行评测前请使用 Python `yaml.safe_load` 校验语法。
2. 报告每个 case 命中情况时，先看 `expected_response`：
   - `answer`：使用 `gold_answer`/`answer_values` 作为评判基准；
   - `refuse`：使用 `gold_answer` 作为拒答依据的合规说明。
3. 当答案出现偏差时，结合 `evidence[].quote` 做溯源比对，再决定是修题（更新 `gold_answer`/`answer_values`）还是改模型。

评测命令：

```bash
uv run datasheet-agent-evaluate \
  --golden dataset/golden/eval_golden.yaml \
  --online-url http://127.0.0.1:8001 \
  --evidence-map dataset/golden/evidence_map.yaml \
  --split test --modes hybrid --rerank --answers \
  --report-json reports/stage6/test.json \
  --report-markdown reports/stage6/test.md
```

当前 32 个 runnable case 含 59 条 evidence，其中 56 条已映射到 102 个 Chunk（2026-09-20
修正 4 处 chunk 映射并补齐 case 54 的 chunks 与 6 条 evidence 映射后；其余 3 条 evidence
未被任何 retrieval requirement 引用，暂不阻塞评测）。在线评测同时报告
Evidence hit（每条 evidence 的任一关联 Chunk 命中）与 Chunk coverage（全部关联 Chunk
覆盖程度）。

检索结果格式：

```yaml
cases:
  - id: 1
    ranked_evidence_ids: [ev-icc-1, ev-other]
```

答案结果格式与黄金集中的 `answer_values` 分组相同，另包含响应类型和引用：

```yaml
cases:
  - id: 1
    response: answer
    answer_values:
      - name: 静态电源电流
        conditions: WDI 和 MR 未连接
        values:
          - {qualifier: "VCC=1.8V, 典型", value: "2.2", unit: "µA"}
    cited_evidence_ids: [ev-icc-1]
```

Atomic benchmark 只能由 `review_status=human_verified` 的需求派生，样例 ID 为
`<case_id>:<requirement_id>`。它评估 Evidence Hit@5/10/20、Requirement Success@5/10/20、
Chunk Recall、MRR 和 nDCG@10；`scope=exhaustive` 是未来 Agent 的覆盖提示，不改变本阶段的召回口径。

```bash
uv run datasheet-agent-evaluate --golden dataset/golden/eval_golden.yaml \
  --generate-atomic dataset/golden/atomic_retrieval.yaml
uv run datasheet-agent-evaluate --golden dataset/golden/eval_golden.yaml \
  --atomic dataset/golden/atomic_retrieval.yaml \
  --evidence-map dataset/golden/evidence_map.yaml
```

远程评测示例：调用真实运行的 datasheet-agent API 时，必须显式传入物理索引
或构建版本（`--index-version`），避免把内容哈希或自动探测的构建号误当
成索引标识写入报告。原子在线评测必须同时提供 `--report-json` 和
`--report-markdown` 两个产物路径。给定 `--modes bm25,vector,hybrid --rerank`，
报告同时输出 raw 与 rerank 两套 stage（`bm25`、`bm25+rerank`、`vector`、
`vector+rerank`、`hybrid`、`hybrid+rerank`），并在 Markdown 中追加
**Per-case rerank changes** 段，列出每个 atomic case 的 raw / rerank
success@10、hit@10 与 first rank，以及 `improved` / `regressed` /
`unchanged` 分类，便于逐题审计 rerank 是否带来净增益或退化，而不是
只看平均分。JSON 报告会同步带 `outcomes` 与 `comparisons` 字段：

```bash
uv run datasheet-agent-evaluate \
  --golden dataset/golden/eval_golden.yaml \
  --atomic dataset/golden/atomic_retrieval.yaml \
  --evidence-map dataset/golden/evidence_map.yaml \
  --online-url http://127.0.0.1:8001 \
  --modes bm25,vector,hybrid --rerank \
  --index-version es-prod-2026.09.16-rev42 \
  --report-json reports/stage6/atomic.json \
  --report-markdown reports/stage6/atomic.md
```

派生文件与黄金集 SHA-256 不一致、evidence 未映射、跨文档或 split 泄漏都会使校验失败。
原题检索诊断改为最大的稳定统一 cutoff `@20`，避免把只保留 20 条的 rerank 结果标为 `@50`。
