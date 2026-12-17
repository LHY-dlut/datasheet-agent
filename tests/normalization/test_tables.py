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


def test_structured_row_text_omits_empty_min() -> None:
    """结构化分支同样走 expand_html_table + 行渲染：空 MIN 不能出现在行文本里。"""
    from pathlib import Path

    from datasheet_agent.normalization.service import DatasheetNormalizer
    from datasheet_agent.normalization.tables import expand_html_table

    html = (
        Path(__file__).parent / "fixtures" / "opa188_noise_table.html"
    ).read_text(encoding="utf-8")
    rows = expand_html_table(html)
    header, data = rows[0], rows[1:]
    rendered = [DatasheetNormalizer._row_text(header, row) for row in data]
    noise = next(text for text in rendered if "noise density" in text)
    assert "TYP: 8.8" in noise
    assert "MIN: 8.8" not in noise
    assert "MIN:" not in noise
