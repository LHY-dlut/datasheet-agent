"""Evaluate the existing structured single-document review kernel, without SRM lookup."""

import asyncio
from time import monotonic
from typing import Any

from langchain_core.messages import AIMessage

from datasheet_agent.agent.review import ReviewDocument, ReviewRuntime, State
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.judge import _evidence_limit
from datasheet_agent.evaluation.models import GoldenCase


async def evaluate_review_case(
    runtime: ReviewRuntime,
    judge: Any,
    case: GoldenCase,
    *,
    timeout: float,
    document: ReviewDocument | None = None,
) -> dict[str, Any]:
    """只替换单册输入范围，复用线上结构化查证、引用回填、校验与渲染。"""
    document = document or {
        "document_id": case.document_id,
        "file_name": case.datasheet_name,
    }
    row: dict[str, Any] = {
        "id": case.id,
        "document_id": case.document_id,
        "question": case.question,
        "category": case.category.value,
        "agent_path": "review",
        "answer": None,
        "judge": None,
        "agent_error": None,
        "judge_error": None,
        "citation_binding": "structured_item_ids",
        "messages": [],
        "tool_calls": [],
        "retrieved_evidence": [],
        "cited_evidence_ids": [],
        "judge_evidence_ids": [],
    }
    trace: dict[str, Any] = {}
    started = monotonic()
    try:
        if document["document_id"] != case.document_id:
            raise ValueError("评测目标文档与查证文档不一致")
        state: State = {
            "question": case.question,
            "deadline": started + timeout,
            "documents": [document],
        }
        items, registry, warnings = await asyncio.wait_for(
            runtime.investigate_document(document, state, trace=trace), timeout=timeout
        )
        state.update(
            {
                "items": items,
                "evidence": list(registry.values()),
                "warnings": warnings,
                "answer": runtime.render_items(items),
            }
        )
        response = runtime.finalize(state)["response"]
        row["review_response"] = response.model_dump(mode="json")
        if response.status == "failed":
            raise ValueError("结构化查证失败；不得将无效引用当作普通答案送裁判")
        # 不再从可读答案反推引用：ID以查询项为准，原文仅来自已校验的工具回填。
        by_id = {entry.id: entry for entry in response.evidence}
        refs = list(dict.fromkeys(ref for item in response.items for ref in item.evidence_ids))
        evidence = []
        for ref in refs:
            entry = by_id[ref]
            if entry.document_id != case.document_id:
                raise ValueError("结构化证据引用了其他文档")
            evidence.append(
                Evidence(
                    chunk_id=entry.chunk_id,
                    document_id=entry.document_id,
                    page=entry.page,
                    section_title=entry.section,
                    text=entry.quote,
                    source="review_validated_evidence",
                )
            )
        row["answer"] = response.answer
        row["validated_evidence"] = [entry.model_dump(mode="json") for entry in evidence]
        row["cited_evidence_ids"] = [entry.chunk_id for entry in evidence]
        row["cited_evidence_count"] = len(evidence)
        limit = _evidence_limit()
        row["judge_evidence_limit"] = limit
        row["judge_evidence_ids"] = [entry.chunk_id for entry in evidence[:limit]]
        row["judge_evidence_dropped"] = max(0, len(evidence) - limit)
        row["judge_evidence_text_truncated"] = sum(
            len(entry.text) > 3000 for entry in evidence[:limit]
        )
    except Exception as exc:
        row["agent_error"] = f"{type(exc).__name__}: {exc}"
    row["agent_seconds"] = round(monotonic() - started, 3)
    messages = trace.get("messages", [])
    # 工具候选池与程序回填的被引原文分开；这里只复用解码，不做答案文字匹配。
    from datasheet_agent.evaluation.agent import collected_evidence

    visible = collected_evidence(messages, case.document_id)
    row["retrieved_evidence"] = [entry.model_dump(mode="json") for entry in visible]
    row["retrieved_evidence_count"] = len(visible)
    row["messages"] = [message.model_dump(mode="json") for message in messages]
    row["tool_calls"] = [
        call
        for message in messages
        if isinstance(message, AIMessage)
        for call in message.tool_calls
    ]
    row["evidence_reads"] = trace.get("evidence_reads", [])
    if row["answer"]:
        started = monotonic()
        try:
            result = await judge.evaluate(
                case,
                Answer(
                    conclusion=row["answer"],
                    evidence=evidence,
                    confidence=AnswerConfidence.LOW,
                ),
            )
            row["judge"] = result.model_dump(mode="json")
            row["judge_status"] = "ok"
        except Exception as exc:
            row["judge_error"] = f"{type(exc).__name__}: {exc}"
            row["judge_status"] = "failed"
        row["judge_seconds"] = round(monotonic() - started, 3)
    return row
