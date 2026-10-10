import httpx

from datasheet_agent.adapters.health import HealthProbe, OverallState, ServiceState
from datasheet_agent.config import Settings


async def test_probe_reports_unconfigured_services() -> None:
    settings = Settings(
        _env_file=None,
        mineru_url=None,
        elasticsearch_url=None,
        embedding_url=None,
        rerank_url=None,
        llm_url=None,
    )

    report = await HealthProbe(settings).probe_all()

    assert report.status is OverallState.DEGRADED
    assert all(item.state is ServiceState.NOT_CONFIGURED for item in report.services.values())


async def test_probe_discovers_known_capabilities() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "mineru.test":
            assert request.url.path == "/v1/health"
            return httpx.Response(
                200,
                json={
                    "version": "4.0.2",
                    "features": {"output_formats": ["zip"], "sources": ["file_id"]},
                },
            )
        return httpx.Response(200, json={"version": {"number": "8.17.1"}})

    settings = Settings(
        _env_file=None,
        mineru_url="http://mineru.test",
        elasticsearch_url="http://elasticsearch.test",
        elasticsearch_rrf_supported=True,
        embedding_url=None,
        rerank_url=None,
        llm_url=None,
    )
    report = await HealthProbe(settings, transport=httpx.MockTransport(handler)).probe_all()

    assert report.services["mineru"].capabilities["version"] == "4.0.2"
    assert report.services["mineru"].capabilities["features"]["output_formats"] == ["zip"]
    assert report.services["elasticsearch"].capabilities["version"] == "8.17.1"
    assert report.services["elasticsearch"].capabilities["rrf_supported"] is True


async def test_probe_does_not_expose_credentials_in_errors() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    settings = Settings(
        _env_file=None,
        mineru_url=None,
        elasticsearch_url="http://elasticsearch.test",
        elasticsearch_username="user",
        elasticsearch_password="super-secret",
    )
    report = await HealthProbe(settings, transport=httpx.MockTransport(handler)).probe_all()

    serialized = report.model_dump_json()
    assert report.services["elasticsearch"].state is ServiceState.UNHEALTHY
    assert "super-secret" not in serialized
