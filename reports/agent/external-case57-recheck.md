# Agent test 评测

模型：glm-5.3；裁判：glm-5

Agent 完成：1/1；全量通过率：100.0%

跳过（runnable=false）：[]

裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；同模型裁判和未经人工终审的黄金集限制了结论可信度。

| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |
|---|---|---|---|---|---|
| 57 | condition_lookup | pass | 3 | 24.521 | The candidate fully and correctly reports the operating supply range (2.5–5.5 V, ±1.25 V to ±2.75 V) and the specified range (2.7–5.5 V, ±1.35 V to ±2.75 V), matching the gold answer exactly, with correct units, qualifiers, and comprehensive conditions. Only a minor citation weakness exists where one quoted sentence is not present in the retrieved chunk text, but the underlying claim is supported by other cited evidence. |
