#!/usr/bin/env python3
"""Split the merged Langfuse 20-question set into single/multi-manual groups.

Grouping rule (confirmed with the project owner): a question is single-manual
when ``document_answers`` contains exactly one unique ``attachment_path``.
Everything else is multi-manual.

The source item blocks are copied byte-for-byte into the two raw YAML files.
The ``*.eval_golden.yaml`` adapters add the schema-1.3 fields required by
``datasheet-agent-evaluate-chat``; they never edit question, answer, SRM
sources or quotes.

Usage:
    python3 dataset/eval_20/build_eval20.py
"""

import hashlib
import re
from pathlib import Path

import yaml

SRC = Path("/home/10362846/下载/langfuse_questions_selected_20_answers_merged.yaml")
OUT = Path(__file__).resolve().parent

HEADING_RE = re.compile(r"(?m)^\s*#{1,6}\s+(.+?)\s*$")
SHA_PATH_RE = re.compile(r"/documents/([0-9a-f]{64})/([^/]+)$")


class BlockDumper(yaml.SafeDumper):
    """Dump long/multiline evidence quotes as literal blocks."""

    def ignore_aliases(self, data):
        return True


def _represent_str(dumper, data):
    style = "|" if ("\n" in data or len(data) > 200) else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", data, style=style)


BlockDumper.add_representer(str, _represent_str)


def split_blocks(text):
    """Split the top-level YAML list into verbatim item blocks."""
    starts = [m.start() for m in re.finditer(r"(?m)^- question_id:", text)]
    if not starts:
        raise SystemExit("no '- question_id:' blocks found")
    blocks = []
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else len(text)
        blocks.append(text[start:end])
    return blocks


def manual_of(document_answer):
    match = SHA_PATH_RE.search(str(document_answer.get("attachment_path", "")))
    if match is None:
        raise SystemExit("unexpected attachment_path: %r" % document_answer.get("attachment_path"))
    sha256, file_name = match.group(1), match.group(2)
    stem = re.sub(r"\.(pdf|docx)$", "", file_name, flags=re.IGNORECASE)
    return {
        "file_name": file_name,
        "stem": stem,
        "attachment_path": document_answer.get("attachment_path"),
        "sha256": sha256,
        "document_id": "doc-" + sha256[:32],
    }


def srm_sources(document_answers):
    result = []
    for document in document_answers:
        for source in document.get("sources") or []:
            result.append(
                {
                    "item_no": source.get("item_no"),
                    "item_uuid": source.get("item_uuid"),
                    "brand_style": source.get("brand_style"),
                    "brand_name": source.get("brand_name"),
                    "supplier_no": source.get("supplier_no"),
                    "supplier_name": source.get("supplier_name"),
                    "original_file_name": source.get("original_file_name"),
                    "file_url": source.get("file_url"),
                    "fetched_at": source.get("fetched_at"),
                }
            )
    return result


def category_of(question):
    lowered = question.lower()
    if "pin" in lowered or "管脚" in question or "引脚" in question:
        return "pinout"
    if "类型" in question and ("元器件" in question or "器件" in question):
        return "device_type"
    return "parameter_lookup"


def difficulty_of(question):
    if "所有" in question or "逐项" in question or "list all" in question.lower():
        return "hard"
    return "medium"


def evidence_of(record, limit=None):
    """Build golden evidence from the recorded quotes, preserving quote text."""
    evidence = []
    seen = set()
    for document in record.get("document_answers") or []:
        for quote in document.get("原文引用") or []:
            text = str(quote).strip()
            if not text or text in seen:
                continue
            seen.add(text)
            heading = HEADING_RE.search(text)
            is_table = "<table" in text.lower() or "| ---" in text or text.startswith("|")
            evidence.append(
                {
                    "evidence_id": "%s-ev%03d" % (record["question_id"], len(evidence) + 1),
                    "page": None,
                    "type": "table" if is_table else "text",
                    "section": heading.group(1).strip() if heading else "手册原文",
                    "quote": text,
                }
            )
            if limit is not None and len(evidence) >= limit:
                return evidence
    return evidence


def adapter_case(record, index, manuals, evidence):
    stem = manuals[0]["stem"]
    return {
        "id": index,
        "difficulty": difficulty_of(record["question"]),
        "data_source": "Trajectory",
        "datasheet_name": stem,
        "material_code": record.get("material_code"),
        "document_page_count": None,
        # Schema 1.3 requires this exact legacy form. The real doc-<hash> id
        # lives in metadata and is applied by run_single_manual_eval.py.
        "document_id": "legacy:" + stem,
        "split": "test",
        "category": category_of(record["question"]),
        "runnable": True,
        "question": record["question"],
        "gold_answer": record["answer"],
        "expected_response": "answer",
        "answer_values": [],
        "derivation": None,
        "evidence": evidence,
        "retrieval_requirements": [],
        "source_review": {
            "status": "ai_verified",
            "notes": "来自 Langfuse 20 题答案合并集；未做工程师对照 PDF 的终审。",
        },
    }


