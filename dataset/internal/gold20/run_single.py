"""内部单册评测：默认只检查审核/映射；--probe查就绪，--run才会调用真实模型。"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import yaml

from datasheet_agent.agent import chat
from datasheet_agent.config import get_settings
from datasheet_agent.evaluation.agent import _code_fingerprint, evaluate_case, write_report
from datasheet_agent.evaluation.internal_split import reviewed_case, source_digest
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge


async def run(args: argparse.Namespace) -> None:
    raw = args.candidates.read_bytes()
    candidates = yaml.safe_load(raw)
    reviews = json.loads(args.reviews.read_text(encoding="utf-8")) if args.reviews else {}
    remap = json.loads(args.document_map.read_text(encoding="utf-8")) if args.document_map else {}
    ids = {c["child_id"] for c in candidates["cases"]}
    if set(reviews) - ids:
        raise ValueError("reviews contain unknown child IDs")
    prepared = []
    for child in candidates["cases"]:
        review = reviews.get(child["child_id"])
        case = reviewed_case(child, review) if review is not None else None
        actual_id = remap.get(child["expected_document_id"], child["expected_document_id"])
        prepared.append((child, case, actual_id, "not_probed" if case else "review_pending"))
    if args.probe or args.run:
        async with httpx.AsyncClient(base_url=args.base_url, timeout=30) as client:
            probed = []
            for child, case, doc, status in prepared:
                if case:
                    try:
                        response = await client.get(f"/v1/documents/{doc}")
                        response.raise_for_status()
                        status = response.json()["status"]
                    except (httpx.HTTPError, ValueError, KeyError) as exc:
                        status = "probe_failed:" + type(exc).__name__
                probed.append((child, case, doc, status))
            prepared = probed
    summary: dict[str, Any] = {
        "selected": len(prepared),
        "reviewed": sum(case is not None for _, case, _, _ in prepared),
        "ready": sum(status == "ready" for _, _, _, status in prepared),
        "model_calls": "enabled" if args.run else 0,
        "reference_review_counts": {
            kind: sum(
                case is not None and case.source_review.status.value == kind
                for _, case, _, _ in prepared
            )
            for kind in ("ai_verified", "human_verified")
        },
        "cases": [
            {
                "child_id": child["child_id"],
                "parent_id": child["parent_id"],
                "document_id": doc,
                "status": status,
            }
            for child, _, doc, status in prepared
        ],
    }
    if not args.run:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return
    if not any(status == "ready" for _, _, _, status in prepared):
        raise ValueError("no reviewed and ready cases; no model calls were submitted")
    if not args.report:
        raise ValueError("--run requires a new --report path")
    if args.report.exists():
        raise ValueError("report exists; use a new path to preserve earlier results")
    settings = get_settings()
    graph = await chat.build_graph(settings)
    judge = OpenAICompatibleJudge.from_settings(settings)
    report: dict[str, Any] = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "run_type": "original_eval",
        "scope": "internal_single_manual_closed_document",
        "split": "test",
        "model": settings.llm_model,
        "judge_model": judge.model,
        "code_fingerprint": _code_fingerprint(),
        "system_prompt": chat.system_prompt(),
        "prompt_sha256": source_digest(chat.system_prompt().encode()),
        "review_timeout_seconds": args.timeout,
        "concurrency": 1,
        "runtime_config": {
            name: value
            for name, value in settings.model_dump(mode="json").items()
            if name.startswith(
                ("retrieval_", "rerank_top", "rerank_raw", "llm_max", "llm_request", "judge_llm_")
            )
            and "key" not in name
        },
        "candidate_sha256": source_digest(raw),
        "source_sha256": candidates["metadata"]["source_sha256"],
        "review_sha256": source_digest(args.reviews.read_bytes()),
        "reference_review_counts": summary["reference_review_counts"],
        "benchmark_status": (
            "exploratory_ai_reviewed"
            if summary["reference_review_counts"]["ai_verified"]
            else "human_reviewed_subset"
        ),
        "document_map": remap,
        "selected_ids": [child["id"] for child, _, _, _ in prepared],
        "skipped_ids": [child["id"] for child, _, _, status in prepared if status != "ready"],
        "cases": [],
    }
    try:
        # 首轮串行运行，先辨别单册事实错误，避免引入题间并发和配额争抢。
        for child, case, doc, status in prepared:
            if status == "ready":
                assert case is not None
                actual = case.model_copy(update={"document_id": doc})
                row = await evaluate_case(
                    graph, judge, actual, timeout=args.timeout, recursion_limit=40
                )
            else:
                row = {
                    "id": child["id"],
                    "document_id": doc,
                    "category": case.category.value if case else "unreviewed",
                    "answer": None,
                    "judge": None,
                    "agent_error": "未运行：" + status,
                    "judge_error": None,
                    "agent_seconds": None,
                    "tool_calls": [],
                }
            row.update(
                {
                    "child_id": child["child_id"],
                    "parent_id": child["parent_id"],
                    "source_state": status,
                    "reference_source": "per_manual_answer",
                    "source_review": case.source_review.model_dump(mode="json") if case else None,
                }
            )
            report["cases"].append(row)
            write_report(args.report, report)
    finally:
        await judge.aclose()
        write_report(args.report, report)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candidates", type=Path, default=Path(__file__).with_name("manual_candidates.yaml")
    )
    parser.add_argument("--reviews", type=Path, help="显式逐题审核JSON；未审核题保持固定分母并跳过")
    parser.add_argument("--document-map", type=Path, help="原doc-ID到实际doc-ID的JSON映射")
    parser.add_argument("--base-url", default="http://127.0.0.1:8001")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--timeout", type=float, default=300)
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("timeout must be positive")
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
