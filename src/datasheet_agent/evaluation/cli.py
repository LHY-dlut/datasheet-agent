import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import TypeAdapter

from datasheet_agent.config import get_settings
from datasheet_agent.evaluation.atomic import (
    load_atomic_dataset,
    validate_atomic_dataset,
    write_atomic_dataset,
)
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.metrics import evaluate_retrieval
from datasheet_agent.evaluation.models import (
    EvaluationSplit,
    GoldenDataset,
    RetrievalExperimentConfig,
    RetrievalPrediction,
)
from datasheet_agent.evaluation.runner import (
    AtomicOnlineEvaluationReport,
    HttpEvaluationGateway,
    OnlineEvaluationReport,
    OnlineRunConfig,
    load_evidence_map,
    run_atomic_online_evaluation,
    run_online_evaluation,
    write_atomic_online_report,
    write_online_report,
)
from datasheet_agent.retrieval import RetrievalMode


def _load_prediction_data(path: Path) -> Any:
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    return raw["cases"] if isinstance(raw, dict) and "cases" in raw else raw


def run() -> None:
    parser = argparse.ArgumentParser(description="Evaluate datasheet QA golden-set results")
    parser.add_argument("--golden", type=Path, required=True)
    parser.add_argument(
        "--generate-atomic",
        type=Path,
        help="Deterministically derive atomic_retrieval.yaml from reviewed retrieval_requirements",
    )
    parser.add_argument(
        "--atomic",
        type=Path,
        help="Validate an existing derived atomic benchmark (requires --evidence-map)",
    )
    parser.add_argument("--retrieval-results", type=Path)
    parser.add_argument(
        "--answer-results",
        type=Path,
        help="Retired rule-scoring input; use --online-url --answers with an LLM Judge",
    )
    parser.add_argument("--split", choices=[item.value for item in EvaluationSplit])
    parser.add_argument("--online-url", help="Run cases against a running datasheet-agent API")
    parser.add_argument("--evidence-map", type=Path, help="Stable evidence_id to chunk_id map")
    parser.add_argument(
        "--modes",
        default=RetrievalMode.HYBRID.value,
        help="Comma-separated retrieval modes: bm25,vector,hybrid",
    )
    parser.add_argument("--rerank", action="store_true", help="Measure post-rerank candidates")
    parser.add_argument("--answers", action="store_true", help="Also run /v1/ask and score answers")
    parser.add_argument("--candidate-limit", type=int, default=50)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--report-json", type=Path)
    parser.add_argument("--report-markdown", type=Path)
    parser.add_argument(
        "--index-version",
        help="Operator-supplied physical index/build identifier for remote runs; "
        "recorded verbatim, not as a content hash",
    )
    parser.add_argument(
        "--experiment-config",
        type=Path,
        help="JSON file with an auditable retrieval experiment snapshot "
        "(RetrievalExperimentConfig); values must match the evaluated service",
    )
    args = parser.parse_args()

    if args.answer_results:
        parser.error(
            "--answer-results rule scoring has been retired; use --online-url --answers "
            "with JUDGE_LLM_MODEL"
        )

    dataset = load_golden_dataset(args.golden)
    if args.generate_atomic:
        generated = write_atomic_dataset(dataset, args.golden, args.generate_atomic)
        print(
            json.dumps(
                {"atomic_cases": len(generated.cases), "path": str(args.generate_atomic)},
                ensure_ascii=False,
            )
        )
        return
    if args.atomic:
        if not args.evidence_map:
            parser.error("--atomic requires --evidence-map")
        validate_atomic_dataset(
            dataset,
            load_evidence_map(args.evidence_map),
            load_atomic_dataset(args.atomic),
            args.golden,
        )
    split = EvaluationSplit(args.split) if args.split else None
    if args.online_url:
        if not args.evidence_map:
            parser.error("--online-url requires --evidence-map")
        if args.retrieval_results or args.answer_results:
            parser.error("--online-url cannot be combined with offline result files")
        if args.atomic and args.answers:
            parser.error("atomic online evaluation does not call /v1/ask; remove --answers")
        # Atomic online reports MUST be persisted as a paired JSON/Markdown
        # artifact; the stdout JSON stays for quick inspection.
        if args.atomic and (args.report_json is None or args.report_markdown is None):
            parser.error(
                "--atomic with --online-url requires both --report-json and --report-markdown"
            )
        try:
            modes = [
                RetrievalMode(value.strip()) for value in args.modes.split(",") if value.strip()
            ]
        except ValueError as exc:
            parser.error(f"invalid --modes: {exc}")
        if not modes:
            parser.error("--modes must include at least one retrieval mode")
        experiment = None
        if args.experiment_config:
            try:
                experiment = RetrievalExperimentConfig.model_validate(
                    json.loads(args.experiment_config.read_text(encoding="utf-8"))
                )
            except (OSError, ValueError) as exc:
                parser.error(f"--experiment-config could not be loaded: {exc}")
        config = OnlineRunConfig(
            modes=modes,
            rerank=args.rerank,
            include_answers=args.answers,
            candidate_limit=args.candidate_limit,
            concurrency=args.concurrency,
            index_version=args.index_version,
            experiment=experiment,
        )
        report: AtomicOnlineEvaluationReport | OnlineEvaluationReport
        if args.atomic:
            report = asyncio.run(
                _run_atomic_online(args.atomic, args.evidence_map, args.online_url, config, split)
            )
        else:
            report = asyncio.run(
                _run_online(dataset, args.evidence_map, args.online_url, config, split)
            )
        online_output = report.model_dump(mode="json")
        if isinstance(report, OnlineEvaluationReport):
            if args.report_json and args.report_markdown:
                write_online_report(report, args.report_json, args.report_markdown)
            elif args.report_json or args.report_markdown:
                parser.error("--report-json and --report-markdown must be supplied together")
        else:
            # Atomic online runs always write both files; the path check above
            # guarantees both arguments are present.
            assert args.report_json is not None and args.report_markdown is not None
            write_atomic_online_report(report, args.report_json, args.report_markdown)
        print(json.dumps(online_output, ensure_ascii=False, indent=2))
        return
    output: dict[str, object] = {
        "golden_cases": len(dataset.cases),
        "runnable_cases": sum(case.runnable for case in dataset.cases),
    }
    if args.retrieval_results:
        retrieval_predictions = TypeAdapter(list[RetrievalPrediction]).validate_python(
            _load_prediction_data(args.retrieval_results)
        )
        output["retrieval"] = evaluate_retrieval(dataset, retrieval_predictions, split).model_dump()
    print(json.dumps(output, ensure_ascii=False, indent=2))


async def _run_online(
    dataset: GoldenDataset,
    evidence_map_path: Path,
    online_url: str,
    config: OnlineRunConfig,
    split: EvaluationSplit | None,
) -> OnlineEvaluationReport:
    gateway = HttpEvaluationGateway(online_url)
    judge = None
    try:
        if config.include_answers:
            judge = OpenAICompatibleJudge.from_settings(get_settings())
        return await run_online_evaluation(
            dataset,
            load_evidence_map(evidence_map_path),
            gateway,
            config,
            split,
            judge,
        )
    finally:
        await gateway.aclose()
        if judge is not None:
            await judge.aclose()


async def _run_atomic_online(
    atomic_path: Path,
    evidence_map_path: Path,
    online_url: str,
    config: OnlineRunConfig,
    split: EvaluationSplit | None,
) -> AtomicOnlineEvaluationReport:
    gateway = HttpEvaluationGateway(online_url)
    try:
        return await run_atomic_online_evaluation(
            load_atomic_dataset(atomic_path),
            load_evidence_map(evidence_map_path),
            gateway,
            config,
            split,
        )
    finally:
        await gateway.aclose()


if __name__ == "__main__":
    run()
