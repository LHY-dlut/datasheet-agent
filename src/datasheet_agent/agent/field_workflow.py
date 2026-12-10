"""可选单册字段工作流：计划、查证、一次补查、确定性合成。"""

import asyncio
import hashlib
import json
import re
from dataclasses import asdict
from functools import partial
from time import monotonic
from typing import Annotated, Any, TypedDict
from uuid import uuid4

from langchain.agents import create_agent
from langchain.agents.structured_output import ToolStrategy
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, START, StateGraph, add_messages

from datasheet_agent.agent.evidence_cache import (
    RAW_READ_TOOLS,
    raw_read_rows,
    read_context_for_sections,
    read_once,
    request_reads,
)
from datasheet_agent.agent.field_models import (
    FieldAssessment,
    FieldFinding,
    FieldResult,
    QuestionField,
    QuestionPlan,
)
from datasheet_agent.agent.review import INVESTIGATION_TOOLS, decode_tool_result
from datasheet_agent.agent.review_budget import (
    REVIEW_GRAPH_RECURSION_LIMIT,
    DocumentScope,
    ReviewBudget,
    ReviewBudgetMiddleware,
)
from datasheet_agent.agent.source_policy import SOURCE_MAPPING_POLICY
from datasheet_agent.agent.tool_input import ToolInputRecoveryMiddleware
from datasheet_agent.config import Settings

INPUT_CLASSIFICATION_POLICY = (
    "业务规则：当题干分类表确实包含其他输入管脚类别（例如e类）时，"
    "若已确认目标引脚是输入，但查证后无法确定具体输入级结构或内部上下拉，"
    "按该表的其他输入类别兜底，并明确写结构未知；不推断上下拉不存在。"
    "这属于题设分类规则，不是手册原文中的物理结构事实。"
    "型号、封装或引脚方向本身未确认时，不得用此规则兜底为已证实的目标分类。"
)

PLAN_PROMPT = (
    "将用户当前问题拆成不遗漏的单册必答字段，提交 QuestionPlan。只规划，不作答。"
    "保留原问题点名的所有参数、引脚、Min/Typ/Max、条件和分类要求。"
    "depends_on只填写真正影响当前任务是否执行或结论的前提，禁止所有字段统一挂到型号/封装确认。"
    "封装或测试条件通常归入对应事实的适用条件；即使目标适用性未知，也可读取文档事实并注明条件。"
    "寄存器分辨率等独立事实无需等待准确度的封装/温区确认。"
    "输入输出方向确实决定查输入或输出指标，或题干明确说若不满足则跳过时，才设硬依赖。"
    "条件分支记录 activation_condition，不假定前置结论。"
    "用户已给定的DIR高低、温度等测试工况直接写入question，不填activation_condition，"
    "也不为已知工况创建查询前置；只有依赖尚未查证事实的分支才填写activation_condition及depends_on。"
    "仅当用户明确给出查证无结果时的处理规则，才设accept_not_found_dependency为true。"
    "只问最大值不增添最小/典型值；必要的适用条件归入对应字段，不扩张为全文总结。"
    "共用同一表/章节且同一依赖的关联项如VIH/VIL、多个增益档或速率档设置相同evidence_group，"
    "每项仍用独立ID回答。简单同表查询通常一组即可，不为每个数字创建独立检索Agent。"
    "范围存在歧义时将歧义写入 scope_notes，不擅自加入题干未点名的控制引脚。"
    "scope_notes只记录会改变用户判断的范围歧义，不重复document_id、工具名或实现约束。"
    "计划只能依据用户问题，不使用标准答案、评测题号或外部常识。最多16项，"
    "超出范围或无法计划的用户请求必须写入omitted_requests，不得静默删减。"
) + INPUT_CLASSIFICATION_POLICY
FIELD_PROMPT = (
    (
        "本轮按 QuestionPlan 的全部字段提交 FieldAssessment，field_id 必须原样保留。"
        "这是内部结构化提交，question留空；只在chunk_ids填写引用ID，fact/conclusion/conditions不重复引用。"
        "应用负责补回问题和显示引用；直接查值的conclusion留空，不复述fact。"
        "所有字段都需返回，包括未找到、歧义、不适用和失败项，不能只答主要参数。"
        "先确认依赖项，再依据有引用的事实判断条件分支；不执行条件中的代码。"
        "仅在本册查证，逐项区分事实与按用户规则作出的结论，保留必要工况。"
        "已证实项必须引用工具实际返回的原始 chunk_id，"
        "使用get_evidence或read_document_sections核对正文。"
        "已读取章节返回的块就是完整原文，无需再为同一chunk重复get_evidence；搜索摘要不能代替正文。"
        "表头默认条件及脚注同样属于来源，保留会改变所问数值的温度、脉冲宽度及占空比限制。"
        "不能从TTL/CMOS驱动兼容性推定输入级结构或内部上下拉；"
        "不能从端点漏电指标推定整个工作范围的内部结构或高阻行为。"
        "分类依据不够时，按用户给出的规则处理未知情况，不编造分类依据。"
        "not_found只表示本轮未找到证据，不能声称功能不存在。"
        "图片只有路径时不能假装已读图，明确标记相关字段尚未得到证据。"
    )
    + INPUT_CLASSIFICATION_POLICY
    + SOURCE_MAPPING_POLICY
)


def prompt_fingerprints(base_prompt: str) -> dict[str, str]:
    return {
        name: hashlib.sha256(value.encode()).hexdigest()
        for name, value in {"plan": PLAN_PROMPT, "worker": base_prompt + FIELD_PROMPT}.items()
    }


