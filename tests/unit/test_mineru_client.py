import hashlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from datasheet_agent.adapters.mineru import MinerUClient, MinerUError


def job(status="completed", **changes):
    return {
        "job_id": "job-1",
        "status": status,
        "files": [{"status": status, "output_files": {"zip": {"file_id": "zip-1"}}}],
        **changes,
    }


@pytest.mark.parametrize("reuse", [False, True])
async def test_upload_parse_and_download(tmp_path: Path, reuse: bool) -> None:
    calls = []
    pdf = tmp_path / "manual.pdf"
    pdf.write_bytes(b"%PDF-test")

    def handler(request):
        calls.append((request.method, request.url.path))
        assert "authorization" not in request.headers
        path = request.url.path
        if path == "/v1/uploads":
            assert json.loads(request.content) == {
                "filename": "manual.pdf",
                "bytes": 9,
                "mime_type": "application/pdf",
                "purpose": "parse",
                "sha256sum": hashlib.sha256(pdf.read_bytes()).hexdigest(),
            }
            return httpx.Response(
                200,
                json={
                    "id": "up-1",
                    "status": "completed" if reuse else "pending",
                    "file": {"id": "file-1"} if reuse else None,
                    "upload_url": "/v1/uploads/up-1/content",
                    "upload_method": "PUT",
                    "upload_headers": {"Content-Type": "application/pdf"},
                },
            )
        if path.endswith("/complete"):
            return httpx.Response(
                200, json={"id": "up-1", "status": "completed", "file": {"id": "file-1"}}
            )
        if request.method == "PUT":
            assert request.content == b"%PDF-test"
            assert request.headers["content-type"] == "application/pdf"
            return httpx.Response(204)
        if path == "/v1/parse/jobs":
            assert json.loads(request.content) == {
                "files": [
                    {"source": {"type": "file_id", "file_id": "file-1"}, "page_range": "all"}
                ],
                "tier": "advanced",
                "ocr_mode": "auto",
                "output_formats": ["zip"],
            }
            return httpx.Response(202, json=job("queued"))
        if path.endswith("/job-1"):
            return httpx.Response(200, json=job())
        return httpx.Response(200, content=b"PK-result")

    c = MinerUClient(
        httpx.URL("http://mineru.test"), timeout_seconds=1, transport=httpx.MockTransport(handler)
    )
    try:
        submitted = await c.submit(pdf)
        assert submitted.task_id == "job-1" and submitted.status == "queued"
        assert (await c.get_task(submitted.task_id)).status == "completed"
        assert (await c.download_result(submitted.task_id)).body == b"PK-result"
    finally:
        await c.close()
    assert ("PUT", "/v1/uploads/up-1/content") in calls if not reuse else len(calls) == 5
    assert ("GET", "/v1/files/zip-1/content") in calls


async def test_docx_submit_omits_page_range(tmp_path: Path) -> None:
    docx = tmp_path / "manual.docx"
    docx.write_bytes(b"PK-test")

    def handler(request):
        path = request.url.path
        if path == "/v1/uploads":
            assert json.loads(request.content) == {
                "filename": "manual.docx",
                "bytes": 7,
                "mime_type": (
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                ),
                "purpose": "parse",
                "sha256sum": hashlib.sha256(docx.read_bytes()).hexdigest(),
            }
            return httpx.Response(
                200,
                json={
                    "id": "up-1",
                    "status": "completed",
                    "file": {"id": "file-1"},
                },
            )
        if path == "/v1/parse/jobs":
            assert json.loads(request.content) == {
                "files": [{"source": {"type": "file_id", "file_id": "file-1"}}],
                "tier": "advanced",
                "ocr_mode": "auto",
                "output_formats": ["zip"],
            }
            return httpx.Response(202, json=job("queued"))
        return httpx.Response(200, json=job())

    c = MinerUClient(
        httpx.URL("http://mineru.test"), timeout_seconds=1, transport=httpx.MockTransport(handler)
    )
    try:
        submitted = await c.submit(docx)
        assert submitted.task_id == "job-1" and submitted.status == "queued"
    finally:
        await c.close()


@pytest.mark.parametrize(
    "target",
    ["http://storage.test/content", "http://mineru.test:81/content", "https://mineru.test/content"],
)
async def test_download_redirect_does_not_leak_key(target):
    def handler(r):
        if r.url.path.endswith("job-1"):
            assert r.headers["authorization"] == "Bearer secret"
            return httpx.Response(200, json=job())
        if r.url.path.startswith("/v1/files"):
            assert r.headers["authorization"] == "Bearer secret"
            return httpx.Response(302, headers={"location": target})
        assert "authorization" not in r.headers
        return httpx.Response(200, content=b"PK-data")

    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        api_key=SecretStr("secret"),
        transport=httpx.MockTransport(handler),
    )
    try:
        assert (await c.download_result("job-1")).body == b"PK-data"
    finally:
        await c.close()


@pytest.mark.parametrize(
    "status", ["queued", "running", "completed", "partial", "failed", "canceled"]
)
async def test_job_states(status):
    payload = job(status)
    payload["files"][0]["error"] = {"message": "parse error"}
    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)),
    )
    try:
        task = await c.get_task("job-1")
        assert task.status == status and task.error == "parse error"
    finally:
        await c.close()


@pytest.mark.parametrize("payload", [[], {}, job("unknown"), job(job_id="other"), job(files=[])])
async def test_rejects_invalid_job_responses(payload):
    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=payload)),
    )
    try:
        with pytest.raises(MinerUError):
            await c.get_task("job-1")
    finally:
        await c.close()


async def test_preserves_http_status():
    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(lambda r: httpx.Response(404)),
    )
    try:
        with pytest.raises(MinerUError) as exc:
            await c.get_task("job-1")
        assert exc.value.status_code == 404
    finally:
        await c.close()


@pytest.mark.parametrize("same_origin", [False, True])
async def test_upload_preserves_headers_and_scopes_key(tmp_path, same_origin):
    pdf = tmp_path / "manual.pdf"
    pdf.write_bytes(b"%PDF-test")
    upload_url = "/bytes" if same_origin else "http://storage.test/bytes"

    def handler(r):
        if r.url.path == "/v1/uploads":
            return httpx.Response(
                200,
                json={
                    "id": "up-1",
                    "status": "pending",
                    "upload_url": upload_url,
                    "upload_method": "PUT",
                    "upload_headers": {"X-Upload": "signed-value"},
                },
            )
        if r.url.path == "/bytes":
            assert r.headers["X-Upload"] == "signed-value"
            assert ("authorization" in r.headers) == same_origin
            return httpx.Response(204)
        if r.url.path.endswith("/complete"):
            return httpx.Response(200, json={"status": "completed", "file": {"id": "f-1"}})
        return httpx.Response(202, json=job("queued"))

    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        api_key=SecretStr("secret"),
        transport=httpx.MockTransport(handler),
    )
    try:
        assert (await c.submit(pdf)).task_id == "job-1"
    finally:
        await c.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, text="invalid JSON"),
        httpx.Response(200, json=job(files=[{"status": "completed"}])),
    ],
)
async def test_rejects_invalid_or_missing_download_result(response):
    c = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(lambda r: response),
    )
    try:
        with pytest.raises(MinerUError):
            await c.download_result("job-1")
    finally:
        await c.close()
