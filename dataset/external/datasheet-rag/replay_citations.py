#!/usr/bin/env python3
"""用修复后的证据合并/引用匹配，回放冻结报告里的 90 题（不调用模型）。

输出每个非通过题在修复前后的：证据条数、缺章节名的条数、被引用条数、
能支撑 gold 数值的证据是否被引用。
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from langchain_core.messages import ToolMessage

from datasheet_agent.evaluation.agent import cites_evidence, collected_evidence

REPORT = Path("reports/agent/frozen-2026-12-04/external-datasheet-rag-mineru-baseline.json")
GOLDEN = Path("dataset/external/datasheet-rag/eval_golden.yaml")
NUM = re.compile(r"\d+(?:\.\d+)?")


def supports(text: str, numbers: list[str]) -> bool:
    flat = re.sub(r"\s+", "", text or "").lower()
    return all(re.sub(r"\s+", "", n) in flat for n in numbers) if numbers else False


def main() -> None:
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    dataset = yaml.safe_load(GOLDEN.read_text(encoding="utf-8"))
    gold = {case["id"]: case["gold_answer"] for case in dataset["cases"]}

    print(f"{'id':>3} {'verdict':<8} {'old':>3} {'new':>3} {'old-noTitle':>11} {'new-noTitle':>11} "
          f"{'cited':>5} {'support':>7} {'covered':>7}")
    totals = {"old_evidence": 0, "new_evidence": 0, "old_no_title": 0, "new_no_title": 0,
              "support": 0, "covered": 0, "cases": 0}
    for case in report["cases"]:
        judge = case.get("judge") or {}
        if judge.get("verdict") == "pass":
            continue
        totals["cases"] += 1
        messages = [
            ToolMessage(content=item.get("content"), tool_call_id=item.get("tool_call_id", ""))
            for item in case.get("messages", [])
            if item.get("type") == "tool"
        ]
        rebuilt = collected_evidence(messages, case["document_id"])
        old = case.get("retrieved_evidence") or []
        numbers = NUM.findall(gold.get(case["id"], ""))
        old_no_title = sum(1 for item in old if not item.get("section_title"))
        new_no_title = sum(1 for item in rebuilt if not item.section_title)
        cited = [item for item in rebuilt if cites_evidence(case["answer"] or "", item)]
        support = [item for item in rebuilt if supports(item.text, numbers)]
        covered = [item for item in support if item in cited]
        totals["old_evidence"] += len(old)
        totals["new_evidence"] += len(rebuilt)
        totals["old_no_title"] += old_no_title
        totals["new_no_title"] += new_no_title
        totals["support"] += len(support)
        totals["covered"] += len(covered)
        print(
            f"{case['id']:>3} {judge.get('verdict'):<8} {len(old):>3} {len(rebuilt):>3} "
            f"{old_no_title:>11} {new_no_title:>11} {len(cited):>5} {len(support):>7} "
            f"{len(covered):>7}"
        )

    print(
        f"\n漏章节名：{totals['old_no_title']} -> {totals['new_no_title']}；"
        f"gold 证据被引用：{totals['covered']}/{totals['support']}（{totals['cases']} 题）"
    )


if __name__ == "__main__":
    main()
