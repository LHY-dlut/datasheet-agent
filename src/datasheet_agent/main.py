import asyncio
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import uvicorn
from fastapi import FastAPI

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.mineru import MinerUClient
from datasheet_agent.adapters.srm import SRMClient
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.adapters.zte_sso import LocalUDSSSOClient
from datasheet_agent.api.ask import router as ask_router
from datasheet_agent.api.documents import router as documents_router
from datasheet_agent.api.health import router as health_router
from datasheet_agent.api.parameters import router as parameters_router
from datasheet_agent.api.reading import router as reading_router
from datasheet_agent.api.retrieval import router as retrieval_router
from datasheet_agent.api.sch_review_ask import router as review_agent_router
from datasheet_agent.api.srm import router as srm_router
from datasheet_agent.config import Settings, get_settings
from datasheet_agent.database import Database
from datasheet_agent.errors import register_error_handlers
from datasheet_agent.extraction import (
    ExtractionRepository,
    ExtractionService,
    OpenAICompatibleExtractionClient,
)
from datasheet_agent.indexing import DocumentPipeline
from datasheet_agent.ingestion import DocumentRepository, DocumentStorage, IngestionService
from datasheet_agent.observability import configure_logging, register_request_logging
from datasheet_agent.reading import ChunkCatalog, ReadingService
from datasheet_agent.retrieval.service import RetrievalService


