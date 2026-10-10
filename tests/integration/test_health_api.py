import httpx
from psycopg.conninfo import make_conninfo

from datasheet_agent.adapters.health import HealthProbe
from datasheet_agent.api.health import get_health_probe
from datasheet_agent.config import Settings
from datasheet_agent.main import create_app


async def test_health_endpoint_reports_every_dependency() -> None:
    settings = Settings(
        _env_file=None,
        environment="test",
        mineru_url=None,
        elasticsearch_url=None,
        embedding_url=None,
        rerank_url=None,
        llm_url=None,
    )
    app = create_app(settings)
    app.dependency_overrides[get_health_probe] = lambda: HealthProbe(settings)

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/health", headers={"X-Request-ID": "test-request"})

    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "test-request"
    payload = response.json()
    assert payload["status"] == "degraded"
    assert set(payload["services"]) == {
        "postgresql",
        "mineru",
        "elasticsearch",
        "embedding",
        "rerank",
        "llm",
    }


async def test_readiness_checks_storage_and_liveness_ignores_external_models(database) -> None:
    settings = Settings(_env_file=None, elasticsearch_url="http://elasticsearch.test")
    app = create_app(settings)
    app.dependency_overrides[get_health_probe] = lambda: HealthProbe(
        settings, transport=httpx.MockTransport(lambda _: httpx.Response(200, json={}))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://test"
    ) as client:
        assert (await client.get("/health/live")).status_code == 200
        ready = await client.get("/health/ready")
        assert ready.status_code == 200
        assert set(ready.json()["services"]) == {"postgresql", "elasticsearch"}
        settings.database_url = type(settings.database_url)(
            make_conninfo(settings.database_url.get_secret_value(), port=1)
        )
        ready = await client.get("/health/ready")
        assert ready.status_code == 503
        assert ready.json()["services"]["postgresql"]["state"] == "unhealthy"
        assert "datasheet-test-only" not in ready.text
        assert (await client.get("/health/live")).status_code == 200
