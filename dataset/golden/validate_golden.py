#!/usr/bin/env python3
"""Validate dataset/golden/eval_golden.yaml structure and evidence."""

import os
import re
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from html import unescape
from pathlib import Path

import yaml

from datasheet_agent.evaluation.atomic import (
    load_atomic_dataset,
    validate_atomic_artifacts,
    validate_atomic_dataset,
)
from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.runner import load_evidence_map

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
YAML_PATH = os.path.join(ROOT, "dataset", "golden", "eval_golden.yaml")
DS_ROOT = os.path.join(ROOT, "dataset", "datasheets")
EVAL_PATH = os.path.join(ROOT, "dataset", "eval_datas.yaml")
EVIDENCE_MAP_PATH = os.path.join(ROOT, "dataset", "golden", "evidence_map.yaml")
ATOMIC_PATH = os.path.join(ROOT, "dataset", "golden", "atomic_retrieval.yaml")

CATEGORIES = {
    "parameter_lookup",
    "condition_lookup",
    "pinout",
    "device_type",
    "calculation",
    "refusal",
}
DIFFICULTIES = {"easy", "medium", "hard"}
DATA_SOURCES = {"Generated", "Trajectory"}


def pdf_page_count(path: str) -> int:
    """Read the page count from PDF metadata."""
    output = subprocess.check_output(
        ["pdfinfo", path], text=True, stderr=subprocess.STDOUT, errors="replace"
    )
    match = re.search(r"^Pages:\s+(\d+)\s*$", output, flags=re.MULTILINE)
    if not match:
        raise AssertionError(f"pdfinfo did not return a page count for {path}")
    return int(match.group(1))


def docx_page_count(path: str) -> int:
    """Read the page count saved by the DOCX-producing application."""
    with zipfile.ZipFile(path) as archive:
        root = ET.fromstring(archive.read("docProps/app.xml"))
    pages = root.find(
        "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}Pages"
    )
    if pages is None or pages.text is None or not pages.text.isdigit():
        raise AssertionError(f"DOCX has no saved page count in docProps/app.xml: {path}")
    return int(pages.text)


def visible_tokens(text: str) -> list[str]:
    """Tokenize rendered Markdown text, including HTML table cell contents."""
    text = unescape(text)
    text = re.sub(r"</?[A-Za-z][^>]*>", " ", text)
    text = re.sub(r"!\[[^]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\\(?:mathsf|mathrm|mathbf|text|overline)", "", text)
    text = re.sub(r"[$\\{}_]", "", text)
    text = unicodedata.normalize("NFKC", text).lower().replace("µ", "μ")
    return re.findall(r"[\u4e00-\u9fff]+|[a-z]+|\d+(?:\.\d+)?|[%Ωμ°±≥≤]+", text)


def evidence_anchor_coverage(quote: str, markdown: str) -> float:
    """Return token coverage after rendering Markdown/HTML formatting away.

    Golden quotes are concise evidence excerpts assembled from table cells. HTML
    attributes and empty Min/Typ/Max cells can sit between those values in the raw
    Markdown, so byte-substring matching is not a valid locator for this legacy data.
    """
    quote_counts = Counter(visible_tokens(quote))
    source_counts = Counter(visible_tokens(markdown))
    total = sum(quote_counts.values())
    if not total:
        return 0.0
    matched = sum(min(count, source_counts[token]) for token, count in quote_counts.items())
    return matched / total


