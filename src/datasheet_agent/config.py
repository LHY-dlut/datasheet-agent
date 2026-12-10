from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, HttpUrl, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables or a local .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        env_prefix="DATASHEET_",
        extra="ignore",
    )

    app_name: str = "datasheet-agent"
    app_version: str = "0.1.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"
    host: str = "127.0.0.1"
    port: int = Field(default=8001, ge=1, le=65535)
    health_timeout_seconds: float = Field(default=3.0, gt=0, le=30)

    storage_root: Path = Path("runtime/datasheet-agent")
    database_url: SecretStr | None = None
    upload_max_bytes: int = Field(default=100 * 1024 * 1024, gt=0)
    upload_max_pages: int = Field(default=2000, gt=0)
    ingestion_poll_interval_seconds: float = Field(default=3.0, gt=0, le=300)
    ingestion_retry_delay_seconds: float = Field(default=5.0, ge=0, le=3600)
    ingestion_max_attempts: int = Field(default=3, ge=1, le=20)
    ingestion_max_concurrency: int = Field(default=3, ge=1, le=32)
    mineru_request_timeout_seconds: float = Field(default=60.0, gt=0, le=1800)
    mineru_tier: Literal["flash", "basic", "standard", "advanced"] = "advanced"
    mineru_ocr_mode: Literal["auto", "txt", "ocr"] = "auto"

    mineru_url: HttpUrl | None = HttpUrl("http://10.233.179.130:7000")
    mineru_health_path: str = "/v1/health"
    mineru_api_key: SecretStr | None = None

    srm_material_split_url: HttpUrl | None = HttpUrl(
        "http://iscp.zte.com.cn/zte-iscp-unproductive-bff/"
        "zte-scm-iscp-bff-service/external/item/split"
    )
    srm_signature_url: HttpUrl = HttpUrl(
        "https://iscp.zte.com.cn/zte-iscp-unproductive-bff/"
        "zte-iscp-procurementcenter-baseconfig/signature/generate"
    )
    srm_tenant_id: str = "ifckxwyk"
    srm_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    local_sso_url: HttpUrl = HttpUrl("https://127.0.0.1:19996/requestToken?appId=1000000000")
    local_sso_timeout_seconds: float = Field(default=5.0, gt=0, le=30)

    elasticsearch_url: HttpUrl | None = None
    elasticsearch_health_path: str = "/"
    elasticsearch_username: str | None = None
    elasticsearch_password: SecretStr | None = None
    elasticsearch_license: str | None = None
    elasticsearch_rrf_supported: bool | None = None
    # v2 adds retrieval_terms under a strict mapping; migrate by reindexing and
    # switching the existing alias rather than writing v2 documents into v1.
    elasticsearch_index_name: str = "datasheet-agent-chunks-v2"
    elasticsearch_index_alias: str = "datasheet-agent-chunks-current"
    elasticsearch_request_timeout_seconds: float = Field(default=30.0, gt=0, le=300)

    embedding_url: HttpUrl | None = None
    embedding_health_path: str = "/health"
    embedding_api_key: SecretStr | None = None
    embedding_model: str | None = None
    embedding_dimension: int | None = Field(default=None, gt=0)
    embedding_max_batch_size: int | None = Field(default=None, gt=0)
    embedding_max_input_tokens: int | None = Field(default=None, gt=0)
    embedding_batch_size: int = Field(default=32, ge=1, le=256)

    rerank_url: HttpUrl | None = None
    rerank_health_path: str = "/health"
    rerank_api_key: SecretStr | None = None
    rerank_model: str | None = None
    rerank_max_candidates: int | None = Field(default=None, gt=0)
    rerank_max_input_tokens: int | None = Field(default=None, gt=0)
    rerank_top_n: int = Field(default=10, ge=1, le=50)
    # 0 = 纯 rerank 顺序；>0 时与 raw rank 按 reciprocal-rank 融合。
    rerank_raw_rank_weight: float = Field(default=0.0, ge=0, le=1)

    llm_url: HttpUrl | None = None
    llm_health_path: str = "/health"
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_context_window: int | None = Field(default=None, gt=0)
    llm_max_tokens: int = Field(default=2048, ge=256, le=16384)
    llm_request_timeout_seconds: float = Field(default=120.0, gt=0, le=1800)
    judge_llm_model: str | None = Field(
        default=None,
        validation_alias=AliasChoices("JUDGE_LLM_MODEL", "DATASHEET_JUDGE_LLM_MODEL"),
    )
    judge_llm_max_tokens: int = Field(default=2048, ge=256, le=16384)
    judge_llm_request_timeout_seconds: float = Field(default=120.0, gt=0, le=1800)
    judge_llm_max_retries: int = Field(default=2, ge=0, le=5)
    retrieval_bm25_top_k: int = Field(default=50, ge=1, le=200)
    retrieval_vector_top_k: int = Field(default=50, ge=1, le=200)
    retrieval_num_candidates: int = Field(default=300, ge=1, le=2000)
    retrieval_rrf_window: int = Field(default=60, ge=1, le=200)
    retrieval_rrf_rank_constant: int = Field(default=60, ge=1, le=1000)
    # Requested RRF channel weights for hybrid fusion; they are normalized to a
    # sum of 2 before use (1:1 stays 1:1).  Single-channel modes ignore them.
    retrieval_bm25_rrf_weight: float = Field(default=1.0, gt=0, le=100)
    retrieval_vector_rrf_weight: float = Field(default=1.0, gt=0, le=100)

    # Optional remote MCP; otherwise the agent starts the local stdio server.
    agent_mcp_url: HttpUrl | None = None
    field_workflow_enabled: bool = False
    field_workflow_timeout_seconds: float = Field(default=300.0, gt=5, le=1800)
    field_workflow_max_tool_calls: int = Field(default=24, ge=1, le=100)
    field_workflow_max_model_calls: int = Field(default=16, ge=1, le=100)
    field_workflow_concurrency: int = Field(default=1, ge=1, le=4)
    review_timeout_seconds: float = Field(default=300.0, gt=5, le=3600)
    review_document_concurrency: int = Field(default=1, ge=1, le=8)
    review_planning_enabled: bool = False
    review_max_tool_calls: int = Field(default=12, ge=1, le=100)
    review_max_model_calls: int = Field(default=16, ge=1, le=200)
    tool_input_max_corrections: int = Field(default=4, ge=0, le=20)

    # Parameter extraction configuration
    extraction_max_concurrency: int = Field(default=3, ge=1, le=16)
    extraction_batch_max_chars: int = Field(default=8_000, ge=2_000, le=100_000)
    extraction_max_retries: int = Field(default=2, ge=0, le=5)
    extraction_default_wait_seconds: float = Field(default=60.0, gt=0, le=600)
    extraction_schema_version: str = "1.0.0"
    extraction_extractor_version: str = "1.0.0"


@lru_cache
def get_settings() -> Settings:
    return Settings()
