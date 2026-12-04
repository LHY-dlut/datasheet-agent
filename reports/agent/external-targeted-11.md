# Agent test 评测

模型：RCH_SYS_YJQ_GLM_5_3；裁判：RCH_SYS_YJQ_GLM_5

Agent 完成：4/11；全量通过率：36.4%

跳过（runnable=false）：[]

裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；同模型裁判和未经人工终审的黄金集限制了结论可信度。

| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |
|---|---|---|---|---|---|
| 17 | condition_lookup | pass | 3 | 21.527 | The candidate gives the correct TMP117 operating supply range of 1.7 V to 5.5 V and supports the main claim with relevant cited evidence. The extra table adds unsupported-by-citation detail but does not change the correct answer. |
| 28 | parameter_lookup | pass | 7 | 42.867 | The candidate's answer of 256 Kbytes (including 128 Kbytes with ECC) exactly matches the gold answer, with a coherent 128+128 KB breakdown, correct units and ECC qualifier, and grounded supporting quotes. No material omissions or factual errors. |
| 32 | parameter_lookup | pass | 4 | 33.295 | The candidate provides the correct slew rate (190 V/μs) matching the gold answer, with correct units, Typ qualifiers, and complete test conditions. All extra detail is accurate and grounded in cited datasheet evidence. Minor transparency note about missing page numbers does not affect correctness. |
| 33 | parameter_lookup | pass | 5 | 27.507 | The candidate correctly reports the OPA2591 typical slew rate as 100 V/µs with appropriate conditions and supporting citations. |
| 34 | parameter_lookup | error | 3 | 29.627 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][2026120416164896ab1c3eb01a4708]'}, 'request_id': '2026120416164896ab1c3eb01a4708'} |
| 46 | parameter_lookup | error | 0 | 3.26 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041616358dd3b27ab5064db2]'}, 'request_id': '202612041616358dd3b27ab5064db2'} |
| 48 | parameter_lookup | error | 1 | 16.713 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][20261204161652a1e5427b56574da6]'}, 'request_id': '20261204161652a1e5427b56574da6'} |
| 51 | parameter_lookup | error | 0 | 4.195 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][20261204161652b77f66a50b5e4f88]'}, 'request_id': '20261204161652b77f66a50b5e4f88'} |
| 57 | condition_lookup | error | 0 | 3.011 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041616558b4c880d3e5942a0]'}, 'request_id': '202612041616558b4c880d3e5942a0'} |
| 62 | condition_lookup | error | 0 | 3.644 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041616565ea65f75d9a54dac]'}, 'request_id': '202612041616565ea65f75d9a54dac'} |
| 84 | refusal | error | 0 | 3.494 | OpenAIRateLimitError: Error code: 429 - {'type': 'error', 'error': {'type': 'rate_limit_error', 'code': '1302', 'message': '[1302][您的账户已达到速率限制，请您控制请求频率][202612041616586e0be2e9956a47ef]'}, 'request_id': '202612041616586e0be2e9956a47ef'} |
