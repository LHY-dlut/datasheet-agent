#!/usr/bin/env python3
"""Compute completeness-aware metrics from existing eval20 reports.

`pass_rate` alone overstates quality because a case can pass while some
manuals failed investigation.  This script keeps the raw reports immutable and
adds a separate, reproducible metrics artifact.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MULTI = ROOT / "reports/eval20/multi_manual.json"
SINGLE = ROOT / "reports/eval20/single_manual.json"
OUT = ROOT / "reports/eval20/quality_metrics.json"

BUDGET_MARKERS = ("超时", "预算")


def verdict(case: dict) -> str:
    return ((case.get("judge") or {}).get("verdict")) or "error"


def clean_pass(case: dict) -> bool:
    return (
        verdict(case) == "pass"
        and case.get("review_status") in (None, "answered")
        and not case.get("warnings")
        and not case.get("missing_documents")
    )


def summarize(cases: list[dict]) -> dict:
    total = len(cases)
    verdicts = {"pass": 0, "partial": 0, "fail": 0, "error": 0}
    for case in cases:
        verdicts[verdict(case)] += 1
    clean = [case for case in cases if clean_pass(case)]
    warnings = [case for case in cases if case.get("warnings")]
    partial = [case for case in cases if case.get("review_status") == "partial"]
    budget = [
        case
        for case in cases
        if any(marker in warning for warning in case.get("warnings") or [] for marker in BUDGET_MARKERS)
    ]
    return {
        "total": total,
        "pass": verdicts["pass"],
        "partial": verdicts["partial"],
        "fail": verdicts["fail"],
        "error": verdicts["error"],
        "pass_rate": round(verdicts["pass"] / total, 4) if total else 0.0,
        "clean_pass": len(clean),
        "clean_pass_rate": round(len(clean) / total, 4) if total else 0.0,
        "clean_pass_ids": [case.get("question_id") or case.get("id") for case in clean],
        "incomplete_pass": verdicts["pass"] - len(clean),
        "warning_cases": len(warnings),
        "review_partial_cases": len(partial),
        "budget_related_cases": len(budget),
        "missing_document_cases": sum(bool(c.get("missing_documents")) for c in cases),
    }


def selected_rows(report: dict) -> list[dict]:
    rows = list(report["cases"])
    completed = {row["id"] for row in rows}
    # 旧 runner 会跳过所有手册未就绪的题，阶段性快照也可能缺行。均保留在分母中。
    requested = set(report.get("selected_ids", [])) | set(report.get("skipped_ids", []))
    rows.extend({"id": case_id, "judge": None} for case_id in sorted(requested - completed))
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="复算已选题目通过率及缺失情况")
    parser.add_argument("--multi", type=Path, default=MULTI)
    parser.add_argument("--single", type=Path, default=SINGLE)
    parser.add_argument("--output", type=Path, default=OUT)
    args = parser.parse_args()
    multi = selected_rows(json.loads(args.multi.read_text(encoding="utf-8")))
    single = selected_rows(json.loads(args.single.read_text(encoding="utf-8")))
    result = {
        "definitions": {
            "clean_pass": "judge pass, status answered or null, no warnings or missing documents",
            "incomplete_pass": "judge pass that did not meet the clean_pass criteria",
            "budget_related_cases": "warnings explicitly mention 超时 or 预算",
        },
        "multi": summarize(multi),
        "single": summarize(single),
    }
    result["overall"] = summarize(multi + single)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
