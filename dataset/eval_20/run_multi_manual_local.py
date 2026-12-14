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
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml
from langchain.chat_models import init_chat_model
from langchain.mcp import MCPAdapter

from datasheet_agent.agent import review
from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.agent import write_report
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge
from datasheet_agent.evaluation.loader import load_golden_dataset

SOURCE = Path("/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml")
DEFAULT_GOLDEN = Path(__file__).with_name("multi_manual_17.eval_golden.yaml")
DEFAULT_AGENT_MODEL = "RCH_SYS_YJQ_GLM_5_3"
DEFAULT_JUDGE_MODEL = "RCH_SYS_YJQ_GLM_5"
CODE_RE = re.compile(r"(?<!\d)([0-9]{12})(?!\d)")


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


def source_by_question() -> dict[str, dict[str, Any]]:
    records = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    return {record["question_id"]: record for record in records}


def load_remap(path: Path | None) -> dict[str, str]:
    if path is None or not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("remap") or {}


def documents_for(
    record: dict[str, Any], remap: dict[str, str]
) -> list[dict[str, Any]]:
    """Build review documents from the source record, PDFs only."""
    documents = []
    for item in record["document_answers"]:
        rel = item["attachment_path"]
        file_name = rel.rsplit("/", 1)[-1]
        if not file_name.lower().endswith((".pdf", ".docx")):
            continue
        sha_dir = rel.split("/")[2]
        sources = [
            {
                "file_name": file_name,
                "brand_style": source.get("brand_style") or "",
                "item_uuid": source.get("item_uuid") or "",
                "material_code": source.get("item_no") or "",
            }
            for source in item.get("sources") or []
        ]
        original_id = "doc-" + sha_dir[:32]
        documents.append(
            {
                "document_id": remap.get(original_id, original_id),
                "file_name": file_name,
                "sources": sources,
            }
        )
    return documents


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
    return Answer(conclusion=response.answer, evidence=evidence, confidence=AnswerConfidence.LOW)


async def build_runtime(
    settings: Any, documents: list[dict[str, Any]]
) -> review.ReviewRuntime:
    target: Any = (
        str(settings.agent_mcp_url)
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
        extra_body={"reasoning_split": True},
    )
    return LocalReviewRuntime(
        settings,
        model,
        {tool.name: tool for tool in tools},
        documents=documents,
    )


async def run_case(
    settings: Any,
    judge: OpenAICompatibleJudge,
    case: Any,
    record: dict[str, Any],
    documents: list[dict[str, Any]],
    missing: list[str],
    *,
    timeout: float,
) -> dict[str, Any]:
    started = time.monotonic()
    row: dict[str, Any] = {
        "id": case.id,
        "question_id": record["question_id"],
        "document_id": case.document_id,
        "document_ids": [item["document_id"] for item in documents],
        "question": case.question,
        "category": case.category.value,
        "answer": None,
        "review_status": None,
        "review_items": [],
        "warnings": [],
        "judge": None,
        "agent_error": None,
        "judge_error": None,
        "messages": [],
        "tool_calls": [],
        "retrieved_evidence": [],
        "missing_documents": missing,
    }
    answer: Answer | None = None
    try:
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
        row["retrieved_evidence"] = [
            item.model_dump(mode="json") for item in answer.evidence
        ]
    except Exception as exc:
        row["agent_error"] = f"{type(exc).__name__}: {exc}"
    row["agent_seconds"] = round(time.monotonic() - started, 3)

    if answer is not None:
        started = time.monotonic()
        try:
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
    source = source_by_question()
    remap = load_remap(args.document_map)

    prepared: list[tuple[Any, dict[str, Any], list[dict[str, Any]], list[str]]] = []
    skipped: list[int] = []
    skip_reasons: dict[int, str] = {}
    async with httpx.AsyncClient(
        base_url=args.base_url.rstrip("/"), timeout=httpx.Timeout(30)
    ) as client:
        for case in dataset.cases:
            record = source[meta[str(case.id)]["question_id"]]
            documents = documents_for(record, remap)
            if not documents:
                skipped.append(case.id)
                skip_reasons[case.id] = "no ingestible PDF (DOCX-only)"
                continue
            ready_documents = []
            missing: list[str] = []
            for document in documents:
                status, error = await document_status(client, document["document_id"])
                if status == "ready":
                    ready_documents.append(document)
                else:
                    missing.append(
                        f"{document['document_id']}: {status or error}"
                    )
            if not ready_documents:
                skipped.append(case.id)
                skip_reasons[case.id] = "; ".join(missing)
                continue
            prepared.append((case, record, ready_documents, missing))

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
                    for case, record, documents, missing in prepared
                ],
                "skipped": skip_reasons,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.dry_run:
        return

    settings = get_settings()
    judge = OpenAICompatibleJudge.from_settings(settings)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "split": "test",
        "model": settings.llm_model,
        "judge_model": judge.model,
        "golden": str(args.golden),
        "base_url": args.base_url,
        "concurrency": args.concurrency,
        "selected_ids": [case.id for case, _, _, _ in prepared],
        "skipped_ids": skipped,
        "cases": [],
    }
    semaphore = asyncio.Semaphore(args.concurrency)

    async def one(
        case: Any,
        record: dict[str, Any],
        documents: list[dict[str, Any]],
        missing: list[str],
    ) -> None:
        async with semaphore:
            row = await run_case(
                settings,
                judge,
                case,
                record,
                documents,
                missing,
                timeout=args.review_timeout,
            )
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
        await judge.aclose()
        write_report(args.report, report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate multi-manual cases with local documents")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--report", type=Path, default=Path("reports/eval20/multi_manual.json"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--review-timeout", type=float, default=900)
    parser.add_argument("--case-ids", type=int, nargs="+")
    parser.add_argument(
        "--document-map",
        type=Path,
        default=Path("dataset/eval_20/local_document_ids_multi.json"),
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