def build_adapter(records, source_sha, title, rule):
    cases = []
    case_meta = {}
    document_ids = {}
    for index, record in enumerate(records, start=1):
        manuals = [manual_of(item) for item in record["document_answers"]]
        evidence = evidence_of(record)
        if not evidence:
            raise SystemExit("no evidence quotes for %s" % record["question_id"])
        case = adapter_case(record, index, manuals, evidence)
        cases.append(case)
        document_ids[str(index)] = [item["document_id"] for item in manuals]
        case_meta[str(index)] = {
            "question_id": record["question_id"],
            "source_index": record.get("source_index"),
            "material_code": record.get("material_code"),
            "manual_count": len(manuals),
            "manual_files": [item["file_name"] for item in manuals],
            "document_ids": [item["document_id"] for item in manuals],
            "srm_list": srm_sources(record["document_answers"]),
            "source_status": record.get("status"),
            "source_review_status": record.get("review_status"),
        }
    return {
        "schema_version": "1.3",
        "metadata": {
            "title": title,
            "source_file": str(SRC),
            "source_sha256": source_sha,
            "grouping_rule": rule,
            "adapter_note": (
                "question/gold_answer 原样来自源文件；difficulty/category 由问题文本启发式生成，"
                "仅作为评测元数据；evidence 由源文件“原文引用”生成；"
                "case.document_id 为通过 schema 1.3 校验的 legacy 标签，"
                "真实 doc-<sha[:32]> 见 document_ids。"
            ),
            "document_ids": document_ids,
            "cases": case_meta,
        },
        "cases": cases,
    }


def dump(path, payload):
    text = yaml.dump(
        payload,
        Dumper=BlockDumper,
        allow_unicode=True,
        sort_keys=False,
        width=100000,
        default_flow_style=False,
    )
    path.write_text(text, encoding="utf-8")
    return len(text.encode("utf-8"))


def main():
    source_text = SRC.read_text(encoding="utf-8")
    source_sha = hashlib.sha256(source_text.encode("utf-8")).hexdigest()
    blocks = split_blocks(source_text)
    records = [yaml.safe_load(block)[0] for block in blocks]
    if len(records) != 20:
        raise SystemExit("expected 20 records, got %d" % len(records))

    groups = {"single": [], "multi": []}
    for block, record in zip(blocks, records):
        count = len({item.get("attachment_path") for item in record["document_answers"]})
        groups["single" if count == 1 else "multi"].append((block, record))

    expected = {"single": 3, "multi": 17}
    for name, items in groups.items():
        if len(items) != expected[name]:
            raise SystemExit("%s: expected %d, got %d" % (name, expected[name], len(items)))

    # Raw, byte-preserving group files.
    raw = {}
    for name in ("single", "multi"):
        text = "".join(block for block, _ in groups[name])
        if not text.endswith("\n"):
            text += "\n"
        path = OUT / ("%s_manual_%d.yaml" % (name, len(groups[name])))
        path.write_text(text, encoding="utf-8")
        raw[name] = path
        # Re-read and prove every item is byte-identical to its source block.
        loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        if len(loaded) != len(groups[name]):
            raise SystemExit("%s item count mismatch" % path)
        for (block, record), item in zip(groups[name], loaded):
            if item != record:
                raise SystemExit("%s changed fields for %s" % (path, record["question_id"]))
            if block.strip() not in source_text:
                raise SystemExit("%s block is not verbatim" % record["question_id"])

    # Schema 1.3 adapters.
    single_records = [record for _, record in groups["single"]]
    multi_records = [record for _, record in groups["multi"]]
    single_adapter = build_adapter(
        single_records,
        source_sha,
        "Langfuse 20 题 · 单手册 3 题",
        "document_answers 去重 attachment_path 数 == 1",
    )
    multi_adapter = build_adapter(
        multi_records,
        source_sha,
        "Langfuse 20 题 · 多手册 17 题",
        "document_answers 去重 attachment_path 数 >= 2",
    )
    dump(OUT / "single_manual_3.eval_golden.yaml", single_adapter)
    dump(OUT / "multi_manual_17.eval_golden.yaml", multi_adapter)

    print("wrote raw:", ", ".join(str(p.name) for p in raw.values()))
    print("wrote adapters: single=3, multi=17")
    for name in ("single", "multi"):
        print("%s ids: %s" % (name, ", ".join(r["question_id"] for _, r in groups[name])))


if __name__ == "__main__":
    main()
