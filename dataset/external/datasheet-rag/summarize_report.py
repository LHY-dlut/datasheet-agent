#!/usr/bin/env python3
"""把评测报告 JSON 汇总成可复核的 Markdown（临时分析脚本，放 runtime/ 不入库）。

用法：
  .venv/bin/python runtime/summarize_report.py reports/agent/external-datasheet-rag-mineru.json
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

import yaml

GOLD_CORRECTED = {13: "g013 16KB", 18: "g018 800mA+注", 34: "g038 450µA", 59: "g063 2.5-5.5V"}
DIMS = [
    "semantic_correctness",
    "numeric_correctness",
    "unit_correctness",
    "qualifier_correctness",
    "condition_completeness",
    "citation_groundedness",
]


def score(entry: object) -> float | None:
    if isinstance(entry, dict) and isinstance(entry.get("score"), (int, float)):
        return float(entry["score"])
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("report", type=Path)
    parser.add_argument(
        "--golden",
        type=Path,
        default=Path("dataset/external/datasheet-rag/eval_golden.yaml"),
    )
    args = parser.parse_args()

    golden = yaml.safe_load(args.golden.read_text(encoding="utf-8"))
    ext = {int(k): v for k, v in golden["metadata"]["case_id_to_external_id"].items()}
    report = json.loads(args.report.read_text(encoding="utf-8"))
    cases = report["cases"]

    print(f"# {args.report.name}\n")
    print(f"- 模型：{report.get('model')} / 裁判：{report.get('judge_model')}")
    print(f"- 题数：{len(cases)}；完成：{report.get('agent_completed')}")
    print(f"- 通过率：{report.get('pass_rate_all_attempted'):.1%}")
    print(f"- 开始：{report.get('started_at')}")

    verdict = Counter(c["judge"]["verdict"] if c.get("judge") else "no-judge" for c in cases)
    print(f"\n## 判定分布\n")
    for key, value in verdict.most_common():
        print(f"- {key}: {value}")

    print("\n## 分类\n")
    print("| 类别 | 题数 | pass | partial | fail | 平均 semantic | 平均 citation |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for case in cases:
        by_cat[case["category"]].append(case)
    for cat, rows in sorted(by_cat.items()):
        counts = Counter(r["judge"]["verdict"] for r in rows if r.get("judge"))
        sem = [score(r["judge"].get("semantic_correctness")) for r in rows if r.get("judge")]
        cit = [score(r["judge"].get("citation_groundedness")) for r in rows if r.get("judge")]
        sem = [x for x in sem if x is not None]
        cit = [x for x in cit if x is not None]
        print(
            f"| {cat} | {len(rows)} | {counts['pass']} | {counts['partial']} | {counts['fail']} "
            f"| {mean(sem):.2f} | {mean(cit):.2f} |"
        )

    print("\n## 维度均值（1-4）\n")
    for dim in DIMS:
        values = [score(c["judge"].get(dim)) for c in cases if c.get("judge")]
        values = [v for v in values if v is not None]
        if values:
            print(f"- {dim}: {mean(values):.3f} (n={len(values)})")

    print("\n## 非通过题\n")
    print("| case | 外部题号 | 手册 | 分类 | 判定 | 说明 |")
    print("|---:|---|---|---|---|---|")
    for case in cases:
        judge = case.get("judge") or {}
        if judge.get("verdict") == "pass":
            continue
        note = (judge.get("rationale") or case.get("judge_error") or "").replace("\n", " ")
        print(
            f"| {case['id']} | {ext.get(case['id'], '?')} | {case.get('document_id')} "
            f"| {case['category']} | {judge.get('verdict')} | {note[:220]} |"
        )

    print("\n## gold 修正题的单列结果\n")
    print("| case | 外部题号 | 修正 | 判定 | 说明 |")
    print("|---:|---|---|---|---|")
    for case in cases:
        if case["id"] not in GOLD_CORRECTED:
            continue
        judge = case.get("judge") or {}
        note = (judge.get("rationale") or "").replace("\n", " ")
        print(
            f"| {case['id']} | {ext.get(case['id'])} | {GOLD_CORRECTED[case['id']]} "
            f"| {judge.get('verdict')} | {note[:160]} |"
        )

    print("\n## partial 分类（核心错 vs 仅附加/引用）\n")
    core = []
    extra = []
    for case in cases:
        judge = case.get("judge") or {}
        if judge.get("verdict") != "partial":
            continue
        sem = score(judge.get("semantic_correctness")) or 0
        cit = score(judge.get("citation_groundedness")) or 0
        if sem < 3:
            core.append(case["id"])
        else:
            extra.append((case["id"], cit))
    print(f"- 核心答案错（semantic<3）：{len(core)} {core}")
    print(f"- 主答案对、附加/引用问题：{len(extra)} {[i for i, _ in extra]}")
    print(f"  - 其中 citation<3：{sum(1 for _, c in extra if c < 3)}")

    print("\n## 子集\n")
    gold_ids = set(golden["metadata"].get("gold_modified_ids") or [])
    manifest_path = Path("dataset/external/datasheet-rag/parse_manifest.json")
    parser_by_part = {}
    if manifest_path.is_file():
        import json as _json

        manifest = _json.loads(manifest_path.read_text(encoding="utf-8"))
        parser_by_part = {
            part: info.get("parser") for part, info in manifest["documents"].items()
        }
    groups = {
        "全量": cases,
        "金标修改": [c for c in cases if c["id"] in gold_ids],
        "MinerU解析": [
            c
            for c in cases
            if parser_by_part.get(c["document_id"].split(":")[-1]) == "mineru"
        ],
        "兜底解析": [
            c
            for c in cases
            if parser_by_part.get(c["document_id"].split(":")[-1]) not in (None, "mineru")
        ],
    }
    for name, rows in groups.items():
        judged = [c for c in rows if c.get("judge")]
        passes = sum(1 for c in judged if c["judge"]["verdict"] == "pass")
        print(f"- {name}: {len(rows)} 题，judged {len(judged)}，pass {passes}")

    errors = [c for c in cases if c.get("agent_error") or c.get("judge_error")]
    print(f"\n## 失败运行\n\n- agent/judge 报错题数：{len(errors)}")
    for case in errors:
        print(f"- case {case['id']}: {case.get('agent_error') or case.get('judge_error')}")


if __name__ == "__main__":
    main()
