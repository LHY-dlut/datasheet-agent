# 新工具调用 Agent 的 tuning / test 评测

评测日期：2026-10-10（Asia/Shanghai）。直接使用 `src/datasheet_agent/agent/chat.py:create_graph` 与真实 MCP 工具，未调用旧 `/v1/ask`。

## 结果与选择

| 运行 | 题数 | 通过 | 部分通过 | 失败 | 裁判未完成 | 全量通过率 | Agent P50 / P95（秒） |
|---|---:|---:|---:|---:|---:|---:|---|
| tuning 基线 | 19 | 16 | 1 | 2 | 0 | 84.2% | 11.4 / 48.0 |
| tuning 提示词实验 | 19 | 15 | 3 | 1 | 0 | 78.9% | 15.6 / 74.8 |
| 冻结 test（补跑裁判后） | 13 | 12 | 1 | 0 | 0 | 92.3% | 20.3 / 78.3 |

提示词实验补充了型号核对、独立查询、完整证据核对、额定值区分和全文覆盖规则。id=32 从失败变为通过，但 id=33、76 从通过变为部分通过，完整通过率下降。因此未采用实验提示词，`chat.py` 恢复原始基线；保留实验报告以便审查。只进行了这两轮 tuning 和一次独立 test，不根据 test 继续调参。

test 与选定基线的提示词 SHA256 相同：`887b181fbc320df88a30c09378efd92c9207bd14935be8c84884406f2f586876`。黄金集 SHA256、检索/模型运行配置也一致。两个集合按原黄金集文档拆分，原始问题和 document_id 是 Agent 唯一评测输入。跳过 id=16（tuning）、44（test），它们在黄金集中标为 runnable=false。

## 失败分析

- tuning id=30：基线混淆推荐工作电压与连续耐受上限；实验已回答 20 V 上限，但仍未回答黄金答案中的 22 V 瞬态值。工具的 ABSOLUTE MAXIMUM RATINGS 文本缺失该瞬态数值，不能靠提示词补造。
- tuning id=32：手册为 FDMF5076，问题为 TDA21490。基线识别了型号不符，却仍提供另一型号参数；实验正确拒答。
- tuning id=49：实际工具 chunk-f47d2fb1f8e6e3257f837076 写成 MIN=110、TYP=180、MAX=180 mV，与黄金答案 Typ=110、Max=180 mV 不符。两轮均据此报错典型值，属于证据列对齐问题；本次未修改解析/归一化管线。
- 实验 id=33：核心计算正确，但补充的精度/偏移声明未被引用证据完整支持。
- 实验 id=76：总览范围与具体产品规格表不一致，采用总览下限导致部分通过。
- test id=63：VOH 和传播延迟结论正确，但引用的 chunk 对应不同电流条件，且没有完整支持 A→Y 延迟值；裁判判为部分通过。

## 裁判补跑与边界

首次 test：Agent 13/13 完成，裁判 11/13 完成，10 通过、1 部分通过、2 格式校验失败；全量通过率 76.9%。id=9、54 在默认三次裁判尝试后失败，随后各对已保存的同一答案和相同证据独立补跑一次裁判，均通过。补跑未重新执行 Agent。test JSON 保存 initial_metrics 和逐题 judge_recovery，最终结果为 12/13（92.3%），不能将其称为首次运行通过率。

回答与裁判模型均为 `yjq-minimax-m3-openai`，同模型裁判存在偏差；黄金集仍需人工终审。裁判仅收到答案明确引用的 chunk_id/章节对应工具证据，不把黄金证据当作候选引用。章节级引用无法保证每条声明均精准落在对应行，页码缺失时未猜测。本次覆盖已入库手册问答，不评测器件代码定位、SRM 下载或首次 PDF 入库。

## 复现与验证

```bash
uv run datasheet-agent-evaluate-chat --split tuning --report reports/agent/tuning.json
uv run datasheet-agent-evaluate-chat --split test --report reports/agent/test.json
```

默认并发 2、Agent 单题超时 600 秒、图递归限制 40。报告包含完整工具轨迹、实际工具证据、答案、裁判结果、耗时、提示词及配置指纹。实验提示词保存在 tuning-experiment.json 的 system_prompt 字段。

验证：全量 pytest 327 通过；提示词实验后的针对性回归 6 通过；Ruff 与 mypy（62 个源文件）通过。最终 chat.py 与原始基线一致。
