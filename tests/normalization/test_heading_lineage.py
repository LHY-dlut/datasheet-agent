import pytest

from datasheet_agent.normalization import DatasheetNormalizer


def test_same_topic_next_revision_does_not_inherit_previous_revision():
    headings = [(1, "6 Electrical characteristics (rev Y)"), (2, "6.4 Conditions")]
    DatasheetNormalizer._append_heading(headings, 2, "7 Electrical characteristics (rev V)")
    DatasheetNormalizer._append_heading(headings, 2, "7.3.1 General operating conditions")
    assert headings == [
        (1, "7 Electrical characteristics (rev V)"),
        (2, "7.3.1 General operating conditions"),
    ]


@pytest.mark.parametrize(
    "title",
    [
        "6.2 Conditions",
        "3.3 V operating range",
        "250 MHz response",
        "7 Unrelated topic",
        "8 Electrical characteristics (rev X)",
    ],
)
def test_non_peer_or_non_section_headings_keep_native_hierarchy(title):
    headings = [(1, "6 Electrical characteristics (rev Y)")]
    DatasheetNormalizer._append_heading(headings, 2, title)
    assert headings[0] == (1, "6 Electrical characteristics (rev Y)")


def test_ordinary_same_level_chapter_replacement_unchanged():
    headings = [(1, "1 Introduction")]
    DatasheetNormalizer._append_heading(headings, 1, "2 Features")
    assert headings == [(1, "2 Features")]
