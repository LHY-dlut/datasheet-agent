#!/usr/bin/env python3
"""Run the single-manual 3-case set with the production chat graph.

Why this exists: ``GoldenCase`` in schema 1.3 hard-codes
``document_id == "legacy:<datasheet_name>"``. The real knowledge-base ids are
``doc-<sha256[:32]>``, so the adapter YAML validates but cannot be pointed at
the real documents by the stock command alone. This bridge keeps the adapter
loadable by ``datasheet-agent-evaluate-chat`` and swaps in the real ids from
``metadata.document_ids`` before reusing the same ``evaluate_case`` and
``write_report`` implementation.

Usage:
    uv run python dataset/eval_20/run_single_manual_eval.py \
        --report reports/eval20/single_manual.json

    # Offline check: validate mappings without calling the model.
    uv run python dataset/eval_20/run_single_manual_eval.py --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from datasheet_agent.agent import chat
from datasheet_agent.config import get_settings
from datasheet_agent.evaluation.agent import evaluate_case, write_report
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge
from datasheet_agent.evaluation.loader import load_golden_dataset

DEFAULT_GOLDEN = Path(__file__).with_name("single_manual_3.eval_golden.yaml")
DEFAULT_AGENT_MODEL = "RCH_SYS_YJQ_GLM_5_3"
DEFAULT_JUDGE_MODEL = "RCH_SYS_YJQ_GLM_5"


def apply_model_defaults(agent_model: str, judge_model: str) -> None:
    """Environment wins over .env; keep this run comparable with run_eval.sh."""
    os.environ["DATASHEET_LLM_MODEL"] = agent_model
    os.environ["JUDGE_LLM_MODEL"] = judge_model
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_TOKENS", "16384")
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_RETRIES", "4")


def resolve_cases(golden: Path, split: str) -> tuple[list[Any], list[int]]:
    raw = yaml.safe_load(golden.read_text(encoding="utf-8"))
    mapping = raw["metadata"]["document_ids"]
    dataset = load_golden_dataset(golden)
    selected = [case for case in dataset.cases if case.split.value == split and case.runnable]
    skipped = [case.id for case in dataset.cases if not case.runnable]
    resolved = []
    for case in selected:
        ids = mapping.get(str(case.id)) or []
        if len(ids) != 1:
            raise SystemExit(
                f"case {case.id} needs exactly one document_id in metadata, got {ids}"
            )
        resolved.append(case.model_copy(update={"document_id": ids[0]}))
    return resolved, skipped


async def run(args: argparse.Namespace) -> None:
    cases, skipped = resolve_cases(args.golden, args.split)
    print(
        json.dumps(
            {
                "cases": [
                    {
                        "id": case.id,
                        "question_prefix": case.question[:40],
                        "document_id": case.document_id,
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

    apply_model_defaults(args.agent_model, args.judge_model)
    settings = get_settings()
    graph = await chat.create_graph()
    judge = OpenAICompatibleJudge.from_settings(settings)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "split": args.split,
        "model": settings.llm_model,
        "judge_model": judge.model,
        "golden": str(args.golden),
        "selected_ids": [case.id for case in cases],
        "skipped_ids": skipped,
        "cases": [],
    }
    semaphore = asyncio.Semaphore(args.concurrency)

    async def one(case: Any) -> None:
        async with semaphore:
            row = await evaluate_case(
                graph,
                judge,
                case,
                timeout=args.timeout,
                recursion_limit=args.recursion_limit,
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
        await judge.aclose()
        write_report(args.report, report)


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate single-manual cases with chat graph")
    parser.add_argument("--golden", type=Path, default=DEFAULT_GOLDEN)
    parser.add_argument("--report", type=Path, default=Path("reports/eval20/single_manual.json"))
    parser.add_argument("--split", default="test", choices=["tuning", "test"])
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=600)
    parser.add_argument("--recursion-limit", type=int, default=40)
    parser.add_argument("--agent-model", default=DEFAULT_AGENT_MODEL)
    parser.add_argument("--judge-model", default=DEFAULT_JUDGE_MODEL)
    parser.add_argument("--dry-run", action="store_true", help="validate mappings only")
    args = parser.parse_args()
    if args.concurrency < 1 or args.timeout <= 0 or args.recursion_limit < 1:
        parser.error("concurrency, timeout and recursion-limit must be positive")
    if not args.dry_run:
        args.report.parent.mkdir(parents=True, exist_ok=True)
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
