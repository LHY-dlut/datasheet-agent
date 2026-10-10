# /v1/ask 接入 Agent 验证

日期：2026-10-10。

## 变更

旧 QA 模块、固定答案生成、JSON 输出约束和数值/引用校验已删除。
检索与 Rerank 迁移到 retrieval，REST 检索和 MCP search_evidence 共用该服务，不依赖 LLM。
`POST /v1/ask` 输入仍为 document_id 和 question，返回 document_id 和 answer 文本。
HTTP 首次请求懒加载 Agent，后续复用图；每次问答独立，不共享消息历史。
LangGraph Server 保留无参数 create_graph 入口，与 HTTP 共用 build_graph 实现。

## 验证

- 全量测试：366 passed，4 skipped。
- Ruff、mypy 和 MCP 契约检查通过。
- 测试覆盖 HTTP → Agent → MCP 工具 → 最终回答、并发懒加载、请求隔离、文档状态、配置缺失、失败重试以及文本/推理内容分离。
- 真实请求使用此前已入库的 Littelfuse 501 三页手册，未更改模型配置或禁用工具。
- 问题：501系列15A保险丝的最大额定电压和标称电阻分别是多少？请引用手册页码。
- `/v1/ask` 返回 HTTP 200，Agent 回答 32 V、0.00250 Ω，引用第1页，并保留“标称电阻在小于10%额定电流条件下测量”的说明。
- 请求结果保存在未提交的 runtime/mineru-v4-validation/agent-ask-response.json。

此结果替代上一份 MinerU 验证记录中的旧 /v1/ask 验收限制。
REST 响应不再提供结构化参数、机器可读引用或置信度；详细工具证据评测使用 evaluate-chat。
