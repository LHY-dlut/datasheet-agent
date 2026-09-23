import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import uvicorn
from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from llama_index.llms.openai_like import OpenAILike

from datasheet_agent.adapters.elasticsearch import ElasticsearchChunkStore
from datasheet_agent.adapters.mineru import MinerUClient
from datasheet_agent.adapters.srm import SRMClient
from datasheet_agent.adapters.xinference import XinferenceClient
from datasheet_agent.adapters.zte_sso import LocalUDSSSOClient
from datasheet_agent.agent.manager import AgentRunManager
from datasheet_agent.api.agent import router as agent_router
from datasheet_agent.api.agent_ui import AGENT_WEB_ROOT
from datasheet_agent.api.agent_ui import router as agent_ui_router
from datasheet_agent.api.documents import router as documents_router
from datasheet_agent.api.health import router as health_router
from datasheet_agent.api.qa import router as qa_router
from datasheet_agent.api.reading import router as reading_router
from datasheet_agent.api.srm import router as srm_router
from datasheet_agent.config import Settings, get_settings
from datasheet_agent.errors import register_error_handlers
from datasheet_agent.indexing import DocumentPipeline
from datasheet_agent.ingestion import DocumentRepository, DocumentStorage, IngestionService
from datasheet_agent.observability import configure_logging, register_request_logging
from datasheet_agent.qa import DatasheetQAService
from datasheet_agent.reading import ChunkCatalog, ReadingService


def create_app(settings: Settings | None = None, *, enable_agent: bool = True) -> FastAPI:
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        repository = DocumentRepository(resolved_settings.database_path)
        # Reading services only need SQLite and the local chunks artifacts, so
        # they stay available regardless of MinerU/Elasticsearch/LLM health.
        await asyncio.to_thread(repository.initialize)
        reading_catalog = ChunkCatalog(resolved_settings.database_path)
        await asyncio.to_thread(reading_catalog.initialize)
        app.state.reading_service = ReadingService(repository, reading_catalog)
        local_sso = None
        if resolved_settings.environment == "development":
            local_sso = LocalUDSSSOClient(
                resolved_settings.local_sso_url,
                timeout_seconds=resolved_settings.local_sso_timeout_seconds,
            )
        app.state.local_sso_client = local_sso
        srm = None
        if resolved_settings.srm_material_split_url is not None:
            srm = SRMClient(
                resolved_settings.srm_material_split_url,
                resolved_settings.srm_signature_url,
                tenant_id=resolved_settings.srm_tenant_id,
                timeout_seconds=resolved_settings.srm_request_timeout_seconds,
            )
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
            await pipeline.start()
            app.state.document_pipeline = pipeline
            if (
                resolved_settings.rerank_model
                and resolved_settings.llm_url
                and resolved_settings.llm_model
            ):
                llm = OpenAILike(
                    model=resolved_settings.llm_model,
                    api_base=str(resolved_settings.llm_url).rstrip("/"),
                    api_key=(
                        resolved_settings.llm_api_key.get_secret_value()
                        if resolved_settings.llm_api_key
                        else "not-required"
                    ),
                    context_window=resolved_settings.llm_context_window or 32_768,
                    max_tokens=resolved_settings.llm_max_tokens,
                    additional_kwargs={"response_format": {"type": "json_object"}},
                    timeout=resolved_settings.llm_request_timeout_seconds,
                    is_chat_model=True,
                )
                app.state.qa_service = DatasheetQAService(
                    store=store,
                    models=models,
                    llm=llm,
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
                    answer_context_top_n=resolved_settings.qa_context_top_n,
                )
        else:
            app.state.document_pipeline = None
            app.state.qa_service = None

        service = None
        if resolved_settings.mineru_url is not None:
            mineru = MinerUClient(
                resolved_settings.mineru_url,
                timeout_seconds=resolved_settings.mineru_request_timeout_seconds,
                api_key=resolved_settings.mineru_api_key,
                backend=resolved_settings.mineru_backend,
                parse_method=resolved_settings.mineru_parse_method,
                effort=resolved_settings.mineru_effort,
                language=resolved_settings.mineru_language,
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
            app.state.ingestion_service = service
            await service.start()

        # The persistent agent runs API needs its own MCP knowledge base
        # endpoint plus a structured LLM; without both the router answers 503
        # and every other service keeps working exactly as before.
        app.state.agent_manager = None
        if enable_agent and (
            resolved_settings.agent_mcp_url
            and resolved_settings.llm_url
            and resolved_settings.llm_model
        ):
            agent_manager = AgentRunManager.from_settings(resolved_settings)
            await agent_manager.start()
            app.state.agent_manager = agent_manager
        try:
            yield
        finally:
            manager_to_close = getattr(app.state, "agent_manager", None)
            if manager_to_close is not None:
                await manager_to_close.close()
            if service is not None:
                await service.close()
            if pipeline is not None:
                await pipeline.close()
            if srm is not None:
                await srm.close()
            if local_sso is not None:
                await local_sso.close()

    app = FastAPI(
        title="Datasheet Agent",
        version=resolved_settings.app_version,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    register_request_logging(app)
    register_error_handlers(app)
    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(qa_router)
    app.include_router(srm_router)
    app.include_router(reading_router)
    app.include_router(agent_router)
    app.include_router(agent_ui_router)
    app.mount("/agent-assets", StaticFiles(directory=AGENT_WEB_ROOT), name="agent-assets")
    return app


app = create_app()


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "datasheet_agent.main:app",
        host=settings.host,
        port=settings.port,
        reload=settings.environment == "development",
    )
