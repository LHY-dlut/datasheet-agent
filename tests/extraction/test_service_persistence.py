"""真实PG、产物目录和抽取编排联合验证；模型返回受控，不调用外部API。"""

import asyncio
import json
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import httpx
import pytest

from datasheet_agent.config import Settings
from datasheet_agent.domain import Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.extraction.models import JobStatus
from datasheet_agent.extraction.repository import ExtractionRepository
from datasheet_agent.extraction.service import ExtractionService
from datasheet_agent.ingestion.repository import DocumentRepository
from datasheet_agent.main import create_app
from datasheet_agent.reading import ChunkCatalog, ReadingService


class Model:
    def __init__(self):
        self.calls = 0

    async def complete_json(self, system_prompt, user_prompt):
        self.calls += 1
        return {
            "candidates": [
                {
                    "parameter_key": "voh",
                    "raw_name": "High-level output voltage",
                    "raw_symbol": "VOH",
                    "section_domain": "electrical_characteristics",
                    "status": "found",
                    "value_min": "2.4",
                    "raw_unit": "V",
                    "conditions": {"VCC": "3.3 V"},
                    "evidence_chunk_ids": ["c-voh"],
                    "evidence_quote": "invented quote is not source",
                }
            ]
        }

    async def close(self):
        pass


@pytest.fixture
def env(database, tmp_path):
    documents = DocumentRepository(database)
    documents.initialize()
    now = datetime.now(timezone.utc)
    path = tmp_path / "chunks.jsonl"
    chunk = Chunk(
        chunk_id="c-voh",
        document_id="d-extract",
        element_type=ElementType.TABLE_ROW,
        page=2,
        heading_path=["Electrical Characteristics"],
        text="VOH High-level output voltage Min 2.4 V; VCC=3.3 V",
        retrieval_text="VOH High-level output voltage Min 2.4 V; VCC=3.3 V",
    )
    path.write_text(json.dumps(chunk.model_dump(mode="json")) + "\n", encoding="utf8")
    doc = Document(
        document_id="d-extract",
        sha256="a" * 64,
        component_code="123456789012",
        source_name="logic.pdf",
        source_path=tmp_path / "logic.pdf",
        source_type="application/pdf",
        status=DocumentStatus.READY,
        chunks_path=path,
        chunk_count=1,
        created_at=now,
        updated_at=now,
    )
    documents.create_document(doc)
    catalog = ChunkCatalog(database)
    catalog.initialize()
    store = ExtractionRepository(database)
    store.initialize()
    store.initialize()  # 启动幂等，不修改已有文档或读索引。
    reading = ReadingService(documents, catalog)
    settings = Settings(_env_file=None, environment="test", mineru_url=None)
    model = Model()
    service = ExtractionService(
        settings=settings,
        document_repository=documents,
        reading_service=reading,
        extraction_repository=store,
        llm_client=model,
    )
    return service, model, documents, store, settings


async def test_rest_job_roundtrip_reuses_persisted_cache_and_real_source_quote(env):
    service, model, docs, store, settings = env
    app = create_app(settings, mount_mcp=False)
    app.state.extraction_service = service
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/v1/parameter-extractions",
                json={"component_code": "123456789012", "parameter_keys": ["voh"], "wait": True},
            )
            assert response.status_code == 200
            job = response.json()
            assert job["status"] == "completed", job
            assert job["results"][0]["facts"][0]["status"] == "found", job
            fact = job["results"][0]["facts"][0]
            assert fact["normalized_values"]["min"] == 2.4
            assert (
                fact["evidence"][0]["quote"] == "VOH High-level output voltage Min 2.4 V; VCC=3.3 V"
            )
            assert "evidence_quote_replaced_with_source" in fact["warnings"]
            fetched = await client.get("/v1/parameter-extractions/" + job["job_id"])
            assert fetched.json() == job
            again = await client.post(
                "/v1/parameter-extractions",
                json={"document_ids": ["d-extract"], "parameter_keys": ["voh"], "wait": True},
            )
            assert again.json()["results"][0]["cached"] is True
            assert model.calls == 1
            assert docs.get_document("d-extract").status is DocumentStatus.READY
    finally:
        await service.close()


async def test_versions_and_custom_specs_cannot_silently_reuse_incompatible_cached_facts(env):
    service, model, docs, store, settings = env
    try:
        first = await service.start_extraction(
            document_ids=["d-extract"], parameter_keys=["voh"], wait=True
        )
        assert first.results[0].status is JobStatus.COMPLETED
        builtin = service.profile_registry.get_spec("voh")
        custom = builtin.model_copy(
            update={"description": "another target under different conditions"}
        )
        second = await service.start_extraction(
            document_ids=["d-extract"], custom_parameters=[custom], wait=True
        )
        assert second.results[0].cached is False and model.calls == 2
        again = await service.start_extraction(
            document_ids=["d-extract"], parameter_keys=["voh"], wait=True
        )
        assert again.results[0].cached is True and model.calls == 2
        assert service._request_fingerprint(
            document_ids=["d-extract"], specs=[builtin], target_mpn=None
        ) != service._request_fingerprint(
            document_ids=["d-extract"], specs=[custom], target_mpn=None
        )
        service.settings = settings.model_copy(update={"extraction_extractor_version": "2"})
        changed = await service.start_extraction(
            document_ids=["d-extract"], parameter_keys=["voh"], wait=True
        )
        assert changed.results[0].cached is False and model.calls == 3
        assert all(f.extractor_version == "2" for f in changed.results[0].facts)
    finally:
        await service.close()


async def test_shutdown_marks_running_job_failed_instead_of_polling_forever(env):
    service, _, _, store, _ = env
    started = asyncio.Event()

    async def wait(**kwargs):
        started.set()
        await asyncio.sleep(30)

    service._extract_or_load_document = AsyncMock(side_effect=wait)
    job = await service.start_extraction(document_ids=["d-extract"], parameter_keys=["voh"])
    await asyncio.wait_for(started.wait(), timeout=2)
    await service.close()
    saved = store.get_job(job.job_id)
    assert saved.status is JobStatus.FAILED and "stopped" in saved.error


async def test_lifespan_exposes_profiles_without_llm_or_mineru(database, monkeypatch, tmp_path):
    from datasheet_agent.database import Database

    monkeypatch.setattr(Database, "from_settings", lambda _: database)
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            storage_root=tmp_path,
            llm_url=None,
            llm_model=None,
            mineru_url=None,
        ),
        mount_mcp=False,
    )
    async with app.router.lifespan_context(app):
        assert app.state.extraction_service is not None
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://test"
        ) as client:
            result = await client.get("/v1/parameter-profiles")
            assert result.status_code == 200 and result.json()["total_count"] == 7
