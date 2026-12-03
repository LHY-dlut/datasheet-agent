import json
import logging

from datasheet_agent.observability import JsonFormatter, request_id_context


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
