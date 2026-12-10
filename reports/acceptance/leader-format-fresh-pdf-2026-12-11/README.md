# leader回答模板与新PDF链路验收

2026-12-11。当前为实施中记录，最终以本目录验证摘要为准；不调用付费生成模型或Judge。

范围：厂家/完整型号展示、共同结论/差异项/不可比/未完成模板，以及一份新PDF的真实解析→入库→检索→阅读。
参数提取算法、原冻结题集和索引保持不动；本次不生成24题/q017的新回答或评分。

## 实现

- SRM候选补可选brand_name和model_sources，将同PDF的厂家—型号配对传入Review。隐藏下载URL，不猜厂家/订货后缀，Item.target保留原有含义。
- 已有程序渲染器统一共同结论、差异、不可直接比较及未完成项；数值/单位/属性/工况不被格式化改写。
- 小结果模型合成仍有原18秒上限，输出也走同一模板；大结果及超时回退不再呈现另一种格式。
- 普通Chat只在当前轮已确认多册时动态加入格式规则，原单册90题提示词指纹不变；新轮单册不受旧多册上下文污染。
- Skill内置leader模板reference，保持REST及yj抽取工作流。MCP仍9工具，新增可选候选字段的YAML/OpenAPI同步更新。

## 环境与验证命令

依赖由uv管理，Python3.10+；无新增第三方库。沿用公司数据库、ES、MinerU及模型环境变量，不覆盖.env。

```bash
uv sync --frozen
uv run pytest tests/unit/test_leader_answer_format.py tests/integration/test_manufacturer_identity.py tests/integration/test_answer_format_routing.py
uv run ruff check src tests
uv run mypy
uv run datasheet-agent-mcp-export --check
uv run python deployment/export_skill_openapi.py --check
```

本地阶段317项无数据库回归通过，mypy86源模块/Ruff及接口快照校验通过。真实Linux/PG和新PDF结果待补。
所有格式示例是固定事实/虚构样例回放，不作为模型答案准确率。

## 新PDF计划

TI官方TMP235/TMP236手册，25页。独立空数据库、独立ES索引/存储，首次上传必须reused=false，真实MinerU任务必须advanced。
现有MinerU4.0.12的服务启动--tier standard表示服务能力，实际支持advanced任务；不能把服务启动参数写advanced。
将分别记录解析任务、排队/运行/入库耗时、产物/页码与表格抽样、检索阅读和SHA去重。
完成后补齐结果与限制，未做的生成、DSH现场和参数大样本精度不标通过。
