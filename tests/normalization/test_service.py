import json
from datetime import datetime, timezone
from pathlib import Path

from datasheet_agent.domain import Document, DocumentStatus, ElementType
from datasheet_agent.normalization import DatasheetNormalizer
from datasheet_agent.normalization.retrieval_text import (
    enrich_retrieval_text,
    normalize_query,
    retrieval_terms,
)
from datasheet_agent.normalization.service import (
    _is_label_cell,
    _is_value_cell,
    _looks_like_header_row,
)


def _document(tmp_path: Path, **paths: Path | None) -> Document:
    return Document(
        document_id="doc-test",
        sha256="a" * 64,
        source_name="manual.pdf",
        source_path=tmp_path / "manual.pdf",
        source_type="pdf",
        status=DocumentStatus.PARSED,
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
        is_legacy="markdown_path" in paths and "structured_content_path" not in paths,
        **paths,
    )


def test_normalizes_mineru_table_with_evidence_context_and_stable_ids(tmp_path: Path) -> None:
    content_path = tmp_path / "structured_content.json"
    middle_path = tmp_path / "middle_json.json"
    geometry = {
        "docvortex_layout": {
            "version": 1,
            "pages": [
                {"page_idx": 0, "width_pt": 612, "height_pt": 792},
                {"page_idx": 1, "width_pt": 612, "height_pt": 792},
            ],
        }
    }
    table_html = (
        "<table><tr><td>Mode</td><td>Time</td></tr>"
        '<tr><td rowspan="2">Continuous</td><td>1085 us</td></tr>'
        "<tr><td>540 us</td></tr></table>"
    )
    pages = [
        {
            "page_idx": 0,
            "blocks": [
                {"type": "footer", "content": "Datasheet footer", "bbox": [0.01, 0.95, 0.25, 0.97]},
                {
                    "type": "paragraph_title",
                    "content": "Electrical characteristics",
                    "level": 2,
                    "bbox": [0.1, 0.1, 0.6, 0.13],
                },
                {
                    "type": "table",
                    "content": "| Mode | Time |\n| --- | --- |\n| Continuous | 1085 us |",
                    "captions": [{"content": "Timing limits"}],
                    "footnotes": [{"content": "Applies at 25 C"}],
                    "bbox": [0.1, 0.2, 0.9, 0.4],
                },
            ],
        },
        {
            "page_idx": 1,
            "blocks": [
                {"type": "footer", "content": "Datasheet footer", "bbox": [0.01, 0.95, 0.25, 0.97]},
            ],
        },
    ]
    content_path.write_text(
        json.dumps({"pages": pages, "extensions": geometry, "is_full_document": True}),
        encoding="utf-8",
    )
    middle_path.write_text(
        json.dumps(
            {
                "schema": "docvortex.middle",
                "schema_version": "2.0",
                "is_full_document": True,
                "pages": [
                    {
                        "page_idx": 0,
                        "blocks": [
                            {
                                "type": "table",
                                "bbox": [0.1, 0.2, 0.9, 0.4],
                                "content": [{"type": "table_body", "content": table_html}],
                            }
                        ],
                    },
                    {"page_idx": 1, "blocks": []},
                ],
                "extensions": geometry,
            }
        ),
        encoding="utf-8",
    )
    document = _document(
        tmp_path, structured_content_path=content_path, middle_json_path=middle_path
    )
    normalizer = DatasheetNormalizer()

    first = normalizer.normalize(document)
    second = normalizer.normalize(document)

    assert [chunk.chunk_id for chunk in first.chunks] == [chunk.chunk_id for chunk in second.chunks]
    assert len(first.chunks) == 3
    assert first.chunks[0].element_type is ElementType.HEADING
    chunk = first.chunks[1]
    assert chunk.element_type is ElementType.TABLE_ROW
    assert chunk.heading_path == ["Electrical characteristics"]
    assert chunk.table_title == "Timing limits"
    assert chunk.column_headers == ["Mode", "Time"]
    assert chunk.row_text == "Mode: Continuous | Time: 1085 us"
    assert chunk.footnotes == ["Applies at 25 C"]
    assert "Columns: Mode | Time" in chunk.retrieval_text
    assert "column_" not in chunk.retrieval_text
    assert chunk.bbox is not None
    assert chunk.bbox.x0 == 61.2
    assert first.chunks[2].row_text == "Mode: Continuous | Time: 540 us"
    assert chunk.bbox.y1 == 316.8
    assert first.nodes[1].node_id == chunk.chunk_id
    assert first.nodes[1].metadata["document_id"] == "doc-test"


