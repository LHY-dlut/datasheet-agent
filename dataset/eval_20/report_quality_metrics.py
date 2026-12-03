#!/usr/bin/env python3
"""Compute completeness-aware metrics from existing eval20 reports.

`pass_rate` alone overstates quality because a case can pass while some
manuals failed investigation.  This script keeps the raw reports immutable and
adds a separate, reproducible metrics artifact.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MULTI = ROOT / "reports/eval20/multi_manual.json"
SINGLE = ROOT / "reports/eval20/single_manual.json"
OUT = ROOT / "reports/eval20/quality_metrics.json"

BUDGET_MARKERS = ("超时", "预算", "合成失败", "查证失败")


def verdict(case: dict) -> str:
    return ((case.get("judge") or {}).get("verdict")) or "error"


def clean_pass(case: dict) -> bool:
    return (
        verdict(case) == "pass"
        and case.get("review_status") in (None, "answered")
        and not case.get("warnings")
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
    }


def main() -> None:
    multi = json.loads(MULTI.read_text(encoding="utf-8"))
    single = json.loads(SINGLE.read_text(encoding="utf-8"))
    result = {
        "definitions": {
            "clean_pass": "judge verdict=pass AND review_status in (answered, null) AND warnings empty",
            "incomplete_pass": "pass but review_status=partial or warnings non-empty",
            "budget_related_cases": "warnings contain 超时/预算/合成失败/查证失败",
        },
        "multi": summarize(multi["cases"]),
        "single": summarize(single["cases"]),
    }
    result["overall"] = summarize(multi["cases"] + single["cases"])
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
