from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any

import httpx

from datasheet_agent.domain import Chunk
from datasheet_agent.normalization.retrieval_text import normalize_query, retrieval_terms

logger = logging.getLogger(__name__)


class ElasticsearchError(RuntimeError):
    pass


class ElasticsearchChunkStore:
    def __init__(
        self,
        base_url: str,
        *,
        index_name: str,
        alias: str,
        dimension: int,
        username: str | None = None,
        password: str | None = None,
        timeout_seconds: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        auth = httpx.BasicAuth(username, password) if username and password else None
        self.index_name = index_name
        self.alias = alias
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            auth=auth,
            timeout=httpx.Timeout(timeout_seconds),
            transport=transport,
        )
        self.dimension = dimension

    async def close(self) -> None:
        await self._client.aclose()

    async def initialize(self) -> None:
        template_name = "datasheet-agent-chunks-template-v2"
        template = await self._client.put(
            f"/_index_template/{template_name}",
            json={
                "index_patterns": ["datasheet-agent-chunks-v*"],
                "priority": 100,
                "template": {
                    "settings": {"index": {"number_of_shards": 1}},
                    "mappings": self._mappings(),
                },
                "_meta": {"owner": "datasheet-agent", "schema_version": 2},
            },
        )
        if template.status_code == 403:
            logger.warning(
                "index template installation skipped: Elasticsearch role lacks "
                "manage_index_templates"
            )
        else:
            self._raise(template, "install index template")
        response = await self._client.head(f"/{self.index_name}")
        if response.status_code == 404:
            created = await self._client.put(
                f"/{self.index_name}",
                json={
                    "settings": {"index": {"number_of_shards": 1}},
                    "mappings": self._mappings(),
                    "aliases": {self.alias: {}},
                },
            )
            self._raise(created, "create index")
        else:
            self._raise(response, "inspect index")
        await self._ensure_alias()

    async def _ensure_alias(self) -> None:
        response = await self._client.get(f"/_alias/{self.alias}")
        current: list[str] = []
        if response.status_code != 404:
            payload = self._json(response, "inspect index alias")
            current = list(payload)
        if current == [self.index_name]:
            return
        actions: list[dict[str, Any]] = [
            {"remove": {"index": index, "alias": self.alias}} for index in current
        ]
        actions.append({"add": {"index": self.index_name, "alias": self.alias}})
        updated = await self._client.post("/_aliases", json={"actions": actions})
        self._raise(updated, "update index alias")

    def _mappings(self) -> dict[str, Any]:
        return {
            "dynamic": "strict",
            "properties": {
                "chunk_id": {"type": "keyword"},
                "document_id": {"type": "keyword"},
                "parent_id": {"type": "keyword"},
                "neighbor_ids": {"type": "keyword"},
                "element_type": {"type": "keyword"},
                "heading_path": {"type": "keyword"},
                "page": {"type": "integer"},
                "text": {"type": "text"},
                "retrieval_text": {"type": "text"},
                "retrieval_terms": {"type": "keyword"},
                "metadata": {"type": "object", "enabled": False},
                "text_vector": {
                    "type": "dense_vector",
                    "dims": self.dimension,
                    "index": True,
                    "similarity": "cosine",
                },
            },
        }

    async def replace_document(self, document_id: str, chunks: Sequence[Chunk]) -> None:
        """Replace one document's chunks, keeping each bulk request bounded.

        Large manuals (4000+ chunks with 1024-d vectors) exceed Elasticsearch's
        default HTTP request size in a single bulk call, so write in batches.
        """
        deleted = await self._client.post(
            f"/{self.index_name}/_delete_by_query?refresh=true&conflicts=proceed",
            json={"query": {"term": {"document_id": document_id}}},
        )
        if deleted.status_code != 404:
            self._raise(deleted, "delete old document chunks")
        if not chunks:
            return
        batch_size = 250
        for offset in range(0, len(chunks), batch_size):
            lines: list[str] = []
            for chunk in chunks[offset : offset + batch_size]:
                if chunk.text_vector is None or len(chunk.text_vector) != self.dimension:
                    raise ElasticsearchError(
                        f"chunk {chunk.chunk_id} has invalid embedding dimension"
                    )
                lines.append(
                    json.dumps({"index": {"_index": self.index_name, "_id": chunk.chunk_id}})
                )
                lines.append(json.dumps(self._source(chunk), ensure_ascii=False))
            response = await self._client.post(
                "/_bulk?refresh=wait_for",
                content="\n".join(lines) + "\n",
                headers={"Content-Type": "application/x-ndjson"},
            )
            payload = self._json(response, "bulk index")
            if payload.get("errors"):
                failures = [
                    item for item in payload.get("items", []) if item.get("index", {}).get("error")
                ]
                raise ElasticsearchError(
                    f"bulk index failed for {len(failures)} chunks in batch {offset // batch_size}"
                )

    async def bm25_search(self, document_id: str, query: str, size: int) -> list[dict[str, Any]]:
        normalized = normalize_query(query)
        exact_terms = retrieval_terms(normalized)
        should: list[dict[str, Any]] = []
        if exact_terms:
            should.append({"terms": {"retrieval_terms": exact_terms, "boost": 8}})
        response = await self._client.post(
            f"/{self.alias}/_search",
            json={
                "size": size,
                "query": {
                    "bool": {
                        "filter": [{"term": {"document_id": document_id}}],
                        "must": [
                            {
                                "multi_match": {
                                    "query": normalized,
                                    "fields": ["retrieval_text^3", "text"],
                                    "type": "best_fields",
                                }
                            }
                        ],
                        "should": should,
                    }
                },
            },
        )
        return self._hits(response, "BM25 search")

    async def vector_search(
        self,
        document_id: str,
        vector: Sequence[float],
        *,
        size: int,
        num_candidates: int,
    ) -> list[dict[str, Any]]:
        response = await self._client.post(
            f"/{self.alias}/_search",
            json={
                "size": size,
                "knn": {
                    "field": "text_vector",
                    "query_vector": list(vector),
                    "k": size,
                    "num_candidates": max(size, num_candidates),
                    "filter": {"term": {"document_id": document_id}},
                },
            },
        )
        return self._hits(response, "vector search")

    async def get_chunks(self, chunk_ids: Sequence[str]) -> dict[str, Chunk]:
        if not chunk_ids:
            return {}
        response = await self._client.post(
            f"/{self.alias}/_mget", json={"ids": list(dict.fromkeys(chunk_ids))}
        )
        payload = self._json(response, "get chunks")
        found: dict[str, Chunk] = {}
        for row in payload.get("docs", []):
            if row.get("found") and isinstance(row.get("_source"), dict):
                chunk = self._chunk(row["_source"])
                found[chunk.chunk_id] = chunk
        return found

    @staticmethod
    def _source(chunk: Chunk) -> dict[str, Any]:
        dumped = chunk.model_dump(mode="json")
        vector = dumped.pop("text_vector")
        return {
            "chunk_id": chunk.chunk_id,
            "document_id": chunk.document_id,
            "parent_id": chunk.parent_id,
            "neighbor_ids": chunk.neighbor_ids,
            "element_type": chunk.element_type.value,
            "heading_path": chunk.heading_path,
            "page": chunk.page,
            "text": chunk.text,
            "retrieval_text": chunk.retrieval_text,
            "retrieval_terms": retrieval_terms(chunk.retrieval_text),
            "metadata": dumped,
            "text_vector": vector,
        }

    async def get_sibling_chunks(
        self,
        document_id: str,
        parent_ids: Sequence[str],
        *,
        size: int = 100,
    ) -> list[Chunk]:
        if not parent_ids:
            return []
        response = await self._client.post(
            f"/{self.alias}/_search",
            json={
                "size": size,
                "query": {
                    "bool": {
                        "filter": [
                            {"term": {"document_id": document_id}},
                            {"terms": {"parent_id": list(dict.fromkeys(parent_ids))}},
                        ]
                    }
                },
                "sort": [{"_doc": "asc"}],
            },
        )
        return [self.chunk_from_hit(hit) for hit in self._hits(response, "sibling search")]

    @staticmethod
    def _chunk(source: dict[str, Any]) -> Chunk:
        metadata = dict(source.get("metadata") or {})
        metadata.update(
            {
                "chunk_id": source["chunk_id"],
                "document_id": source["document_id"],
                "parent_id": source.get("parent_id"),
                "neighbor_ids": source.get("neighbor_ids") or [],
                "element_type": source["element_type"],
                "heading_path": source.get("heading_path") or [],
                "page": source.get("page"),
                "text": source["text"],
                "retrieval_text": source["retrieval_text"],
                "text_vector": source.get("text_vector"),
            }
        )
        return Chunk.model_validate(metadata)

    def _hits(self, response: httpx.Response, operation: str) -> list[dict[str, Any]]:
        payload = self._json(response, operation)
        hits = payload.get("hits", {}).get("hits", [])
        return [
            hit for hit in hits if isinstance(hit, dict) and isinstance(hit.get("_source"), dict)
        ]

    @classmethod
    def chunk_from_hit(cls, hit: dict[str, Any]) -> Chunk:
        source = hit.get("_source")
        if not isinstance(source, dict):
            raise ElasticsearchError("search hit has no _source object")
        return cls._chunk(source)

    def _json(self, response: httpx.Response, operation: str) -> dict[str, Any]:
        self._raise(response, operation)
        try:
            payload = response.json()
        except ValueError as exc:
            raise ElasticsearchError(f"{operation} returned invalid JSON") from exc
        if not isinstance(payload, dict):
            raise ElasticsearchError(f"{operation} returned invalid payload")
        return payload

    @staticmethod
    def _raise(response: httpx.Response, operation: str) -> None:
        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ElasticsearchError(
                f"{operation} returned HTTP {response.status_code}: {response.text[:300]}"
            ) from exc
