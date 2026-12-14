"""瞬时查询失败可以重试，结果未知的create不能盲目重提。"""

import httpx
import pytest

from datasheet_agent.adapters.mineru import MinerUClient, MinerUError


@pytest.mark.parametrize("failure", ["read", "timeout", 429, 503])
async def test_poll_retries_same_job_without_any_submission(failure):
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if len(calls) == 1:
            if failure == "read":
                raise httpx.ReadError("connection lost", request=request)
            if failure == "timeout":
                raise httpx.ReadTimeout("temporarily unavailable", request=request)
            return httpx.Response(failure)
        return httpx.Response(
            200,
            json={"job_id": "known-job", "status": "completed", "files": [{"status": "completed"}]},
        )

    client = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
        retry_base_seconds=0,
    )
    try:
        assert (await client.get_task("known-job")).status == "completed"
    finally:
        await client.close()
    assert calls == [("GET", "/v1/parse/jobs/known-job")] * 2


async def test_poll_retries_are_bounded_and_404_is_not_hidden():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(503 if "unavailable" in request.url.path else 404)

    client = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
        retry_base_seconds=0,
    )
    try:
        with pytest.raises(MinerUError) as error:
            await client.get_task("unavailable")
        assert error.value.status_code == 503 and len(calls) == 3
        with pytest.raises(MinerUError) as error:
            await client.get_task("missing")
        assert error.value.status_code == 404 and len(calls) == 4
    finally:
        await client.close()


async def test_create_read_error_is_unknown_and_not_automatically_retried(tmp_path):
    source = tmp_path / "manual.pdf"
    source.write_bytes(b"%PDF-test")
    calls = []

    def handler(request):
        calls.append((request.method, request.url.path))
        if request.url.path == "/v1/uploads":
            return httpx.Response(
                200, json={"id": "up", "status": "completed", "file": {"id": "file"}}
            )
        raise httpx.ReadError("create response lost", request=request)

    client = MinerUClient(
        httpx.URL("http://mineru.test"),
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
        retry_base_seconds=0,
    )
    try:
        with pytest.raises(MinerUError) as error:
            await client.submit(source)
        assert error.value.submission_outcome_unknown
    finally:
        await client.close()
    assert calls.count(("POST", "/v1/parse/jobs")) == 1
