import argparse
import asyncio
import importlib
import json
import logging
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.judge import judge_evidence_window
from datasheet_agent.observability import JsonFormatter, request_id_context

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
            trace_enabled=False,
            log_level="INFO",
            review_document_concurrency=3,
            review_synthesis_enabled=False,
            review_synthesis_reserve_seconds=60,
        ),
    )
    monkeypatch.setattr(runner, "configure_logging", lambda *_: None)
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
    assert report["review_document_concurrency"] == 3
    assert report["review_synthesis_enabled"] is False
    assert report["review_synthesis_reserve_seconds"] == 60
    row = report["cases"][0]
    assert row["question_id"] == "q009"
    assert len(row["expected_document_ids"]) == len(row["missing_documents"]) == 4
    assert row["document_ids"] == [] and row["tool_calls"] is None
    assert "未采集" in path.with_suffix(".md").read_text(encoding="utf-8")
    assert metrics.summarize(metrics.selected_rows(report))["error"] == 1


async def test_concurrent_reviews_and_failed_judges_keep_case_trace(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(EVAL20))
    runner = importlib.import_module("run_multi_manual_local")
    settings = SimpleNamespace(
        llm_model="agent",
        judge_llm_model="judge",
        trace_enabled=True,
        log_level="INFO",
        storage_root=tmp_path,
        review_max_tool_calls=4,
        review_document_concurrency=1,
        review_synthesis_enabled=True,
        review_synthesis_reserve_seconds=30,
    )
    reviews, judgments = {}, {}

    async def build(_settings, docs):
        case_trace = request_id_context.get()

        async def invoke(state, **kwargs):
            await asyncio.sleep(0)
            assert request_id_context.get() == case_trace
            reviews[state["question"]] = case_trace
            return {
                "response": SimpleNamespace(
                    answer="done", warnings=[], items=[], evidence=[], status="answered"
                )
            }

        return SimpleNamespace(graph=lambda: SimpleNamespace(ainvoke=invoke))

    class Judge:
        model = "judge"

        async def evaluate(self, case, _answer):
            judgments[case.question] = request_id_context.get()
            raise RuntimeError("controlled judge error")

        async def aclose(self):
            pass

    async def ready(*args):
        return "ready", None

    monkeypatch.setattr(runner, "document_status", ready)
    monkeypatch.setattr(runner, "get_settings", lambda: settings)
    monkeypatch.setattr(runner.OpenAICompatibleJudge, "from_settings", lambda _: Judge())
    monkeypatch.setattr(runner, "build_runtime", build)
    monkeypatch.setattr(runner, "configure_logging", lambda *_: None)
    path = tmp_path / "result.json"
    args = argparse.Namespace(
        golden=runner.DEFAULT_GOLDEN,
        source=runner.SOURCE,
        document_map=EVAL20 / "local_document_map.json",
        base_url="http://example.test",
        agent_model="agent",
        judge_model="judge",
        review_timeout=10,
        concurrency=2,
        case_ids=[1, 2],
        report=path,
        dry_run=False,
    )
    stage_logger = logging.getLogger("datasheet_agent.trace")
    handler = logging.FileHandler(tmp_path / "traces.jsonl", encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    monkeypatch.setattr(stage_logger, "handlers", [handler])
    monkeypatch.setattr(stage_logger, "level", logging.INFO)
    token = request_id_context.set("parent")
    try:
        with patch.dict(os.environ):
            await runner.run(args)
        assert request_id_context.get() == "parent"
    finally:
        request_id_context.reset(token)
        handler.close()

    report = json.loads(path.read_text(encoding="utf-8"))
    traces = {row["question"]: row["trace_id"] for row in report["cases"]}
    assert reviews == judgments == traces
    assert len({UUID(value) for value in traces.values()}) == 2
    events = [
        json.loads(line) for line in Path(report["trace_file"]).read_text("utf-8").splitlines()
    ]
    failed = [e for e in events if e["stage"] == "eval.judge" and e["event"] == "failed"]
    assert {e["request_id"] for e in failed} == set(traces.values())
    assert all(e["error_type"] == "RuntimeError" and "duration_ms" in e for e in failed)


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
