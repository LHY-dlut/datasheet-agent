"""实际HTTP协议验证：安装包脚本独立运行，不依赖后端Python模块或外部模型。"""

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / ".agents/skills/datasheet-reader/scripts/datasheet_client.py"
spec = importlib.util.spec_from_file_location("skill_client", SCRIPT)
api = importlib.util.module_from_spec(spec)
spec.loader.exec_module(api)


@pytest.fixture
def http_service():
    calls, polls = [], []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, payload, code=200):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Request-ID", "test-trace")
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode())

        def do_GET(self):
            path = urlsplit(self.path).path
            calls.append(("GET", self.path, dict(self.headers), None))
            if path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "http://example.test")
                self.end_headers()
            elif path.startswith("/v1/components/"):
                self.reply({"documents": [{"file_name": "a.pdf", "ingestible": True}]})
            elif path == "/v1/documents/doc-test":
                self.reply(
                    {"document_id": "doc-test", "status": polls.pop(0) if polls else "ready"}
                )
            elif path.startswith("/v1/parameter-extractions/"):
                self.reply({"job_id": "ext-test", "status": polls.pop(0) if polls else "completed"})
            else:
                self.reply(
                    {
                        "document": {"document_id": "doc-test"},
                        "evidence": {"document_id": "doc-test", "text": "VOH Min 2.4 V"},
                    }
                )

        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            calls.append(("POST", self.path, dict(self.headers), body))
            if self.path == "/v1/documents":
                self.reply({"document_id": "doc-test", "status": "parsing"}, 202)
            elif self.path == "/v1/parameter-extractions":
                self.reply({"job_id": "ext-test", "status": "running"}, 202)
            elif self.path == "/v1/ask":
                self.reply({"error": {"code": "unavailable"}}, 503)
            else:
                self.reply({"document_id": "doc-test", "results": []})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever, daemon=True)
    worker.start()
    env = {
        "DATASHEET_API_BASE_URL": f"http://127.0.0.1:{server.server_port}",
        "DATASHEET_API_TOKEN": "gateway-test",
        "DATASHEET_SRM_TOKEN": "srm-test",
    }
    try:
        yield api.Client(env), calls, polls, env
    finally:
        server.shutdown()
        server.server_close()
        worker.join(timeout=2)


def test_upload_wait_search_and_evidence_on_real_http(http_service, tmp_path):
    client, calls, polls, _ = http_service
    source = tmp_path / "中文手册.pdf"
    source.write_bytes(b"%PDF-1.7 mock")
    uploaded = client.upload(source)
    assert uploaded["http_status"] == 202
    assert uploaded["request_id"] == "test-trace"
    assert 'name="file"' in calls[-1][3].decode()
    assert source.read_bytes() in calls[-1][3]
    polls.extend(["indexing", "ready"])
    ready = client.wait("document", uploaded["payload"]["document_id"], interval=0.001, timeout=1)
    assert ready["polls"] == 2 and ready["response"]["payload"]["status"] == "ready"
    client.request(
        "POST",
        "/v1/search:batch",
        {"document_id": "doc-test", "queries": [{"query_id": "voh", "query": "VOH", "limit": 4}]},
    )
    result = client.request(
        "GET", "/v1/evidence/chunk-test", query={"expected_document_id": "doc-test"}
    )
    assert result["payload"]["evidence"]["text"] == "VOH Min 2.4 V"
    assert parse_qs(urlsplit(calls[-1][1]).query)["expected_document_id"] == ["doc-test"]


def test_component_credentials_are_scoped_and_extraction_only_polls_once_submitted(http_service):
    client, calls, polls, _ = http_service
    client.request("GET", "/v1/components/001234567890/documents")
    assert {k.lower(): v for k, v in calls[-1][2].items()}["coclaw-token"] == "srm-test"
    job = client.request(
        "POST",
        "/v1/parameter-extractions",
        {"document_ids": ["doc-test"], "parameter_keys": ["voh"], "wait": False},
    )
    assert "coclaw-token" not in {k.lower(): v for k, v in calls[-1][2].items()}
    polls.extend(["running", "partial"])
    result = client.wait("extraction", job["payload"]["job_id"], interval=0.001, timeout=1)
    assert result["response"]["payload"]["status"] == "partial"
    assert sum(c[0] == "POST" and c[1] == "/v1/parameter-extractions" for c in calls) == 1


def test_post_failure_not_replayed_and_failed_doc_is_terminal(http_service):
    client, calls, polls, _ = http_service
    with pytest.raises(api.ClientError) as err:
        client.request("POST", "/v1/ask", {"question": "q"})
    assert err.value.status == 503 and err.value.submitted
    assert len(calls) == 1
    polls.append("failed")
    result = client.wait("document", "doc-test", timeout=1, interval=0.001)
    assert (
        result["wait_status"] == "finished" and result["response"]["payload"]["status"] == "failed"
    )


def test_wait_timeout_preserves_original_id_without_resubmitting(http_service):
    client, calls, polls, _ = http_service
    polls.extend(["parsing"] * 30)
    result = client.wait("document", "doc-test", timeout=0.025, interval=0.01)
    assert result["wait_status"] == "timeout_waiting" and result["id"] == "doc-test"
    assert all(c[0] == "GET" for c in calls)


def test_cli_preserves_responses_and_redacts_secrets(http_service, monkeypatch, tmp_path, capsys):
    _, calls, _, env = http_service
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    body = tmp_path / "request.json"
    body.write_text('{"document_ids":["doc-test"],"parameter_keys":["voh"]}', encoding="utf8")
    output = tmp_path / "out.json"
    assert (
        api.main(
            [
                "--output",
                str(output),
                "request",
                "POST",
                "/v1/parameter-extractions",
                "--body-file",
                str(body),
            ]
        )
        == 0
    )
    assert json.loads(output.read_text())["payload"]["job_id"] == "ext-test"
    before = output.read_bytes()
    assert api.main(["--output", str(output), "request", "GET", "/health/live"]) == 1
    assert before == output.read_bytes() and len(calls) == 1
    assert "gateway-test" not in capsys.readouterr().out


def test_cli_keeps_repeated_query_parameters_for_cached_parameter_filters(
    http_service, monkeypatch
):
    _, calls, _, env = http_service
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert (
        api.main(
            [
                "request",
                "GET",
                "/v1/documents/doc-test/parameters",
                "--query",
                "parameter_keys=voh",
                "--query",
                "parameter_keys=vol",
            ]
        )
        == 0
    )
    assert parse_qs(urlsplit(calls[-1][1]).query)["parameter_keys"] == ["voh", "vol"]


@pytest.mark.parametrize(
    "path", ["https://evil.test", "//evil.test/a", "/mcp", "/../config", "/v1/%2e%2e"]
)
def test_unsupported_paths_rejected_before_network(http_service, path):
    client, calls, _, _ = http_service
    with pytest.raises(api.ClientError):
        client.request("GET", path)
    assert not calls


def test_generated_openapi_matches_source_and_covers_actual_script_routes():
    import runpy

    exporter = runpy.run_path(str(ROOT / "deployment/export_skill_openapi.py"))
    snapshot = ROOT / ".agents/skills/datasheet-reader/references/openapi.json"
    assert snapshot.read_text(encoding="utf8") == exporter["render"]()
    payload = json.loads(snapshot.read_text(encoding="utf8"))
    assert "/v1/parameter-extractions" in payload["paths"]
    assert "/mcp" not in payload["paths"]
