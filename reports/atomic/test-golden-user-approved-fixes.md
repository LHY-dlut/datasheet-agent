# test 黄金集用户授权修正实施记录（test-golden-user-approved-fixes）

- executed_at: 2026-09-20
- 执行主体: 本轮修正由用户逐项人工复核确认后授权实施；映射结论采用用户提供的 Codex 源文档复核结果（`reviewer: user-approved`，`method: user_authorized_codex_source_review`），未伪写具体人员姓名。
- 前置快照: `reports/atomic/test-golden-ai-review.md` / `.yaml`（2026-09-17 AI 审计，修改前状态，未覆盖、保留原样）。本报告只记录本轮已实施并通过校验的修正。

## 已实施修正（6 项）

1. **ev-gt24c256b-scl（case 9）**：`evidence_map.yaml` 原映射 `chunk-23b3eb29111026d99306cd58`（Pin 5 SDA 行，误引），改为唯一正确的 SCL Pin 6 行 `chunk-453bfce19494622905be9f8e`（Spec2023091200151.md 4. Pin Configuration 表，已核对 chunk row_text/retrieval_text）。
2. **ev-aip74lvc1g08-pins（case 15）**：追加遗漏的 XSON6 Pin 5 n.c. 未连接行 `chunk-5bea5349fe7f30170745ddcb`，其余 5 个正确管脚 chunk 保留（Spec2025061800332.md Pin Description 表按行拆块）。
3. **ev-mc74vhc1g04-tpd（case 36）**：不再映射 FEATURES 段落 `chunk-aba28559dcc13a7357fdfc25`，改为完整 AC Electrical Characteristics 表行 `chunk-c3bba55a90f9d26e182866d3`（tPLH/tPHL，VCC=5.0±0.5V、CL=15pF，3.5/5.5/6.5/8.0 ns）。
4. **ev-hj077-12c-name（case 65）**：追加规格型号 `chunk-50c8c0401bce7266f06775db`（"规格型号：HJ077-2X6PZH"），与物料名称 chunk 一起覆盖完整 quote（Spec2026072700534.md 基本信息）。
5. **case 54（NewItemSSCM202112022961782）**：
   - 用 DatasheetNormalizer 标准流程（legacy Document → normalize → write_jsonl，与 DocumentPipeline 一致，未触及 ES/embedding）从 `parse/NewItemSSCM202112022961782.md` 生成 `parse/chunks.jsonl`：1213 chunks，`chunks_sha256=84a6ce32da2cc89ee52a6a719a8056c5230505c75c3e407d6bd63290adbb30be`。生成方式先以 Spec2023091200151 复现验证，与已提交 chunks.jsonl 逐字节一致。
   - `evidence_map.yaml` documents 新增该文档指纹（source_sha256=264144be…cd95）；六组 evidence 逐条人工定位到确切 chunk（核对 chunk text/retrieval_text，非模糊匹配）：固定 Open Drain 6 行（Pin 13/14/16/18/22/23）、可配置 Open Drain/CMOS 5 行（Pin 15/19/20/24/41）、7.2 Power-up configuration 段落、8.16 SVID / 8.17 SMBus-I2C / 8.18 PMBus 段落，共 15 chunks。
   - 新增 3 条 atomic retrieval requirements：`open_drain_pins`（scope=exhaustive）、`bus_interface_pins`（scope=exhaustive）、`powerup_pwm_default_levels`（scope=local，以正向 power-up 配置证据锚定，未创建"没有内部下拉"纯否定 requirement）。case 54 不再静默缺席。
6. **case 63（SPEC2026082400178）**：`output_voltage_and_delay` 拆分为 `output_voltage`（VCC=3V、IOH=-24mA、minimum 2.3V，仅引用 ev-sn74lvc244a-voh）与 `propagation_delay`（VCC=3.3V±0.3V、TA=25C、A to Y、typ 3.9ns/max 5.7ns，仅引用 ev-sn74lvc244a-tpd），scope 均 local。

## 变更前后数量

| 指标 | 修改前 | 修改后 |
| --- | --- | --- |
| test case | 14 | 14 |
| 全库 test case / 总 case | 34（不变） | 34 |
| atomic requirement（全库） | 43 | 47 |
| atomic requirement（split=test） | 15 | 19 |
| case 54 requirement | 0（静默缺席） | 3 |
| case 63 requirement | 1 | 2 |
| evidence_map evidence 条目 | 54 | 60 |
| evidence_map documents | 25 | 26 |
| runnable case 引用的已映射 evidence | 50 | 56 |
| 上述 evidence 映射的 Chunk（去重） | 85 | 102 |

其余 chunks.jsonl 文件未改动（仅 case 54 新生成）；未修改 src 代码、ES/alias，未调用检索 API，未运行在线评测。

## 校验结果（2026-09-20 实测）

- `uv run python dataset/golden/validate_golden.py`：通过（含 evidence quote 锚点覆盖、atomic drift、chunks_sha256/chunk_count 与被引用 chunk 存在性校验）。
- atomic 派生：`uv run datasheet-agent-evaluate --golden … --generate-atomic dataset/golden/atomic_retrieval.yaml` 重新生成，未手改派生文件；显式 drift check 通过（47 cases，source_golden_sha256 与当前 eval_golden.yaml 一致）。
- 覆盖检查：全部 runnable=true case 均有 retrieval_requirements；唯一无 requirements 的是 id=44（runnable=false、blocked、缺手册拒答题，有书面理由）。
- `uv run pytest tests/ -q`：全量 118 项通过。
- `uv run ruff check .`：通过。`ruff format --check` 提示的 6 个文件（src/evaluation、qa、tests 等）均为本轮之前工作区已有的未提交变更，本轮未修改任何 src/tests 代码，故不作格式化，mypy 亦因此无需运行。
- 其余 chunks.jsonl 文件 sha256 与 evidence_map 记录一致（仅 case 54 新生成）；`evidence_review.yaml` 与 `test-golden-ai-review.md/yaml` 为修改前快照，保留未覆盖。
