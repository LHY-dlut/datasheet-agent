"""CLI parameter path tests for ``datasheet-agent-evaluate``."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import datasheet_agent.evaluation.cli as cli
from datasheet_agent.evaluation.runner import (
    AtomicOnlineEvaluationReport,
    OnlineEvaluationReport,
    OnlineRunConfig,
)


def _empty_atomic_report() -> AtomicOnlineEvaluationReport:
    return AtomicOnlineEvaluationReport(
        generated_at=datetime.now(UTC),
        config=OnlineRunConfig(),
        source_versions={"index_version": "unspecified"},
        mode_metrics=[],
        cases=[],
    )


def _empty_online_report() -> OnlineEvaluationReport:
    return OnlineEvaluationReport(
        generated_at=datetime.now(UTC),
        config=OnlineRunConfig(),
        golden_cases=1,
        runnable_cases=0,
        mapped_cases=0,
        mode_metrics=[],
    )


def _write_minimal_dataset(tmp_path: Path) -> Path:
    """One non-runnable case is enough to satisfy ``min_length=1`` without scoring."""
    path = tmp_path / "eval_golden.yaml"
    path.write_text(
        "schema_version: '1.3'\n"
        "metadata: {}\n"
        "cases:\n"
        "  - id: 1\n"
        "    difficulty: easy\n"
        "    data_source: Generated\n"
        "    datasheet_name: manual-a\n"
        "    document_page_count: 1\n"
        "    document_id: legacy:manual-a\n"
        "    split: test\n"
        "    category: parameter_lookup\n"
        "    runnable: false\n"
        "    question: 'unused'\n"
        "    gold_answer: '-'\n"
        "    expected_response: refuse\n"
        "    evidence:\n"
        "      - evidence_id: ev-a\n"
        "        type: paragraph\n"
        "        section: A\n"
        "        quote: 'placeholder'\n"
        "    source_review:\n"
        "      status: ai_verified\n"
        "      notes: placeholder\n",
        encoding="utf-8",
    )
    return path


def _write_atomic_dataset(tmp_path: Path, golden_path: Path) -> Path:
    """Derive the atomic dataset from the golden YAML so validation succeeds."""
    from datasheet_agent.evaluation.atomic import write_atomic_dataset
    from datasheet_agent.evaluation.loader import load_golden_dataset

    path = tmp_path / "atomic.yaml"
    write_atomic_dataset(load_golden_dataset(golden_path), golden_path, path)
    return path


def _write_evidence_map(tmp_path: Path) -> Path:
    path = tmp_path / "evidence_map.yaml"
    path.write_text("schema_version: '1.0'\nevidence: []\n", encoding="utf-8")
    return path


def _invoke(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr("sys.argv", ["datasheet-agent-evaluate", *args])
    cli.run()


def test_cli_rejects_atomic_online_without_paired_report_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Atomic online runs MUST supply both --report-json and --report-markdown."""
    golden = _write_minimal_dataset(tmp_path)
    atomic = _write_atomic_dataset(tmp_path, golden)
    evidence_map = _write_evidence_map(tmp_path)

    with pytest.raises(SystemExit):
        _invoke(
            monkeypatch,
            "--golden",
            str(golden),
            "--atomic",
            str(atomic),
            "--evidence-map",
            str(evidence_map),
            "--online-url",
            "http://example.invalid",
            "--report-json",
            str(tmp_path / "r.json"),
        )


def test_cli_plumbs_index_version_into_atomic_run_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    golden = _write_minimal_dataset(tmp_path)
    atomic = _write_atomic_dataset(tmp_path, golden)
    evidence_map = _write_evidence_map(tmp_path)

    captured: dict[str, Any] = {}
    fake_report = _empty_atomic_report()

    async def fake_run_atomic(atomic_dataset, evidence_map_arg, gateway, config, split):
        del atomic_dataset, evidence_map_arg, gateway, split
        captured["config"] = config
        return fake_report

    monkeypatch.setattr(cli, "run_atomic_online_evaluation", fake_run_atomic)
    written: dict[str, Path] = {}

    def fake_writer(report: Any, json_path: Path, markdown_path: Path) -> None:
        del report
        written["json"] = json_path
        written["markdown"] = markdown_path
        json_path.write_text("{}", encoding="utf-8")
        markdown_path.write_text("# atomic\n", encoding="utf-8")

    monkeypatch.setattr(cli, "write_atomic_online_report", fake_writer)

    json_path = tmp_path / "atomic.json"
    markdown_path = tmp_path / "atomic.md"
    _invoke(
        monkeypatch,
        "--golden",
        str(golden),
        "--atomic",
        str(atomic),
        "--evidence-map",
        str(evidence_map),
        "--online-url",
        "http://example.invalid",
        "--index-version",
        "es-prod-2026.09.16-rev42",
        "--report-json",
        str(json_path),
        "--report-markdown",
        str(markdown_path),
    )

    assert captured["config"].index_version == "es-prod-2026.09.16-rev42"
    assert written == {"json": json_path, "markdown": markdown_path}


