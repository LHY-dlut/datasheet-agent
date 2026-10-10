"""Settings coverage for the RRF channel weight knobs."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from datasheet_agent.config import Settings

WEIGHT_ENV_VARS = (
    "DATASHEET_RETRIEVAL_BM25_RRF_WEIGHT",
    "DATASHEET_RETRIEVAL_VECTOR_RRF_WEIGHT",
)


def _settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in WEIGHT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    return Settings(_env_file=None)


def test_rrf_weights_default_to_one(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _settings(monkeypatch)

    assert settings.retrieval_bm25_rrf_weight == 1.0
    assert settings.retrieval_vector_rrf_weight == 1.0


def test_rrf_weights_are_configured_via_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for name in WEIGHT_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("DATASHEET_RETRIEVAL_BM25_RRF_WEIGHT", "7")
    monkeypatch.setenv("DATASHEET_RETRIEVAL_VECTOR_RRF_WEIGHT", "3")

    settings = Settings(_env_file=None)

    assert settings.retrieval_bm25_rrf_weight == 7.0
    assert settings.retrieval_vector_rrf_weight == 3.0


@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "101"])
def test_rrf_weights_reject_non_positive_or_non_finite_values(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("DATASHEET_RETRIEVAL_BM25_RRF_WEIGHT", value)

    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_mineru_v4_defaults() -> None:
    settings = Settings(_env_file=None)
    assert str(settings.mineru_url) == "http://your-mineru-host:7000/"
    assert settings.mineru_health_path == "/v1/health"
    assert settings.mineru_tier == "advanced"
    assert settings.mineru_ocr_mode == "auto"


@pytest.mark.parametrize(
    "field,value", [("mineru_tier", "hybrid-engine"), ("mineru_ocr_mode", "invalid")]
)
def test_mineru_v4_rejects_invalid_options(field, value) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{field: value})


def test_mineru_v4_environment(monkeypatch) -> None:
    monkeypatch.setenv("DATASHEET_MINERU_TIER", "standard")
    monkeypatch.setenv("DATASHEET_MINERU_OCR_MODE", "ocr")
    settings = Settings(_env_file=None)
    assert settings.mineru_tier == "standard"
    assert settings.mineru_ocr_mode == "ocr"