FieldBudget = ReviewBudget


def evidence_registry(messages: list[BaseMessage], document_id: str) -> tuple[set[str], set[str]]:
    seen: set[str] = set()
    full: set[str] = set()
    for message in messages:
        if not isinstance(message, ToolMessage):
            continue
        try:
            payload = decode_tool_result(message)
        except (ValueError, TypeError):
            continue
        if payload.get("document_id") != document_id:
            continue
        rows = list(payload.get("blocks", []))
        if isinstance(payload.get("evidence"), dict):
            rows.append(payload["evidence"])
        for group in payload.get("results", []):
            rows.extend(group.get("evidence", []))
        rows = [r for r in rows if r.get("document_id") in (None, document_id)]
        seen.update(r["chunk_id"] for r in rows if r.get("chunk_id"))
        full.update(r["chunk_id"] for r in raw_read_rows(payload, document_id, message.name or ""))
    return seen, full


def normalize_results(
    plan: QuestionPlan,
    assessment: FieldAssessment | None,
    full: set[str],
    previous: list[FieldResult] | None = None,
    dependencies: dict[str, FieldResult] | None = None,
) -> list[FieldResult]:
    items = assessment.items if assessment else []
    by_id: dict[str, FieldFinding | FieldResult] = {
        item.field_id: item for item in previous or [] if item.status == "supported"
    }
    by_id.update(
        {
            item.field_id: item
            for item in items
            if item.field_id not in by_id or item.status != "failed"
        }
    )
    duplicates = {
        item.field_id for item in items if sum(x.field_id == item.field_id for x in items) > 1
    }
    results = dict(dependencies or {})
    # 依赖的逻辑真假仍由查证模型判断；程序仅要求前置项存在且具有完整来源。
    pending = list(plan.fields)
    while pending:
        for field in list(pending):
            if any(key not in results for key in field.depends_on):
                continue
            pending.remove(field)
            result = FieldResult(field_id=field.id, question=field.question, status="failed")
            finding = by_id.get(field.id)
            dependency_ready = all(
                results[key].status == "supported"
                or (field.accept_not_found_dependency and results[key].status == "not_found")
                for key in field.depends_on
            )
            if finding is None or field.id in duplicates:
                result.conclusion = "模型未返回唯一的计划查询项，尚未完成查证。"
            elif set(finding.chunk_ids) - full or (
                finding.status == "supported"
                and (not finding.chunk_ids or not (finding.fact or finding.conclusion).strip())
            ):
                result.conclusion = "结果缺少本手册中已读取的完整证据或有效结论。"
            elif not dependency_ready and finding.status in {
                "supported",
                "not_found",
                "not_applicable",
            }:
                result.status = "ambiguous"
                result.fact = finding.fact if finding.chunk_ids else ""
                result.conditions = finding.conditions if finding.chunk_ids else []
                result.chunk_ids = list(dict.fromkeys(finding.chunk_ids))
                result.conclusion = (
                    "前置条件未确认，本分支尚未完成对目标对象的查证，不等于手册未提供参数。"
                )
            elif finding.status == "not_applicable" and (
                not field.depends_on or not finding.conclusion.strip() or not dependency_ready
            ):
                result.status = "ambiguous"
                result.conclusion = "前置条件未确认，不能将本项视为不适用。"
            else:
                result = FieldResult(
                    field_id=field.id,
                    question=field.question,
                    status=finding.status,
                    fact=(
                        finding.fact
                        if finding.status == "supported"
                        or (finding.status in {"ambiguous", "not_found"} and finding.chunk_ids)
                        else ""
                    ),
                    conclusion=(
                        "本轮未找到足够证据，不代表手册中不存在该信息。"
                        if finding.status == "not_found"
                        else finding.conclusion
                    ),
                    conditions=finding.conditions,
                    chunk_ids=list(dict.fromkeys(finding.chunk_ids)),
                )
            results[field.id] = result
    return [results[field.id] for field in plan.fields]


def render_results(results: list[FieldResult], warnings: list[str]) -> str:
    labels = {
        "supported": "已查证",
        "not_found": "未找到足够证据",
        "ambiguous": "待确认",
        "not_applicable": "不适用",
        "failed": "未完成",
    }
    lines = []
    for item in results:
        fact = item.fact
        if fact and item.status != "supported":
            fact = "相关来源事实（对目标的适用性待确认）：" + fact
        text = "；".join(dict.fromkeys(x for x in (fact, item.conclusion) if x))
        if item.conditions:
            text += "（条件：" + "；".join(item.conditions) + "）"
        refs = " ".join(f"[{key}]" for key in item.chunk_ids)
        lines.append(f"- {item.question}：{labels[item.status]}。{text} {refs}".rstrip())
    if warnings:
        lines.append("说明：" + "；".join(dict.fromkeys(warnings)))
    return "\n".join(lines)


class FieldState(TypedDict, total=False):
    messages: Annotated[list[BaseMessage], add_messages]
    document_id: str
    question: str
    deadline: float
    field_plan: QuestionPlan
    field_results: list[FieldResult]
    field_budget: dict[str, Any]
    progress: dict[str, Any]
    coalesce_ready: bool
    assessment_audit: dict[str, Any]
    worker_messages: list[BaseMessage]
    warnings: list[str]
    repair_used: bool
    field_trace: dict[str, Any]
    dependencies: dict[str, FieldResult]
    task_trace: list[dict[str, Any]]
    group_messages: list[BaseMessage]
    repair_field_ids: list[str]
    prefetch_trace: dict[str, Any]


