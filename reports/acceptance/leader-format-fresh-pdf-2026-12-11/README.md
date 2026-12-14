# leader回答模板与新PDF链路验收

2026-12-11。**厂家型号、回答格式与解析→入库→检索→阅读链路通过本轮工程验证；新PDF解析质量为部分通过，已确认两行Max误归Typ。** 未调用付费生成模型或Judge，未生成新的24题/q017答题成绩。

运行时最终提交`f93551f`，分支`codex/leader-format-acceptance`；基于已推送的`8a0594c`，保留其章节证据复用、并行补查及跨册前提检查。参数提取算法、Gold及原冻结索引保持不动。

## 按leader要求落地的修改

对照`doc/原理图评审场景/answer_template.md`、场景需求及首版Agent方案：

| 要求或缺口 | 实现及位置 | 验证 |
|---|---|---|
| 一个代码对应多厂家/型号，PDF去重后身份不能丢 | `datasheets/service.py`与`mcp/models.py`增加可选`brand_name/model_sources`；`agent/review.py:prepare`传递厂家—完整型号配对 | 类型候选→去重→Review集成测试；不靠常识、文件名补厂家或订货后缀 |
| 共同结论只说一次，差异明确对应型号，条件不同不能直接比较 | `agent/review_synthesis.py`统一共同结论/差异项/不可比/逐项结果/未完成；小结果模型归纳与程序回退走同一展示模板 | leader虚构样例、13条冻结结果回放；同名文件同页保留两个文档来源 |
| 排版、小数零与微符号不应制造假差异 | `agent/compare_key.py`只给完整、同单位标量/范围与已知工况赋值生成比较键 | Decimal精确处理；不换算单位、不改原始事实、不合并Min/Typ/Max或未知型号 |
| Chat及Skill遵循回答模板 | `agent/chat.py`仅当前轮确认多册后追加规则；Skill内置`references/answer-format.md` | 原单册系统提示词不变；多册→下一轮单册隔离测试；接口快照通过 |
| Gemini提出“同组失败阻塞全部依赖” | `tests/integration/test_parallel_field_repair.py`增加受控轨迹 | F1成功、F2失败时先执行仅依赖F1的F3，再补查F2；现有实现已支持，不另造调度器 |

不修改`Item.target`的计划身份；展示层取真实配对。共同结论仅涵盖已列明的已查证型号，缺项、不适用、歧义和执行失败分别保留。
同单位等价表达合并时展示一份原始值，结构化Item保留全部原始表达和条件。默认字段图/多册规划开关、预算、时限及并发均不变。

## 历史表格修复核查：保留旧成果，再补缺口

检索了本地可达分支/历史与本次fetch的`origin/develop@43761cb`，并检查同事仓库相关分支。当前`tables.py`的Git blob为`36cdec231ffc17f75a9aa9639bdbf8c7fbb5e808`，与develop一致。

| 历史改动 | 当前结论 |
|---|---|
| `bd15127`跨列数值只落一列；`83a3724`真实表格回归 | 已保留，解决重复写入Min/Typ/Max；不是本轮重新实现 |
| `2528557`反例测试；`7404218`空MIN行渲染 | 已保留；既有测试明确锁定部分跨列值优先Typ的行为 |
| `03e40e7/43761cb`原PDF坐标只读审计 | 已保留；原检查主要比多值列顺序，单值行跳过 |
| 其他历史多层表头修复及同事分支 | 多层表头是另一类问题；未发现已解决本次单值Max归属的后续实现，不整分支覆盖当前修复 |

对同一次MinerU原始HTML运行7个历史版本，旧版把500/1000复制进三列，`bd15127`及后续版本只落Typ；原PDF两行实际在Max。见[跨版本复现](table-version-reproduction.json)。
**旧修复没有丢，但不能从一个colspan=3反推出原始数值列。直接改成Max优先会伤及真正的Typ值。**

本轮复用`dataset/external/datasheet-rag/column_audit.py`，补单值行的原PDF行锚＋Min/Typ/Max表头定位，检出两处错列；只报告唯一可定位疑点，不自动改数据。兼容Poppler加粗文本；缺可执行文件时登记不可读，不崩溃或当作通过。7项专项测试覆盖错列、重复数值/行锚与缺依赖。

