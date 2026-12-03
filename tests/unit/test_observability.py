import json
import logging

import pytest

from datasheet_agent.observability import JsonFormatter, request_id_context


@pytest.mark.parametrize(
    "kind,expected_kind", [(None, None), ("invalid", "invalid"), ("private-code", None)]
)
def test_stage_failure_records_ids_duration_without_exception_text(tmp_path, kind, expected_kind):
    from datasheet_agent.observability import trace_stage

    path = tmp_path / "trace.jsonl"
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(JsonFormatter(include_exceptions=False))
    logger = logging.getLogger("datasheet_agent.trace")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    token = request_id_context.set("upload-request")
    try:
        with (
            pytest.raises(ValueError),
            trace_stage("mineru.download", document_id="doc-1", task_id="job-1"),
        ):
            error = ValueError("private-provider-error")
            error.kind = kind
            raise error
    finally:
        request_id_context.reset(token)
        logger.removeHandler(handler)
        handler.close()
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [e["event"] for e in events] == ["started", "failed"]
    assert events[-1]["error_type"] == "ValueError"
    assert events[-1].get("error_kind") == expected_kind
    assert events[-1]["duration_ms"] >= 0
    assert all(e["request_id"] == "upload-request" for e in events)
    assert all(e["document_id"] == "doc-1" and e["task_id"] == "job-1" for e in events)
    assert "private-provider-error" not in path.read_text(encoding="utf-8")
    assert "private-code" not in path.read_text(encoding="utf-8")


def test_review_diagnostics_survive_json_formatting():
    token = request_id_context.set("review-request")
    try:
        record = logging.makeLogRecord(
            {
                "name": "datasheet_agent.agent.review",
                "levelname": "WARNING",
                "msg": "Review investigation failed",
                "stage": "investigate",
                "document_id": "doc-1",
                "duration_ms": 12.5,
                "error_type": "TimeoutError",
            }
        )
        payload = json.loads(JsonFormatter().format(record))
    finally:
        request_id_context.reset(token)
    assert payload["request_id"] == "review-request"
    assert payload["stage"] == "investigate"
    assert payload["document_id"] == "doc-1"
    assert payload["duration_ms"] == 12.5
    assert payload["error_type"] == "TimeoutError"