class FieldRuntime:
    def __init__(
        self,
        settings: Settings,
        planner: Any,
        worker: Any,
        direct: Any,
        tools: dict[str, Any],
        base_prompt: str,
    ) -> None:
        self.settings, self.planner, self.worker, self.direct = settings, planner, worker, direct
        self.tools = tools
        self.fingerprints = prompt_fingerprints(base_prompt)
        child = StateGraph(FieldState)
        child.add_node("check_field", self.investigate)
        child.add_edge(START, "check_field")
        child.add_edge("check_field", END)
        self.field_graph = child.compile()

    @staticmethod
    def remaining(state: FieldState) -> float:
        remaining = state["deadline"] - monotonic() - 1
        if remaining <= 0:
            raise TimeoutError("字段查证总预算耗尽")
        return remaining

    async def plan(self, state: FieldState) -> dict[str, Any]:
        question = next(m.text for m in reversed(state["messages"]) if isinstance(m, HumanMessage))
        ids = set(re.findall(r"document_id\s*=\s*([A-Za-z0-9_:-]+)", question))
        if len(ids) != 1:
            return {
                "document_id": "",
                "field_trace": {"route": "original_chat", "reason": "需要明确的单手册document_id"},
            }
        deadline = monotonic() + self.settings.field_workflow_timeout_seconds
        result = await asyncio.wait_for(
            self.planner.ainvoke(
                {"messages": [HumanMessage(content=question)]}, {"recursion_limit": 6}
            ),
            timeout=self.settings.field_workflow_timeout_seconds - 1,
        )
        plan = QuestionPlan.model_validate(result.get("structured_response"))
        doc_id = ids.pop()
        budget = FieldBudget(
            max_tool_calls=self.settings.field_workflow_max_tool_calls,
            max_model_calls=self.settings.field_workflow_max_model_calls,
            document_id=doc_id,
        )
        return {
            "document_id": doc_id,
            "question": question,
            "field_plan": plan,
            "deadline": deadline,
            "field_results": [],
            "field_budget": asdict(budget),
            "repair_used": False,
            "task_trace": [],
            "warnings": [
                *plan.scope_notes,
                *[f"未纳入本轮查证：{q}" for q in plan.omitted_requests],
            ],
            "worker_messages": [
                HumanMessage(
                    content=json.dumps(
                        {"document_id": doc_id, "question": question, "plan": plan.model_dump()},
                        ensure_ascii=False,
                    )
                )
            ],
            "messages": result.get("messages", [])[1:],
            "field_trace": {
                "route": "single_document_fields",
                "plan": plan.model_dump(),
                "prompt_sha256": self.fingerprints,
                "planner_model_calls": sum(
                    isinstance(message, AIMessage) for message in result.get("messages", [])
                ),
            },
        }

    async def investigate(self, state: FieldState) -> dict[str, Any]:
        budget = FieldBudget(**state["field_budget"])
        before = list(state["worker_messages"])
        delta: list[BaseMessage] = []
        assessment: FieldAssessment | None = None
        warnings = list(state["warnings"])
        execution_error: dict[str, Any] | None = None

        async def collect() -> None:
            nonlocal assessment
            async for update in self.worker.astream(
                {"messages": before},
                {"recursion_limit": REVIEW_GRAPH_RECURSION_LIMIT},
                context=budget,
                stream_mode="updates",
            ):
                for value in update.values():
                    if isinstance(value, dict):
                        delta.extend(value.get("messages", []))
                        if value.get("structured_response") is not None:
                            assessment = FieldAssessment.model_validate(
                                value["structured_response"]
                            )

        try:
            await asyncio.wait_for(collect(), timeout=self.remaining(state))
        except Exception as exc:
            warnings.append(f"本轮查证未完整结束：{type(exc).__name__}")
            message = str(exc)
            execution_error = {
                "type": type(exc).__name__,
                "http_status": getattr(getattr(exc, "response", None), "status_code", None),
                "stage": "input_count"
                if "Unable to count inputs" in message
                else ("budget_gate" if "Evaluation budget" in message else "execution"),
            }
        messages = before + delta
        seen, full = evidence_registry(messages, state["document_id"])
        # 复用Review的回填原则：只为真实见过的ID补读，未知ID绝不直接查询后认可。
        refs = (
            dict.fromkeys(c for item in assessment.items for c in item.chunk_ids)
            if assessment
            else {}
        )
        for chunk_id in refs:
            if chunk_id not in seen or chunk_id in full:
                continue
            if budget.tool_calls >= budget.max_tool_calls:
                break
            call = {
                "name": "get_evidence",
                "args": {"chunk_id": chunk_id, "expected_document_id": state["document_id"]},
                "id": f"hydrate-{uuid4().hex}",
                "type": "tool_call",
            }
            try:
                remaining = self.remaining(state)
                budget.tool_calls += 1
                delta.append(AIMessage(content="", tool_calls=[call]))
                response = await asyncio.wait_for(
                    read_once(call, partial(self.tools["get_evidence"].ainvoke, call)),
                    timeout=remaining,
                )
                if not isinstance(response, ToolMessage):
                    response = ToolMessage(
                        content=json.dumps(response, ensure_ascii=False),
                        name="get_evidence",
                        tool_call_id=call["id"],
                    )
                delta.append(response)
            except Exception as exc:
                warnings.append(f"完整原文补读失败：{type(exc).__name__}")
                if delta and isinstance(delta[-1], AIMessage) and delta[-1].tool_calls == [call]:
                    delta.append(
                        ToolMessage(
                            content=f"完整原文读取失败：{type(exc).__name__}",
                            name="get_evidence",
                            tool_call_id=call["id"],
                            status="error",
                        )
                    )
        _, full = evidence_registry(before + delta, state["document_id"])
        results = normalize_results(
            state["field_plan"],
            assessment,
            full,
            state.get("field_results"),
            state.get("dependencies"),
        )
        if execution_error and assessment is None:
            for result in results:
                if result.status == "failed" and result.conclusion.startswith("模型未返回唯一"):
                    result.conclusion = (
                        f"查证执行未完成（{execution_error['type']}），本字段尚未核对。"
                    )
        old = {item.field_id: item for item in state.get("field_results", [])}
        # 补查不能删除或用失败结果覆盖已经完成的字段。
        results = [
            old[item.field_id]
            if item.status == "failed"
            and item.field_id in old
            and old[item.field_id].status == "supported"
            else item
            for item in results
        ]
        known = {field.id for field in state["field_plan"].fields}
        if assessment and any(item.field_id not in known for item in assessment.items):
            warnings.append("模型返回计划外字段，未计入完整性或最终答案。")
        if budget.stop_reason:
            warnings.append(budget.stop_reason)
        return {
            "messages": delta,
            "worker_messages": before + delta,
            "field_results": results,
            "field_budget": asdict(budget),
            "warnings": warnings,
            # 留下校验前的提交和引用集合，以便离线区分未见ID、未补读与空结论。
            "assessment_audit": {
                "submitted": assessment.model_dump(mode="json") if assessment else None,
                "seen_ids": sorted(seen),
                "full_ids": sorted(full),
                "execution_error": execution_error,
                "citations": [
                    {
                        "field_id": item.field_id,
                        "unseen_ids": sorted(set(item.chunk_ids) - seen),
                        "not_full_ids": sorted(set(item.chunk_ids) - full),
                        "has_claim": bool((item.fact or item.conclusion).strip()),
                    }
                    for item in assessment.items
                ]
                if assessment
                else [],
            },
        }

    async def investigate_fields(self, state: FieldState) -> dict[str, Any]:
        # 同请求的兄弟子图复用完整原文；各自消息、字段状态与额度仍独立。
        with request_reads():
            state = await self.seed_plan_reads(state)
            available = FieldBudget(**state["field_budget"])
            # 已一次读到各章节时，同册先批量提交全部字段，避免四组重复模型循环耗尽窗口。
            # 最多16字段，仍按原依赖逐项校验；遗漏项再走既有一次定向补查。
            if (
                state.get("coalesce_ready")
                and state.get("prefetch_trace", {}).get("full_chunks")
                and available.max_model_calls - available.model_calls >= 2
                and state["deadline"] - monotonic() > 5
            ):
                result = await self.investigate_seeded_plan(state)
            else:
                result = await self._investigate_groups(state)
            result["prefetch_trace"] = state.get("prefetch_trace", {})
            result["repair_used"] = state.get("repair_used", False)
            budget = FieldBudget(**result["field_budget"])
            missing = {
                row.field_id
                for row in result["field_results"]
                if row.status in {"failed", "not_found"}
            }
            if (
                not missing
                or result["repair_used"]
                or budget.stop_reason
                or budget.tool_calls >= budget.max_tool_calls
                or budget.model_calls >= budget.max_model_calls
                or state["deadline"] - monotonic() <= 3
            ):
                return result
            # 上游补查成功后允许被阻塞的分支继续；不重做已完成字段或独立的真实歧义。
            rows = {row.field_id: row for row in result["field_results"]}
            for _ in state["field_plan"].fields:
                missing.update(
                    f.id
                    for f in state["field_plan"].fields
                    if rows[f.id].status == "ambiguous" and missing.intersection(f.depends_on)
                )
            repair_state: FieldState = {
                **state,
                "field_results": result["field_results"],
                "field_budget": result["field_budget"],
                "group_messages": result["messages"],
                "task_trace": result["task_trace"],
                "repair_used": True,
                "repair_field_ids": sorted(missing),
            }
            return {
                **await self._investigate_groups(repair_state),
                "repair_used": True,
                "prefetch_trace": state.get("prefetch_trace", {}),
            }

    async def investigate_seeded_plan(self, state: FieldState) -> dict[str, Any]:
        started = monotonic()
        budget = FieldBudget(**state["field_budget"])
        original_limit, original_tools = budget.max_model_calls, budget.max_tool_calls
        used_tools, used_models = budget.tool_calls, budget.model_calls
        phase_deadline = min(state["deadline"], started + (state["deadline"] - started) / 2)
        closing = max(1.0, phase_deadline - started - 1)
        # 首轮只把已读原文转成结构化结果，关闭新检索；给缺项补查保留至少半个剩余窗口。
        # 复用既有强制提交中间件，最多两次格式提交，不新造第二个模型/代理。
        budget.max_tool_calls = used_tools
        budget.stop_reason = "原文预读已完成，本阶段只提交已有证据"
        budget.evidence_reserve = 0
        budget.investigation_deadline = phase_deadline - 1
        budget.finalization_deadline = phase_deadline - 1
        budget.hard_model_limit = min(original_limit, used_models + 2)
        budget.max_model_calls = min(original_limit, used_models + 1)
        payload = {
            "document_id": state["document_id"],
            "question": state["question"],
            "fields": [f.model_dump() for f in state["field_plan"].fields],
            "instruction": "已按计划读取本册相关原文。先利用已读内容一次提交全部field_id，"
            "在同一次提交中判断依赖与条件分支；本阶段不再检索，缺少证据的字段明确标未完成，随后定向补查。"
            "后缀适用性与系列事实分别说明，不把不相关的封装疑问变成整册拒答。",
        }
        child = await self.investigate(
            {
                **state,
                "deadline": phase_deadline,
                "worker_messages": [
                    HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
                    *state.get("group_messages", []),
                ],
                "field_budget": asdict(budget),
            }
        )
        used = FieldBudget(**child["field_budget"])
        phase_stop = used.stop_reason
        used.max_model_calls = original_limit
        used.max_tool_calls = original_tools
        used.hard_model_limit = original_limit
        # 局部“只提交”限制不是请求总额度耗尽；错误仍保留在本阶段审计中。
        if used.model_calls < original_limit and used.tool_calls < original_tools:
            used.stop_reason = None
        trace = {
            "field_id": state["field_plan"].fields[0].id,
            "field_ids": [f.id for f in state["field_plan"].fields],
            "document_id": state["document_id"],
            "mode": "prefetched_document_batch",
            "status": "supported"
            if all(r.status in {"supported", "not_applicable"} for r in child["field_results"])
            else "partial",
            "seconds": round(monotonic() - started, 3),
            "tool_calls": used.tool_calls - used_tools,
            "model_calls": used.model_calls - used_models,
            "tool_limit": 0,
            "model_limit": budget.hard_model_limit - used_models,
            "phase_stop_reason": phase_stop,
            "finalization_reserved_seconds": closing,
            "assessment_audit": child.get("assessment_audit", {}),
            "reason": "；".join(child["warnings"]) or None,
            "repair": False,
        }
        result = {
            **child,
            "messages": [*state.get("group_messages", []), *child["messages"]],
            "field_budget": asdict(used),
            "task_trace": [trace],
        }
        state.get("progress", {}).update(result)
        return result

    async def seed_plan_reads(self, state: FieldState) -> FieldState:
        """复杂多册先按证据组批量定位原文，避免每组用模型重复检索/补读。

        只共享实际返回的本册正文；两次调用计入原总预算，分页未完不宣称全章已读。
        定位失败退回原查证流程，不把搜索摘要当完整证据，也不额外重试请求。
        """
        required = {"search_evidence", "read_document_sections"}
        budget = FieldBudget(**state["field_budget"])
        if (
            not state.get("coalesce_ready")
            or len(state["field_plan"].fields) < 4
            or state.get("group_messages")
            or not self.tools.keys() >= required
            or budget.max_tool_calls - budget.tool_calls < 6
        ):
            return state
        started = monotonic()
        deadline = min(state["deadline"] - 2, started + 12)
        if deadline - started < 3:
            return state
        fields = state["field_plan"].fields
        query_groups = {f"plan-{i}": f.evidence_group or f.id for i, f in enumerate(fields)}
        queries = [
            {"query_id": f"plan-{i}", "query": field.question[:4000], "limit": 2}
            for i, field in enumerate(fields)
        ]
        messages = list(state.get("group_messages", []))
        trace: dict[str, Any] = {"tool_calls": 0, "full_chunks": 0}
        trace.update(atomic_queries=len(queries), lookup_rerank=False)

        async def call(name: str, args: dict[str, Any]) -> dict[str, Any]:
            ident = "plan-read-" + uuid4().hex
            invocation = {"name": name, "args": args, "id": ident, "type": "tool_call"}
            budget.tool_calls += 1
            trace["tool_calls"] += 1
            value = await asyncio.wait_for(
                read_once(invocation, lambda: self.tools[name].ainvoke(invocation)),
                timeout=max(0.001, deadline - monotonic()),
            )
            payload = decode_tool_result(value)
            if payload.get("document_id") != state["document_id"]:
                raise ValueError("预读结果不属于当前文档")
            message = (
                value
                if isinstance(value, ToolMessage)
                else ToolMessage(
                    name=name, tool_call_id=ident, content=json.dumps(payload, ensure_ascii=False)
                )
            )
            messages.extend([AIMessage(content="", tool_calls=[invocation]), message])
            return payload

        try:
            results = []
            # 定位章节要保留每个参数的召回；合并长查询会使VIH/VIL等不同项互相稀释。
            # 此处只做高召回路由，跳过昂贵rerank；最终补查仍沿用原混合检索/Rerank。
            for offset in range(0, len(queries), 8):
                search = await call(
                    "search_evidence",
                    {
                        "document_id": state["document_id"],
                        "queries": queries[offset : offset + 8],
                        "rerank": False,
                    },
                )
                results.extend(search.get("results", []))
            # 每组只取真实返回的首个有章节定位的候选；不从标题拼造section_id。
            sections = []
            group_sections: dict[str, list[str]] = {}
            for group in results:
                for hit in group.get("evidence", []):
                    if hit.get("section_id"):
                        if hit["section_id"] not in sections:
                            sections.append(hit["section_id"])
                        key = query_groups.get(group.get("query_id", ""))
                        if key is not None:
                            assigned = group_sections.setdefault(key, [])
                            if hit["section_id"] not in assigned:
                                assigned.append(hit["section_id"])
            trace["section_ids"] = sections
            trace["group_sections"] = group_sections
            if sections:
                trace["omitted_section_ids"] = sections[20:]
                body = await call(
                    "read_document_sections",
                    {
                        "document_id": state["document_id"],
                        "section_ids": sections[:20],
                        "limit": 50,
                    },
                )
                trace["full_chunks"] = len(
                    raw_read_rows(body, state["document_id"], "read_document_sections")
                )
                trace["has_more"] = bool(body.get("next_cursor"))
        except Exception as exc:
            trace["error"] = type(exc).__name__
        trace["seconds"] = round(monotonic() - started, 3)
        return {
            **state,
            "group_messages": messages,
            "field_budget": asdict(budget),
            "prefetch_trace": trace,
        }

    async def _investigate_groups(self, state: FieldState) -> dict[str, Any]:
        plan = state["field_plan"]
        retry = set(state.get("repair_field_ids", []))
        pending = {field.id: field for field in plan.fields if not retry or field.id in retry}
        results = {row.field_id: row for row in state.get("field_results", [])}
        messages = list(state.get("group_messages", []))
        traces = list(state.get("task_trace", []))
        budget = FieldBudget(**state["field_budget"])
        concurrency = self.settings.field_workflow_concurrency
        progress = state.get("progress", {})
        coalesce = state.get("coalesce_ready", False)

        def dependencies_confirmed(field: QuestionField) -> bool:
            return all(
                results[key].status == "supported"
                or (field.accept_not_found_dependency and results[key].status == "not_found")
                for key in field.depends_on
            )

        def publish() -> None:
            # 父图即使取消当前等待，也能交付已经校验完的组，绝不将摘要升级为事实。
            progress.update(
                field_results=list(results.values()),
                messages=list(messages),
                task_trace=list(traces),
                field_budget=asdict(budget),
                repair_used=state.get("repair_used", False),
                prefetch_trace=state.get("prefetch_trace", {}),
            )

        async def run_group(
            fields: list[QuestionField], tools: int, models: int, deadline: float
        ) -> tuple[Any, ...]:
            started = monotonic()
            dependencies = {key: results[key] for f in fields for key in f.depends_on}
            ready = all(dependencies_confirmed(field) for field in fields)
            reason = None
            if not ready:
                reason = "dependency_unresolved"
            elif min(tools, models) <= 0 or deadline - started <= 1:
                reason = "budget_exhausted"
            if reason:
                items = [
                    FieldResult(
                        field_id=f.id,
                        question=f.question,
                        status="ambiguous" if not ready else "failed",
                        conclusion="前置查证未确认，本字段待确认。"
                        if not ready
                        else "请求预算耗尽，本字段未启动。",
                    )
                    for f in fields
                ]
                return fields, items, [], 0, 0, 0.0, reason, tools, models, 0.0, {}
            remaining = deadline - started
            # 大依赖层的结构化提交比单字段更长；在同一文档时限内预留输出时间。
            closing = (
                min(remaining * 0.65, max(12, 5 * len(fields)))
                if coalesce
                else min(12, remaining / 3)
            )
            child_budget = FieldBudget(
                max_tool_calls=tools,
                max_model_calls=max(1, models - 1),
                hard_model_limit=models,
                document_id=state["document_id"],
                # 小组仅2~3次读取额度时不提前扣走一格，让“检索→读正文”在提交前完成。
                evidence_reserve=min(2, tools // 4),
                investigation_deadline=deadline - 1 - closing,
                finalization_deadline=deadline - 1,
            )
            child_plan = QuestionPlan.model_construct(fields=fields)
            payload: dict[str, Any] = {
                "document_id": state["document_id"],
                "question": state["question"],
                "fields": [f.model_dump() for f in fields],
                "dependencies": [item.model_dump() for item in dependencies.values()],
                "instruction": "只查并提交本组全部field_id，共用同一表的项一起读取。"
                "先判断真实分支条件；前置不成立才not_applicable。"
                "原文测试条件随事实返回，不为不相关封装问题阻断独立字段。"
                "一轮批量检索后定向读取，证据足够立即提交，缺项至多定向补查一轮。",
            }
            section_map = state.get("prefetch_trace", {}).get("group_sections", {})
            preferred_sections = {
                s for f in fields for s in section_map.get(f.evidence_group or f.id, [])
            }
            payload["located_section_ids"] = sorted(preferred_sections)
            if state.get("repair_used"):
                payload["repair"] = [results[f.id].model_dump() for f in fields if f.id in results]
                payload["instruction"] += "本轮只修复这些缺项；先复用已读正文，不重查已完成项。"
            # 仅带入已经完整读取的原文及对应工具调用，不共享兄弟模型的自由结论。
            shared: list[BaseMessage] = []
            original_calls = {
                call["id"]: call
                for message in messages
                if isinstance(message, AIMessage)
                for call in message.tool_calls
            }
            for message in messages:
                if isinstance(message, ToolMessage) and message.name in RAW_READ_TOOLS:
                    if message.status == "error":
                        continue
                    try:
                        payload_read = decode_tool_result(message)
                        rows = raw_read_rows(payload_read, state["document_id"], message.name)
                        if not rows:
                            continue
                        context_message = read_context_for_sections(
                            message,
                            state["document_id"],
                            preferred_sections,
                            {key for dep in dependencies.values() for key in dep.chunk_ids},
                        )
                        if context_message is None:
                            continue
                        call = original_calls.get(message.tool_call_id)
                        if call is None:
                            # 兼容只有工具消息的恢复轨迹；不伪造没有实际返回的正文或章节。
                            args = (
                                {
                                    "chunk_id": rows[0]["chunk_id"],
                                    "expected_document_id": state["document_id"],
                                }
                                if message.name == "get_evidence"
                                else {
                                    "document_id": state["document_id"],
                                    "section_ids": list(
                                        dict.fromkeys(
                                            row["section_id"]
                                            for row in rows
                                            if row.get("section_id")
                                        )
                                    ),
                                }
                            )
                            call = {
                                "name": message.name,
                                "id": message.tool_call_id,
                                "args": args,
                                "type": "tool_call",
                            }
                        shared.extend(
                            [
                                AIMessage(content="", tool_calls=[call]),
                                context_message,
                            ]
                        )
                    except (ValueError, KeyError, TypeError):
                        continue
            child = await self.field_graph.ainvoke(
                {
                    "document_id": state["document_id"],
                    "deadline": deadline,
                    "field_plan": child_plan,
                    "dependencies": dependencies,
                    "field_budget": asdict(child_budget),
                    "warnings": [],
                    "worker_messages": [
                        HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
                        *shared,
                    ],
                }
            )
            used = child["field_budget"]
            return (
                fields,
                child["field_results"],
                child["messages"],
                used["tool_calls"],
                used["model_calls"],
                round(monotonic() - started, 3),
                "；".join(child["warnings"]) or None,
                tools,
                models,
                closing,
                child.get("assessment_audit", {}),
            )

        publish()
        while pending:
            grouped: dict[tuple[Any, ...], list[QuestionField]] = {}
            for field in pending.values():
                if results.keys() >= set(field.depends_on) and not pending.keys() & set(
                    field.depends_on
                ):
                    # 多册已有册间并行；册内按证据位置合查，避免同层的功能/管脚/电气表混成大任务。
                    # 没有位置提示的字段保留同层合查；不靠关键词硬编码具体评测题。
                    key = (
                        (
                            "evidence",
                            field.evidence_group or "unlocated",
                            dependencies_confirmed(field),
                        )
                        if coalesce
                        else (
                            field.evidence_group or field.id,
                            tuple(sorted(field.depends_on)),
                            field.activation_condition,
                            field.accept_not_found_dependency,
                        )
                    )
                    grouped.setdefault(key, []).append(field)
            prerequisites = {parent for f in pending.values() for parent in f.depends_on}
            groups = list(grouped.values())
            if coalesce:
                # 先完成能解锁后续任务的组，再优先一次读取可覆盖更多必答项的组；展示顺序仍按计划。
                groups.sort(
                    key=lambda fields: (
                        -int(any(f.id in prerequisites for f in fields)),
                        -len(fields),
                    )
                )
            batch = groups[:concurrency]
            if not batch:
                raise ValueError("字段计划中存在未解决的依赖环或未知依赖")
            weights = {key: 1 + int(key in prerequisites) for key in pending}
            total_weight = sum(weights.values())
            tool_quota = max(0, budget.max_tool_calls - budget.tool_calls)
            model_quota = max(0, budget.max_model_calls - budget.model_calls)
            allocated_tools = allocated_models = 0
            calls = []
            # 按剩余证据组分配时间，保留后续组机会；同表字段只消耗一个查证循环。
            group_count = len(
                {
                    (
                        f.evidence_group or ("unlocated" if coalesce else f.id),
                        tuple(sorted(f.depends_on)),
                    )
                    for f in pending.values()
                }
            )
            waves = max(1, (group_count + concurrency - 1) // concurrency)
            for fields in batch:
                weight = sum(weights[f.id] for f in fields)
                floor = 4 if coalesce and any(f.id in prerequisites for f in fields) else 0
                # 先为后续证据组保留基本的检索/读文和结构化提交机会，再按字段权重分配余量。
                # 总额不足时按现有额度降级，不增加整册调用上限。
                tool_floor = min(2, tool_quota // group_count) if coalesce else 0
                model_floor = min(3, model_quota // group_count) if coalesce else 0
                tool_extra = tool_quota - tool_floor * group_count
                model_extra = model_quota - model_floor * group_count
                tools = min(
                    tool_quota - allocated_tools,
                    max(
                        floor, tool_floor + (tool_extra * weight + total_weight - 1) // total_weight
                    ),
                )
                models = min(
                    model_quota - allocated_models,
                    max(
                        floor,
                        model_floor + (model_extra * weight + total_weight - 1) // total_weight,
                    ),
                )
                allocated_tools += tools
                allocated_models += models
                now = monotonic()
                # 文档总时限与总调用额度仍生效；依赖层不再被等额切成十几秒的小片。
                deadline = (
                    state["deadline"]
                    if coalesce
                    else (now + max(0, state["deadline"] - now) / waves)
                )
                calls.append(asyncio.create_task(run_group(fields, tools, models, deadline)))
            try:
                # 按完成顺序收集，慢组不会阻止快组进入可交付状态。
                for completed in asyncio.as_completed(calls):
                    (
                        fields,
                        items,
                        delta,
                        tools,
                        models,
                        seconds,
                        reason,
                        tl,
                        ml,
                        closing,
                        audit,
                    ) = await completed
                    for item in items:
                        results[item.field_id] = item
                        pending.pop(item.field_id)
                    messages.extend(delta)
                    budget.tool_calls += tools
                    budget.model_calls += models
                    traces.append(
                        {
                            "field_id": fields[0].id,
                            "field_ids": [f.id for f in fields],
                            "document_id": state["document_id"],
                            "status": "supported"
                            if all(i.status == "supported" for i in items)
                            else "partial",
                            "seconds": seconds,
                            "reason": reason,
                            "tool_calls": tools,
                            "model_calls": models,
                            "tool_limit": tl,
                            "model_limit": ml,
                            "finalization_reserved_seconds": round(closing, 3),
                            "assessment_audit": audit,
                            "repair": state.get("repair_used", False),
                        }
                    )
                    publish()
            finally:
                for call in calls:
                    if not call.done():
                        call.cancel()
                await asyncio.gather(*calls, return_exceptions=True)
        return {
            "field_results": [results[f.id] for f in plan.fields],
            "field_budget": asdict(budget),
            "messages": messages,
            "task_trace": traces,
        }

    async def repair(self, state: FieldState) -> dict[str, Any]:
        missing = [
            item.field_id
            for item in state["field_results"]
            if item.status in {"failed", "not_found"}
        ]
        return {
            "repair_used": True,
            "worker_messages": [
                *state["worker_messages"],
                HumanMessage(
                    content=(
                        f"仅补查尚未完成的字段 {missing}，保留其他已完成项；"
                        "仍需按原计划ID提交结果。预算不足标记failed。"
                    )
                ),
            ],
        }

    def route(self, state: FieldState) -> str:
        budget = state["field_budget"]
        if (
            not state["repair_used"]
            and not budget.get("stop_reason")
            and budget["tool_calls"] < budget["max_tool_calls"]
            and budget["model_calls"] < budget["max_model_calls"]
            and state["deadline"] - monotonic() > 2
            and any(item.status in {"failed", "not_found"} for item in state["field_results"])
        ):
            return "repair"
        return "finish"

    async def direct_call(self, state: FieldState) -> dict[str, Any]:
        result = await self.direct.ainvoke({"messages": state["messages"]})
        return {"messages": result["messages"][len(state["messages"]) :]}

    def finish(self, state: FieldState) -> dict[str, Any]:
        results = state["field_results"]
        complete = all(item.status in {"supported", "not_applicable"} for item in results)
        complete = complete and not state["field_plan"].omitted_requests
        has_answer = any(item.status == "supported" for item in results)
        status = "answered" if complete else "partial" if has_answer else "unresolved"
        if not has_answer and all(item.status == "failed" for item in results):
            status = "failed"
        trace = {
            **state["field_trace"],
            "results": [item.model_dump() for item in results],
            "planned_fields": len(results),
            "supported_fields": sum(i.status == "supported" for i in results),
            "status": status,
            "covered_fields": sum(i.status in {"supported", "not_applicable"} for i in results),
            "repair_used": state["repair_used"],
            "budget": state["field_budget"],
            "warnings": state["warnings"],
            "coverage_basis": "模型生成的计划；不等于已核验的真实需求召回率",
        }
        if state.get("task_trace"):
            trace["subgraphs"] = state["task_trace"]
        return {
            "messages": [AIMessage(content=render_results(results, state["warnings"]))],
            "field_trace": trace,
        }

    def graph(self) -> Any:
        graph = StateGraph(FieldState)
        for name in [
            "plan",
            "investigate",
            "investigate_fields",
            "repair",
            "finish",
            "direct_call",
        ]:
            graph.add_node(name, getattr(self, name))
        graph.add_edge(START, "plan")
        graph.add_conditional_edges(
            "plan",
            self.route_plan,
            ["investigate", "investigate_fields", "direct_call"],
        )
        graph.add_conditional_edges("investigate", self.route, ["repair", "finish"])
        graph.add_edge("repair", "investigate")
        graph.add_edge("investigate_fields", "finish")
        graph.add_edge("finish", END)
        graph.add_edge("direct_call", END)
        return graph.compile()

    def route_plan(self, state: FieldState) -> str:
        if not state["document_id"]:
            return "direct_call"
        if self.settings.field_workflow_concurrency > 1 and len(state["field_plan"].fields) > 1:
            return "investigate_fields"
        return "investigate"


def build_field_graph(
    settings: Settings, model: Any, tools: list[Any], base_prompt: str, direct: Any
) -> Any:
    return make_field_runtime(settings, model, tools, base_prompt, direct).graph()


def make_field_runtime(
    settings: Settings, model: Any, tools: list[Any], base_prompt: str, direct: Any = None
) -> FieldRuntime:
    selected = [tool for tool in tools if tool.name in INVESTIGATION_TOOLS]
    if "get_evidence" not in {tool.name for tool in selected}:
        raise ValueError("字段工作流需要get_evidence完整原文工具")
    planner = create_agent(
        model=model,
        tools=[],
        system_prompt=PLAN_PROMPT,
        # 复用框架的Schema反馈修正；外层6步与总deadline限制仍生效，不直接吞掉坏计划。
        response_format=ToolStrategy(QuestionPlan, handle_errors=True),
    )
    worker = create_agent(
        model=model,
        tools=selected,
        system_prompt=base_prompt + FIELD_PROMPT,
        response_format=ToolStrategy(FieldAssessment, handle_errors=False),
        context_schema=FieldBudget,
        middleware=[
            ToolInputRecoveryMiddleware(
                selected, max_corrections=settings.tool_input_max_corrections
            ),
            DocumentScope(),
            ReviewBudgetMiddleware("FieldAssessment"),
        ],
    )
    return FieldRuntime(
        settings, planner, worker, direct, {t.name: t for t in selected}, base_prompt
    )
