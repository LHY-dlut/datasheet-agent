"""Versioned prompts for the datasheet agent graph.

Each graph LLM call site owns one prompt with an explicit version tag so
prompt, schema and output can evolve and be compared across runs. Every
prompt repeats the same two hard rules: no external knowledge, and evidence
citations may only reference the chunk ids supplied in the input.
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from .models import (
    AgentDocumentRef,
    AgentEvidence,
    AnswerDraft,
    CalculationPlan,
    CalculationRecord,
    EvidenceEvaluation,
    TaskPlan,
)

PLAN_PROMPT_VERSION = "plan-v1"
EVIDENCE_EVALUATION_PROMPT_VERSION = "evidence-evaluation-v1"
CALCULATION_PLAN_PROMPT_VERSION = "calculation-plan-v1"
ANSWER_PROMPT_VERSION = "answer-v1"

PROMPT_VERSIONS: dict[str, str] = {
    "plan_task": PLAN_PROMPT_VERSION,
    "validate_evidence": EVIDENCE_EVALUATION_PROMPT_VERSION,
    "calculate": CALCULATION_PLAN_PROMPT_VERSION,
    "synthesize": ANSWER_PROMPT_VERSION,
}

_NO_EXTERNAL_KNOWLEDGE = "严禁使用外部知识、经验或猜测；只能基于本提示词提供的输入内容作答。"
_JSON_ONLY = "只输出一个纯 JSON 对象，不要输出 Markdown 代码块、注释或多余文字。"


def _schema_of(model: type[BaseModel]) -> str:
    return json.dumps(model.model_json_schema(), ensure_ascii=False, indent=2)


def format_plan_prompt(question: str, supported_task_types: list[str]) -> str:
    """Prompt for ``plan_task``; output validates as ``TaskPlan``."""

    return f"""你是器件手册问答 Agent 的任务规划器（提示词版本 {PLAN_PROMPT_VERSION}）。
根据问题判断任务类型并规划证据槽位。{_NO_EXTERNAL_KNOWLEDGE}

可分配的任务类型（仅限）：{json.dumps(supported_task_types, ensure_ascii=False)}
- local_fact：局部参数/描述查询
- pin：引脚定义或引脚功能
- condition：条件判断（某条件下是否满足要求）
- calculation：需要派生计算（公式、单位换算、范围比较）
- register_decode：寄存器位域解码
- exhaustive：需要遍历整本手册的全文任务（当前版本不支持执行）

规划规则：
1. evidence_requirements 是回答问题必需的证据槽位，每个槽位一条原子检索查询（1..8 条）。
2. query 必须是自包含的原子查询，包含参数符号、同义词或章节倾向，不含多问。
3. 需要计算、单位换算、范围比较或位域解码时 needs_calculation=true。
4. 槽位仅与次要补充信息相关时可标记 optional=true，主证据不得标记 optional。

{_JSON_ONLY}
输出 JSON Schema：
{_schema_of(TaskPlan)}

问题：{question}
"""


def format_evidence_evaluation_prompt(
    question: str,
    plan: TaskPlan,
    evidence: list[AgentEvidence],
) -> str:
    """Prompt for ``validate_evidence``; output validates as ``EvidenceEvaluation``."""

    requirements = json.dumps(
        [
            {
                "requirement_id": item.requirement_id,
                "description": item.description,
                "query": item.query,
                "optional": item.optional,
            }
            for item in plan.evidence_requirements
        ],
        ensure_ascii=False,
        indent=2,
    )
    evidence_blocks = "\n\n".join(
        f"[chunk_id={item.chunk_id}] 页码={item.page} 章节={item.section_title or '未知'}"
        f" 类型={item.element_type}\n{item.content}"
        for item in evidence
    )
    return f"""你是器件手册问答 Agent 的证据评估器
（提示词版本 {EVIDENCE_EVALUATION_PROMPT_VERSION}）。
判断当前证据是否满足每个证据槽位。{_NO_EXTERNAL_KNOWLEDGE}

评估规则：
1. satisfied=true 仅当该槽位的证据内容直接支撑其 description，不能凭标题或主题相近推断。
2. 未满足的槽位给出 refined_query：改写后的原子检索查询（换同义词、补参数符号或章节名）。
3. recommendation 取值：
   - done：全部必需槽位已满足，可以生成答案。
   - refetch：有未满足槽位，值得用 refined_query 再检索一次。
   - read_sections：证据缺口更适合按章节读取（如完整引脚表、跨页表格），而不是关键词检索。
   - give_up：即使继续检索也无法满足，或证据与问题明显无关。
4. assessments 必须覆盖全部槽位，requirement_id 原样返回。

{_JSON_ONLY}
输出 JSON Schema：
{_schema_of(EvidenceEvaluation)}

问题：{question}

证据槽位：
{requirements}

当前证据：
{evidence_blocks or "（无证据）"}
"""


def format_calculation_plan_prompt(
    question: str,
    task_type: str,
    evidence: list[AgentEvidence],
) -> str:
    """Prompt for ``calculate``; output validates as ``CalculationPlan``."""

    evidence_blocks = "\n\n".join(
        f"[chunk_id={item.chunk_id}] 页码={item.page} 章节={item.section_title or '未知'}"
        f"\n{item.content}"
        for item in evidence
    )
    return f"""你是器件手册问答 Agent 的计算规划器（提示词版本 {CALCULATION_PLAN_PROMPT_VERSION}）。
