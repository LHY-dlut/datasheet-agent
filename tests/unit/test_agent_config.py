"""Settings coverage for the LangGraph agent runtime knobs."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import HttpUrl, ValidationError

from datasheet_agent.config import Settings

AGENT_ENV_VARS = (
    "DATASHEET_AGENT_MCP_URL",
    "DATASHEET_AGENT_DATABASE_PATH",
    "DATASHEET_AGENT_MAX_CONCURRENCY",
    "DATASHEET_AGENT_RUN_TIMEOUT_SECONDS",
    "DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS",
    "DATASHEET_AGENT_MCP_TIMEOUT_SECONDS",
    "DATASHEET_AGENT_MAX_TOOL_CALLS",
    "DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS",
    "DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS",
)


def _settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in AGENT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return Settings(_env_file=None)


def test_agent_settings_default_to_disabled_and_local(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch)

    assert settings.agent_mcp_url is None
    assert settings.agent_database_path == Path("runtime/datasheet-agent/agent.sqlite3")
    assert settings.agent_max_concurrency == 4
    assert settings.agent_run_timeout_seconds == 600.0
    assert settings.agent_ingestion_timeout_seconds == 1800.0
    assert settings.agent_mcp_timeout_seconds == 60.0
    assert settings.agent_max_tool_calls == 40
    assert settings.agent_max_retrieval_rounds == 3
    assert settings.agent_ingestion_poll_interval_seconds == 5.0


def test_agent_settings_are_configured_via_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATASHEET_AGENT_MCP_URL", "http://127.0.0.1:8001/mcp")
    monkeypatch.setenv("DATASHEET_AGENT_DATABASE_PATH", "runtime/agent/agent.sqlite3")
    monkeypatch.setenv("DATASHEET_AGENT_MAX_CONCURRENCY", "8")
    monkeypatch.setenv("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "300")
    monkeypatch.setenv("DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS", "3600")
    monkeypatch.setenv("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "30")
    monkeypatch.setenv("DATASHEET_AGENT_MAX_TOOL_CALLS", "64")
    monkeypatch.setenv("DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS", "3")
    monkeypatch.setenv("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "2.5")

    settings = Settings(_env_file=None)

    assert settings.agent_mcp_url == HttpUrl("http://127.0.0.1:8001/mcp")
    assert settings.agent_database_path == Path("runtime/agent/agent.sqlite3")
    assert settings.agent_max_concurrency == 8
    assert settings.agent_run_timeout_seconds == 300.0
    assert settings.agent_ingestion_timeout_seconds == 3600.0
    assert settings.agent_mcp_timeout_seconds == 30.0
    assert settings.agent_max_tool_calls == 64
    assert settings.agent_max_retrieval_rounds == 3
    assert settings.agent_ingestion_poll_interval_seconds == 2.5


@pytest.mark.parametrize(
    ("env_name", "value", "expected"),
    [
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "1", 1),
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "64", 64),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "0.1", 0.1),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "86400", 86400.0),
        ("DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS", "86400", 86400.0),
        ("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "1800", 1800.0),
        ("DATASHEET_AGENT_MAX_TOOL_CALLS", "1", 1),
        ("DATASHEET_AGENT_MAX_TOOL_CALLS", "200", 200),
        ("DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS", "1", 1),
        ("DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS", "20", 20),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "0.5", 0.5),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "300", 300.0),
    ],
)
def test_agent_settings_accept_boundary_values(
    monkeypatch: pytest.MonkeyPatch, env_name: str, value: str, expected: float
) -> None:
    monkeypatch.setenv(env_name, value)

    settings = Settings(_env_file=None)

    assert getattr(settings, env_name.removeprefix("DATASHEET_").lower()) == expected


@pytest.mark.parametrize(
    ("env_name", "value"),
    [
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "0"),
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "-1"),
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "65"),
        ("DATASHEET_AGENT_MAX_CONCURRENCY", "nan"),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "0"),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "-1"),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "nan"),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "inf"),
        ("DATASHEET_AGENT_RUN_TIMEOUT_SECONDS", "86401"),
        ("DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS", "0"),
        ("DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS", "nan"),
        ("DATASHEET_AGENT_INGESTION_TIMEOUT_SECONDS", "86401"),
        ("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "0"),
        ("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "-0.5"),
        ("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "inf"),
        ("DATASHEET_AGENT_MCP_TIMEOUT_SECONDS", "1801"),
        ("DATASHEET_AGENT_MAX_TOOL_CALLS", "0"),
        ("DATASHEET_AGENT_MAX_TOOL_CALLS", "-3"),
        ("DATASHEET_AGENT_MAX_TOOL_CALLS", "201"),
        ("DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS", "0"),
        ("DATASHEET_AGENT_MAX_RETRIEVAL_ROUNDS", "21"),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "0"),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "-1"),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "nan"),
        ("DATASHEET_AGENT_INGESTION_POLL_INTERVAL_SECONDS", "301"),
    ],
)
def test_agent_settings_reject_out_of_range_values(
    monkeypatch: pytest.MonkeyPatch, env_name: str, value: str
) -> None:
    monkeypatch.setenv(env_name, value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


@pytest.mark.parametrize("value", ["", "not-a-url", "ftp://127.0.0.1:8001/mcp"])
def test_agent_mcp_url_rejects_non_http_values(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("DATASHEET_AGENT_MCP_URL", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)
