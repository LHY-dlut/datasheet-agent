# Agent test 评测

模型：RCH_SYS_YJQ_GLM_5_3；裁判：RCH_SYS_YJQ_GLM_5

Agent 完成：2/2；全量通过率：0.0%

跳过（runnable=false）：[]

裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；同模型裁判和未经人工终审的黄金集限制了结论可信度。

| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |
|---|---|---|---|---|---|
| 11 | pinout | fail | 0 | 15.253 | Candidate reports only document verification failures and gives no tri-state pin inventory, while the reference enumerates SDA and OS/ALERT-class pins across SGM452, CT75, ADT75, LM75A, and PCT2075. Wrong response behavior with no usable content. |
| 12 | pinout | error | 0 | 2.377 | RuntimeError: judge failed after 5 attempt(s): ValidationError |
