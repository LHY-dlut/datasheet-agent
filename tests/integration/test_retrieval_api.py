from datetime import datetime, timezone

import httpx
from llama_index.core.schema import NodeWithScore, TextNode

from datasheet_agent.api.retrieval import get_repository, get_retrieval_service
from datasheet_agent.config import Settings
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.main import create_app
from datasheet_agent.retrieval.service import RetrievalService, SearchBatchQuery


class ReadyRepository:
    def get_document(self, document_id: str) -> Document | None:
        if document_id != "ready-doc":
            return None
        now = datetime.now(timezone.utc)
        return Document(
            document_id=document_id,
            sha256="a" * 64,
            source_name="manual.pdf",
            source_path="manual.pdf",
            source_type="application/pdf",
            page_count=1,
            status=DocumentStatus.READY,
            created_at=now,
            updated_at=now,
        )


class ProcessingRepository:
    """Returns a document that exists but has not yet reached READY."""

    def get_document(self, document_id: str) -> Document | None:
        if document_id != "processing-doc":
            return None
        now = datetime.now(timezone.utc)
        return Document(
            document_id=document_id,
            sha256="b" * 64,
            source_name="pending.pdf",
            source_path="pending.pdf",
            source_type="application/pdf",
            page_count=1,
            status=DocumentStatus.INDEXING,
            created_at=now,
            updated_at=now,
        )


class BatchSearchService:
    def __init__(self) -> None:
        self.calls: list[list[SearchBatchQuery]] = []

    async def search_batch(
        self, document_id: str, queries: list[SearchBatchQuery], **_kwargs: object
    ) -> list[list[NodeWithScore]]:
        assert document_id == "ready-doc"
        self.calls.append(queries)
        return [
            [
                NodeWithScore(
                    node=TextNode(
                        id_=f"chunk-{query.query_id}",
                        text=query.question,
                        metadata={"document_id": document_id},
                    ),
                    score=1,
                )
            ]
            for query in queries
        ]

    evidence = staticmethod(RetrievalService.evidence)


def _app_with_batch_service(service: BatchSearchService):
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    app = create_app(settings)
    app.dependency_overrides[get_retrieval_service] = lambda: service
    app.dependency_overrides[get_repository] = lambda: ReadyRepository()
    return app


async def test_search_batch_returns_results_in_request_order() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "ready-doc",
                "mode": "hybrid",
                "rerank": False,
                "queries": [
                    {"query_id": "pins", "query": "pin mapping", "limit": 2},
                    {"query_id": "input", "query": "input type", "limit": 3},
                ],
            },
        )

    assert response.status_code == 200
    assert [item["query_id"] for item in response.json()["results"]] == ["pins", "input"]
    assert [item["results"][0]["chunk_id"] for item in response.json()["results"]] == [
        "chunk-pins",
        "chunk-input",
    ]
    assert [(query.query_id, query.limit) for query in service.calls[0]] == [
        ("pins", 2),
        ("input", 3),
    ]


async def test_search_batch_rejects_duplicate_query_ids_before_service_execution() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "ready-doc",
                "queries": [
                    {"query_id": "same", "query": "one"},
                    {"query_id": "same", "query": "two"},
                ],
            },
        )

    assert response.status_code == 422
    assert service.calls == []


async def test_search_batch_rejects_more_than_eight_queries_before_service_execution() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "ready-doc",
                "queries": [{"query_id": f"q-{index}", "query": "query"} for index in range(9)],
            },
        )

    assert response.status_code == 422
    assert service.calls == []


async def test_search_batch_requires_ready_document() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={"document_id": "missing", "queries": [{"query_id": "q", "query": "query"}]},
        )

    assert response.status_code == 404
    assert service.calls == []


async def test_search_batch_succeeds_with_a_single_query() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "ready-doc",
                "queries": [{"query_id": "only", "query": "single query"}],
            },
        )

    assert response.status_code == 200
    payload = response.json()
    assert [item["query_id"] for item in payload["results"]] == ["only"]
    assert payload["results"][0]["results"][0]["chunk_id"] == "chunk-only"
    assert [(query.query_id, query.question) for query in service.calls[0]] == [
        ("only", "single query")
    ]


async def test_search_batch_rejects_empty_query_before_service_execution() -> None:
    service = BatchSearchService()
    transport = httpx.ASGITransport(app=_app_with_batch_service(service))

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "ready-doc",
                "queries": [{"query_id": "q", "query": ""}],
            },
        )

    assert response.status_code == 422
    assert service.calls == []


async def test_search_batch_fails_entire_batch_when_document_not_ready() -> None:
    service = BatchSearchService()
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    app = create_app(settings)
    app.dependency_overrides[get_retrieval_service] = lambda: service
    app.dependency_overrides[get_repository] = lambda: ProcessingRepository()
    transport = httpx.ASGITransport(app=app)

    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/search:batch",
            json={
                "document_id": "processing-doc",
                "queries": [
                    {"query_id": "a", "query": "one"},
                    {"query_id": "b", "query": "two"},
                ],
            },
        )

    assert response.status_code == 409
    assert service.calls == []
