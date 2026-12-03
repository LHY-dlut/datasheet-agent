#!/usr/bin/env python3
"""Offline validation for the eval_20 split and schema-1.3 adapters.

No project dependencies (pydantic/httpx) are needed: this only checks YAML
structure, field preservation and the invariants enforced by GoldenCase.

Usage:
    python3 dataset/eval_20/validate_eval20.py
"""

import argparse
import re
import sys
from pathlib import Path

import yaml

BASE = Path(__file__).resolve().parent

REQUIRED = {
    "id",
    "difficulty",
    "data_source",
    "datasheet_name",
    "material_code",
    "document_page_count",
    "document_id",
    "split",
    "category",
    "runnable",
    "question",
    "gold_answer",
    "expected_response",
    "answer_values",
    "derivation",
    "evidence",
    "retrieval_requirements",
    "source_review",
}
CATEGORIES = {
    "parameter_lookup",
    "condition_lookup",
    "pinout",
    "device_type",
    "calculation",
    "refusal",
}


def fail(message):
    raise SystemExit("VALIDATION FAILED: " + message)


def load(path):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def manual_count(record):
    return len({item.get("attachment_path") for item in record["document_answers"]})


def main():
    parser = argparse.ArgumentParser(description="校验 20 题原始记录与适配后的黄金集")
    parser.add_argument("--source", type=Path, help="可选：对照独立的 20 题合并源 YAML")
    args = parser.parse_args()
    # 新检出默认对照仓库随附的逐手册原始记录，保留外部合并源的独立复核入口。
    source = (
        load(args.source)
        if args.source
        else load(BASE / "single_manual_3.yaml") + load(BASE / "multi_manual_17.yaml")
    )
    if len(source) != 20:
        fail("source has %d records, expected 20" % len(source))
    by_qid = {record["question_id"]: record for record in source}
    if len(by_qid) != 20:
        fail("duplicate question_id in source")

    counts = {qid: manual_count(record) for qid, record in by_qid.items()}
    singles = sorted(qid for qid, count in counts.items() if count == 1)
    multis = sorted(qid for qid, count in counts.items() if count >= 2)
    if len(singles) != 3 or len(multis) != 17:
        fail("expected 3 single / 17 multi, got %d / %d" % (len(singles), len(multis)))

    seen = set()
    for name, expected in (("single_manual_3.yaml", 3), ("multi_manual_17.yaml", 17)):
        records = load(BASE / name)
        if len(records) != expected:
            fail("%s has %d records" % (name, len(records)))
        for record in records:
            qid = record["question_id"]
            if qid in seen:
                fail("duplicate qid across raw files: " + qid)
            seen.add(qid)
            if qid not in by_qid:
                fail("unknown qid in raw file: " + qid)
            if record != by_qid[qid]:
                fail("raw fields changed for " + qid)
    if seen != set(by_qid):
        fail("raw files do not cover all 20 questions")

    total_evidence = 0
    for name, expected_single in (
        ("single_manual_3.eval_golden.yaml", True),
        ("multi_manual_17.eval_golden.yaml", False),
    ):
        document = load(BASE / name)
        if document.get("schema_version") != "1.3":
            fail(name + " schema_version is not 1.3")
        metadata = document.get("metadata") or {}
        cases = document.get("cases") or []
        if len(cases) != (3 if expected_single else 17):
            fail("%s has %d cases" % (name, len(cases)))
        ids = [case["id"] for case in cases]
        if len(ids) != len(set(ids)) or ids != list(range(1, len(ids) + 1)):
            fail(name + " ids are not 1..N unique")
        for case in cases:
            missing = REQUIRED - set(case)
            if missing:
                fail("%s case %s missing %s" % (name, case.get("id"), sorted(missing)))
            extra = set(case) - REQUIRED
            if extra:
                fail("%s case %s has unexpected fields %s" % (name, case.get("id"), sorted(extra)))
            if not isinstance(case["id"], int) or not isinstance(case["runnable"], bool):
                fail("%s case %s has wrong id/runnable types" % (name, case["id"]))
            meta = metadata["cases"][str(case["id"])]
            qid = meta["question_id"]
            src = by_qid[qid]
            if case["document_id"] != "legacy:" + case["datasheet_name"]:
                fail("%s case %s document_id is not legacy:<datasheet_name>" % (name, qid))
            if case["question"] != src["question"]:
                fail("%s changed question for %s" % (name, qid))
            if case["gold_answer"] != src["answer"]:
                fail("%s changed answer for %s" % (name, qid))
            if case["material_code"] != src.get("material_code"):
                fail("%s changed material_code for %s" % (name, qid))
            count = manual_count(src)
            if meta["manual_count"] != count:
                fail("%s manual_count mismatch for %s" % (name, qid))
            if expected_single != (count == 1):
                fail("%s contains %s in the wrong group" % (name, qid))
            if len(meta["document_ids"]) != count:
                fail("%s document_ids length mismatch for %s" % (name, qid))
            for doc_id in meta["document_ids"]:
                if not re.match(r"^doc-[0-9a-f]{32}$", doc_id):
                    fail("%s bad derived document_id for %s: %s" % (name, qid, doc_id))
            if metadata["document_ids"][str(case["id"])] != meta["document_ids"]:
                fail("%s top-level document_ids mismatch for %s" % (name, qid))
            if case["category"] not in CATEGORIES:
                fail("%s bad category for %s" % (name, qid))
            if case["split"] != "test":
                fail("%s split is not test for %s" % (name, qid))
            if case["runnable"] is not True:
                fail("%s case is not runnable for %s" % (name, qid))
            if case["expected_response"] != "answer":
                fail("%s expected_response is not answer for %s" % (name, qid))
            if case["document_page_count"] is not None:
                fail("%s fabricated page count for %s" % (name, qid))
            if not case["evidence"]:
                fail("%s has no evidence for %s" % (name, qid))
            allowed_quotes = set()
            for item in src["document_answers"]:
                for quote in item.get("原文引用") or []:
                    allowed_quotes.add(str(quote).strip())
            for evidence in case["evidence"]:
                if not all(evidence.get(key) for key in ("evidence_id", "type", "section", "quote")):
                    fail("%s incomplete evidence for %s" % (name, qid))
                if evidence["quote"] not in allowed_quotes:
                    fail("%s evidence quote is not from the source for %s" % (name, qid))
            total_evidence += len(case["evidence"])
            if case["source_review"]["status"] != "ai_verified":
                fail("%s unexpected review status for %s" % (name, qid))
        print(
            "%s: cases=%d evidence=%d bytes=%d"
            % (name, len(cases), sum(len(case["evidence"]) for case in cases), (BASE / name).stat().st_size)
        )

    print("source:", args.source or "repository single_manual_3.yaml + multi_manual_17.yaml")
    print("20 questions, single=3, multi=17")
    print("single ids: " + ", ".join(singles))
    print("multi ids: " + ", ".join(multis))
    print("evidence total: %d" % total_evidence)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    sys.exit(main())
