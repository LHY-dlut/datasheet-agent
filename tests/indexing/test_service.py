import logging

import pytest

from datasheet_agent.config import Settings
from datasheet_agent.domain import Chunk, ElementType
from datasheet_agent.indexing.service import (
    DocumentPipeline,
    _estimate_tokens,
    _limit_embedding_input,
)


def _chunk(chunk_id: str, retrieval_text: str) -> Chunk:
    return Chunk(
        chunk_id=chunk_id,
        document_id="doc-test",
        element_type=ElementType.PARAGRAPH,
        text=retrieval_text,
        retrieval_text=retrieval_text,
    )


class RecordingModels:
    """Stand-in for XinferenceClient that records every embedding batch."""

    def __init__(self) -> None:
        self.batches: list[list[str]] = []

    async def embed(self, texts, model: str) -> list[list[float]]:
        self.batches.append(list(texts))
        return [[float(index)] for index, _ in enumerate(texts)]


def _pipeline(max_input_tokens: int | None, batch_size: int = 2) -> DocumentPipeline:
    settings = Settings(
        _env_file=None,
        environment="test",
        embedding_model="bge-m3",
        embedding_batch_size=batch_size,
        embedding_max_input_tokens=max_input_tokens,
    )
    return DocumentPipeline(
        settings,
        repository=None,
        store=None,
        models=RecordingModels(),  # type: ignore[arg-type]
    )


def test_estimate_tokens_charges_cjk_more_than_ascii() -> None:
    # ASCII datasheet prose measures ~3.3-4 chars/token on bge-m3, CJK ~1-1.5,
    # so one token per CJK char and one per three other chars never under-counts.
    assert _estimate_tokens("abcdefghij") == 4
    assert _estimate_tokens("电压范围测试") == 6
    assert _estimate_tokens("") == 0


def test_limit_embedding_input_returns_short_text_unchanged() -> None:
    text = "Mode: Continuous | Time: 1085 us"

    assert _limit_embedding_input(text, 8192) == text
    assert _limit_embedding_input(text, 8192) is text


def test_limit_embedding_input_bounds_head_and_tail_to_budget() -> None:
    text = (
        "HEAD-START "
        + "filler content " * 2_000
        + "MIDDLE-SENTINEL "
        + "filler content " * 2_000
        + "TAIL-END"
    )
    budget = int(8192 * 0.9)

    limited = _limit_embedding_input(text, 8192)

    assert limited is not text
    assert _estimate_tokens(limited) <= budget
    assert limited.startswith("HEAD-START")
    assert limited.endswith("TAIL-END")
    assert "embedding input truncated" in limited
    # The clipped middle never leaks into the bounded input.
    assert "MIDDLE-SENTINEL" not in limited
    # Deterministic for identical input.
    assert limited == _limit_embedding_input(text, 8192)


def test_limit_embedding_input_bounds_cjk_heavy_text() -> None:
    text = "电压范围与工作条件参数说明" * 3_000
    budget = int(8192 * 0.9)

    limited = _limit_embedding_input(text, 8192)

    assert _estimate_tokens(limited) <= budget
    assert limited.startswith("电压范围")
    assert limited.endswith("参数说明")


async def test_embed_truncates_only_the_model_input_not_the_chunk() -> None:
    pipeline = _pipeline(max_input_tokens=8192)
    oversized_text = (
        "HEAD-START " + "filler " * 2_500 + "MIDDLE-SENTINEL " + "filler " * 2_500 + "TAIL-END"
    )
    oversized = _chunk("chunk-case54", oversized_text)

    embedded = await pipeline._embed([oversized])

    sent = pipeline.models.batches[0][0]
    assert sent.startswith("HEAD-START")
    assert sent.endswith("TAIL-END")
    assert "MIDDLE-SENTINEL" not in sent
    assert _estimate_tokens(sent) <= int(8192 * 0.9)
    # The stored chunk keeps its id and its full reference/retrieval text.
    assert embedded[0].chunk_id == "chunk-case54"
    assert embedded[0].text == oversized.text
    assert embedded[0].retrieval_text == oversized.retrieval_text
    assert embedded[0].text_vector is not None


async def test_embed_without_token_limit_sends_retrieval_text_unchanged() -> None:
    pipeline = _pipeline(max_input_tokens=None)
    chunks = [_chunk("chunk-a", "short text"), _chunk("chunk-b", "x" * 50_000)]

    await pipeline._embed(chunks)

    assert pipeline.models.batches == [["short text", "x" * 50_000]]


async def test_embed_truncation_keeps_every_batch_complete() -> None:
    pipeline = _pipeline(max_input_tokens=8192, batch_size=2)
    oversized_text = "HEAD " + "filler " * 5_000 + "TAIL"
    chunks = [
        _chunk("chunk-a", "normal row one"),
        _chunk("chunk-b", oversized_text),
        _chunk("chunk-c", "normal row two"),
        _chunk("chunk-d", "normal row three"),
        _chunk("chunk-e", "normal row four"),
    ]

    embedded = await pipeline._embed(chunks)

    # Batch layout and ordering survive: 2+2+1, one vector per chunk.
    assert [len(batch) for batch in pipeline.models.batches] == [2, 2, 1]
    assert [chunk.chunk_id for chunk in embedded] == [chunk.chunk_id for chunk in chunks]
    assert all(chunk.text_vector is not None for chunk in embedded)
    # Untouched chunks are sent byte-identical, only the oversized one changes.
    assert pipeline.models.batches[0][0] == "normal row one"
    assert pipeline.models.batches[1][0] == "normal row two"
    assert pipeline.models.batches[2][0] == "normal row four"
    assert pipeline.models.batches[0][1].startswith("HEAD")


async def test_embed_truncation_warning_reports_ids_and_lengths_only(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pipeline = _pipeline(max_input_tokens=8192)
    text = "HEAD-START " + "filler " * 2_500 + "MIDDLE-SENTINEL " + "filler " * 2_500 + "TAIL-END"
    chunk = _chunk("chunk-case54", text)

    with caplog.at_level(logging.WARNING, logger="datasheet_agent.indexing.service"):
        await pipeline._embed([chunk])

    message = caplog.records[0].getMessage()
    assert "document_id=doc-test" in message
    assert "chunk_id=chunk-case54" in message
    assert f"original_chars={len(text)}" in message
    # Chunk content must never be logged.
    assert "MIDDLE-SENTINEL" not in message
    assert "HEAD-START" not in message
