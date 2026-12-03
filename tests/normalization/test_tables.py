from datetime import datetime, timezone

from datasheet_agent.domain import Document
from datasheet_agent.normalization.service import DatasheetNormalizer
from datasheet_agent.normalization.tables import (
    clip_head_tail,
    is_synthetic_column_name,
    retrieval_column_headers,
)


def test_full_width_specification_banner_does_not_replace_numeric_headers(tmp_path):
    banner = ["SPECIFICATIONS TJ=25°C"] * 7
    columns = ["Parameter", "Symbol", "Conditions", "Min", "Typ", "Max", "Unit"]
    data = ["Gate Threshold Voltage", "VGS(th)", "ID=-250 µA", "-1.0", "", "-3.0", "V"]
    now = datetime.now(timezone.utc)
    doc = Document(
        document_id="doc-specs",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )
    chunks = DatasheetNormalizer()._table_chunks(
        doc, [banner, columns, data], [], None, [], 1, None, 0
    )
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.column_headers == columns and chunk.conditions == [banner[0]]
    assert "Min: -1.0" in chunk.text and "Max: -3.0" in chunk.text
    assert "Typ:" not in chunk.text
    assert chunk.text == f"{banner[0]}\n{chunk.row_text}"
    assert chunk.text in chunk.retrieval_text


def test_header_search_does_not_skip_a_real_data_row():
    rows = [["Modes", "Modes"], ["Operating", "Standby"], ["Min", "Max"]]
    headers, body, conditions = DatasheetNormalizer._table_header_and_rows(rows)
    assert headers == rows[0]
    assert body == rows[1:]
    assert conditions == []


def test_repeated_data_and_single_column_are_not_promoted_to_table_conditions():
    for rows in (
        [["0", "0"], ["Min", "Max"], ["1", "2"]],
        [["Option A"], ["Option B"], ["Option C"]],
    ):
        _, _, conditions = DatasheetNormalizer._table_header_and_rows(rows)
        assert conditions == []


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
