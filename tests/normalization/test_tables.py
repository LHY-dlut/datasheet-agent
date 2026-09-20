from datasheet_agent.normalization.tables import (
    clip_head_tail,
    is_synthetic_column_name,
    retrieval_column_headers,
)


def test_synthetic_column_name_matches_text_and_position() -> None:
    assert is_synthetic_column_name("column_4", 3)
    assert is_synthetic_column_name("column_1", 0)
    # A different position, an empty label or a real header never matches.
    assert not is_synthetic_column_name("column_4", 0)
    assert not is_synthetic_column_name("", 3)
    assert not is_synthetic_column_name("VID code (HEX)", 3)


def test_retrieval_column_headers_drops_placeholders_keeps_real_ones() -> None:
    # case54 shape: three real labels followed by positionally generated
    # placeholders (column_4 belongs at index 3, ..., column_960 at index 959).
    headers = [
        "VID code (HEX)",
        "5 mV step mode voltage",
        "10 mV step mode voltage",
        *[f"column_{index}" for index in range(4, 961)],
    ]

    assert retrieval_column_headers(headers) == [
        "VID code (HEX)",
        "5 mV step mode voltage",
        "10 mV step mode voltage",
    ]
    # Normal tables and genuinely named columns pass through untouched.
    assert retrieval_column_headers(["Mode", "Time"]) == ["Mode", "Time"]
    assert retrieval_column_headers(["Mode", "column_7", "Time"]) == [
        "Mode",
        "column_7",
        "Time",
    ]
    assert retrieval_column_headers([]) == []


def test_clip_head_tail_returns_short_text_unchanged() -> None:
    assert clip_head_tail("Mode: Continuous", 4_000) == "Mode: Continuous"
    assert clip_head_tail("", 4_000) == ""


def test_clip_head_tail_keeps_head_and_tail_within_budget() -> None:
    text = " | ".join(f"column_{index}: {index}" for index in range(1, 400))

    clipped = clip_head_tail(text, 500)

    assert len(clipped) <= 500
    assert clipped.startswith("column_1: 1")
    assert clipped.endswith("column_399: 399")
    assert "[...truncated...]" in clipped
    # Deterministic for identical input.
    assert clipped == clip_head_tail(text, 500)


def test_clip_head_tail_budget_reaches_both_ends_for_cjk_rows() -> None:
    text = "条件甲" * 100 + "单位条件乙" * 100

    clipped = clip_head_tail(text, 120)

    assert len(clipped) <= 120
    assert clipped.startswith("条件甲")
    assert clipped.endswith("条件乙")