这是验收工具增强，**生产归一化规则未修改**。下一步可沿单元格与原文字坐标对齐恢复列归属，该思路与[Docling官方cell matching](https://docling-project.github.io/docling/reference/pipeline_options/)一致。本轮复用已有Poppler审计，没有引入Docling、新模型或运行时Python依赖，也未宣称Docling必然修好这些表。

## 无付费验证结果

| 检查 | 结果 | 解释范围 |
|---|---|---|
| 最终Linux真实PG工程回归 | **715 passed / 1 skipped / 4实时模型项deselected，58.23秒** | 包含既有参数提取、MCP、Skill和服务回归，不是抽取或问答准确率 |
| 本地针对性回归 | **59 passed**；Ruff、mypy87源模块通过 | 格式、比较键、依赖解锁和审计；与完整套件重叠，不相加 |
| MCP/REST契约 | 快照一致；MCP仍9工具、REST快照17个path | 候选新增输出字段可选，严格客户端应更新reference |
| 冻结结果格式回放 | **多册12题＋q017，13/13完成**；124个Item、103条Evidence及状态/条件/告警保持不变 | 仅渲染前后对照；历史未保存厂家时标未知，没有新评分 |
| 新PDF解析到ready | advanced任务49秒；上传到ready观测58.575秒；395块 | 任务与端到端时间分开，轮询不作为精确阶段计时 |
| 新PDF检索/阅读 | 两个查询可取正文；推荐条件1页游标/4块，电气章节4页游标/31块；同ID正文一致 | 读至next_cursor为空，版本63197985b9423ba8一致；最终复测1.475秒 |
| 去重及隔离 | 首次reused=false；再次上传复用同文档和任务；14个既有DB未见源SHA | 独立PG/ES/存储；原32份冻结输入哈希与索引数量不变 |
| 付费调用 | 新Agent/Judge调用0；生成转发禁用；历史账本与预留未重置 | 仅自托管MinerU、Embedding/Rerank与GPU租赁时长 |

见[Linux回归](tests-linux-final.log)、[PDF收据](fresh-pdf-receipt.json)、[阅读链路](rest-reading.json)、[冻结语料检查](frozen-corpus-final.json)。

首轮57版本测试误继承实际MinerU配置，默认值用例2处失败：[原始失败日志](tests-linux.log)保留；隔离后同代码[686项通过](tests-linux-isolated.log)。最终715项使用隔离环境，没有删用例。
首次最终版打包也被安全检查拒绝，因为旧仓库仍跟踪.env；停止跟踪并保留本地文件后重新打包、部署和验证。新包不含.env，历史认证配置需另行更换，不在报告披露值。

## 新PDF质量与未解决项

源为[TI官方TMP235/TMP236手册](https://www.ti.com/lit/ds/symlink/tmp235.pdf)，25页，SHA及产物指纹见收据。原件、Markdown、middle_json、structured_content、chunks与ZIP已保存到本地忽略目录，不把整本厂商手册复制进Git。

实际MinerU为4.0.12，服务启动的--tier standard为能力配置；任务收据明确advanced。新PDF在57a9874真实解析，最终f93551f只更新展示/审计与环境跟踪；部署时逐文件校验解析、归一化、检索及阅读源码相同，未为展示修改重复解析。

| 原PDF定向核对 | 结果/处理 |
|---|---|
| 两型号推荐电压、四组工作电流、两组精度范围 | 8行数值及列属性匹配，型号与测试条件仍在行文中 |
| IOUT=500μA、CLOAD=1000pF | **2行失败：原PDF为Max，chunk为Typ**；两种坐标核验及人工核对一致；生产产物未改 |
| 页码/bbox | 395/395块有页码及bbox，25页均有块；是可追溯覆盖，不是语义正确率 |
| 电气表默认VDD/TA/no-load条件 | 在章节开头，完整阅读可见；未复制进每行conditions。读一行不等于拿齐条件 |
| 第一页曲线估读 | 图表文字将TMP236在0°C写约0.2V，正文/电气表明确Typ400mV；记录冲突，不把估读当精确规格 |

见[质量核对](quality-audit.json)、[单值错列审计](single-value-column-audit.json)。8/10仅是10行定向核对，不可写整本PDF“80%准确率”；两行错列未解决，不能写解析质量全通过。

尚未做：新24题/q017真实Agent与Judge；公司DSH触发/130部署；参数抽取大样本精度；新PDF全表逐值核验。旧M04/M05/M11与q017漏答未因本轮工程测试就宣称消除。

## 环境、运行与复现

Python3.10+，uv管理依赖，无新增Python包。按根README用.env.example创建本地.env，配置既有PG、ES、MinerU及模型环境变量，不提交认证配置。

```bash
uv sync --frozen
uv run pytest tests/unit/test_leader_answer_format.py tests/unit/test_compare_key.py tests/unit/test_column_audit.py tests/integration/test_manufacturer_identity.py tests/integration/test_answer_format_routing.py tests/integration/test_parallel_field_repair.py
uv run ruff check src tests dataset/external/datasheet-rag/column_audit.py
uv run mypy
uv run datasheet-agent-mcp-export --check
uv run python deployment/export_skill_openapi.py --check
uv run python reports/acceptance/leader-format-fresh-pdf-2026-12-11/replay.py
```

完整工程回归另需DATASHEET_TEST_DATABASE_URL及测试PG；避免继承生产DATASHEET_*覆盖默认配置测试。不调用模型时排除现有live_reasoning_separation实时项。
列审计沿用系统依赖Poppler（Ubuntu为poppler-utils，本次22.02.0）：

```bash
uv run python dataset/external/datasheet-rag/column_audit.py --datasheets dataset/datasheets --only TMP235 --out reports/agent/tmp235-column-audit.jsonl
```

要求TMP235/TMP235.pdf与TMP235/parse/structured_content.json布局；没有强制把隔离上传目录复制进正式题集。

[可读格式前后示例](replay-examples.md)、[回放摘要](replay.json)。本回放固定上述workflow-convergence的raw/after：q017为60项/35引用，不能混成更早的91项/85引用合成回放。复杂单册12题是普通Chat文本，本次没有伪造Item作为格式对照。

## 取舍与交付提交

- 57a9874：贯通厂家型号与leader模板，更新Skill/接口reference。
- 811b97d：同单位比较键、同名来源保留及依赖解锁反例，没有增加Agent层。
- cccb85f：复用存量列审计补单值盲点，不调整生产Typ优先规则。
- f93551f：停止跟踪旧.env；本地保留，安装包不含认证配置。

把只读审计与恢复列位分开，避免改Gold或硬编码TMP235。后续恢复列位须同时保持本次Max反例及既有真Typ/Min=Typ反例，再做独立新输入回归，不覆盖冻结数据追分。
