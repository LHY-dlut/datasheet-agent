# Agent test 评测

模型：RCH_SYS_YJQ_GLM_5_3；裁判：RCH_SYS_YJQ_GLM_5

Agent 完成：1/7；全量通过率：14.3%

跳过（runnable=false）：[]

裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；同模型裁判和未经人工终审的黄金集限制了结论可信度。

| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |
|---|---|---|---|---|---|
| 34 | parameter_lookup | error | 0 | 4.304 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041617298015337d06014139]'}, 'request_id': '202612041617298015337d06014139'} |
| 46 | parameter_lookup | error | 0 | 3.692 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][2026120416173207ede35c1b8e477e]'}, 'request_id': '2026120416173207ede35c1b8e477e'} |
| 48 | parameter_lookup | pass | 3 | 26.002 | The answer 2 MHz is fully correct, properly qualified as typical, and every citation in the candidate directly supports the stated value; no omissions or factual errors. |
| 51 | parameter_lookup | error | 1 | 14.681 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][20261204161826887544d0bb4d47cd]'}, 'request_id': '20261204161826887544d0bb4d47cd'} |
| 57 | condition_lookup | error | 0 | 3.162 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][20261204161829047d3618448c4dea]'}, 'request_id': '20261204161829047d3618448c4dea'} |
| 62 | condition_lookup | error | 0 | 4.433 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041618331d872f032ef24d69]'}, 'request_id': '202612041618331d872f032ef24d69'} |
| 84 | refusal | error | 0 | 3.924 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][20261204161837c8fc7d40c9304d60]'}, 'request_id': '20261204161837c8fc7d40c9304d60'} |
