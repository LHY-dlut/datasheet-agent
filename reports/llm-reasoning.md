# 模型推理字段探测结果

日期：2026-10-10。模型：`yjq-minimax-m3-openai`。

2 项客户端单元测试、4 项真实接口测试全部通过。

| 请求参数 | 返回方式 | 正文 content | 独立 reasoning_content |
|---|---|---|---|
| 默认 | 非流式 | 含 `<think>...</think>` 和答案 | 无 |
| 默认 | 流式 | 含 `<think>...</think>` 和答案 | 无 |
| `reasoning_split: true` | 非流式 | 仅答案 `391` | 有，220 字符 |
| `reasoning_split: true` | 流式 | 仅答案 `391` | 有，180 字符 |

分离模式还返回 `reasoning_details`。流式返回在 `choices[].delta` 中携带独立推理字段。
上述字符数来自本次请求，每次生成可能不同。

当前通用 `ChatOpenAI` 客户端会忽略提供方自定义的 `reasoning_content`，
保留正文；单元测试覆盖了非流式和流式行为。
正式 Agent 已在 `init_chat_model` 中启用分离：

```python
extra_body={"reasoning_split": True}
```

Agent 通过接口参数分离推理和正文，前端显示正文。结论适用于当前配置模型及接口，
其他模型需重新探测。

离线测试：

```bash
uv run --frozen pytest tests/unit/test_llm_reasoning.py
```

真实接口探测（读取现有 `.env` 配置并调用模型，常规测试默认跳过）：

```bash
DATASHEET_TEST_LIVE_LLM=1 uv run --frozen pytest tests/integration/test_llm_reasoning.py -rA
```
