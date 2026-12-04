#!/usr/bin/env python3
"""用修复后的证据选择，对冻结报告里的非通过题做"只补判、不重跑 Agent"的定向评测。"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

from langchain_core.messages import ToolMessage

from datasheet_agent.config import get_settings
from datasheet_agent.domain import Answer, AnswerConfidence
from datasheet_agent.evaluation.agent import cites_evidence, collected_evidence
from datasheet_agent.evaluation.judge import OpenAICompatibleJudge
from datasheet_agent.evaluation.loader import load_golden_dataset

REPORT = Path("reports/agent/frozen-2026-12-04/external-datasheet-rag-mineru-baseline.json")
OUTPUT = Path("reports/agent/rejudge-evidence-fix.json")


async def main() -> None:
    os.environ.setdefault("DATASHEET_JUDGE_LLM_MAX_RETRIES", "5")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    dataset = load_golden_dataset(Path("dataset/external/datasheet-rag/eval_golden.yaml"))
    cases = {case.id: case for case in dataset.cases}
    judge = OpenAICompatibleJudge.from_settings(get_settings())

    rows = []
    for row in report["cases"]:
        verdict = (row.get("judge") or {}).get("verdict")
        if verdict == "pass":
            continue
        messages = [
            ToolMessage(content=item.get("content"), tool_call_id=item.get("tool_call_id", ""))
            for item in row.get("messages", [])
            if item.get("type") == "tool"
        ]
        evidence = collected_evidence(messages, row["document_id"])
        cited = [item for item in evidence if cites_evidence(row["answer"] or "", item)]
        try:
            result = await judge.evaluate(
                cases[row["id"]],
                Answer(conclusion=row["answer"], evidence=cited, confidence=AnswerConfidence.LOW),
            )
        except Exception as exc:  # noqa: BLE001
            print(f"{row['id']:>3} {verdict:<8} -> ERROR {type(exc).__name__}: {exc}", flush=True)
            continue
        rows.append(
            {
                "id": row["id"],
                "before": verdict,
                "after": result.verdict,
                "citation_before": (row.get("judge") or {})
                .get("citation_groundedness", {})
                .get("score"),
                "citation_after": result.citation_groundedness.score,
                "semantic_after": result.semantic_correctness.score,
                "cited": len(cited),
                "rationale": result.rationale,
            }
        )
        print(
            f"{row['id']:>3} {verdict:<8} -> {result.verdict:<8} "
            f"cit {(row.get('judge') or {}).get('citation_groundedness', {}).get('score')}"
            f" -> {result.citation_groundedness.score} cited={len(cited)}",
            flush=True,
        )

    OUTPUT.write_text(json.dumps({"rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    changed = sum(1 for row in rows if row["after"] != row["before"])
    print(f"\n补判 {len(rows)} 题，判定变化 {changed} 题；明细 {OUTPUT}")


if __name__ == "__main__":
    asyncio.run(main())
