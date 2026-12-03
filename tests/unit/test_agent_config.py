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


def test_model_request_options_are_configurable_via_json_environment(monkeypatch):
    body = '{"thinking":{"type":"disabled"}}'
    monkeypatch.setenv("DATASHEET_LLM_EXTRA_BODY", body)
    monkeypatch.setenv("DATASHEET_JUDGE_LLM_EXTRA_BODY", body)
    settings = Settings(_env_file=None)
    assert settings.llm_extra_body == {"thinking": {"type": "disabled"}}
    assert settings.judge_llm_extra_body == {"thinking": {"type": "disabled"}}


def test_model_request_options_preserve_existing_defaults(monkeypatch):
    monkeypatch.delenv("DATASHEET_LLM_EXTRA_BODY", raising=False)
    monkeypatch.delenv("DATASHEET_JUDGE_LLM_EXTRA_BODY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.llm_extra_body == {"reasoning_split": True}
    assert settings.judge_llm_extra_body == {}
