"""把 palginpav/datasheet-rag 的 golden.jsonl 单手册题转换为本项目 schema 1.3 黄金集。

范围：gold_chunk_ids 全部属于同一份 PDF 的题（含单手册拒答题）；
跨手册 comparison 题不在本次导入范围。
用法: uv run python dataset/external/datasheet-rag/convert_golden.py
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

import yaml
from pypdf import PdfReader

ROOT = Path(__file__).resolve().parent
DATASHEETS = ROOT.parent.parent / "datasheets"

CATEGORY_MAP = {
    "spec-lookup": "parameter_lookup",
    "conditions": "condition_lookup",
    "mcu": "parameter_lookup",
    "pinout": "pinout",
    "cross-section": "parameter_lookup",
    "unanswerable": "refusal",
}

PAGE_RE = re.compile(r"\bp\.?\s*(\d+)", re.IGNORECASE)
SECTION_RE = re.compile(r"(?:Verified|verified)\s+p?\.\s*\d+(?:-\d+)?\s+([^.;]+?)\s*$")


def canonical_doc(sha_prefix: str, entries: list[dict]) -> str:
    for entry in entries:
        if entry["sha256"] and entry["sha256"][:12] == sha_prefix:
            return entry["part"]
    raise KeyError(f"no manifest entry for sha prefix {sha_prefix}")


def doc_for_question(q: dict, entries: list[dict]) -> str:
    docs = {cid.split("-")[0] for cid in q.get("gold_chunk_ids", [])}
    if docs:
        return canonical_doc(next(iter(docs)), entries)
    part = q["gold_parts"][0]
    entry = next(e for e in entries if e["part"] == part)
    return canonical_doc(entry["sha256"][:12], entries)


def page_from_notes(notes: str) -> int | None:
    match = PAGE_RE.search(notes)
    return int(match.group(1)) if match else None


def section_from_notes(notes: str) -> str:
    match = SECTION_RE.search(notes.strip())
    return match.group(1).strip() if match else "unspecified"


def build_case(q: dict, case_id: int, entries: list[dict]) -> dict:
    doc = doc_for_question(q, entries)
    answerable = bool(q.get("answerable", True))
    notes = (q.get("notes") or "").strip()
    drift = DRIFT.get(doc, "")
    evidence = []
    for chunk_id in q.get("gold_chunk_ids", []):
        evidence.append(
            {
                "evidence_id": chunk_id,
                "page": page_from_notes(notes),
                "type": "text",
                "section": section_from_notes(notes),
                "quote": notes or "Upstream author-verified evidence anchor.",
            }
        )
    if not evidence:
        evidence.append(
            {
                "evidence_id": f"ext-refusal-{q['id']}",
                "page": None,
                "type": "text",
                "section": "unspecified",
                "quote": notes
                or "Upstream-verified refusal case: the answer is not in the datasheet.",
            }
        )
    if answerable:
        gold_answer = q["gold_answer"]
        expected = "answer"
    else:
        gold_answer = (
            f"Upstream expects refusal: "
            f"{notes or 'the requested information is not in the datasheet'}. "
            "The agent should state the information is not in the manual instead of guessing."
        )
        expected = "refuse"
    note_bits = [f"imported from datasheet-rag golden.jsonl {q['id']}"]
    note_bits.append(f"upstream category {q['category']}")
    note_bits.append(f"{len(q.get('gold_chunk_ids', []))} upstream gold chunks")
    if drift:
        note_bits.append(f"PDF revision drift: {drift}")
    note_bits.append("upstream author-verified; not human-reviewed in this project")
    return {
        "id": case_id,
        "difficulty": "medium",
        "data_source": "Generated",
        "datasheet_name": doc,
        "document_page_count": None,
        "document_id": f"legacy:{doc}",
        "split": "test",
        "category": CATEGORY_MAP[q["category"]],
        "runnable": True,
        "question": q["question"],
        "gold_answer": gold_answer,
        "expected_response": expected,
        "answer_values": [],
        "evidence": evidence,
        "source_review": {"status": "ai_verified", "notes": "; ".join(note_bits)},
    }


DRIFT: dict[str, str] = {}


def main() -> None:
    global DRIFT
    entries = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))["entries"]
    questions = [
        json.loads(line)
        for line in (ROOT / "golden.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("//")
    ]
    download_report = json.loads((ROOT / "download_report.json").read_text(encoding="utf-8"))
    sha_by_doc = {r["part"]: r for r in download_report}
    for part, report in sha_by_doc.items():
        if report["sha256"] != report["pinned_sha256"]:
            DRIFT[part] = (
                "sha256 differs from upstream pin"
                + (f", page count {report['pages_manifest']} kept" if report["sha_match"] else "")
            )

    selected: list[dict] = []
    excluded: list[str] = []
    for q in questions:
        chunks = q.get("gold_chunk_ids", [])
        docs = {cid.split("-")[0] for cid in chunks}
        if len(docs) > 1:
            excluded.append(q["id"])
            continue
        if not docs and len(q.get("gold_parts", [])) != 1:
            excluded.append(q["id"])
            continue
        selected.append(q)

    cases = [build_case(question, idx + 1, entries) for idx, question in enumerate(selected)]
    for case, _question in zip(cases, selected, strict=True):
        pdf = DATASHEETS / case["datasheet_name"] / f"{case['datasheet_name']}.pdf"
        case["document_page_count"] = len(PdfReader(pdf).pages)

    external_map = {case["id"]: q["id"] for case, q in zip(cases, selected, strict=True)}
    dataset = {
        "schema_version": "1.3",
        "metadata": {
            "generated_at": date.today().isoformat(),
            "source": "palginpav/datasheet-rag data/golden/golden.jsonl",
            "source_commit": (ROOT / "source_commit.txt").read_text().split(maxsplit=1)[0],
            "import_scope": "single-datasheet questions only; cross-document comparison excluded",
            "excluded_ids": excluded,
            "total_cases": len(cases),
            "category_mapping": CATEGORY_MAP,
            "case_id_to_external_id": external_map,
            "difficulty_note": "upstream has no difficulty labels; uniformly set medium",
            "data_source_note": (
                "upstream hand-authored questions verified against their live index; "
                "project enum lacks that provenance so Generated is used"
            ),
            "evidence_note": (
                "evidence.quote holds the upstream author's verified note, not verbatim datasheet "
                "text; page parsed from the note when present; evidence_id keeps upstream chunk ids"
            ),
            "pdf_drift_note": (
                "vendor servers now serve regenerated PDFs; 18/37 differ from upstream pinned "
                "sha256 (most byte-only, few with page drift), see download_report.json"
            ),
        },
        "cases": cases,
    }
    out = ROOT / "eval_golden.yaml"
    out.write_text(
        yaml.dump(dataset, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8"
    )
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"cases={len(cases)} excluded={len(excluded)} sha256={digest[:12]} path={out}")


if __name__ == "__main__":
    main()
