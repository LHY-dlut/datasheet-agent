#!/usr/bin/env python3
"""Run the multi-manual 17-case set through the review agent endpoint.

The stock ``datasheet-agent-evaluate-chat`` command injects exactly one
``document_id`` per case. These questions need 2-7 manuals, so this runner
posts the original question to ``POST /v1/datasheet-agent/ask``: the review
agent resolves every SRM candidate for the component code, reuses already
ingested documents, and returns a synthesized answer with chunk evidence.

The LLM Judge is the same implementation used by the golden-set evaluation.

Usage:
    uv run python dataset/eval_20/run_multi_manual_eval.py \
        --report reports/eval20/multi_manual.json

    # Offline check: validate the adapter without calling any service.
    uv run python dataset/eval_20/run_multi_manual_eval.py --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml

from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.agent import write_report
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge, judge_evidence_window
from datasheet_agent.evaluation.loader import load_golden_dataset

DEFAULT_GOLDEN = Path(__file__).with_name("multi_manual_17.eval_golden.yaml")
DEFAULT_AGENT_MODEL = "glm-5.3"
DEFAULT_JUDGE_MODEL = "glm-5"


def apply_judge_defaults(judge_model: str) -> None:
    """Only the local judge is configured here; the agent runs inside the server."""
    os.environ["JUDGE_LLM_MODEL"] = judge_model
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_TOKENS", "16384")
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_RETRIES", "4")


async def server_agent_model(client: httpx.AsyncClient) -> str | None:
    """Read the model the running 8001 app actually uses, from /health."""
    response = await client.get("/health")
    response.raise_for_status()
    payload = response.json()
    llm = (payload.get("services") or {}).get("llm") or {}
    capabilities = llm.get("capabilities") or {}
    return capabilities.get("model")


def metadata_of(golden: Path) -> dict[str, Any]:
    raw = yaml.safe_load(golden.read_text(encoding="utf-8"))
    return raw["metadata"]


def answer_from_payload(payload: dict[str, Any]) -> Answer:
    evidence = []
    for item in payload.get("evidence") or []:
        quote = str(item.get("quote") or "").strip()
        if not quote or not item.get("chunk_id") or not item.get("document_id"):
            continue
        evidence.append(
            Evidence(
                chunk_id=item["chunk_id"],
                document_id=item["document_id"],
                page=item.get("page"),
                section_title=item.get("section"),
                text=quote,
            )
        )
    answer = str(payload.get("answer") or "").strip()
    if not answer:
        raise ValueError("review response did not contain an answer")
    return Answer(
        conclusion=answer, evidence=evidence, warnings=payload.get("warnings") or [],
        confidence=AnswerConfidence.LOW,
    )


async def evaluate_case(
    client: httpx.AsyncClient,
    judge: OpenAICompatibleJudge,
    case: Any,
    meta: dict[str, Any],
    *,
    timeout: float,
) -> dict[str, Any]:
    started = time.monotonic()
    row: dict[str, Any] = {
        "id": case.id,
        "question_id": meta["question_id"],
        "document_id": case.document_id,
        "document_ids": meta["document_ids"],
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
    }
    payload: dict[str, Any] | None = None
    answer: Answer | None = None
    try:
        response = await asyncio.wait_for(
            client.post("/v1/datasheet-agent/ask", json={"question": case.question}),
            timeout=timeout,
        )
        response.raise_for_status()
        payload = response.json()
        row["answer"] = payload["answer"]
        row["review_status"] = payload.get("status")
        row["review_items"] = payload.get("items") or []
        row["warnings"] = payload.get("warnings") or []
        answer = answer_from_payload(payload)
        row["judge_evidence_window"] = judge_evidence_window(answer.evidence)[1]
        row["retrieved_evidence"] = [item.model_dump(mode="json") for item in answer.evidence]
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
    meta = metadata_of(args.golden)
    dataset = load_golden_dataset(args.golden)
    cases = [case for case in dataset.cases if case.split.value == args.split and case.runnable]
    skipped = [case.id for case in dataset.cases if not case.runnable]
    print(
        json.dumps(
            {
                "cases": [
                    {
                        "id": case.id,
                        "question_id": meta["cases"][str(case.id)]["question_id"],
                        "manual_count": meta["cases"][str(case.id)]["manual_count"],
                        "document_ids": meta["cases"][str(case.id)]["document_ids"],
                    }
                    for case in cases
                ],
                "skipped": skipped,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.dry_run:
        return

    apply_judge_defaults(args.judge_model)
    settings = get_settings()
    judge = OpenAICompatibleJudge.from_settings(settings)
    timeout = httpx.Timeout(args.timeout)
    try:
        async with httpx.AsyncClient(
            base_url=args.base_url.rstrip("/"), timeout=timeout
        ) as client:
            try:
                actual_model = await server_agent_model(client)
            except Exception as exc:
                raise SystemExit(f"无法读取 {args.base_url}/health 的模型：{exc}")
            if actual_model != args.agent_model and not args.allow_model_mismatch:
                raise SystemExit(
                    "服务端 agent 模型不一致："
                    f"实际={actual_model!r}，期望={args.agent_model!r}。"
                    "请用 DATASHEET_LLM_MODEL 重启 8001 服务，"
                    "或显式加 --allow-model-mismatch 记录偏差。"
                )
            report: dict[str, Any] = {
                "started_at": datetime.now(timezone.utc).isoformat(),
                "split": args.split,
                "model": actual_model or "unknown",
                "expected_agent_model": args.agent_model,
                "judge_model": judge.model,
                "golden": str(args.golden),
                "base_url": args.base_url,
                "concurrency": args.concurrency,
                "selected_ids": [case.id for case in cases],
                "skipped_ids": skipped,
                "cases": [],
            }
            semaphore = asyncio.Semaphore(args.concurrency)

            async def one(case: Any) -> None:
                async with semaphore:
                    row = await evaluate_case(
                        client,
                        judge,
                        case,
                        meta["cases"][str(case.id)],
                        timeout=args.timeout,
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
                await asyncio.gather(*(one(case) for case in cases))
            finally:
                write_report(args.report, report)
    finally:
        await judge.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate multi-manual cases via review API")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--report", type=Path, default=Path("reports/eval20/multi_manual.json"))
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--split", default="test", choices=["tuning", "test"])
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=900)
    parser.add_argument("--agent-model", default=DEFAULT_AGENT_MODEL)
    parser.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    parser.add_argument(
        "--allow-model-mismatch",
        action="store_true",
        help="记录服务端模型与期望值不一致，而不是直接失败",
    )
    parser.add_argument("--dry-run", action="store_true", help="validate adapter only")
    args = parser.parse_args()
    if args.concurrency < 1 or args.timeout <= 0:
        parser.error("concurrency and timeout must be positive")
    if not args.dry_run:
        args.report.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
