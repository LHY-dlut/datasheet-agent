from datetime import datetime, timezone

from datasheet_agent.domain import Document, DocumentStatus, ElementType
from datasheet_agent.normalization import DatasheetNormalizer


def normalize(tmp_path, content):
    path = tmp_path / "manual.md"
    path.write_text(content, encoding="utf-8")
    doc = Document(
        document_id="legacy:test",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="application/pdf",
        status=DocumentStatus.LEGACY,
        markdown_path=path,
        is_legacy=True,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    return [
        c
        for c in DatasheetNormalizer().normalize(doc).chunks
        if c.element_type == ElementType.TABLE_ROW
    ]


def test_parameter_group_is_context_not_a_fake_value_row(tmp_path):
    rows = normalize(
        tmp_path,
        """# Characteristics
<table><tr><td>Parameter</td><td>Condition</td><td>Min</td><td>Typ</td><td>Max</td><td>Unit</td></tr>
<tr><td colspan="6">OFFSET VOLTAGE</td></tr>
<tr><td>VOS</td><td>Default condition</td><td></td><td>0.25</td><td>1</td><td>mV</td></tr>
<tr><td>VOS</td><td>Special condition</td><td></td><td>0.2</td><td>0.7</td><td>mV</td></tr>
</table>""",
    )
    assert len(rows) == 2
    assert all("Table group: OFFSET VOLTAGE" in c.retrieval_text for c in rows)
    assert "Typ: 0.25" in rows[0].text and "Max: 1" in rows[0].text
    assert "Typ: 0.2" in rows[1].text and "Min:" not in rows[1].text


def test_repeated_enum_or_numeric_cells_are_not_removed(tmp_path):
    rows = normalize(
        tmp_path,
        """# Modes
<table><tr><td>Mode</td><td>ChipA</td><td>ChipB</td></tr>
<tr><td>Active</td><td>Active</td><td>Active</td></tr></table>
<table><tr><td>Parameter</td><td>Min</td><td>Typ</td><td>Max</td></tr>
<tr><td>1</td><td>1</td><td>1</td><td>1</td></tr></table>""",
    )
    assert len(rows) == 2
