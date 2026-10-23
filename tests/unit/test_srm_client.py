import json

import httpx
import pytest

from datasheet_agent.adapters.srm import (
    SRMAttachment,
    SRMAuth,
    SRMClient,
    SRMDownloadTooLargeError,
)


async def test_srm_client_signs_query_and_preserves_distinct_attachment_urls() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path.endswith("/signature/generate"):
            payload = json.loads(request.content)
            assert payload["method"] == "POST"
            assert payload["path"] == "/external/item/split"
            assert request.headers["X-Auth-Value"] == "secret"
            return httpx.Response(200, json={"data": "signed-request-value"})
        assert request.headers["X-Auth-Signature"] == "signed-request-value"
        return httpx.Response(
            200,
            json={
                "code": {"code": "0000"},
                "bo": {
                    "list": [
                        {
                            "itemNo": "002010300023",
                            "itemUuid": "uuid-1",
                            "brandStyle": "ABC",
                            "itemName": "part",
                            "specpdfFile": "https://files.test/SPEC001.pdf",
                        },
                        {
                            "itemNo": "002010300023",
                            "itemUuid": "uuid-1",
                            "brandStyle": "ABC",
                            "itemName": "part",
                            "specpdfFile": "https://files.test/SPEC002.pdf",
                        },
                    ]
                },
            },
        )

    client = SRMClient(
        httpx.URL("https://srm.test/external/item/split"),
        httpx.URL("https://srm.test/signature/generate"),
        tenant_id="tenant",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    documents = await client.query_documents(["002010300023"], SRMAuth("000001", "secret", "app"))
    await client.close()

    # Numeric filename suffixes do not establish a revision relationship,
    # even when both attachments belong to the same item and model.
    assert [document.file_name for document in documents] == ["SPEC001.pdf", "SPEC002.pdf"]
    assert len(requests) == 2


async def test_srm_client_downloads_with_per_request_auth() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Emp-No"] == "000001"
        assert request.headers["X-Auth-Value"] == "secret"
        return httpx.Response(
            200, content=b"%PDF-test", headers={"content-type": "application/pdf"}
        )

    client = SRMClient(
        httpx.URL("https://srm.test/external/item/split"),
        httpx.URL("https://srm.test/signature/generate"),
        tenant_id="tenant",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    attachment = SRMAttachment(
        material_code="002010300023",
        item_uuid="uuid-1",
        brand_style="ABC",
        item_name="part",
        file_name="manual.pdf",
        file_url="https://files.test/manual.pdf",
        file_type="PDF",
    )
    downloaded = await client.download(attachment, SRMAuth("000001", "secret"), max_bytes=100)
    await client.close()

    assert downloaded.body == b"%PDF-test"
    assert downloaded.content_type == "application/pdf"


@pytest.mark.parametrize("declared_size", [True, False])
async def test_download_limit_is_typed_with_or_without_content_length(declared_size) -> None:
    class Body(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b"%PDF-"
            yield b"too-large"

    def handler(request):
        return httpx.Response(
            200,
            headers={"content-length": "14"} if declared_size else {},
            stream=Body(),
        )

    client = SRMClient(
        httpx.URL("https://srm.test/query"),
        httpx.URL("https://srm.test/signature"),
        tenant_id="tenant",
        timeout_seconds=1,
        transport=httpx.MockTransport(handler),
    )
    attachment = SRMAttachment(
        material_code="002010300023",
        item_uuid="uuid-1",
        brand_style="ABC",
        item_name="part",
        file_name="manual.pdf",
        file_url="https://files.test/manual.pdf",
        file_type="PDF",
    )
    try:
        with pytest.raises(SRMDownloadTooLargeError, match="download limit"):
            await client.download(attachment, SRMAuth("000001", "secret"), max_bytes=10)
    finally:
        await client.close()