def create_app(settings: Settings | None = None, *, mount_mcp: bool = True) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            database = Database.from_settings(resolved_settings)
            stack.push_async_callback(asyncio.to_thread, database.close)
            await asyncio.to_thread(database.open)
            app.state.database = database
            repository = DocumentRepository(database)
            app.state.repository = repository
            # Reading services only need PostgreSQL and the local chunks artifacts, so
            # they stay available regardless of MinerU/Elasticsearch/LLM health.
            await asyncio.to_thread(repository.initialize)
            reading_catalog = ChunkCatalog(database)
            await asyncio.to_thread(reading_catalog.initialize)
            app.state.reading_service = ReadingService(repository, reading_catalog)
            local_sso = None
            if resolved_settings.environment == "development":
                local_sso = LocalUDSSSOClient(
                    resolved_settings.local_sso_url,
                    timeout_seconds=resolved_settings.local_sso_timeout_seconds,
                )
                stack.push_async_callback(local_sso.close)
            app.state.local_sso_client = local_sso
            srm = None
            if resolved_settings.srm_material_split_url is not None:
                srm = SRMClient(
                    resolved_settings.srm_material_split_url,
                    resolved_settings.srm_signature_url,
                    tenant_id=resolved_settings.srm_tenant_id,
                    timeout_seconds=resolved_settings.srm_request_timeout_seconds,
                )
                stack.push_async_callback(srm.close)
            app.state.srm_client = srm
            pipeline = None
            if (
                resolved_settings.elasticsearch_url
                and resolved_settings.embedding_url
                and resolved_settings.embedding_model
                and resolved_settings.embedding_dimension
            ):
                model_key = (
                    resolved_settings.embedding_api_key.get_secret_value()
                    if resolved_settings.embedding_api_key
                    else None
                )
                models = XinferenceClient(str(resolved_settings.embedding_url), api_key=model_key)
                store = ElasticsearchChunkStore(
                    str(resolved_settings.elasticsearch_url),
                    index_name=resolved_settings.elasticsearch_index_name,
                    alias=resolved_settings.elasticsearch_index_alias,
                    dimension=resolved_settings.embedding_dimension,
                    username=resolved_settings.elasticsearch_username,
                    password=(
                        resolved_settings.elasticsearch_password.get_secret_value()
                        if resolved_settings.elasticsearch_password
                        else None
                    ),
                    timeout_seconds=resolved_settings.elasticsearch_request_timeout_seconds,
                )
                pipeline = DocumentPipeline(resolved_settings, repository, store, models)
                stack.push_async_callback(pipeline.close)
                await pipeline.start()
                app.state.document_pipeline = pipeline
                if resolved_settings.rerank_model:
                    app.state.retrieval_service = RetrievalService(
                        store=store,
                        models=models,
                        embedding_model=resolved_settings.embedding_model,
                        rerank_model=resolved_settings.rerank_model,
                        bm25_top_k=resolved_settings.retrieval_bm25_top_k,
                        vector_top_k=resolved_settings.retrieval_vector_top_k,
                        num_candidates=resolved_settings.retrieval_num_candidates,
                        rrf_window=resolved_settings.retrieval_rrf_window,
                        rank_constant=resolved_settings.retrieval_rrf_rank_constant,
                        bm25_rrf_weight=resolved_settings.retrieval_bm25_rrf_weight,
                        vector_rrf_weight=resolved_settings.retrieval_vector_rrf_weight,
                        rerank_top_n=resolved_settings.rerank_top_n,
                        rerank_raw_rank_weight=resolved_settings.rerank_raw_rank_weight,
                    )
            else:
                app.state.document_pipeline = None

            service = None
            if resolved_settings.mineru_url is not None:
                mineru = MinerUClient(
                    resolved_settings.mineru_url,
                    timeout_seconds=resolved_settings.mineru_request_timeout_seconds,
                    api_key=resolved_settings.mineru_api_key,
                    tier=resolved_settings.mineru_tier,
                    ocr_mode=resolved_settings.mineru_ocr_mode,
                )
                service = IngestionService(
                    resolved_settings,
                    repository,
                    DocumentStorage(
                        resolved_settings.storage_root,
                        max_upload_bytes=resolved_settings.upload_max_bytes,
                        max_pages=resolved_settings.upload_max_pages,
                    ),
                    mineru,
                    downstream=pipeline,
                )
            if service is not None:
                app.state.ingestion_service = service
                stack.push_async_callback(service.close)
                await service.start()

            extraction_repository = ExtractionRepository(database)
            await asyncio.to_thread(extraction_repository.initialize)
            extraction_llm = (
                OpenAICompatibleExtractionClient.from_settings(resolved_settings)
                if resolved_settings.llm_url and resolved_settings.llm_model
                else None
            )
            extraction_service = ExtractionService(
                settings=resolved_settings,
                document_repository=repository,
                reading_service=app.state.reading_service,
                extraction_repository=extraction_repository,
                retrieval_service=app.state.retrieval_service,
                llm_client=extraction_llm,
            )
            app.state.extraction_service = extraction_service
            stack.push_async_callback(extraction_service.close)

            if mcp_app is not None:
                await stack.enter_async_context(mcp_app.lifespan(mcp_app))
            yield

    app = FastAPI(
        title="Datasheet Agent",
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.retrieval_service = None
    app.state.extraction_service = None
    app.state.agent_graph = None
    app.state.agent_lock = asyncio.Lock()
    app.state.review_agent_graph = None
    app.state.review_agent_lock = asyncio.Lock()
    register_request_logging(app)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(retrieval_router)
    app.include_router(ask_router)
    app.include_router(review_agent_router)
    app.include_router(srm_router)
    app.include_router(reading_router)
    app.include_router(parameters_router)
    mcp_app = None
    if mount_mcp:
        from datasheet_agent.mcp.server import create_mcp_server

        mcp_app = create_mcp_server(fixed_state=app.state).http_app(path="/mcp")
        # Register last: REST routes take precedence and MCP keeps its exact
        # /mcp endpoint without the trailing-slash redirect of a /mcp mount.
        app.mount("/", mcp_app)
    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    reload = settings.environment == "development"
    uvicorn.run(
        "datasheet_agent.main:app",
        host=settings.host,
        port=settings.port,
        reload=reload,
        reload_dirs=[str(Path(__file__).resolve().parent)] if reload else None,
    )
