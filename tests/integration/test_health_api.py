import httpx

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
        "mineru",
        "elasticsearch",
        "embedding",
        "rerank",
        "llm",
    }