只规划确定性计算，不执行计算，也不直接给出计算结果。{_NO_EXTERNAL_KNOWLEDGE}

可用操作（operation 判别字段）：
1. formula：expression 只允许命名操作数、数字、括号和 + - * / 与一元正负号；
   inputs 提供全部操作数。
2. unit_conversion：同一量纲族内的单位换算（电压/电流/功率/电阻/频率/时间/电容/电感）。
3. range_comparison：判断 value 与可选上下界的关系（below/within/above）。
4. parse_integer：解析 0x/0b/0o 前缀或指定 base 的整数。
5. format_binary：按 width 输出二进制（负数按二进制补码），width 1..64。
6. extract_bits：从寄存器值中按 bit_offset/bit_width 提取位域，寄存器不超过 64 位。

输入来源规则（必须遵守）：
- 取自证据的操作数 source="evidence"，并填写 evidence_id 为该证据的 chunk_id。
- 来自用户问题本身的数值 source="user_input"，不得填 evidence_id。
- value 必须是纯数值或进制字面量（如 "1.2"、"3300"、"0x0085"）。

规划规则：
1. 只规划回答问题所必需的计算，最多 8 条；无需计算则返回空列表。
2. 计算所需的每个中间数值都必须有来源输入，不得凭空构造。
3. 寄存器解码先用 parse_integer/format_binary 处理进制的，可直接使用 extract_bits。

{_JSON_ONLY}
输出 JSON Schema：
{_schema_of(CalculationPlan)}

任务类型：{task_type}
问题：{question}

证据：
{evidence_blocks}
"""


def format_answer_prompt(
    question: str,
    evidence: list[AgentEvidence],
    calculations: list[CalculationRecord],
    document: AgentDocumentRef | None,
) -> str:
    """Prompt for ``synthesize``; output validates as ``AnswerDraft``."""

    evidence_blocks = "\n\n".join(
        f"[chunk_id={item.chunk_id}] 页码={item.page} 章节={item.section_title or '未知'}"
        f" 类型={item.element_type}\n{item.content}"
        for item in evidence
    )
    calculation_blocks = "\n\n".join(
        f"[calculation_id={item.calculation_id}] {item.expression} = {item.result}"
        f"{f' {item.result_unit}' if item.result_unit else ''}"
        for item in calculations
    )
    document_line = (
        f"文档：document_id={document.document_id} revision={document.revision or '未标注'}"
        if document
        else "文档：未知"
    )
    return f"""你是器件手册问答 Agent 的答案生成器（提示词版本 {ANSWER_PROMPT_VERSION}）。
只能基于下方证据和计算记录回答问题。{_NO_EXTERNAL_KNOWLEDGE}

回答规则：
1. 证据不足以支撑结论时 answerable=false，并在 reason 说明缺失内容；不得猜测或补充常识。
2. citations 只能填写证据中出现的 chunk_id，且必须真实支撑结论；禁止编造 chunk_id。
3. parameter_values：
   - 直接来自证据的值 kind="source"，evidence_ids 填支撑它的 chunk_id。
   - 由计算得到的值 kind="derived"，calculation_id 填对应计算记录，不得手算。
   - 必须带单位（unit），并正确标注 qualifier（min/typ/max/nominal/range）。
4. 读取表格时只组合同一参数行或明确共享表头的条件和值，不得混入相邻参数行。
5. conditions 填写结论依赖的测试条件（电源、温度、负载、模式等）；没有则为空对象。
6. 数值、单位、Min/Typ/Max 必须与证据原文一致，不得换算或四舍五入（换算交给计算记录）。

{_JSON_ONLY}
输出 JSON Schema：
{_schema_of(AnswerDraft)}

{document_line}
问题：{question}

证据：
{evidence_blocks or "（无证据）"}

计算记录：
{calculation_blocks or "（无）"}
"""


def format_json_repair_prompt(original_prompt: str, raw_output: str, errors: str) -> str:
    """Repair prompt used by the LLM port after an invalid structured output."""

    return f"""你上一次的输出无法通过 JSON Schema 校验，请修复后重新输出。
{_NO_EXTERNAL_KNOWLEDGE}
{_JSON_ONLY}
不要改变语义，只修复结构：补齐必填字段、删除多余字段、纠正枚举值和类型。

校验错误：
{errors}

原始任务提示词：
{original_prompt}

上一次的输出：
{raw_output}
"""


__all__ = [
    "ANSWER_PROMPT_VERSION",
    "CALCULATION_PLAN_PROMPT_VERSION",
    "EVIDENCE_EVALUATION_PROMPT_VERSION",
    "PLAN_PROMPT_VERSION",
    "PROMPT_VERSIONS",
    "format_answer_prompt",
    "format_calculation_plan_prompt",
    "format_evidence_evaluation_prompt",
    "format_json_repair_prompt",
    "format_plan_prompt",
]
