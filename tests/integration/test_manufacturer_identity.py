"""SRM候选到Review回答保留厂家/型号配对，不泄露下载信息。"""

from datetime import datetime, timezone
from time import monotonic
from types import SimpleNamespace
from unittest.mock import AsyncMock

from datasheet_agent.adapters.srm import SRMAttachment, SRMAuth
from datasheet_agent.agent.review import ReviewRuntime
from datasheet_agent.agent.review_models import Item
from datasheet_agent.agent.review_synthesis import target_names
from datasheet_agent.config import Settings
from datasheet_agent.datasheets.service import resolve_datasheet
from datasheet_agent.domain import SRMSource


async def test_candidate_to_prepare_keeps_all_manufacturers_after_pdf_deduplication():
    sources = [
        SRMSource(
            item_no="012090100042",
            item_uuid="same-file",
            item_name="part",
            brand_name=brand,
            brand_style=model,
            supplier_no="s",
            supplier_name="supplier",
            supplier_record_id=model,
            material_status="PL",
            attachment_field="specpdfFile",
            original_file_name="series.pdf",
            file_url="https://private.test/manual.pdf",
            fetched_at=datetime.now(timezone.utc),
        )
        for brand, model in [("甲厂", "MPN-A-完整后缀"), ("乙厂", "MPN-B-完整后缀")]
    ]
    attachment = SRMAttachment(
        material_code="012090100042",
        item_uuid="same-file",
        brand_style="MPN-A-完整后缀",
        item_name="part",
        file_name="series.pdf",
        file_url="https://private.test/manual.pdf",
        file_type="PDF",
        srm_sources=sources,
    )
    candidates = await resolve_datasheet(
        "012090100042",
        client=SimpleNamespace(query_documents=AsyncMock(return_value=[attachment])),
        auth=SRMAuth("e", "secret"),
    )
    payload = candidates[0].model_dump(mode="json")
    assert payload["brand_name"] == "甲厂"
    assert payload["model_sources"] == [
        {"brand_name": "甲厂", "brand_style": "MPN-A-完整后缀"},
        {"brand_name": "乙厂", "brand_style": "MPN-B-完整后缀"},
    ]
    assert "file_url" not in str(payload)
    runtime = ReviewRuntime(Settings(_env_file=None), None, {})
    runtime.tool = AsyncMock(
        side_effect=[{"candidates": [payload]}, {"document_id": "doc", "status": "ready"}]
    )
    result = await runtime.prepare({"component_code": "012090100042", "deadline": monotonic() + 20})
    assert len(result["documents"][0]["sources"]) == 2
    row = Item(
        id="row",
        target="MPN-A-完整后缀、MPN-B-完整后缀",
        document_ids=["doc"],
        question="q",
        status="supported",
    )
    label, note = target_names([row], result["documents"])
    assert "甲厂 MPN-A-完整后缀" in label and "乙厂 MPN-B-完整后缀" in label
    assert not note
