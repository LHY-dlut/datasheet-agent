import json

from datasheet_agent.trace_report import render_html, select_events


def test_trace_follows_mcp_links_and_escapes_html(tmp_path):
    events = [
        {"request_id": "root", "stage": "upload", "document_id": "d1"},
        {"request_id": "root", "mcp_trace_id": "child", "stage": "agent.tool.result"},
        {
            "request_id": "child",
            "stage": "mcp.read",
            "event": "failed",
            "error_type": "<script>alert(1)</script>",
            "stop_reason": "本册结果提交超时",
            "evidence_reads": 2,
        },
        {"request_id": "other", "document_id": "d2"},
    ]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events) + '\n{"unfinished":', encoding="utf-8")
    selected = select_events(path, document_id="d1")
    assert selected == events[:3]
    page = render_html(selected)
    assert '<tr class="failed">' in page
    assert "<script>" not in page and "&lt;script&gt;" in page
    assert "本册结果提交超时" in page and "evidence_reads" in page


def test_trace_from_child_id_or_child_document_finds_parent_and_siblings(tmp_path):
    events = [
        {"request_id": "parent", "stage": "agent"},
        {"request_id": "a", "document_id": "d1", "stage": "mcp.read"},
        {"request_id": "parent", "mcp_trace_id": "a"},
        {"request_id": "parent", "mcp_trace_id": "b"},
        {"request_id": "b", "stage": "mcp.search"},
        {"request_id": "unrelated"},
    ]
    path = tmp_path / "trace.jsonl"
    path.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    assert select_events(path, request_id="a") == events[:-1]
    assert select_events(path, document_id="d1") == events[:-1]
    assert select_events(path, request_id="not-in-log") == []
