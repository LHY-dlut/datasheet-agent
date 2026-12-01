from __future__ import annotations

import json

import httpx
import pytest

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.domain import Chunk, ElementType


def _chunk() -> Chunk:
    return Chunk(
        chunk_id="chunk-1",
        document_id="doc-1",
        element_type=ElementType.PARAGRAPH,
        text="tPLH is 5 us",
        retrieval_text="tPLH is 5 us\nSearch aliases: propagation delay | 传播延迟",
        text_vector=[0.1, 0.2],
    )


def test_v2_mapping_and_source_include_exact_retrieval_terms() -> None:
    store = ElasticsearchChunkStore(
        "http://elasticsearch", index_name="chunks-v2", alias="current", dimension=2
    )

    assert store._mappings()["properties"]["retrieval_terms"] == {"type": "keyword"}
    assert ElasticsearchChunkStore._source(_chunk())["retrieval_terms"] == ["tplh", "μs"]


@pytest.mark.asyncio
async def test_bm25_boosts_exact_symbols_without_losing_document_filter() -> None:
    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"hits": {"hits": []}})

    store = ElasticsearchChunkStore(
        "http://elasticsearch",
        index_name="chunks-v2",
        alias="current",
        dimension=2,
        transport=httpx.MockTransport(handler),
    )
    try:
        await store.bm25_search("doc-1", "tPLH propagation delay", 10)
    finally:
        await store.close()

    query = captured["query"]
    assert isinstance(query, dict)
    bool_query = query["bool"]
    assert bool_query["filter"] == [{"term": {"document_id": "doc-1"}}]
    assert bool_query["must"][0]["multi_match"]["fields"] == ["retrieval_text^3", "text"]
    assert bool_query["should"] == [{"terms": {"retrieval_terms": ["tplh"], "boost": 8}}]


@pytest.mark.asyncio
async def test_bm25_multi_match_uses_normalized_query() -> None:
    captured: dict[str, object] = {}

    async def handler(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(200, json={"hits": {"hits": []}})

    store = ElasticsearchChunkStore(
        "http://elasticsearch",
        index_name="chunks-v2",
        alias="current",
        dimension=2,
        transport=httpx.MockTransport(handler),
    )
    try:
        await store.bm25_search("doc-1", r"$1 2 5 ^ {\circ} C$ PDMAX", 10)
    finally:
        await store.close()

    query = captured["query"]
    assert isinstance(query, dict)
    multi_match = query["bool"]["must"][0]["multi_match"]
    assert "125" in multi_match["query"]
    assert "PDMAX" in multi_match["query"]


@pytest.mark.asyncio
async def test_replace_document_batches_bulk_requests() -> None:
    bulk_bodies: list[str] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("_delete_by_query"):
            return httpx.Response(200, json={"deleted": 0})
        if request.url.path == "/_bulk":
            bulk_bodies.append(request.content.decode())
            return httpx.Response(200, json={"errors": False, "items": []})
        return httpx.Response(404)

    chunk = _chunk()
    chunks = [chunk.model_copy(update={"chunk_id": f"chunk-{index}"}) for index in range(600)]
    store = ElasticsearchChunkStore(
        "http://elasticsearch",
        index_name="chunks-v2",
        alias="current",
        dimension=2,
        transport=httpx.MockTransport(handler),
    )
    try:
        await store.replace_document("doc-1", chunks)
    finally:
        await store.close()

    assert len(bulk_bodies) == 3
    assert all(body.endswith("\n") for body in bulk_bodies)
    assert sum(body.count('"_index"') for body in bulk_bodies) == 600