def test_markdown_fallback_and_jsonl_artifact(tmp_path: Path) -> None:
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        (
            "# Device\n\n## Electrical\n\nThe bus conversion time is 1085 us.\n\n"
            "The shunt conversion time is 1085 us.\n"
        ),
        encoding="utf-8",
    )
    result = DatasheetNormalizer(max_text_length=48).normalize(
        _document(tmp_path, markdown_path=markdown_path)
    )
    output_path = DatasheetNormalizer().write_jsonl(result, tmp_path / "chunks.jsonl")

    assert len(result.chunks) == 4
    assert result.chunks[-1].heading_path == ["Device", "Electrical"]
    assert result.chunks[0].element_type is ElementType.HEADING
    assert result.chunks[1].element_type is ElementType.HEADING
    stored = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
    assert [item["chunk_id"] for item in stored] == [chunk.chunk_id for chunk in result.chunks]


def test_markdown_html_table_expands_rowspan(tmp_path: Path) -> None:
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        "# Electrical\n<table><tr><th>Mode</th><th>Time</th></tr>"
        '<tr><td rowspan="2">Continuous</td><td>1085 us</td></tr>'
        "<tr><td>540 us</td></tr></table>\n",
        encoding="utf-8",
    )

    result = DatasheetNormalizer().normalize(_document(tmp_path, markdown_path=markdown_path))

    assert len(result.chunks) == 3
    assert result.chunks[2].row_text == "Mode: Continuous | Time: 540 us"
    assert all(chunk.page is None and chunk.bbox is None for chunk in result.chunks)


def test_is_value_cell_classifies_pure_values_and_units() -> None:
    value_cells = [
        "1",
        "5",
        "0.6",
        "100 to 200",
        "-",
        "N/A",
        "NC",
        "ns",
        "1085 us",
        "3.3V",
    ]
    label_cells = [
        "tPLH",
        "A1",
        "input",
        "R1 (kΩ)",
        "VBUSCT2 D8",
        "CONVERSION TIME (μS)",
        "Abbreviations",
    ]
    for cell in value_cells:
        assert _is_value_cell(cell), f"{cell!r} should be a value cell"
        assert not _is_label_cell(cell), f"{cell!r} should not be a label cell"
    for cell in label_cells:
        assert not _is_value_cell(cell), f"{cell!r} should not be a value cell"
        assert _is_label_cell(cell), f"{cell!r} should be a label cell"


def test_looks_like_header_row_classifies_real_parameter_tables() -> None:
    vout = [
        [
            "{OUT}(V)$",
            "R1 (kΩ)",
            "R2 (kΩ)",
            "L1(μH)",
            "COUT_MIN (μF)",
            "COUT_TYPICAL(μF)",
            "CFF (pF)",
        ],
        ["5.0", "100", "110", "4.7", "22", "10", "33"],
    ]
    vbusct = [
        ["VBUSCT2 D8", "VBUSCT1 D7", "VBUSCT0 D6", "CONVERSION TIME (μS)"],
        ["1", "0", "0", "1085"],
    ]
    abbreviations = [
        ["Abbreviations", "CPLD"],
        ["CPLD", "Complex programmable logic device"],
    ]
    tplh = [["tPLH", "5", "ns"], ["tPHL", "6", "ns"]]
    pin = [["1", "A1", "input"], ["2", "B1", "output"]]

    assert _looks_like_header_row(vout) is True
    assert _looks_like_header_row(vbusct) is True
    assert _looks_like_header_row(abbreviations) is True
    assert _looks_like_header_row(tplh) is False
    assert _looks_like_header_row(pin) is False


