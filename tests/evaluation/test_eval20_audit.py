import argparse
import importlib
import json
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.judge import judge_evidence_window

EVAL20 = Path(__file__).resolve().parents[2] / "dataset" / "eval_20"


def test_q010_shared_public_manual_retains_both_source_models(monkeypatch):
    monkeypatch.syspath_prepend(str(EVAL20))
    runner = importlib.import_module("run_multi_manual_local")
    record = runner.source_by_question(runner.SOURCE)["q010"]
    sources = runner.documents_for(record, {})
    mxic = [doc for doc in sources if doc["sources"][0]["brand_style"].startswith("MX25L")]
    assert len(mxic) == 2
    remap = {doc["document_id"]: "doc-public-mxic" for doc in mxic}
    merged = runner.documents_for(record, remap)
    assert len(sources) == 7 and len(merged) == 6
    (manual,) = [doc for doc in merged if doc["document_id"] == "doc-public-mxic"]
    assert manual["file_name"] == mxic[0]["file_name"]
    assert {(s["brand_style"], s["file_name"]) for s in manual["sources"]} == {
        ("MX25L51245GMI-08G", "FDS2019031310253287.pdf"),
        ("MX25L51245GMI-10G", "Spec2026020200201.pdf"),
    }


def test_judge_keeps_second_manual_and_records_excerpt_truncation():
    evidence = [Evidence(document_id="large", chunk_id=f"row-{i}", text="value") for i in range(25)]
    evidence.append(Evidence(document_id="small", chunk_id="only-row", text="x" * 3001))
    selected, window = judge_evidence_window(evidence)
    assert len(selected) == 20 and selected[1].chunk_id == "only-row"
    assert window["total"] == 26 and window["truncated"]
    assert window["text_truncated_chunk_ids"] == ["only-row"]


async def test_unready_case_stays_in_report_without_model_call(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(EVAL20))
    runner = importlib.import_module("run_multi_manual_local")
    metrics = importlib.import_module("report_quality_metrics")

    async def missing(_client, _document_id):
        return None, "not ingested"

    monkeypatch.setattr(runner, "document_status", missing)
    monkeypatch.setattr(
        runner,
        "get_settings",
        lambda: SimpleNamespace(
            llm_model="test",
            judge_llm_model="test",
        ),
    )
    path = tmp_path / "result.json"
    args = argparse.Namespace(
        golden=runner.DEFAULT_GOLDEN,
        source=runner.SOURCE,
        document_map=EVAL20 / "local_document_map.json",
        base_url="http://example.test",
        agent_model="test",
        judge_model="test",
        review_timeout=10,
        concurrency=1,
        case_ids=[7],
        report=path,
        dry_run=False,
    )
    with patch.dict(os.environ):
        await runner.run(args)
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["selected_ids"] == report["skipped_ids"] == [7]
    row = report["cases"][0]
    assert row["question_id"] == "q009"
    assert len(row["expected_document_ids"]) == len(row["missing_documents"]) == 4
    assert row["document_ids"] == [] and row["tool_calls"] is None
    assert "未采集" in path.with_suffix(".md").read_text(encoding="utf-8")
    assert metrics.summarize(metrics.selected_rows(report))["error"] == 1


def test_legacy_skips_and_missing_manuals_count_in_quality_metrics(monkeypatch):
    monkeypatch.syspath_prepend(str(EVAL20))
    metrics = importlib.import_module("report_quality_metrics")
    report = {
        "selected_ids": [1],
        "skipped_ids": [2],
        "cases": [
            {
                "id": 1,
                "judge": {"verdict": "pass"},
                "review_status": "answered",
                "warnings": [],
                "missing_documents": ["doc-x"],
            }
        ],
    }
    result = metrics.summarize(metrics.selected_rows(report))
    assert result["total"] == 2 and result["pass_rate"] == 0.5
    assert result["clean_pass"] == 0 and result["incomplete_pass"] == 1
