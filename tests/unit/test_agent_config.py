"""Configuration for the optional remote knowledge base MCP."""

import pytest
from pydantic import HttpUrl, ValidationError

from datasheet_agent.config import Settings


def test_agent_defaults_to_local_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATASHEET_AGENT_MCP_URL", raising=False)
    assert Settings(_env_file=None).agent_mcp_url is None


def test_remote_mcp_configured_via_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASHEET_AGENT_MCP_URL", "http://127.0.0.1:8002/mcp")
    assert Settings(_env_file=None).agent_mcp_url == HttpUrl("http://127.0.0.1:8002/mcp")


@pytest.mark.parametrize("value", ["", "not-a-url", "ftp://127.0.0.1:8002/mcp"])
def test_reject_invalid_mcp_url(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DATASHEET_AGENT_MCP_URL", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