def test_keeps_first_table_row_when_it_does_not_look_like_a_header(tmp_path: Path) -> None:
    # [tPLH, 5, ns]: only one of three cells is a label, so the row is data.
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        "# Timing\n<table><tr><td>tPLH</td><td>5</td><td>ns</td></tr>"
        "<tr><td>tPHL</td><td>6</td><td>ns</td></tr></table>\n",
        encoding="utf-8",
    )

    result = DatasheetNormalizer().normalize(_document(tmp_path, markdown_path=markdown_path))

    assert [chunk.row_text for chunk in result.chunks[1:]] == [
        "column_1: tPLH | column_2: 5 | column_3: ns",
        "column_1: tPHL | column_2: 6 | column_3: ns",
    ]
    # Without any real headers there is no Columns context at all -- a line of
    # purely synthetic column_N names carries no retrieval signal.
    assert all("Columns:" not in chunk.retrieval_text for chunk in result.chunks[1:])


def test_keeps_pin_number_first_row_as_data(tmp_path: Path) -> None:
    # [1, A1, input]: the leading pin-number cell is a value, so the row is data.
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        "# Pins\n<table><tr><td>1</td><td>A1</td><td>input</td></tr>"
        "<tr><td>2</td><td>B1</td><td>output</td></tr></table>\n",
        encoding="utf-8",
    )

    result = DatasheetNormalizer().normalize(_document(tmp_path, markdown_path=markdown_path))

    assert [chunk.row_text for chunk in result.chunks[1:]] == [
        "column_1: 1 | column_2: A1 | column_3: input",
        "column_1: 2 | column_2: B1 | column_3: output",
    ]


def _vid_table_html(columns: int) -> str:
    """case54 shape: three real VID labels padded to a wide degenerate table."""
    header = (
        "<tr><td>VID code (HEX)</td><td>5 mV step mode voltage</td>"
        "<td>10 mV step mode voltage</td>" + "<td></td>" * (columns - 3) + "</tr>"
    )
    glued = "5" + "1" * 120
    row = f"<tr><td>{glued}</td>" + "<td>5</td>" * (columns - 2) + "<td>1</td></tr>"
    return f"<table>{header}{row}</table>"


def test_degenerate_wide_vid_table_is_bounded_without_fake_columns(tmp_path: Path) -> None:
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        "# XDPE152C4D\n\n## 8.6 Voltage identification (VID)\n\n" + _vid_table_html(600) + "\n",
        encoding="utf-8",
    )
    document = _document(tmp_path, markdown_path=markdown_path)
    normalizer = DatasheetNormalizer()

    first = normalizer.normalize(document)
    second = normalizer.normalize(document)

    assert [chunk.chunk_id for chunk in first.chunks] == [chunk.chunk_id for chunk in second.chunks]
    chunk = first.chunks[-1]
    assert chunk.element_type is ElementType.TABLE_ROW
    # Heading, real table name and real column headers survive at the head.
    assert chunk.retrieval_text.startswith(
        "XDPE152C4D\n8.6 Voltage identification (VID)\nTable: 8.6 Voltage identification (VID)"
    )
    columns_line = next(
        line for line in chunk.retrieval_text.split("\n") if line.startswith("Columns:")
    )
    assert columns_line == (
        "Columns: VID code (HEX) | 5 mV step mode voltage | 10 mV step mode voltage"
    )
    # The glued row is head-tail clipped, not tail-dropped: both ends plus the
    # marker stay, and the whole chunk fits far below the embedding limit.
    assert len(chunk.row_text) <= 4_000
    assert chunk.row_text.startswith("VID code (HEX): 5111")
    assert chunk.row_text.endswith("column_600: 1")
    assert "[...truncated...]" in chunk.row_text
    assert len(chunk.retrieval_text) < 8_000


def test_extremely_wide_real_header_set_caps_columns_context(tmp_path: Path) -> None:
    headers = "".join(f"<td>Parameter with long name {index}</td>" for index in range(300))
    markdown_path = tmp_path / "document.md"
    markdown_path.write_text(
        f"# Electrical\n<table><tr>{headers}</tr><tr><td>1</td></tr></table>\n",
        encoding="utf-8",
    )

    result = DatasheetNormalizer().normalize(_document(tmp_path, markdown_path=markdown_path))

    chunk = result.chunks[-1]
    columns_line = next(
        line for line in chunk.retrieval_text.split("\n") if line.startswith("Columns:")
    )
    assert len(columns_line) <= len("Columns: ") + 2_000
    assert "Parameter with long name 0" in columns_line
    assert "Parameter with long name 299" in columns_line
    assert "[...truncated...]" in columns_line
    assert chunk.row_text == "Parameter with long name 0: 1"


