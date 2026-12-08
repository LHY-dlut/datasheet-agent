import argparse
import importlib.util
import json
import sys
from pathlib import Path

import pytest
import yaml

from datasheet_agent.evaluation.internal_split import source_digest, split_manual_cases


def load_script(name):
    path = Path(__file__).resolve().parents[2] / "dataset/internal/gold20" / f"{name}.py"
    spec = importlib.util.spec_from_file_location("internal_" + name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def candidate():
    return split_manual_cases(
        [
            {
                "question_id": "q001",
                "question": "What is the voltage?",
                "answer": "parent summary",
                "document_answers": [
                    {
                        "attachment_path": "answer_artifacts/documents/" + "a" * 64 + "/one.pdf",
                        "sources": [{"brand_style": "<M1>"}],
                        "answer": "3 V",
                        "原文引用": ["3 V typ"],
                    }
                ],
            }
        ],
        "source",
    )


async def test_default_inventory_never_builds_a_model_or_queries_network(
    tmp_path, monkeypatch, capsys
):
    module = load_script("run_single")
    path = tmp_path / "cases.yaml"
    path.write_text(yaml.safe_dump(candidate()), encoding="utf-8")
    monkeypatch.setattr(
        module.chat, "build_graph", lambda *_a: pytest.fail("model must not be built")
    )
    monkeypatch.setattr(
        module.httpx, "AsyncClient", lambda **_k: pytest.fail("network not requested")
    )
    args = argparse.Namespace(
        candidates=path, reviews=None, document_map=None, probe=False, run=False
    )
    await module.run(args)
    report = json.loads(capsys.readouterr().out)
    assert report["selected"] == 1 and report["model_calls"] == 0
    assert report["cases"][0]["status"] == "review_pending"


def test_parent_coverage_distinguishes_no_run_from_a_failed_answer():
    module = load_script("coverage")
    data = candidate()
    unrun = module.render(data, {})
    assert "尚未评测" in unrun and "&lt;M1&gt;" in unrun
    identity = data["cases"][0]["child_id"]
    page = module.render(
        data,
        {
            "source_sha256": "source",
            "cases": [
                {
                    "child_id": identity,
                    "source_state": "ready",
                    "answer": "wrong voltage",
                    "judge": {"verdict": "fail"},
                    "agent_error": None,
                }
            ],
        },
    )
    assert "wrong voltage" not in page
    assert "| fail" in page
    with pytest.raises(ValueError, match="different source"):
        module.render(data, {"source_sha256": "other", "cases": []})
    with pytest.raises(ValueError, match="unknown or duplicate"):
        module.render(data, {"source_sha256": "source", "cases": [{"child_id": "unknown"}]})


@pytest.mark.parametrize("snapshot_matches", [True, False])
def test_coverage_cli_requires_the_actual_candidate_snapshot(
    tmp_path, monkeypatch, snapshot_matches
):
    module = load_script("coverage")
    raw = yaml.safe_dump(candidate()).encode()
    candidates = tmp_path / "candidates.yaml"
    candidates.write_bytes(raw)
    report = tmp_path / "report.json"
    report.write_text(
        json.dumps(
            {
                "source_sha256": "source",
                "candidate_sha256": source_digest(raw) if snapshot_matches else "old-snapshot",
                "cases": [],
            }
        ),
        encoding="utf-8",
    )
    output = tmp_path / "coverage.html"
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "coverage",
            "--candidates",
            str(candidates),
            "--report",
            str(report),
            "--output",
            str(output),
        ],
    )
    if snapshot_matches:
        module.main()
        assert output.is_file()
    else:
        with pytest.raises(ValueError, match="candidate snapshot"):
            module.main()
        assert not output.exists()
