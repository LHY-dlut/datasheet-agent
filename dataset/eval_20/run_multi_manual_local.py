#!/usr/bin/env python3
"""Evaluate multi-manual cases with the review graph and local ingested PDFs.

The stock review endpoint resolves manuals through SRM. Without coclaw
credentials / local SSO that step fails, even though all 54 PDFs are already
ingested and SHA-256-verified. This runner injects the known documents into the
same review graph, so the investigate/aggregate/finalize behaviour is unchanged
and the LLM Judge is identical to the other evaluation paths.

Usage:
    uv run --frozen python dataset/eval_20/run_multi_manual_local.py --dry-run
    uv run --frozen python dataset/eval_20/run_multi_manual_local.py \
        --report reports/eval20/multi_manual.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastmcp.client.transports import StreamableHttpTransport
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter

from datasheet_agent.agent import review
from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.agent import write_report
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge, judge_evidence_window
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.observability import configure_logging, request_id_context, trace_stage

SOURCE = Path(__file__).with_name("multi_manual_17.yaml")
DEFAULT_GOLDEN = Path(__file__).with_name("multi_manual_17.eval_golden.yaml")
DEFAULT_AGENT_MODEL = "glm-5.3"
DEFAULT_JUDGE_MODEL = "glm-5"


class LocalReviewRuntime(review.ReviewRuntime):
    """Review runtime whose document preparation is supplied, not resolved via SRM."""

    def __init__(self, *args: Any, documents: list[dict[str, Any]], **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._documents = documents

    async def prepare(self, state: Any) -> dict[str, Any]:
        return {
            "documents": self._documents,
            "warnings": [],
            "preparation_failed": False,
        }


def source_by_question(path: Path) -> dict[str, dict[str, Any]]:
    records = yaml.safe_load(path.read_text(encoding="utf-8"))
    by_id = {record["question_id"]: record for record in records}
    if len(by_id) != len(records):
        raise ValueError(f"duplicate question_id in {path}")
    return by_id


def load_remap(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("remap") or {}


def documents_for(
    record: dict[str, Any], remap: dict[str, str]
) -> list[dict[str, Any]]:
    """根据原始记录和入库映射选择本次评测的 PDF 与 DOCX。"""
    documents: dict[str, dict[str, Any]] = {}
    for item in record["document_answers"]:
        rel = item["attachment_path"]
        file_name = rel.rsplit("/", 1)[-1]
        if not file_name.lower().endswith((".pdf", ".docx")):
            continue
        sha_dir = rel.split("/")[2]
        original_id = "doc-" + sha_dir[:32]
        doc_id = remap.get(original_id, original_id)
        # 公开手册可能同时覆盖两个原附件。按实际入库 ID 查证一次，每个源型号和文件名仍参与查证。
        document = documents.setdefault(
            doc_id, {"document_id": doc_id, "file_name": file_name, "sources": []}
        )
        for source in item.get("sources") or []:
            provenance = {
                "file_name": file_name,
                "brand_style": source.get("brand_style") or "",
                "item_uuid": source.get("item_uuid") or "",
                "material_code": source.get("item_no") or "",
            }
            if provenance not in document["sources"]:
                document["sources"].append(provenance)
    return list(documents.values())


async def document_status(
    client: httpx.AsyncClient, document_id: str
) -> tuple[str | None, str | None]:
    response = await client.get(f"/v1/documents/{document_id}")
    if response.status_code == 404:
        return None, "not ingested"
    response.raise_for_status()
    payload = response.json()
    return payload["status"], payload.get("error")


def answer_from_response(response: Any) -> Answer:
    evidence = [
        Evidence(
            chunk_id=item.chunk_id,
            document_id=item.document_id,
            page=item.page,
            section_title=item.section,
            text=item.quote,
        )
        for item in response.evidence
    ]
    return Answer(
        conclusion=response.answer, evidence=evidence, warnings=response.warnings,
        confidence=AnswerConfidence.LOW,
    )


async def build_runtime(
    settings: Any, documents: list[dict[str, Any]]
) -> review.ReviewRuntime:
    trace_id = request_id_context.get()
    target: Any = (
        StreamableHttpTransport(
            str(settings.agent_mcp_url), headers={"X-Request-ID": trace_id} if trace_id else None
        )
        if settings.agent_mcp_url
        else {
            "mcpServers": {
                "datasheet": {"command": "uv", "args": ["run", "--frozen", "datasheet-agent-mcp"]}
            }
        }
    )
    async with MCPAdapter(target) as adapter:
        tools = await adapter.list_tools()
    model = init_chat_model(
        model=settings.llm_model,
        model_provider="openai",
        base_url=str(settings.llm_url).rstrip("/"),
        api_key=settings.llm_api_key.get_secret_value()
        if settings.llm_api_key
        else "not-configured",
        max_tokens=settings.llm_max_tokens,
        timeout=settings.llm_request_timeout_seconds,
        max_retries=0,
        extra_body=settings.llm_extra_body,
    )
    return LocalReviewRuntime(
        settings,
        model,
        {tool.name: tool for tool in tools},
        documents=documents,
    )


async def run_case(
    settings: Any,
    judge: OpenAICompatibleJudge | None,
    case: Any,
    record: dict[str, Any],
    documents: list[dict[str, Any]],
    missing: list[str],
    *,
    expected_ids: list[str],
    timeout: float,
) -> dict[str, Any]:
    started = time.monotonic()
    row: dict[str, Any] = {
        "id": case.id,
        "question_id": record["question_id"],
        "trace_id": request_id_context.get(),
        "document_id": case.document_id,
        "document_ids": [item["document_id"] for item in documents],
        "expected_document_ids": expected_ids,
        "question": case.question,
        "category": case.category.value,
        "answer": None,
        "review_status": None,
        "review_items": [],
        "warnings": [],
        "judge": None,
        "agent_error": None,
        "judge_error": None,
        "messages": None,
        "tool_calls": None,
        "retrieved_evidence": [],
        "missing_documents": missing,
    }
    if not documents:
        row.update(agent_error="没有已就绪的手册", agent_seconds=0, review_status="failed")
        return row
    assert judge is not None
    answer: Answer | None = None
    try:
        with trace_stage("eval.review.build"):
            runtime = await build_runtime(settings, documents)
        graph = runtime.graph()
        result = await asyncio.wait_for(
            graph.ainvoke(
                {
                    "question": case.question,
                    "component_code": record["material_code"],
                    "deadline": time.monotonic() + timeout,
                },
                config={"recursion_limit": settings.review_max_tool_calls * 4 + 10},
            ),
            timeout=timeout + 30,
        )
        response = result.get("response")
        if response is None:
            raise ValueError("review graph did not return a response")
        row["answer"] = response.answer
        row["review_status"] = response.status
        row["review_items"] = [item.model_dump(mode="json") for item in response.items]
        row["warnings"] = response.warnings
        answer = answer_from_response(response)
        if missing:
            warnings = [*answer.warnings, *(f"评测准备未覆盖：{doc}" for doc in missing)]
            answer = answer.model_copy(update={"warnings": warnings})
            row["warnings"] = warnings
        row["judge_evidence_window"] = judge_evidence_window(answer.evidence)[1]
        row["retrieved_evidence"] = [
            item.model_dump(mode="json") for item in answer.evidence
        ]
    except Exception as exc:
        row["agent_error"] = f"{type(exc).__name__}: {exc}"
    row["agent_seconds"] = round(time.monotonic() - started, 3)

    if answer is not None:
        started = time.monotonic()
        try:
            with trace_stage("eval.judge"):
                result = await judge.evaluate(case, answer)
            row["judge"] = result.model_dump(mode="json")
        except Exception as exc:
            row["judge_error"] = f"{type(exc).__name__}: {exc}"
        row["judge_seconds"] = round(time.monotonic() - started, 3)
    return row


async def run(args: argparse.Namespace) -> None:
    os.environ.setdefault("DATASHEET_LLM_MODEL", args.agent_model)
    os.environ.setdefault("JUDGE_LLM_MODEL", args.judge_model)
    os.environ["DATASHEET_REVIEW_TIMEOUT_SECONDS"] = str(args.review_timeout)
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_TOKENS", "16384")
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_RETRIES", "4")

    raw = yaml.safe_load(args.golden.read_text(encoding="utf-8"))
    meta = raw["metadata"]["cases"]
    dataset = load_golden_dataset(args.golden)
    if args.case_ids:
        dataset = dataset.model_copy(
            update={"cases": [case for case in dataset.cases if case.id in set(args.case_ids)]}
        )
    if args.case_ids and set(args.case_ids) != {case.id for case in dataset.cases}:
        raise SystemExit("case-ids 包含此黄金集中不存在的题号")
    source = source_by_question(args.source)
    remap = load_remap(args.document_map)

    prepared: list[tuple[Any, dict[str, Any], list[dict[str, Any]], list[str], list[str]]] = []
    async with httpx.AsyncClient(
        base_url=args.base_url.rstrip("/"), timeout=httpx.Timeout(30)
    ) as client:
        for case in dataset.cases:
            qid = meta[str(case.id)]["question_id"]
            record = source.get(qid)
            if (
                record is None or record["question"] != case.question
                or record["material_code"] != case.material_code
            ):
                raise SystemExit(f"题目 {qid} 的源记录与黄金集不匹配")
            documents = documents_for(record, remap)
            gold_ids = raw["metadata"]["document_ids"][str(case.id)]
            expected_ids = list(dict.fromkeys(remap.get(doc_id, doc_id) for doc_id in gold_ids))
            if set(expected_ids) != {d["document_id"] for d in documents}:
                raise SystemExit(f"题目 {qid} 的源手册与黄金集不匹配")
            ready_documents = []
            missing: list[str] = []
            for document in documents:
                try:
                    status, error = await document_status(client, document["document_id"])
                except httpx.HTTPError as exc:
                    status, error = None, type(exc).__name__
                if status == "ready":
                    ready_documents.append(document)
                else:
                    missing.append(
                        f"{document['document_id']}: {status or error}"
                    )
            # 保留无可用手册的题目和部分就绪时的预期手册，分母固定为用户选择的全部题。
            prepared.append((case, record, ready_documents, missing, expected_ids))

    print(
        json.dumps(
            {
                "cases": [
                    {
                        "id": case.id,
                        "question_id": record["question_id"],
                        "documents": [item["file_name"] for item in documents],
                        "missing": missing,
                    }
                    for case, record, documents, missing, _ in prepared
                ],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.dry_run:
        return

    settings = get_settings()
    trace_file = settings.storage_root / "traces.jsonl" if settings.trace_enabled else None
    configure_logging(settings.log_level, trace_file)
    judge = (
        OpenAICompatibleJudge.from_settings(settings)
        if any(ready for _, _, ready, _, _ in prepared) else None
    )
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "split": "test",
        "model": settings.llm_model,
        "judge_model": judge.model if judge else settings.judge_llm_model,
        "golden": str(args.golden),
        "base_url": args.base_url,
        "concurrency": args.concurrency,
        "trace_file": str(trace_file.resolve()) if trace_file else None,
        "review_timeout_seconds": args.review_timeout,
        "review_document_concurrency": settings.review_document_concurrency,
        "review_synthesis_enabled": settings.review_synthesis_enabled,
        "review_synthesis_reserve_seconds": settings.review_synthesis_reserve_seconds,
        "selected_ids": [case.id for case in dataset.cases],
        "skipped_ids": [case.id for case, _, ready, _, _ in prepared if not ready],
        "skip_reasons": {case.id: missing for case, _, ready, missing, _ in prepared if not ready},
        "cases": [],
    }
    semaphore = asyncio.Semaphore(args.concurrency)

    async def one(
        case: Any,
        record: dict[str, Any],
        documents: list[dict[str, Any]],
        missing: list[str],
        expected_ids: list[str],
    ) -> None:
        async with semaphore:
            # 同一题的 Agent、MCP 和裁判共用请求 ID。异常或取消后恢复调用方上下文。
            token = request_id_context.set(uuid.uuid4().hex)
            try:
                row = await run_case(
                    settings,
                    judge,
                    case,
                    record,
                    documents,
                    missing,
                    expected_ids=expected_ids,
                    timeout=args.review_timeout,
                )
            finally:
                request_id_context.reset(token)
            row["original_document_ids"] = raw["metadata"]["document_ids"][str(case.id)]
            report["cases"].append(row)
            report["cases"].sort(key=lambda item: item["id"])
            write_report(args.report, report)
            print(
                json.dumps(
                    {
                        "id": case.id,
                        "verdict": row["judge"]["verdict"] if row["judge"] else "error",
                        "seconds": row["agent_seconds"],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )

    try:
        await asyncio.gather(*(one(*item) for item in prepared))
    finally:
        if judge is not None:
            await judge.aclose()
        write_report(args.report, report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate multi-manual cases with local documents")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--report", type=Path, default=Path("reports/eval20/multi_manual.json"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--review-timeout", type=float, default=900)
    parser.add_argument("--case-ids", type=int, nargs="+")
    parser.add_argument(
        "--document-map",
        type=Path,
        default=Path(__file__).with_name("local_document_map.json"),
        help="ingestion output containing remap for decrypted PDFs",
    )
    parser.add_argument("--agent-model", default=DEFAULT_AGENT_MODEL)
    parser.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.concurrency < 1 or args.review_timeout <= 0:
        parser.error("concurrency and review-timeout must be positive")
    if not args.dry_run:
        args.report.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