def test_enriches_retrieval_text_without_rewriting_source_text() -> None:
    text = "tPLH is 5 us; nOE uses a Schmitt trigger input."

    enriched = enrich_retrieval_text(text)

    assert enriched.startswith(text)
    assert "propagation delay" in enriched
    assert "传播延迟" in enriched
    assert "microsecond" in enriched
    assert "施密特触发" in enriched
    assert retrieval_terms(enriched) == ["tplh", "noe", "μs"]


def test_i2c_superscript_normalises_to_i2c_only() -> None:
    enriched = enrich_retrieval_text("The I²C bus uses SCL and SDA.")

    assert enriched.startswith("The I²C bus uses SCL and SDA.")
    assert "I2C" in enriched
    assert "SMBus" not in enriched
    assert "PMBus" not in enriched


def test_smbus_and_pmbus_do_not_cross_alias_with_i2c() -> None:
    def aliases(enriched: str) -> str:
        if "Search aliases:" in enriched:
            return enriched.split("Search aliases:", 1)[1]
        return ""

    smbus_aliases = aliases(enrich_retrieval_text("The chip supports SMBus."))
    pmbus_aliases = aliases(enrich_retrieval_text("The chip supports PMBus."))
    i2c_aliases = aliases(enrich_retrieval_text("The chip supports I2C."))

    assert smbus_aliases == ""
    assert pmbus_aliases == ""
    assert i2c_aliases == ""


def test_enrich_case23_power_dissipation_math_aliases() -> None:
    # Real RT2856 (case 23) formula chunk: OCR spaced digits plus LaTeX subscript.
    text = (
        r"$$\mathrm{P} _ {\mathrm{D(MAX)}} = (1 2 5 ^ {\circ} \mathrm{C}"
        r" - 2 5 ^ {\circ} \mathrm{C}) / (4 8 ^ {\circ} \mathrm{C} / \mathrm{W})"
        r" = 2. 0 8 3 \mathrm{W}$$"
    )

    enriched = enrich_retrieval_text(text)

    assert enriched.startswith(text)
    for alias in ("125", "25", "48", "2.083", "PDMAX", "P_DMAX", "maximum power dissipation"):
        assert alias in enriched, alias


def test_normalize_case64_reset_io_symbol_aliases() -> None:
    # Real TPV6823C (case 64) manual-reset electrical-characteristics symbols.
    query = (
        r"TPV6823C $R_{PU\_MR}$ $V_{IH\_MR}$ $V_{IL\_MR}$ $t_{PW\_MR}$ "
        r"RESET VOH VOL reset period"
    )

    normalized = normalize_query(query)

    assert normalized.startswith(query)
    for alias in (
        "RPUMR",
        "R_PU_MR",
        "VIHMR",
        "V_IH_MR",
        "VILMR",
        "V_IL_MR",
        "tPWMR",
        "t_PW_MR",
        "input threshold high",
        "input threshold low",
        "pulse width",
        "pull-up",
        "reset period",
        "output high",
        "output low",
    ):
        assert alias in normalized, alias


def test_normalize_query_covers_classification_and_pin_aliases() -> None:
    query = (
        "判断是否为P沟道器件，pin 1 是否三态输出，是否支持总线保持和电平转换，"
        "ball N9 的阈值是否额定"
    )

    normalized = normalize_query(query)

    assert normalized.startswith(query)
    for alias in (
        "P-channel",
        "P沟道",
        "pin 1",
        "引脚1",
        "P1",
        "tri-state",
        "high-impedance",
        "Bus Hold",
        "总线保持",
        "level translator",
        "ball N9",
        "BGA N9",
        "threshold",
        "rated",
    ):
        assert alias in normalized, alias


