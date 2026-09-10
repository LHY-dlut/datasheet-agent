from pathlib import Path

import httpx

from datasheet_agent.adapters.mineru import MinerUClient


async def test_mineru_client_uses_async_task_contract(tmp_path: Path) -> None:
    requests: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append((request.method, request.url.path))
        if request.method == "POST":
            assert b'name="files"' in request.content
            assert b'name="return_middle_json"' in request.content
            assert b"hybrid-engine" in request.content
            return httpx.Response(202, json={"task_id": "task-1", "status": "pending"})
        if request.url.path.endswith("/result"):
            return httpx.Response(200, content=b"PK-result", headers={"content-type": "zip"})
        return httpx.Response(200, json={"status": "completed"})

    pdf_path = tmp_path / "manual.pdf"
    pdf_path.write_bytes(b"%PDF-test")
    client = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )

    submitted = await client.submit(pdf_path)
    task = await client.get_task(submitted.task_id)
    result = await client.download_result(submitted.task_id)
    await client.close()

    assert task.status == "completed"
    assert result.body == b"PK-result"
    assert requests == [
        ("POST", "/tasks"),
        ("GET", "/tasks/task-1"),
        ("GET", "/tasks/task-1/result"),
    ]
