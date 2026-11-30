"""对已保存评测报告中 judge 失败的题，用相同答案补跑裁判并合并报告。

复用 evaluate-chat 的 write_report 输出格式；补跑结果记入 judge_recovery。
用法: uv run python dataset/external/datasheet-rag/rejudge_failed.py \
        --report reports/agent/external-datasheet-rag-golden-test.json \
        --judge-tokens 16384 [--attempts 8]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path

from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence, Evidence
from datasheet_agent.evaluation.agent import write_report
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge, aggregate_judgments
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import JudgeResult


def load_report(path: Path) -> dict:
    with path.open(encoding="utf-8") as stream:
        text = stream.read()
    return json.JSONDecoder().raw_decode(text)[0]


def cited_from_row(row: dict) -> list[Evidence]:
    answer = row["answer"] or ""
    cited = []
    for item in row["retrieved_evidence"]:
        if item["chunk_id"] in answer or (
            item.get("section_title") and item["section_title"] in answer
        ):
            cited.append(
                Evidence(
                    chunk_id=item["chunk_id"],
                    document_id=item["document_id"],
                    text=item["text"],
                    page=item.get("page"),
                    section_title=item.get("section_title"),
                )
            )
    return cited


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--judge-tokens", type=int, default=16384)
    parser.add_argument("--attempts", type=int, default=8)
    parser.add_argument("--judge-model", help="覆盖裁判模型（如原模型欠费）")
    args = parser.parse_args()

    report = load_report(args.report)
    initial_metrics = report.get("metrics")
    golden_path = Path("dataset/external/datasheet-rag/eval_golden.yaml")
    dataset = load_golden_dataset(golden_path)
    settings = get_settings()
    judge = OpenAICompatibleJudge.from_settings(settings)
    if args.judge_model:
        judge.model = args.judge_model
    judge._max_tokens = args.judge_tokens
    judge._max_retries = args.attempts - 1

    recovered: dict[int, dict] = {}
    still_failed: list[int] = []
    try:
        for row in report["cases"]:
            if row.get("judge") or not row.get("answer"):
                continue
            case = next(c for c in dataset.cases if c.id == row["id"])
            answer = Answer(
                conclusion=row["answer"],
                evidence=cited_from_row(row),
                confidence=AnswerConfidence.LOW,
            )
            judged = None
            for attempt in range(args.attempts):
                try:
                    judged = await judge.evaluate(case, answer)
                    break
                except Exception as exc:
                    print(
                        f"case {row['id']} attempt {attempt}: "
                        f"{type(exc).__name__}: {str(exc)[:120]}",
                        flush=True,
                    )
                    await asyncio.sleep(20)
            if judged is None:
                still_failed.append(row["id"])
                print(f"case {row['id']}: judge still failing", flush=True)
                continue
            recovered[row["id"]] = judged.model_dump(mode="json")
            print(f"case {row['id']}: recovered verdict={judged.verdict}", flush=True)
    finally:
        await judge.aclose()

    for row in report["cases"]:
        if row["id"] in recovered:
            row["judge"] = recovered[row["id"]]
            row["judge_error"] = None
            row["judge_recovery"] = True

    rows = report["cases"]
    judgments = [JudgeResult.model_validate(r["judge"]) for r in rows if r["judge"]]
    report["metrics"] = aggregate_judgments(judgments, attempted_cases=len(rows)).model_dump(
        mode="json"
    )
    report["judge_recovery"] = {
        "recovered_ids": sorted(recovered),
        "still_failed_ids": sorted(still_failed),
        "judge_max_tokens": args.judge_tokens,
        "recovered_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    if initial_metrics is not None:
        report["initial_metrics"] = initial_metrics
        passed = initial_metrics.get("passed_cases")
        total = initial_metrics.get("evaluated_cases")
        if total:
            report["initial_pass_rate_all_attempted"] = passed / len(rows)
    report["agent_completed"] = sum(r["answer"] is not None for r in rows)
    report["pass_rate_all_attempted"] = (
        sum(r["judge"] is not None and r["judge"]["verdict"] == "pass" for r in rows) / len(rows)
        if rows
        else 0
    )
    write_report(args.report, report)
    print(f"merged into {args.report}; recovered={sorted(recovered)} failed={sorted(still_failed)}")
    return 0


if __name__ == "__main__":
    asyncio.run(main())
