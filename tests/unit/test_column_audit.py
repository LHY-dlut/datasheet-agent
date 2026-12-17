"""复用存量只读审计，验证单值列属性检查不会全页按同值错配。"""

import importlib.util
from pathlib import Path

import pytest

_PATH = Path(__file__).resolve().parents[2] / "dataset/external/datasheet-rag/column_audit.py"
_SPEC = importlib.util.spec_from_file_location("column_audit", _PATH)
assert _SPEC and _SPEC.loader
audit = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(audit)


def words():
    return [(390, 100, "MIN", 20), (440, 100, "TYP", 20), (490, 100, "MAX", 20)]


@pytest.mark.parametrize("x,role", [(495, "MAX"), (445, "TYP"), (395, "MIN")])
def test_single_value_uses_unique_row_and_pdf_header_positions(x, role):
    rows = [["PARAMETER", "MIN", "TYP", "MAX"], ["Output current", "", "500", ""]]
    positions = words() + [(100, 200, "Output current", 80), (x, 201, "500", 10)]
    result = audit.single_value_role_mismatches(
        rows, {"MIN": 1, "TYP": 2, "MAX": 3}, positions, 1000
    )
    assert len(result) == (0 if role == "TYP" else 1)
    if result:
        assert result[0]["pdf_role"] == role and result[0]["html_role"] == "TYP"


def test_same_value_in_condition_or_other_row_is_not_used_as_column_evidence():
    rows = [["PARAMETER", "MIN", "TYP", "MAX"], ["Output current", "", "500", ""]]
    positions = words() + [
        (100, 200, "Output current", 80),
        (250, 201, "500", 10),
        (495, 250, "500", 10),
    ]
    assert not audit.single_value_role_mismatches(
        rows, {"MIN": 1, "TYP": 2, "MAX": 3}, positions, 1000
    )


def test_repeated_row_anchor_or_repeated_headers_are_ambiguous_and_skipped():
    rows = [["PARAMETER", "MIN", "TYP", "MAX"], ["Output current", "", "500", ""]]
    positions = words() + [(100, 200, "Output current", 80), (495, 201, "500", 10)]
    for extra in [[(100, 250, "Output current", 80)], [(490, 300, "MAX", 20)]]:
        assert not audit.single_value_role_mismatches(
            rows, {"MIN": 1, "TYP": 2, "MAX": 3}, positions + extra, 1000
        )


def test_bold_poppler_header_text_is_retained(monkeypatch):
    xml = (
        '<pdf2xml><page width="1000" height="1200">'
        '<text left="400" top="100" width="20"><b>MIN</b></text>'
        "</page></pdf2xml>"
    )
    monkeypatch.setattr(audit, "_run_pdftohtml", lambda pdf, page: (xml, ""))
    assert audit.page_words(Path("unused.pdf"), 1)[0] == [(400, 100, "MIN", 20)]


def test_missing_poppler_is_reported_as_unreadable_instead_of_crashing(monkeypatch):
    def missing(*args):
        raise FileNotFoundError("pdftohtml")

    monkeypatch.setattr(audit, "_run_pdftohtml", missing)
    assert audit.page_words(Path("unused.pdf"), 1) is None
