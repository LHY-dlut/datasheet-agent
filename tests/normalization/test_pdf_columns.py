"""原表跨列只保留一值；原PDF的唯一列位置可校正归属，不能盲目改成Max优先。"""

from datetime import datetime, timezone

from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.normalization import service
from datasheet_agent.normalization.pdf_columns import recover_table_columns
from datasheet_agent.normalization.tables import expand_html_table

HTML = (
    "<table><tr><td>PARAMETER</td><td>MIN</td><td>TYP</td><td>MAX</td><td>UNIT</td></tr>"
    '<tr><td>Output current</td><td colspan="3">500</td><td>uA</td></tr>'
    '<tr><td>Operating current</td><td colspan="3">9</td><td>uA</td></tr></table>'
)


def coords():
    return (
        [
            (390, 100, "MIN", 20),
            (440, 100, "TYP", 20),
            (490, 100, "MAX", 20),
            (100, 200, "Output current", 80),
            (495, 201, "500", 10),
            (100, 250, "Operating current", 90),
            (445, 251, "9", 10),
        ],
        1000,
        1000,
    )


def test_merged_max_is_recovered_without_changing_real_typ_or_raw_html():
    before = expand_html_table(HTML)
    after = recover_table_columns(HTML, before, [0, 0, 1, 1], coords())
    assert before[1] == ["Output current", "", "500", "", "uA"]
    assert after[1] == ["Output current", "", "", "500", "uA"]
    assert after[2] == before[2] == ["Operating current", "", "9", "", "uA"]
    assert after[1].count("500") == 1


def test_geometry_cannot_move_value_outside_original_span():
    html = HTML.replace('colspan="3">500', 'colspan="2">500</td><td>')
    before = expand_html_table(html)
    assert recover_table_columns(html, before, [0, 0, 1, 1], coords()) == before


def test_ambiguous_row_positions_do_not_change_values():
    words, w, h = coords()
    words.append((100, 300, "Output current", 80))
    before = expand_html_table(HTML)
    assert recover_table_columns(HTML, before, [0, 0, 1, 1], (words, w, h)) == before


def test_real_equal_min_typ_remain_two_independent_cells():
    html = HTML.replace('<td colspan="3">500</td>', "<td>500</td><td>500</td><td></td>")
    before = expand_html_table(html)
    assert recover_table_columns(html, before, [0, 0, 1, 1], coords()) == before


def test_structured_ingestion_uses_shared_recovery_and_reads_one_page_once(tmp_path, monkeypatch):
    source = tmp_path / "manual.pdf"
    source.write_bytes(b"%PDF-fixture")
    now = datetime.now(timezone.utc)
    doc = Document(
        document_id="doc-test",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=source,
        source_type="application/pdf",
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )
    calls = []

    def read(path, page):
        calls.append((path, page))
        return coords()

    monkeypatch.setattr(service, "pdf_page_words", read)
    record = {"page_idx": 0, "type": "table", "bbox": [0, 0, 1, 1], "content": HTML}
    chunks = service.DatasheetNormalizer()._normalize_structured_content(
        doc, [record, record], {0: (1000, 1000)}, {}
    )
    assert calls == [(source, 1)]
    output = [c for c in chunks if "Output current" in c.text]
    assert len(output) == 2 and all(
        "MAX: 500" in c.text and "TYP: 500" not in c.text for c in output
    )
