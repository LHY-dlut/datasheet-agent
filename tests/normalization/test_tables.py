from datetime import datetime, timezone

import pytest

from datasheet_agent.domain import Document
from datasheet_agent.normalization.service import DatasheetNormalizer
from datasheet_agent.normalization.tables import (
    clip_head_tail,
    expand_html_table,
    is_synthetic_column_name,
    retrieval_column_headers,
)


@pytest.fixture
def document(tmp_path):
    now = datetime.now(timezone.utc)
    return Document(
        document_id="doc-specs",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        created_at=now,
        updated_at=now,
    )


def test_full_width_specification_banner_does_not_replace_numeric_headers(document):
    banner = ["SPECIFICATIONS TJ=25°C"] * 7
    columns = ["Parameter", "Symbol", "Conditions", "Min", "Typ", "Max", "Unit"]
    data = ["Gate Threshold Voltage", "VGS(th)", "ID=-250 µA", "-1.0", "", "-3.0", "V"]
    chunks = DatasheetNormalizer()._table_chunks(
        document, [banner, columns, data], [], None, [], 1, None, 0
    )
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.column_headers == columns and chunk.conditions == [banner[0]]
    assert "Min: -1.0" in chunk.text and "Max: -3.0" in chunk.text
    assert "Typ:" not in chunk.text
    assert chunk.text == f"{banner[0]}\n{chunk.row_text}"
    assert chunk.text in chunk.retrieval_text


@pytest.mark.parametrize("with_banner", [False, True])
def test_bso_two_level_header_assigns_each_threshold_and_keeps_conditions(document, with_banner):
    banner = '<tr><td colspan="7">Electrical characteristics at TJ=25°C</td></tr>'
    rows = expand_html_table(
        "<table>"
        + (banner if with_banner else "")
        + '<tr><td rowspan="2">Parameter</td><td rowspan="2">Symbol</td>'
        '<td rowspan="2">Conditions</td><td colspan="3">Values</td><td rowspan="2">Unit</td></tr>'
        "<tr><td>min.</td><td>typ.</td><td>max.</td></tr>"
        "<tr><td>Gate threshold voltage</td><td>VGS(th)</td><td>ID=-250 µA</td>"
        "<td>-1</td><td>-1.5</td><td>-2</td><td>V</td></tr></table>"
    )
    chunks = DatasheetNormalizer()._table_chunks(document, rows, [], None, [], 1, None, 0)
    assert len(chunks) == 1
    chunk = chunks[0]
    assert chunk.column_headers == [
        "Parameter",
        "Symbol",
        "Conditions",
        "min.",
        "typ.",
        "max.",
        "Unit",
    ]
    assert "Conditions: ID=-250 µA | min.: -1 | typ.: -1.5 | max.: -2 | Unit: V" in chunk.text
    assert chunk.conditions == (["Electrical characteristics at TJ=25°C"] if with_banner else [])
    assert chunk.text in chunk.retrieval_text


@pytest.mark.parametrize(
    "candidate",
    [
        ["VGS(th)", "VGS", "ID=-250 µA", "-1", "-1.5", "-2", "V"],
        ["Parameter", "Symbol", "Conditions", "", "", "", "Unit"],
        ["Other heading", "Symbol", "Conditions", "min.", "typ.", "max.", "Unit"],
    ],
)
def test_unconfirmed_values_subheaders_leave_the_row_in_place(candidate):
    parent = ["Parameter", "Symbol", "Conditions", "Values", "Values", "Values", "Unit"]
    data = ["On-resistance", "Rds(on)", "ID=1A", "2", "3", "4", "Ohm"]
    headers, body, conditions = DatasheetNormalizer._table_header_and_rows(
        [parent, candidate, data]
    )
    assert headers == parent and body == [candidate, data] and conditions == []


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


def test_colspan_value_lands_in_typ_column_only() -> None:
    """MinerU 会把空的 MIN 与 TYP 合并成 colspan=2；不能把数值复制进 MIN。"""
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        "<table>"
        "<tr><td>PARAMETER</td><td>CONDITIONS</td><td>MIN</td><td>TYP</td><td>MAX</td><td>UNIT</td></tr>"
        "<tr><td>GBW</td><td>Gain-bandwidth product</td><td></td>"
        '<td colspan="2">2</td><td></td><td>MHz</td></tr>'
        "</table>"
    )
    rows = expand_html_table(html)
    assert rows[1][2] == ""  # MIN 仍为空
    assert rows[1][3] == "2"  # 数值落在 TYP


def test_colspan_without_typ_column_keeps_value_once() -> None:
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        "<table>"
        "<tr><td>ITEM</td><td>MIN</td><td>MAX</td><td>UNIT</td></tr>"
        '<tr><td>range</td><td colspan="2">5</td><td>V</td></tr>'
        "</table>"
    )
    rows = expand_html_table(html)
    # 没有 TYP 列时落在跨度末列，仍然只出现一次
    assert rows[1] == ["range", "", "5", "V"]


def test_opa188_fixture_no_fake_min() -> None:
    """真实手册片段：TYP 值不得同时写进 MIN。"""
    from pathlib import Path

    from datasheet_agent.normalization.tables import expand_html_table, table_row_text

    html = (
        Path(__file__).parent / "fixtures" / "opa188_noise_table.html"
    ).read_text(encoding="utf-8")
    rows = expand_html_table(html)
    header = rows[0]
    rendered = [table_row_text(header, row) for row in rows[1:]]
    noise = next(text for text in rendered if "noise density" in text)
    gbw = next(text for text in rendered if "GBW" in text)
    assert "TYP: 8.8" in noise
    assert "MIN: 8.8" not in noise
    assert "TYP: 2" in gbw
    assert "MIN: 2" not in gbw


def test_genuine_equal_min_and_typ_are_preserved() -> None:
    """原表分别写了 Min 与 Typ 相同数值时，不能被合并成一个。"""
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        "<table>"
        "<tr><td>PARAMETER</td><td>MIN</td><td>TYP</td><td>MAX</td><td>UNIT</td></tr>"
        "<tr><td>GBW</td><td>2</td><td>2</td><td></td><td>MHz</td></tr>"
        "</table>"
    )
    rows = expand_html_table(html)
    assert rows[1] == ["GBW", "2", "2", "", "MHz"]


def test_header_colspan_keeps_labels() -> None:
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        "<table>"
        '<tr><td colspan="2">PARAMETER</td><td>MIN</td><td>TYP</td><td>MAX</td></tr>'
        "<tr><td>GBW</td><td>bandwidth</td><td></td><td>2</td><td></td></tr>"
        "</table>"
    )
    rows = expand_html_table(html)
    assert rows[0][0] == "PARAMETER" and rows[0][1] == "PARAMETER"


def test_span_covering_typ_and_max_lands_in_typ() -> None:
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        "<table>"
        "<tr><td>PARAMETER</td><td>MIN</td><td>TYP</td><td>MAX</td><td>UNIT</td></tr>"
        '<tr><td>IQ</td><td></td><td colspan="2">450</td><td>uA</td></tr>'
        "</table>"
    )
    rows = expand_html_table(html)
    assert rows[1] == ["IQ", "", "450", "", "uA"]