def main():
    with open(YAML_PATH, encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    with open(EVAL_PATH, encoding="utf-8") as fh:
        eval_data = yaml.safe_load(fh)

    cases = data["cases"]
    assert data["schema_version"] == "1.3", "golden schema must be 1.3"
    eval_map = {c["id"]: c for c in eval_data}

    print(f"Loaded {len(cases)} cases.")

    # ---- 1. count & id uniqueness ----
    ids = [c["id"] for c in cases]
    assert len(ids) == len(set(ids)), "Duplicate IDs!"
    assert 30 <= len(cases) <= 40, f"Count {len(cases)} not in 30-40"
    assert data["metadata"]["total_cases"] == len(cases), "metadata.total_cases is stale"

    # ---- 2. category coverage ----
    cats = {c["category"] for c in cases}
    missing_cats = CATEGORIES - cats
    assert not missing_cats, f"Missing categories: {missing_cats}"
    print(f"Categories present: {sorted(cats)}")

    # ---- 3. field completeness ----
    required = {
        "id",
        "difficulty",
        "data_source",
        "datasheet_name",
        "document_page_count",
        "document_id",
        "split",
        "category",
        "runnable",
        "question",
        "gold_answer",
        "expected_response",
        "answer_values",
        "evidence",
        "source_review",
    }
    for c in cases:
        miss = required - set(c.keys())
        assert not miss, f"id={c['id']} missing fields: {miss}"
        assert c["id"] in eval_map, f"id={c['id']} is not in the source evaluation set"
        source = eval_map[c["id"]]
        assert c["datasheet_name"] == source["datasheet_name"], f"id={c['id']} datasheet changed"
        assert c["data_source"] == source["data_source"], f"id={c['id']} data source changed"
        assert "".join(c["question"].split()) == "".join(source["query"].split()), (
            f"id={c['id']} question changed"
        )
        assert c["document_id"] == f"legacy:{c['datasheet_name']}"
        assert c["split"] in ("tuning", "test")
        assert c["category"] in CATEGORIES
        assert c["difficulty"] in DIFFICULTIES
        assert c["data_source"] in DATA_SOURCES
        assert c["document_page_count"] is None or c["document_page_count"] > 0
        assert c["expected_response"] in ("answer", "refuse")
        if c["runnable"]:
            assert c["source_review"]["status"] in ("ai_verified", "human_verified")
            assert c["evidence"], f"id={c['id']} runnable case has no evidence"
        requirements = c.get("retrieval_requirements", [])
        requirement_ids = [item["requirement_id"] for item in requirements]
        assert len(requirement_ids) == len(set(requirement_ids)), (
            f"id={c['id']} has duplicate retrieval requirement IDs"
        )
        evidence_ids = {item["evidence_id"] for item in c["evidence"]}
        for requirement in requirements:
            assert requirement["scope"] in ("local", "exhaustive")
            assert requirement["review_status"] in ("ai_verified", "human_verified")
            assert requirement["query"].strip()
            assert requirement["required_evidence_ids"]
            assert set(requirement["required_evidence_ids"]).issubset(evidence_ids), (
                f"id={c['id']} requirement has unknown evidence"
            )

    # ---- 4. split uniqueness per datasheet ----
    splits_by_ds = {}
    for c in cases:
        splits_by_ds.setdefault(c["datasheet_name"], set()).add(c["split"])
    bad = {k: v for k, v in splits_by_ds.items() if len(v) > 1}
    assert not bad, f"Datasheets span multiple splits: {bad}"
    print(f"Datasheet split check passed: {len(splits_by_ds)} datasheets, all single-split.")

    # ---- 5. source document page counts ----
    page_counts_by_ds = {}
    pdf_page_counts = {}
    docx_page_counts = {}
    source_type_counts = Counter()
    for datasheet_name in splits_by_ds:
        matching_cases = [c for c in cases if c["datasheet_name"] == datasheet_name]
        labeled_counts = {c["document_page_count"] for c in matching_cases}
        assert len(labeled_counts) == 1, f"{datasheet_name} has inconsistent page counts"
        labeled_count = next(iter(labeled_counts))
        ds_dir = os.path.join(DS_ROOT, datasheet_name)
        source_files = os.listdir(ds_dir) if os.path.isdir(ds_dir) else []
        pdf_files = [f for f in source_files if f.lower().endswith(".pdf")]
        docx_files = [f for f in source_files if f.lower().endswith(".docx")]
        assert len(pdf_files) <= 1, f"{datasheet_name} has multiple source PDFs"
        assert len(docx_files) <= 1, f"{datasheet_name} has multiple source DOCX files"
        if pdf_files:
            actual_count = pdf_page_count(os.path.join(ds_dir, pdf_files[0]))
            assert labeled_count == actual_count, (
                f"{datasheet_name} document_page_count={labeled_count}, actual={actual_count}"
            )
            page_counts_by_ds[datasheet_name] = actual_count
            pdf_page_counts[datasheet_name] = actual_count
            source_type_counts["native_pdf_documents"] += 1
        elif docx_files:
            actual_count = docx_page_count(os.path.join(ds_dir, docx_files[0]))
            assert labeled_count == actual_count, (
                f"{datasheet_name} document_page_count={labeled_count}, actual={actual_count}"
            )
            page_counts_by_ds[datasheet_name] = actual_count
            docx_page_counts[datasheet_name] = actual_count
            source_type_counts["native_docx_documents"] += 1
        else:
            assert labeled_count is None, f"{datasheet_name} has no PDF; count must be null"
            source_type_counts["missing_documents"] += 1

    page_stats = data["metadata"]["document_page_statistics"]
    assert page_stats["unique_datasheets"] == len(splits_by_ds)
    assert page_stats["native_pdf_pages"] == sum(pdf_page_counts.values())
    assert page_stats["native_docx_pages"] == sum(docx_page_counts.values())
    assert page_stats["total_paginated_documents"] == len(page_counts_by_ds)
    assert page_stats["total_document_pages"] == sum(page_counts_by_ds.values())
    for key in ("native_pdf_documents", "native_docx_documents", "missing_documents"):
        assert page_stats[key] == source_type_counts[key]
    print(
        "document pages: "
        f"PDFs={source_type_counts['native_pdf_documents']}/{sum(pdf_page_counts.values())} pages, "
        f"DOCX={source_type_counts['native_docx_documents']}/"
        f"{sum(docx_page_counts.values())} pages, "
        f"total={sum(page_counts_by_ds.values())} pages, "
        f"missing={source_type_counts['missing_documents']}"
    )

    # ---- 6. runnable + datasheet existence + evidence ----
    runnable_counts = {"true": 0, "false": 0}
    blocked_ids = []
    failures = []
    for c in cases:
        runnable_counts[str(c["runnable"]).lower()] += 1
        ds_dir = os.path.join(DS_ROOT, c["datasheet_name"])
        parse_dir = os.path.join(ds_dir, "parse")
        md_files = [f for f in os.listdir(parse_dir)] if os.path.isdir(parse_dir) else []
        md_path = None
        for f in md_files:
            if f.endswith(".md"):
                md_path = os.path.join(parse_dir, f)
                break

        if c["runnable"]:
            assert md_path and os.path.exists(md_path), (
                f"id={c['id']} marked runnable=true but MD missing at {parse_dir}"
            )
        else:
            if not md_path or not os.path.exists(md_path):
                pass

        if c["runnable"] and md_path:
            with open(md_path, encoding="utf-8") as fh:
                md_text = fh.read()
            for ev in c["evidence"]:
                quote = ev.get("quote", "")
                if not quote:
                    failures.append(f"id={c['id']} ev={ev.get('evidence_id')} empty quote")
                    continue
                coverage = evidence_anchor_coverage(quote, md_text)
                if coverage < 0.75:
                    failures.append(
                        f"id={c['id']} ev={ev.get('evidence_id')} has only "
                        f"{coverage:.0%} source-token coverage in {md_path}"
                    )
                if ev.get("page") is not None:
                    failures.append(f"id={c['id']} ev={ev.get('evidence_id')} page must be null")

        status = c["source_review"]["status"]
        assert status in ("ai_verified", "human_verified", "blocked"), (
            f"id={c['id']} bad status {status}"
        )
        if status == "blocked":
            blocked_ids.append(c["id"])
            assert c["runnable"] is False, f"id={c['id']} blocked case must not be runnable"

    # ---- 7. missing datasheet (id=44) must be present with runnable=false ----
    has_44 = any(c["id"] == 44 for c in cases)
    assert has_44, "id=44 (Spec2026021100096) must be included"
    c44 = next(c for c in cases if c["id"] == 44)
    assert c44["runnable"] is False, "id=44 must be runnable=false"
    assert c44["expected_response"] == "refuse", "id=44 expected_response must be refuse"

    # ---- 8. tuning/test totals ----
    tuning = sum(1 for c in cases if c["split"] == "tuning")
    test = sum(1 for c in cases if c["split"] == "test")
    difficulty_counts = Counter(c["difficulty"] for c in cases)
    source_counts = Counter(c["data_source"] for c in cases)
    assert dict(difficulty_counts) == data["metadata"]["difficulty_distribution"]
    assert dict(source_counts) == data["metadata"]["data_source_distribution"]
    print(f"split: tuning={tuning}, test={test}")

    print(f"runnable counts: {runnable_counts}")
    print(f"blocked IDs: {blocked_ids}")
    print(f"difficulty counts: {dict(difficulty_counts)}")
    print(f"data source counts: {dict(source_counts)}")
    print(
        "category counts: "
        + ", ".join(f"{cat}={sum(1 for c in cases if c['category'] == cat)}" for cat in CATEGORIES)
    )

    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  -", f)
        sys.exit(1)

    # A committed derived benchmark must exactly match the reviewed requirements
    # and reference mapped chunks in the same frozen document/split.
    golden = load_golden_dataset(Path(YAML_PATH))
    evidence_map = load_evidence_map(Path(EVIDENCE_MAP_PATH))
    atomic = load_atomic_dataset(Path(ATOMIC_PATH))
    validate_atomic_dataset(golden, evidence_map, atomic, Path(YAML_PATH))
    # The physical chunks backing the benchmark must exist, parse, and match
    # the recorded ``chunks_sha256``. Unrelated historical mappings stay
    # untouched so they cannot block the build.
    validate_atomic_artifacts(atomic, evidence_map, Path(DS_ROOT))

    print("\nAll validations passed.")


if __name__ == "__main__":
    main()
