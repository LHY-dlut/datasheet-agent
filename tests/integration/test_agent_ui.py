from __future__ import annotations

import httpx

from datasheet_agent.config import Settings
from datasheet_agent.main import create_app


async def test_agent_test_page_and_assets_are_served() -> None:
    app = create_app(
        Settings(
            _env_file=None,
            environment="test",
            mineru_url=None,
            elasticsearch_url=None,
            embedding_url=None,
        )
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        page = await client.get("/agent")
        styles = await client.get("/agent-assets/agent.css")
        script = await client.get("/agent-assets/agent.js")

    assert page.status_code == 200
    assert "Datasheet Agent Lab" in page.text
    assert "/v1/agent/runs" in script.text
    assert styles.status_code == 200
    assert script.status_code == 200
    assert styles.headers["content-type"].startswith("text/css")
    assert "javascript" in script.headers["content-type"]