def test_ocr_digits_are_not_merged_outside_math() -> None:
    # "1 2 5" / "4 8" in plain prose must not be fused into 125 / 48.
    query = "Ambient temperature is 1 2 5 C and 4 8 C/W for the TPV6823C device."

    normalized = normalize_query(query)

    assert normalized == query
    assert "Search aliases:" not in normalized
    assert "125" not in normalized
    assert "48" not in normalized


def test_normalize_query_is_idempotent_and_does_not_duplicate_aliases() -> None:
    query = r"$1 2 5 ^ {\circ} C$ had maximum power dissipation, R_{PU\_MR}"

    once = normalize_query(query)
    twice = normalize_query(once)

    assert once == twice
    assert once.count("Search aliases:") == 1


def test_retrieval_terms_recognise_suffixed_symbols_and_keep_units() -> None:
    terms = retrieval_terms(r"$V_{IL\_MR}$ $V_{IH\_MR}$ $t_{PW\_MR}$ $R_{PU\_MR}$")

    assert sorted(terms) == ["rpu", "tpw", "vih", "vil"]
    # Existing tPLH / unit behaviour is unchanged.
    assert retrieval_terms("tPLH is 5 us; nOE uses a Schmitt trigger input.") == [
        "tplh",
        "noe",
        "μs",
    ]


def _native_document(tmp_path, blocks, *, full=True):
    content = {
        "pages": [{"page_idx": 0, "blocks": blocks}],
        "is_full_document": full,
        "extensions": {
            "docvortex_layout": {
                "version": 1,
                "pages": [{"page_idx": 0, "width_pt": 600, "height_pt": 800}],
            }
        },
    }
    middle = {
        "schema": "docvortex.middle",
        "schema_version": "2.0",
        "pages": [{"page_idx": 0, "blocks": []}],
        "is_full_document": True,
    }
    content_path = tmp_path / "structured_content.json"
    middle_path = tmp_path / "middle_json.json"
    content_path.write_text(json.dumps(content))
    middle_path.write_text(json.dumps(middle))
    return _document(tmp_path, structured_content_path=content_path, middle_json_path=middle_path)


def test_native_formula_image_notes_and_markdown_table(tmp_path):
    document = _native_document(
        tmp_path,
        [
            {"type": "doc_title", "content": "Device", "level": 1},
            {"type": "equation", "content": "V=IR", "bbox": [0.1, 0.2, 0.4, 0.3]},
            {
                "type": "image",
                "content": "",
                "image_source": "images/chart.png",
                "captions": [{"content": "Typical response"}],
                "footnotes": [{"content": "25 C"}],
            },
            {"type": "page_footnote", "content": "Measured at 25 C"},
            {
                "type": "table",
                "content": "| Mode | Time |\n| --- | --- |\n| A | 5 us |",
                "captions": [{"content": "Timing"}],
                "footnotes": [{"content": "Typical"}],
            },
        ],
    )
    chunks = DatasheetNormalizer().normalize(document).chunks
    assert len(chunks) == 5
    assert chunks[1].text == "V=IR"
    assert chunks[1].bbox.x0 == 60
    assert chunks[1].bbox.y1 == 240
    assert "images/chart.png" in chunks[2].text and "25 C" in chunks[2].text
    assert chunks[3].element_type is ElementType.FOOTNOTE
    assert chunks[4].row_text == "Mode: A | Time: 5 us"
    assert chunks[4].table_title == "Timing"
    assert chunks[4].footnotes == ["Typical"]
    assert all(c.page == 1 for c in chunks)


def test_native_invalid_artifact_does_not_fall_back_to_markdown(tmp_path):
    import pytest

    document = _native_document(tmp_path, [], full=False)
    md = tmp_path / "markdown.md"
    md.write_text("# fallback")
    document = document.model_copy(update={"markdown_path": md})
    with pytest.raises(ValueError, match="full document"):
        DatasheetNormalizer().normalize(document)


def test_native_rejects_old_bbox_scale(tmp_path):
    import pytest

    document = _native_document(
        tmp_path, [{"type": "text", "content": "Example", "bbox": [100, 200, 300, 400]}]
    )
    with pytest.raises(ValueError, match="0..1"):
        DatasheetNormalizer().normalize(document)
