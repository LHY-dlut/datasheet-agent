import asyncio
import math
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import httpx
import psycopg
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, SecretStr

from datasheet_agent.config import Settings


class ServiceState(str, Enum):
    HEALTHY = "healthy"
    UNHEALTHY = "unhealthy"
    NOT_CONFIGURED = "not_configured"


class OverallState(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"


class ServiceHealth(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: ServiceState
    latency_ms: float | None = Field(default=None, ge=0)
    http_status: int | None = None
    capabilities: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class HealthReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OverallState
    application: str
    version: str
    environment: str
    services: dict[str, ServiceHealth]


@dataclass(frozen=True)
class ServiceSpec:
    name: str
    base_url: HttpUrl | None
    health_path: str
    api_key: SecretStr | None = None
    basic_auth: tuple[str, SecretStr] | None = None
    capabilities: dict[str, Any] = field(default_factory=dict)


def build_service_specs(settings: Settings) -> list[ServiceSpec]:
    elasticsearch_auth = None
    if settings.elasticsearch_username and settings.elasticsearch_password:
        elasticsearch_auth = (settings.elasticsearch_username, settings.elasticsearch_password)

    return [
        ServiceSpec(
            name="mineru",
            base_url=settings.mineru_url,
            health_path=settings.mineru_health_path,
            api_key=settings.mineru_api_key,
        ),
        ServiceSpec(
            name="elasticsearch",
            base_url=settings.elasticsearch_url,
            health_path=settings.elasticsearch_health_path,
            basic_auth=elasticsearch_auth,
            capabilities={
                "license": settings.elasticsearch_license,
                "rrf_supported": settings.elasticsearch_rrf_supported,
            },
        ),
        ServiceSpec(
            name="embedding",
            base_url=settings.embedding_url,
            health_path=settings.embedding_health_path,
            api_key=settings.embedding_api_key,
            capabilities={
                "model": settings.embedding_model,
                "dimension": settings.embedding_dimension,
                "max_batch_size": settings.embedding_max_batch_size,
                "max_input_tokens": settings.embedding_max_input_tokens,
            },
        ),
        ServiceSpec(
            name="rerank",
            base_url=settings.rerank_url,
            health_path=settings.rerank_health_path,
            api_key=settings.rerank_api_key,
            capabilities={
                "model": settings.rerank_model,
                "max_candidates": settings.rerank_max_candidates,
                "max_input_tokens": settings.rerank_max_input_tokens,
            },
        ),
        ServiceSpec(
            name="llm",
            base_url=settings.llm_url,
            health_path=settings.llm_health_path,
            api_key=settings.llm_api_key,
            capabilities={
                "model": settings.llm_model,
                "context_window": settings.llm_context_window,
            },
        ),
    ]


class HealthProbe:
    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.transport = transport

    async def probe_all(self) -> HealthReport:
        timeout = httpx.Timeout(self.settings.health_timeout_seconds)
        specs = build_service_specs(self.settings)
        async with httpx.AsyncClient(timeout=timeout, transport=self.transport) as client:
            health_results = await asyncio.gather(
                *(self._probe_service(client, spec) for spec in specs)
            )
            results = dict(zip((spec.name for spec in specs), health_results, strict=True))

        results["postgresql"] = await asyncio.to_thread(self._probe_database)
        return self._report(results)

    async def probe_storage(self) -> HealthReport:
        spec = next(
            item for item in build_service_specs(self.settings) if item.name == "elasticsearch"
        )
        async with httpx.AsyncClient(
            timeout=self.settings.health_timeout_seconds, transport=self.transport
        ) as client:
            postgres, elasticsearch = await asyncio.gather(
                asyncio.to_thread(self._probe_database), self._probe_service(client, spec)
            )
        return self._report({"postgresql": postgres, "elasticsearch": elasticsearch})

    def _probe_database(self) -> ServiceHealth:
        if self.settings.database_url is None:
            return ServiceHealth(state=ServiceState.NOT_CONFIGURED)
        started = time.perf_counter()
        try:
            with psycopg.connect(
                self.settings.database_url.get_secret_value(),
                connect_timeout=max(1, math.ceil(self.settings.health_timeout_seconds)),
            ) as connection:
                connection.execute("SELECT 1")
            return ServiceHealth(
                state=ServiceState.HEALTHY,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
            )
        except psycopg.Error as exc:
            return ServiceHealth(
                state=ServiceState.UNHEALTHY,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                error=type(exc).__name__,
            )

    def _report(self, results: dict[str, ServiceHealth]) -> HealthReport:

        states = {result.state for result in results.values()}
        if ServiceState.UNHEALTHY in states:
            overall = OverallState.UNHEALTHY
        elif ServiceState.NOT_CONFIGURED in states:
            overall = OverallState.DEGRADED
        else:
            overall = OverallState.HEALTHY

        return HealthReport(
            status=overall,
            application=self.settings.app_name,
            version=self.settings.app_version,
            environment=self.settings.environment,
            services=results,
        )

    async def _probe_service(self, client: httpx.AsyncClient, spec: ServiceSpec) -> ServiceHealth:
        capabilities = {key: value for key, value in spec.capabilities.items() if value is not None}
        if spec.base_url is None:
            return ServiceHealth(
                state=ServiceState.NOT_CONFIGURED,
                capabilities=capabilities,
            )

        headers: dict[str, str] = {}
        if spec.api_key:
            headers["Authorization"] = f"Bearer {spec.api_key.get_secret_value()}"
        auth: httpx.BasicAuth | None = None
        if spec.basic_auth:
            username, password = spec.basic_auth
            auth = httpx.BasicAuth(username, password.get_secret_value())

        url = f"{str(spec.base_url).rstrip('/')}/{spec.health_path.lstrip('/')}"
        started = time.perf_counter()
        try:
            response = await client.get(url, headers=headers, auth=auth)
            latency_ms = round((time.perf_counter() - started) * 1000, 2)
            if response.is_success:
                capabilities.update(self._extract_discovered_capabilities(spec.name, response))
                return ServiceHealth(
                    state=ServiceState.HEALTHY,
                    latency_ms=latency_ms,
                    http_status=response.status_code,
                    capabilities=capabilities,
                )
            return ServiceHealth(
                state=ServiceState.UNHEALTHY,
                latency_ms=latency_ms,
                http_status=response.status_code,
                capabilities=capabilities,
                error=f"health endpoint returned HTTP {response.status_code}",
            )
        except httpx.HTTPError as exc:
            return ServiceHealth(
                state=ServiceState.UNHEALTHY,
                latency_ms=round((time.perf_counter() - started) * 1000, 2),
                capabilities=capabilities,
                error=type(exc).__name__,
            )

    @staticmethod
    def _extract_discovered_capabilities(
        service_name: str, response: httpx.Response
    ) -> dict[str, Any]:
        try:
            payload = response.json()
        except ValueError:
            return {}
        if not isinstance(payload, dict):
            return {}

        if service_name == "elasticsearch":
            version = payload.get("version")
            if isinstance(version, dict) and isinstance(version.get("number"), str):
                return {"version": version["number"]}
        if service_name == "mineru":
            allowed_keys = ("version", "features")
            return {key: payload[key] for key in allowed_keys if key in payload}
        return {}
