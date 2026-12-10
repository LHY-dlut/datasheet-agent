"""检索命中使用同版阅读目录章节ID，不借用归一化parent_id或陈旧ES元数据。"""

from types import SimpleNamespace

import pytest
from fastmcp import Client
from llama_index.core.schema import NodeWithScore, TextNode

from datasheet_agent.domain import ElementType
from datasheet_agent.mcp.server import create_mcp_server
from datasheet_agent.reading.service import ReadingError, ReadingService


def service():
    reading = ReadingService(None, None)
    section = SimpleNamespace(section_id="read-section", title="Electrical")
    catalog = SimpleNamespace(
        fingerprint="v1",
        chunk_by_id={"chunk-real": SimpleNamespace(section_id="read-section")},
        section_by_id={"read-section": section},
    )
    reading._resolve_document = lambda ident: (None, catalog)
    return reading


def test_batch_locations_excludes_unknown_chunk_and_rejects_changed_version():
    reading = service()
    assert set(reading.locate_sections("doc", ["chunk-real", "other"], artifact_version="v1")) == {
        "chunk-real"
    }
    with pytest.raises(ReadingError, match="changed"):
        reading.locate_sections("doc", ["chunk-real"], artifact_version="old")


async def test_search_id_can_be_used_by_section_reader_when_index_has_no_reading_id():
    reading = service()
    reading.get_outline = lambda *args, **kwargs: SimpleNamespace(
        document=SimpleNamespace(document_id="doc", revision=None), artifact_version="v1"
    )

    class Retrieval:
        async def search_batch(self, *args, **kwargs):
            return [
                [
                    NodeWithScore(
                        node=TextNode(
                            id_="chunk-real",
                            text="raw excerpt",
                            metadata={
                                "element_type": "table_row",
                                "section_id": "stale-index-id",
                                "parent_id": "normalizer-parent",
                                "page": 3,
                            },
                        )
                    )
                ]
            ]

    state = SimpleNamespace(reading_service=reading, retrieval_service=Retrieval())
    async with Client(create_mcp_server(fixed_state=state)) as client:
        result = await client.call_tool(
            "search_evidence",
            {"document_id": "doc", "queries": [{"query_id": "q", "query": "voltage"}]},
        )
    item = result.structured_content["results"][0]["evidence"][0]
    assert item["section_id"] == "read-section" and item["section_title"] == "Electrical"
    assert item["excerpt"] == "raw excerpt"


@pytest.mark.parametrize("tool", ["get_evidence", "read_document_sections"])
async def test_read_tools_preserve_original_footnotes_separately_from_content(tool):
    chunk = SimpleNamespace(
        chunk_id="raw",
        text="MAX 1.1 V",
        footnotes=["Pulse width <= 300 us"],
        conditions=[],
        page=2,
        bbox=None,
        element_type=ElementType.TABLE_ROW,
        applicable_mpn=[],
    )
    doc = SimpleNamespace(document_id="doc", revision=None)
    detail = SimpleNamespace(document=doc, artifact_version="v", chunk=chunk, section=None)
    page = SimpleNamespace(
        document=doc,
        artifact_version="v",
        blocks=[
            SimpleNamespace(
                chunk=chunk, section=SimpleNamespace(section_id="s"), entry=SimpleNamespace(seq=0)
            )
        ],
        truncated=False,
        next_cursor=None,
    )
    state = SimpleNamespace(
        reading_service=SimpleNamespace(
            get_evidence=lambda *a, **k: detail, read_sections=lambda *a, **k: page
        )
    )
    async with Client(create_mcp_server(fixed_state=state)) as client:
        args = (
            {"chunk_id": "raw"}
            if tool == "get_evidence"
            else {"document_id": "doc", "section_ids": ["s"]}
        )
        result = await client.call_tool(tool, args)
    row = (
        result.structured_content["evidence"]
        if tool == "get_evidence"
        else result.structured_content["blocks"][0]
    )
    assert row["footnotes"] == chunk.footnotes and row["content"] == chunk.text
