# Agent test 评测

模型：RCH_SYS_YJQ_GLM_5_3；裁判：RCH_SYS_YJQ_GLM_5

Agent 完成：4/4；全量通过率：25.0%

跳过（runnable=false）：[]

裁判仅使用答案明确引用的 chunk_id/章节对应工具证据；同模型裁判和未经人工终审的黄金集限制了结论可信度。

| ID | 类型 | 结果 | 工具次数 | Agent 秒 | 错误/裁判说明 |
|---|---|---|---|---|---|
| 10 | pinout | pass | 0 | 190.062 | The candidate correctly identifies both datasheets' device-level Bus Hold descriptions, applies the required rule (all data-input pins have Bus Hold; power/control/non-input pins do not), and correctly derives DIR pull-up → A-side inputs / B-side outputs and DIR pull-down → B-side inputs / A-side outputs for both variants, using each variant's correct pin names and numbers with proper OEn/OE conditions. No contradictions or unsupported claims found. |
| 11 | pinout | fail | 0 | 13.91 | The reference answer expects a detailed, source-grounded enumeration of pins with tri-state/high-impedance capability for each device variant. The candidate provides only '查证失败' strings with no facts, no pin names, and no evidence, so every applicable dimension fails. |
| 12 | pinout | fail | 0 | 1.517 | 候选答复没有回答所问分类，且与参考结论不符；缺少必要的管脚身份与类别判断。 |
| 16 | pinout | partial | 0 | 196.702 | The candidate gives accurate, well-cited answers for two of the three devices mapped to code 014030200032 (correct P-channel identification, correct min/typ/max Vgs(th) with proper signs and test conditions), but fails to resolve the VISHAY SI4413ADY-T1-E3 and the BSO301SP H pinout, so the pin definitions and the Vgs(th)max answer are materially incomplete — useful and partly correct, hence partial rather than pass or fail. |