def test_cli_composite_online_records_index_version_without_disturbing_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Composite runs must accept --index-version; existing behaviour preserved."""
    golden = _write_minimal_dataset(tmp_path)
    evidence_map = _write_evidence_map(tmp_path)

    captured: dict[str, Any] = {}
    fake_report = _empty_online_report()

    async def fake_run_online(dataset, evidence_map_arg, gateway, config, split, judge=None):
        del dataset, evidence_map_arg, gateway, split, judge
        captured["config"] = config
        return fake_report

    monkeypatch.setattr(cli, "run_online_evaluation", fake_run_online)
    written: dict[str, Path] = {}

    def fake_writer(report: Any, json_path: Path, markdown_path: Path) -> None:
        del report
        written["json"] = json_path
        written["markdown"] = markdown_path
        json_path.write_text("{}", encoding="utf-8")
        markdown_path.write_text("# online\n", encoding="utf-8")

    monkeypatch.setattr(cli, "write_online_report", fake_writer)

    json_path = tmp_path / "online.json"
    markdown_path = tmp_path / "online.md"
    _invoke(
        monkeypatch,
        "--golden",
        str(golden),
        "--evidence-map",
        str(evidence_map),
        "--online-url",
        "http://example.invalid",
        "--index-version",
        "es-prod-2026.09.16-rev42",
        "--report-json",
        str(json_path),
        "--report-markdown",
        str(markdown_path),
    )

    assert captured["config"].index_version == "es-prod-2026.09.16-rev42"
    assert written == {"json": json_path, "markdown": markdown_path}


def test_cli_composite_online_rejects_unpaired_report_paths(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Composite online runs also require both report files when either is given."""
    golden = _write_minimal_dataset(tmp_path)
    evidence_map = _write_evidence_map(tmp_path)

    with pytest.raises(SystemExit):
        _invoke(
            monkeypatch,
            "--golden",
            str(golden),
            "--evidence-map",
            str(evidence_map),
            "--online-url",
            "http://example.invalid",
            "--report-json",
            str(tmp_path / "r.json"),
        )


def _write_experiment_config(tmp_path: Path) -> Path:
    path = tmp_path / "experiment.json"
    path.write_text(
        json.dumps(
            {
                "label": "hybrid-80-20",
                "modes": ["hybrid"],
                "weights_status": "applied",
                "requested_bm25_rrf_weight": 8.0,
                "requested_vector_rrf_weight": 2.0,
                "effective_bm25_rrf_weight": 1.6,
                "effective_vector_rrf_weight": 0.4,
                "bm25_top_k": 50,
                "vector_top_k": 50,
                "num_candidates": 300,
                "rrf_window": 60,
                "rrf_rank_constant": 60,
                "rerank_top_n": 50,
                "rerank_raw_rank_weight": 0.40,
                "elasticsearch_index_name": "datasheet-agent-chunks-test",
                "elasticsearch_index_alias": "datasheet-agent-chunks-test-current",
            }
        ),
        encoding="utf-8",
    )
    return path


def test_cli_plumbs_experiment_config_into_online_run_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    golden = _write_minimal_dataset(tmp_path)
    atomic = _write_atomic_dataset(tmp_path, golden)
    evidence_map = _write_evidence_map(tmp_path)
    experiment_path = _write_experiment_config(tmp_path)

    captured: dict[str, Any] = {}

    async def fake_run_atomic(atomic_dataset, evidence_map_arg, gateway, config, split):
        del atomic_dataset, evidence_map_arg, gateway, split
        captured["config"] = config
        return _empty_atomic_report()

    monkeypatch.setattr(cli, "run_atomic_online_evaluation", fake_run_atomic)
    monkeypatch.setattr(
        cli,
        "write_atomic_online_report",
        lambda report, json_path, markdown_path: (
            json_path.write_text("{}", encoding="utf-8"),
            markdown_path.write_text("# atomic\n", encoding="utf-8"),
        ),
    )

    _invoke(
        monkeypatch,
        "--golden",
        str(golden),
        "--atomic",
        str(atomic),
        "--evidence-map",
        str(evidence_map),
        "--online-url",
        "http://example.invalid",
        "--experiment-config",
        str(experiment_path),
        "--report-json",
        str(tmp_path / "r.json"),
        "--report-markdown",
        str(tmp_path / "r.md"),
    )

    assert captured["config"].experiment is not None
    assert captured["config"].experiment.label == "hybrid-80-20"
    assert captured["config"].experiment.requested_bm25_rrf_weight == 8.0


def test_cli_rejects_experiment_config_without_index_identity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An experiment snapshot that cannot name the physical index is rejected."""

    golden = _write_minimal_dataset(tmp_path)
    atomic = _write_atomic_dataset(tmp_path, golden)
    evidence_map = _write_evidence_map(tmp_path)
    experiment = json.loads(_write_experiment_config(tmp_path).read_text(encoding="utf-8"))
    del experiment["elasticsearch_index_name"]
    incomplete = tmp_path / "experiment-missing-index.json"
    incomplete.write_text(json.dumps(experiment), encoding="utf-8")

    with pytest.raises(SystemExit):
        _invoke(
            monkeypatch,
            "--golden",
            str(golden),
            "--atomic",
            str(atomic),
            "--evidence-map",
            str(evidence_map),
            "--online-url",
            "http://example.invalid",
            "--experiment-config",
            str(incomplete),
            "--report-json",
            str(tmp_path / "r.json"),
            "--report-markdown",
            str(tmp_path / "r.md"),
        )


def test_cli_rejects_unreadable_experiment_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    golden = _write_minimal_dataset(tmp_path)
    atomic = _write_atomic_dataset(tmp_path, golden)
    evidence_map = _write_evidence_map(tmp_path)

    with pytest.raises(SystemExit):
        _invoke(
            monkeypatch,
            "--golden",
            str(golden),
            "--atomic",
            str(atomic),
            "--evidence-map",
            str(evidence_map),
            "--online-url",
            "http://example.invalid",
            "--experiment-config",
            str(tmp_path / "missing.json"),
            "--report-json",
            str(tmp_path / "r.json"),
            "--report-markdown",
            str(tmp_path / "r.md"),
        )
