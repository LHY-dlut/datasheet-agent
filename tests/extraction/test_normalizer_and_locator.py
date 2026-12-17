"""Unit tests for domain classification, normalization, guardrails, and JSON parsing."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from datasheet_agent.domain import BoundingBox, Chunk, Document, DocumentStatus, ElementType
from datasheet_agent.extraction.extractor import extract_json_object
from datasheet_agent.extraction.locator import classify_section_domain
from datasheet_agent.extraction.models import (
    ExtractionStatus,
    RawParameterValues,
    SectionDomain,
    ValueType,
)
from datasheet_agent.extraction.normalizer import (
    RawCandidateFact,
    is_symbol_confused,
    parse_and_normalize_values,
    validate_and_merge_candidates,
)
from datasheet_agent.extraction.profiles import ProfileRegistry
from datasheet_agent.reading.catalog import CatalogEntry, DocumentCatalog, SectionRecord


def _build_catalog(tmp_path: Path, chunks: list[Chunk]) -> tuple[Document, DocumentCatalog]:
    chunks_path = tmp_path / "chunks.jsonl"
    entries: list[CatalogEntry] = []
    offset = 0
    with chunks_path.open("wb") as stream:
        for seq, chunk in enumerate(chunks):
            line = (json.dumps(chunk.model_dump(mode="json"), ensure_ascii=False) + "\n").encode()
            stream.write(line)
            sec_id = f"sec-{chunk.heading_path[0]}" if chunk.heading_path else "sec-preamble"
            entries.append(
                CatalogEntry(
                    chunk_id=chunk.chunk_id,
                    seq=seq,
                    byte_offset=offset,
                    byte_length=len(line),
                    parent_id=chunk.parent_id,
                    element_type=chunk.element_type,
                    section_id=sec_id,
                    page=chunk.page,
                )
            )
            offset += len(line)

    sections: dict[str, SectionRecord] = {}
    for entry, chunk in zip(entries, chunks, strict=True):
        if entry.section_id not in sections:
            title = chunk.heading_path[-1] if chunk.heading_path else "(preamble)"
            sections[entry.section_id] = SectionRecord(
                section_id=entry.section_id,
                ordinal=len(sections),
                parent_section_id=None,
                title=title,
                level=1,
                heading_path=tuple(chunk.heading_path),
                chunk_seq_from=entry.seq,
                chunk_seq_to=entry.seq,
                page_from=chunk.page,
                page_to=chunk.page,
                element_counts={"table": 1},
            )
    now = datetime.now(timezone.utc)
    doc = Document(
        document_id="doc-test-1",
        sha256="a" * 64,
        component_code="005100100002",
        source_name="logic_ic.pdf",
        source_path=tmp_path / "logic_ic.pdf",
        source_type="application/pdf",
        status=DocumentStatus.READY,
        chunks_path=chunks_path,
        created_at=now,
        updated_at=now,
    )
    catalog = DocumentCatalog(
        document_id=doc.document_id,
        fingerprint="1234567890abcdef",
        chunks_path=chunks_path,
        entries=entries,
        sections=list(sections.values()),
    )
    return doc, catalog


def test_classify_section_domain_separates_abs_max_and_electrical() -> None:
    assert (
        classify_section_domain(["6 Specifications", "6.1 Absolute Maximum Ratings"])
        is SectionDomain.ABSOLUTE_MAX_RATINGS
    )
    assert (
        classify_section_domain(["6 Specifications", "6.3 Recommended Operating Conditions"])
        is SectionDomain.RECOMMENDED_OPERATING
    )
    assert (
        classify_section_domain(["6 Specifications", "6.5 Electrical Characteristics"])
        is SectionDomain.ELECTRICAL_CHARACTERISTICS
    )
    assert (
        classify_section_domain(["8.1.1.7 Input and Output Capacitor Requirements"])
        is SectionDomain.APPLICATION_NOTES
    )


def test_unit_normalization_and_expression_preservation() -> None:
    registry = ProfileRegistry()
    v_spec = registry.get_spec("supply_voltage_operating")
    assert v_spec is not None
    v_type, norm, warnings = parse_and_normalize_values(
        RawParameterValues(min="2700", max="5500", unit="mV"), v_spec
    )
    assert v_type is ValueType.RANGE
    assert norm.min == 2.7
    assert norm.max == 5.5
    assert norm.unit == "V"
    assert warnings == []

    voh_spec = registry.get_spec("voh")
    assert voh_spec is not None
    e_type, e_norm, e_warnings = parse_and_normalize_values(
        RawParameterValues(min="V_CC − 0.1 V", unit="V"), voh_spec
    )
    assert e_type is ValueType.EXPRESSION
    assert e_norm.expression_min == "VCC - 0.1"
    assert e_norm.unit == "V"
    assert e_warnings == []

    r_spec = registry.get_spec("rds_on")
    assert r_spec is not None
    _, r_norm, _ = parse_and_normalize_values(RawParameterValues(max="120", unit="mΩ"), r_spec)
    assert r_norm.max == 0.12
    assert r_norm.unit == "Ohm"


def test_symbol_confusion_and_domain_guardrail_block_vo_hijacking(tmp_path: Path) -> None:
    registry = ProfileRegistry()
    voh_spec = registry.get_spec("voh")
    assert voh_spec is not None
    assert is_symbol_confused("VO", "Output voltage", voh_spec, registry.all_known_symbols())
    assert not is_symbol_confused(
        "VOH", "High-level output voltage", voh_spec, registry.all_known_symbols()
    )

    c_abs = Chunk(
        chunk_id="doc-test-1-c001",
        document_id="doc-test-1",
        element_type=ElementType.TABLE_ROW,
        heading_path=["6.1 Absolute Maximum Ratings"],
        row_text="VO | Output voltage | -0.5 | 5.5 | V",
        text="VO | Output voltage | -0.5 | 5.5 | V",
        retrieval_text="VO Output voltage -0.5 5.5 V",
        page=4,
    )
    c_elec = Chunk(
        chunk_id="doc-test-1-c002",
        document_id="doc-test-1",
        element_type=ElementType.TABLE_ROW,
        heading_path=["6.5 Electrical Characteristics"],
        row_text="VOH | High-level output voltage | IOH = -100 uA | VCC - 0.1 | V",
        text="VOH | High-level output voltage | IOH = -100 uA | VCC - 0.1 | V",
        retrieval_text="VOH High-level output voltage VCC - 0.1 V",
        page=5,
        bbox=BoundingBox(x0=10.0, y0=20.0, x1=200.0, y1=40.0, page_width=612.0, page_height=792.0),
    )
    doc, catalog = _build_catalog(tmp_path, [c_abs, c_elec])

    facts = validate_and_merge_candidates(
        document=doc,
        catalog=catalog,
        specs=[voh_spec],
        known_symbols=registry.all_known_symbols(),
        candidates=[
            # Distractor on page 4 (Abs Max + VO symbol)
            RawCandidateFact(
                parameter_key="voh",
                raw_name="Output voltage",
                raw_symbol="VO",
                section_domain=SectionDomain.ABSOLUTE_MAX_RATINGS,
                status=ExtractionStatus.FOUND,
                value_max="5.5",
                raw_unit="V",
                evidence_chunk_ids=["doc-test-1-c001"],
            ),
            # Fabricated chunk_id must be rejected
            RawCandidateFact(
                parameter_key="voh",
                raw_name="High-level output voltage",
                raw_symbol="VOH",
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_min="3.0",
                raw_unit="V",
                evidence_chunk_ids=["non-existent-chunk"],
            ),
            # True VOH on page 5
            RawCandidateFact(
                parameter_key="voh",
                raw_name="High-level output voltage",
                raw_symbol="VOH",
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_min="VCC - 0.1",
                raw_unit="V",
                conditions={"IOH": "-100 uA"},
                evidence_chunk_ids=["doc-test-1-c002"],
            ),
        ],
    )
    assert len(facts) == 1
    assert facts[0].status is ExtractionStatus.FOUND
    assert facts[0].normalized_values.expression_min == "VCC - 0.1"
    assert facts[0].evidence[0].chunk_id == "doc-test-1-c002"
    assert facts[0].evidence[0].page == 5


def test_extract_json_object_strips_think_tags() -> None:
    raw = (
        '<think>let me inspect {"ignored": true}</think>\n'
        '{"candidates": [{"parameter_key": "voh"}]}'
    )
    parsed = extract_json_object(raw)
    assert parsed == {"candidates": [{"parameter_key": "voh"}]}


def _truncation_transport() -> httpx.MockTransport:
    """Always answer with finish_reason=length (truncated JSON)."""

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {
                            "content": '{"candidates": [{"parameter_key": "voh", "sta',
                        },
                    }
                ]
            },
        )

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_client_raises_truncated_error_and_retries_then_fails() -> None:
    """finish_reason=length must not be parsed as partial JSON; retries exhaust
    and surface LLMOutputTruncatedError instead of silently returning []."""
    from datasheet_agent.extraction.extractor import (
        LLMOutputTruncatedError,
        OpenAICompatibleExtractionClient,
    )

    client = OpenAICompatibleExtractionClient(
        base_url="http://llm.test/v1",
        api_key="k",
        model="m",
        max_retries=1,
        retry_base_seconds=0.01,
        transport=_truncation_transport(),
    )
    try:
        with pytest.raises(RuntimeError, match="LLMOutputTruncatedError") as exc_info:
            await client.complete_json("system", "user")
        assert isinstance(exc_info.value.__cause__, LLMOutputTruncatedError)
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_client_succeeds_after_truncated_first_attempt() -> None:
    """First attempt truncated, second attempt complete: retry path must win."""
    from datasheet_agent.extraction.extractor import (
        OpenAICompatibleExtractionClient,
    )

    calls: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(json.loads(request.content.decode("utf-8")))
        if len(calls) == 1:
            payload = {
                "choices": [
                    {
                        "finish_reason": "length",
                        "message": {"content": '{"candidates": [{"parameter_k'},
                    }
                ]
            }
        else:
            payload = {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": (
                                '{"candidates": [{"parameter_key": "vgs_th",'
                                ' "status": "found", "value_max": "1.5"}]}'
                            )
                        },
                    }
                ]
            }
        return httpx.Response(200, json=payload)

    client = OpenAICompatibleExtractionClient(
        base_url="http://llm.test/v1",
        api_key="k",
        model="m",
        max_retries=2,
        retry_base_seconds=0.01,
        transport=httpx.MockTransport(handler),
    )
    try:
        result = await client.complete_json("system", "user")
        assert result["candidates"][0]["parameter_key"] == "vgs_th"
        # The retry must carry the truncation-correction instruction and the
        # doubled max_tokens budget.
        assert len(calls) == 2
        assert calls[1]["max_tokens"] > calls[0]["max_tokens"]
        assert any("截断" in str(m.get("content")) for m in calls[1]["messages"])
    finally:
        await client.close()


def test_classify_section_domain_handles_dotted_headers_and_cross_page_tables() -> None:
    assert (
        classify_section_domain(
            ["P-Channel 30-V MOSFET"],
            column_headers=[
                "PARAMETER",
                "SYMBOL",
                "TEST CONDITIONS",
                "MIN.",
                "TYP.",
                "MAX.",
                "UNIT",
            ],
        )
        is SectionDomain.ELECTRICAL_CHARACTERISTICS
    )
    assert (
        classify_section_domain(["On Characteristics (Note 3)"])
        is SectionDomain.ELECTRICAL_CHARACTERISTICS
    )
    assert (
        classify_section_domain(
            ["Absolute Maximum Ratings"],
            column_headers=["Parameter", "Symbol", "Condition", "Min", "Typ", "Max", "Unit"],
        )
        is SectionDomain.ELECTRICAL_CHARACTERISTICS
    )


def test_normalizer_handles_commas_inequalities_plus_minus_and_negative_mosfet() -> None:
    registry = ProfileRegistry()
    f_spec = registry.get_spec("nominal_frequency")
    c0_spec = registry.get_spec("shunt_capacitance")
    vgs_spec = registry.get_spec("vgs_max")
    vth_spec = registry.get_spec("vgs_th")
    assert f_spec and c0_spec and vgs_spec and vth_spec

    _, f_norm, f_warn = parse_and_normalize_values(
        RawParameterValues(nominal="20,000,000", unit="Hz"), f_spec
    )
    assert f_norm.nominal == 2.0e7
    assert f_warn == []

    _, c0_norm, c0_warn = parse_and_normalize_values(
        RawParameterValues(nominal="<7pF"), c0_spec
    )
    assert c0_norm.max == 7e-12
    assert c0_norm.nominal is None
    assert c0_warn == []

    _, vgs_norm, vgs_warn = parse_and_normalize_values(
        RawParameterValues(nominal="±20", unit="V"), vgs_spec
    )
    assert vgs_norm.min == -20.0
    assert vgs_norm.max == 20.0
    assert vgs_warn == []

    _, vth_norm, vth_warn = parse_and_normalize_values(
        RawParameterValues(min="-1.0", typ="-1.5", max="-2.5", unit="V"), vth_spec
    )
    assert (vth_norm.min, vth_norm.typ, vth_norm.max) == (-1.0, -1.5, -2.5)
    assert vth_warn == []


def test_normalizer_rejects_vendor_unit_typo_dimension_mismatch(tmp_path: Path) -> None:
    registry = ProfileRegistry()
    vil_spec = registry.get_spec("vil")
    assert vil_spec is not None
    c1 = Chunk(
        chunk_id="doc-test-1-c101",
        document_id="doc-test-1",
        element_type=ElementType.TABLE_ROW,
        heading_path=["Recommended Operating Conditions"],
        row_text="VIL | -0.5 | 0.3*VCC | mA",
        text="VIL | -0.5 | 0.3*VCC | mA",
        retrieval_text="VIL -0.5 0.3*VCC mA",
        page=4,
    )
    c2 = Chunk(
        chunk_id="doc-test-1-c102",
        document_id="doc-test-1",
        element_type=ElementType.TABLE_ROW,
        heading_path=["DC Electrical Characteristics"],
        row_text="VIL | 0.3VCC | V",
        text="VIL | 0.3VCC | V",
        retrieval_text="VIL 0.3VCC V",
        page=5,
    )
    doc, catalog = _build_catalog(tmp_path, [c1, c2])
    facts = validate_and_merge_candidates(
        document=doc,
        catalog=catalog,
        specs=[vil_spec],
        known_symbols=registry.all_known_symbols(),
        candidates=[
            RawCandidateFact(
                parameter_key="vil",
                raw_symbol="VIL",
                section_domain=SectionDomain.RECOMMENDED_OPERATING,
                status=ExtractionStatus.FOUND,
                value_max="0.3 * VCC",
                raw_unit="mA",
                evidence_chunk_ids=["doc-test-1-c101"],
            ),
            RawCandidateFact(
                parameter_key="vil",
                raw_symbol="VIL",
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_max="0.3VCC",
                raw_unit="V",
                evidence_chunk_ids=["doc-test-1-c102"],
            ),
        ],
    )
    assert len(facts) == 1
    assert facts[0].normalized_values.expression_max == "0.3 * VCC"
    assert facts[0].evidence[0].chunk_id == "doc-test-1-c102"


@pytest.mark.asyncio
async def test_extractor_splits_truncated_batch_and_recovers() -> None:
    from datasheet_agent.extraction.extractor import (
        LLMOutputTruncatedError,
        LLMParameterExtractor,
    )
    from datasheet_agent.extraction.locator import CandidateBatch, CandidateBlock

    class _SplittingClient:
        def __init__(self) -> None:
            self.calls = 0

        async def complete_json(self, _system: str, user_prompt: str) -> dict[str, object]:
            self.calls += 1
            if "chunk-1" in user_prompt and "chunk-2" in user_prompt:
                raise RuntimeError("truncated") from LLMOutputTruncatedError("length")
            if "chunk-1" in user_prompt:
                return {
                    "candidates": [
                        {
                            "parameter_key": "vgs_th",
                            "status": "found",
                            "value_max": "-2.0",
                            "raw_unit": "V",
                            "evidence_chunk_ids": ["chunk-1"],
                        }
                    ]
                }
            return {"candidates": []}

        async def close(self) -> None:
            return None

    registry = ProfileRegistry()
    spec = registry.get_spec("vgs_th")
    assert spec is not None
    batch = CandidateBatch(
        section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
        blocks=(
            CandidateBlock(
                chunk_id="chunk-1",
                page=2,
                section_id="s1",
                section_title="Static",
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                element_type="table_row",
                text="VGS(th) | -1 | -1.5 | -2 | V",
            ),
            CandidateBlock(
                chunk_id="chunk-2",
                page=2,
                section_id="s1",
                section_title="Static",
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                element_type="table_row",
                text="IDSS | -0.1 | -1 | uA",
            ),
        ),
        target_parameter_keys=("vgs_th",),
    )
    client = _SplittingClient()
    extractor = LLMParameterExtractor(client)
    candidates = await extractor.extract_batches(
        document_name="bso301sp.pdf",
        batches=[batch],
        specs=[spec],
    )
    assert client.calls == 3
    assert len(candidates) == 1
    assert candidates[0].value_max == "-2.0"


def test_locator_latex_braces_roc_rescue_and_table_soft_preference() -> None:
    from datasheet_agent.extraction.locator import (
        CandidateBlock,
        CandidateLocator,
        _block_matches_terms,
        _spec_search_terms,
    )

    registry = ProfileRegistry()
    # 1. ROC heading with Min/Typ/Max columns rescues cross-page Electrical tables.
    assert (
        classify_section_domain(
            ["6.3 Recommended Operating Conditions"],
            column_headers=["Parameter", "Test Conditions", "Min", "Typ", "Max", "Unit"],
        )
        is SectionDomain.ELECTRICAL_CHARACTERISTICS
    )
    # Real ROC table (Min/Nom/Max without Typ) stays RECOMMENDED_OPERATING.
    assert (
        classify_section_domain(
            ["6.3 Recommended Operating Conditions"],
            column_headers=["Parameter", "Min", "Nom", "Max", "Unit"],
        )
        is SectionDomain.RECOMMENDED_OPERATING
    )

    # 2. LaTeX braces/commands in MOSFET and logic symbols must match without 2-char false hits.
    mos_specs = registry.resolve_parameters(
        parameter_keys=["vds_max", "vgs_max", "id_continuous", "qg_total", "vil"]
    )
    for key, text in [
        ("vds_max", r"Symbol: V_{DS}; Max: -30 V"),
        ("vgs_max", r"Symbol: \mathrm{V}_{GS}; Max: ±20 V"),
        ("id_continuous", r"Symbol: I_{D}; Continuous drain current: -5 A"),
        ("qg_total", r"Symbol: Q_{g}; Total gate charge: 12 nC"),
        ("vil", r"Symbol: $V_{IL}$; Max: 0.3 VDD"),
    ]:
        spec = next(s for s in mos_specs if s.key == key)
        block = CandidateBlock(
            chunk_id=f"c-{key}",
            page=2,
            section_id="s1",
            section_title="Characteristics",
            section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
            element_type="table_row",
            text=text,
        )
        assert _block_matches_terms(block, _spec_search_terms([spec])), key

    # 2-char symbol 'ID' must NOT falsely match English words like 'provided'.
    id_spec = registry.get_spec("id_continuous")
    assert id_spec is not None
    noise_block = CandidateBlock(
        chunk_id="c-noise",
        page=10,
        section_id="s2",
        section_title="Application",
        section_domain=SectionDomain.APPLICATION_NOTES,
        element_type="paragraph",
        text="This device is provided in a small package with wide flexibility.",
    )
    assert not _block_matches_terms(noise_block, _spec_search_terms([id_spec]))

    # 3. Table-block soft preference rescues VOH table rows misfiled under ROC (never Abs Max).
    voh_spec = registry.get_spec("voh")
    assert voh_spec is not None
    locator = CandidateLocator(reading=object(), retrieval=None)  # type: ignore[arg-type]
    misfiled_roc = CandidateBlock(
        chunk_id="c-roc-voh",
        page=5,
        section_id="s-roc",
        section_title="Recommended Operating Conditions",
        section_domain=SectionDomain.RECOMMENDED_OPERATING,
        element_type="table_row",
        text=r"Parameter: High-level output voltage; Symbol: V_{OH}; Min: VCC - 0.1; Unit: V",
    )
    abs_max_row = CandidateBlock(
        chunk_id="c-abs-voh",
        page=4,
        section_id="s-abs",
        section_title="Absolute Maximum Ratings",
        section_domain=SectionDomain.ABSOLUTE_MAX_RATINGS,
        element_type="table_row",
        text="Symbol: VOH; Max: 6.5 V",
    )
    batches = locator._build_batches([misfiled_roc, abs_max_row], [voh_spec])
    assert len(batches) == 1
    assert batches[0].section_domain is SectionDomain.RECOMMENDED_OPERATING
    assert batches[0].target_parameter_keys == ("voh",)


def test_normalizer_plus_minus_max_slot_space_expr_and_primary_domain_dedup(
    tmp_path: Path,
) -> None:
    registry = ProfileRegistry()
    vgs_spec = registry.get_spec("vgs_max")
    vil_spec = registry.get_spec("vil")
    temp_spec = registry.get_spec("operating_temperature")
    assert vgs_spec and vil_spec and temp_spec

    # ±20 placed inside value_max slot expands cleanly to min=-20, max=20.
    _, vgs_norm, vgs_warn = parse_and_normalize_values(
        RawParameterValues(max="±20", unit="V"), vgs_spec
    )
    assert (vgs_norm.min, vgs_norm.max) == (-20.0, 20.0)
    assert vgs_warn == []

    # Space-as-multiply before rail token ("0.3 VDD" -> "0.3 * VDD").
    _, vil_norm, _ = parse_and_normalize_values(
        RawParameterValues(max="0.3 VDD", unit="V"), vil_spec
    )
    assert vil_norm.expression_max == "0.3 * VDD"

    # Primary-domain-first dedup: ROC operating_temperature drops AbsMax/AppNotes/Package noise
    # and collapses wording duplicates (junction TJ vs junction T_J) into a single fact.
    chunks = [
        Chunk(
            chunk_id="doc-test-1-roc1",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            heading_path=["Recommended Operating Conditions"],
            row_text="TJ | Operating junction temperature | -40 | 125 | C",
            text="TJ | Operating junction temperature | -40 | 125 | C",
            retrieval_text="TJ Operating junction temperature -40 125 C",
            page=4,
        ),
        Chunk(
            chunk_id="doc-test-1-roc2",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            heading_path=["Recommended Operating Conditions"],
            row_text="T_J | Operating junction temperature | -40 | 125 | C",
            text="T_J | Operating junction temperature | -40 | 125 | C",
            retrieval_text="T_J Operating junction temperature -40 125 C",
            page=5,
        ),
        Chunk(
            chunk_id="doc-test-1-abs",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            heading_path=["Absolute Maximum Ratings"],
            row_text="TJ | Junction temperature | -55 | 150 | C",
            text="TJ | Junction temperature | -55 | 150 | C",
            retrieval_text="TJ Junction temperature -55 150 C",
            page=3,
        ),
        Chunk(
            chunk_id="doc-test-1-app",
            document_id="doc-test-1",
            element_type=ElementType.PARAGRAPH,
            heading_path=["Application Notes"],
            text="For reliable operation keep TJ <= 125 C.",
            retrieval_text="For reliable operation keep TJ <= 125 C.",
            page=18,
        ),
    ]
    doc, catalog = _build_catalog(tmp_path, chunks)
    facts = validate_and_merge_candidates(
        document=doc,
        catalog=catalog,
        specs=[temp_spec],
        known_symbols=registry.all_known_symbols(),
        candidates=[
            RawCandidateFact(
                parameter_key="operating_temperature",
                raw_symbol="TJ",
                section_domain=SectionDomain.RECOMMENDED_OPERATING,
                status=ExtractionStatus.FOUND,
                value_min="-40",
                value_max="125",
                raw_unit="C",
                conditions={"ambient_or_junction": "junction (TJ)"},
                evidence_chunk_ids=["doc-test-1-roc1"],
            ),
            RawCandidateFact(
                parameter_key="operating_temperature",
                raw_symbol="TJ",
                section_domain=SectionDomain.RECOMMENDED_OPERATING,
                status=ExtractionStatus.FOUND,
                value_min="-40",
                value_max="125",
                raw_unit="C",
                conditions={"ambient_or_junction": "junction (T_J)"},
                evidence_chunk_ids=["doc-test-1-roc2"],
            ),
            RawCandidateFact(
                parameter_key="operating_temperature",
                raw_symbol="TJ",
                section_domain=SectionDomain.ABSOLUTE_MAX_RATINGS,
                status=ExtractionStatus.FOUND,
                value_min="-55",
                value_max="150",
                raw_unit="C",
                conditions={"ambient_or_junction": "junction"},
                evidence_chunk_ids=["doc-test-1-abs"],
            ),
            RawCandidateFact(
                parameter_key="operating_temperature",
                raw_symbol="TJ",
                section_domain=SectionDomain.APPLICATION_NOTES,
                status=ExtractionStatus.FOUND,
                value_max="125",
                raw_unit="C",
                conditions={"ambient_or_junction": "junction"},
                evidence_chunk_ids=["doc-test-1-app"],
            ),
        ],
    )
    assert len(facts) == 1
    assert facts[0].section_domain is SectionDomain.RECOMMENDED_OPERATING
    assert (facts[0].normalized_values.min, facts[0].normalized_values.max) == (-40.0, 125.0)
    assert {ev.chunk_id for ev in facts[0].evidence} == {"doc-test-1-roc1", "doc-test-1-roc2"}


def test_simplified_parameter_names_resolution_and_auto_unit_normalization() -> None:
    registry = ProfileRegistry()
    specs = registry.resolve_parameters(
        parameter_names=["VOH", "导通电阻", "关断电流 (ISD)", "ESD HBM"]
    )
    assert [s.key for s in specs[:2]] == ["voh", "rds_on"]

    isd_spec = specs[2]
    assert isd_spec.key.startswith("custom_isd_")
    assert isd_spec.allowed_domains == []
    assert "ISD" in isd_spec.aliases
    assert "关断电流" in isd_spec.aliases

    esd_spec = specs[3]
    assert esd_spec.key == "esd_hbm"
    assert esd_spec.allowed_domains == []

    # Free-form TEXT specs automatically normalize numeric values with recognized physical units.
    v_type, isd_norm, isd_warn = parse_and_normalize_values(
        RawParameterValues(max="1.5", unit="uA"), isd_spec
    )
    assert v_type is ValueType.NUMERIC
    assert isd_norm.max == 1.5e-6
    assert isd_norm.unit == "A"
    assert isd_warn == []

    esd_type, esd_norm, esd_warn = parse_and_normalize_values(
        RawParameterValues(nominal="±2", unit="kV"), esd_spec
    )
    assert esd_type is ValueType.RANGE
    assert (esd_norm.min, esd_norm.max, esd_norm.unit) == (-2000.0, 2000.0, "V")
    assert esd_warn == []

    # Pure text values stay ValueType.TEXT without warnings.
    text_type, text_norm, text_warn = parse_and_normalize_values(
        RawParameterValues(nominal="Ceramic"), isd_spec
    )
    assert text_type is ValueType.TEXT
    assert text_norm.expression_nominal == "Ceramic"
    assert text_warn == []


def test_app_notes_cap_roc_guard_colspan_cleanup_and_sda12_sides() -> None:
    from datasheet_agent.extraction.locator import CandidateBlock, CandidateLocator
    from datasheet_agent.extraction.normalizer import comparison_condition_map

    registry = ProfileRegistry()
    # 1. Stage-1 APPLICATION_NOTES removed from LDO capacitors and crystal_type.
    for key in ("min_output_capacitor", "min_input_capacitor", "crystal_type"):
        spec = registry.get_spec(key)
        assert spec is not None
        assert SectionDomain.APPLICATION_NOTES not in spec.allowed_domains
    body_spec = registry.get_spec("body_material")
    assert body_spec is not None
    assert SectionDomain.APPLICATION_NOTES in body_spec.allowed_domains

    # 2. ROC table with Min/Typ/Max but NO Test Conditions remains RECOMMENDED_OPERATING.
    assert (
        classify_section_domain(
            ["6.3 Recommended Operating Conditions"],
            column_headers=["Parameter", "Min", "Typ", "Max", "Unit"],
        )
        is SectionDomain.RECOMMENDED_OPERATING
    )

    # 3. APPLICATION_NOTES prose is capped at 2 * batch_max_chars while keeping table/retrieval.
    cout_spec = registry.get_spec("min_output_capacitor")
    assert cout_spec is not None
    locator = CandidateLocator(
        reading=object(),  # type: ignore[arg-type]
        retrieval=None,
        batch_max_chars=1000,
    )
    prose_blocks = [
        CandidateBlock(
            chunk_id=f"app-{i}",
            page=10 + i // 4,
            section_id="sec-app",
            section_title="Application and Implementation",
            section_domain=SectionDomain.APPLICATION_NOTES,
            element_type="paragraph",
            text=f"COUT output capacitor design note {i}: " + ("x" * 350),
            sequence=i,
        )
        for i in range(15)
    ]
    table_hit = CandidateBlock(
        chunk_id="app-table",
        page=12,
        section_id="sec-cap",
        section_title="Capacitor Selection",
        section_domain=SectionDomain.APPLICATION_NOTES,
        element_type="table_row",
        text="COUT | Minimum output capacitor | 47 uF",
        sequence=20,
    )
    retrieval_hit = CandidateBlock(
        chunk_id="app-ret",
        page=13,
        section_id="sec-cap",
        section_title="Capacitor Selection",
        section_domain=SectionDomain.APPLICATION_NOTES,
        element_type="paragraph",
        text="Use at least 22 uF effective COUT for stability.",
        source_path="hybrid_retrieval",
        sequence=21,
    )
    pruned = locator._prune_oversized_domain_blocks(
        [*prose_blocks, table_hit, retrieval_hit], [cout_spec]
    )
    pruned_ids = {b.chunk_id for b in pruned}
    assert "app-table" in pruned_ids
    assert "app-ret" in pruned_ids
    total_pruned_chars = sum(len(b.text) + 120 for b in pruned)
    assert total_pruned_chars <= 2000

    # 4. Duplicated min==max=="±20", colspan min==typ==max, and one-sided min==max cleanup.
    vgs_spec = registry.get_spec("vgs_max")
    vds_spec = registry.get_spec("vds_max")
    voh_spec = registry.get_spec("voh")
    vol_spec = registry.get_spec("vol")
    assert vgs_spec and vds_spec and voh_spec and vol_spec

    _, vgs_norm, _ = parse_and_normalize_values(
        RawParameterValues(min="±20", max="±20", unit="V"), vgs_spec
    )
    assert (vgs_norm.min, vgs_norm.max) == (-20.0, 20.0)

    _, voh_norm, _ = parse_and_normalize_values(
        RawParameterValues(min="1.2", typ="1.2", max="1.2", unit="V"), voh_spec
    )
    assert (voh_norm.min, voh_norm.typ, voh_norm.max) == (1.2, None, None)

    _, vds_norm, _ = parse_and_normalize_values(
        RawParameterValues(min="-30", max="-30", unit="V"), vds_spec
    )
    assert (vds_norm.min, vds_norm.max) == (None, -30.0)

    # 5. SDA1/SCL1 -> SIDE=A and SDA2/SCL2 -> SIDE=B.
    assert comparison_condition_map(vol_spec, {"pins": "SDA1, SCL1"}, "")["SIDE"] == "A"
    assert comparison_condition_map(vol_spec, {"pins": "SDA2, SCL2"}, "")["SIDE"] == "B"


@pytest.mark.asyncio
async def test_client_fail_fast_truncation_and_split_depth_cap() -> None:
    from datasheet_agent.config import Settings
    from datasheet_agent.extraction.extractor import (
        LLMOutputTruncatedError,
        LLMParameterExtractor,
        OpenAICompatibleExtractionClient,
    )
    from datasheet_agent.extraction.locator import CandidateBatch, CandidateBlock

    # 1. from_settings raises max_tokens floor to 8192 and disables serial truncation retries.
    settings = Settings(llm_url="http://llm.test/v1", llm_model="glm-5", llm_max_tokens=2048)
    client_from_cfg = OpenAICompatibleExtractionClient.from_settings(settings)
    try:
        assert client_from_cfg._max_tokens == 8192
        assert client_from_cfg._max_truncation_retries == 0
    finally:
        await client_from_cfg.close()

    calls = 0

    def counting_truncation(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(
            200,
            json={
                "choices": [
                    {"finish_reason": "length", "message": {"content": '{"candidates":['}}
                ]
            },
        )

    fast_client = OpenAICompatibleExtractionClient(
        base_url="http://llm.test/v1",
        api_key="k",
        model="glm-5",
        max_tokens=8192,
        max_retries=2,
        max_truncation_retries=0,
        transport=httpx.MockTransport(counting_truncation),
    )
    try:
        with pytest.raises(RuntimeError, match="after 1 attempt") as exc_info:
            await fast_client.complete_json("system", "user")
        assert isinstance(exc_info.value.__cause__, LLMOutputTruncatedError)
        assert calls == 1
    finally:
        await fast_client.close()

    # 2. Default max_split_depth=2 caps worst-case split tree to 1 + 2 + 4 = 7 calls.
    class _PartialSplitClient:
        def __init__(self) -> None:
            self.calls = 0

        async def complete_json(self, _system: str, user_prompt: str) -> dict[str, object]:
            self.calls += 1
            if "chunk-0" in user_prompt and "chunk-1" not in user_prompt:
                return {
                    "candidates": [
                        {
                            "parameter_key": "voh",
                            "status": "found",
                            "value_min": "3.0",
                            "raw_unit": "V",
                            "evidence_chunk_ids": ["chunk-0"],
                        }
                    ]
                }
            raise RuntimeError("truncated") from LLMOutputTruncatedError("length")

        async def close(self) -> None:
            return None

    registry = ProfileRegistry()
    voh_spec = registry.get_spec("voh")
    assert voh_spec is not None
    blocks = tuple(
        CandidateBlock(
            chunk_id=f"chunk-{i}",
            page=5,
            section_id="s1",
            section_title="Electrical Characteristics",
            section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
            element_type="table_row",
            text=f"VOH row {i}",
        )
        for i in range(4)
    )
    batch = CandidateBatch(
        section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
        blocks=blocks,
        target_parameter_keys=("voh",),
    )
    split_client = _PartialSplitClient()
    extractor = LLMParameterExtractor(split_client)
    assert extractor._max_split_depth == 2
    recovered = await extractor.extract_batches(
        document_name="tps7a8401a.pdf",
        batches=[batch],
        specs=[voh_spec],
    )
    assert split_client.calls == 7
    assert len(recovered) == 1
    assert recovered[0].value_min == "3.0"


def test_thermal_package_profile_unit_normalization_and_domain_classification() -> None:
    registry = ProfileRegistry()
    profile = registry.get_profile("thermal_package")
    assert profile is not None
    assert len(registry.list_profiles()) == 7
    assert {spec.key for spec in profile.parameters} == {
        "package_type",
        "package_length",
        "package_width",
        "package_height",
        "package_height_tolerance",
        "operating_temperature",
        "tc_max",
        "tj_max",
        "r_theta_jt",
        "r_theta_jc",
        "r_theta_jb",
        "r_theta_ja",
    }

    # Free-form Chinese/symbol aliases map cleanly to the built-in thermal & package specs.
    assert registry.resolve_parameter_name("热阻 Rjc (Rtheta_JC)").key == "r_theta_jc"
    assert registry.resolve_parameter_name("热阻 Rja").key == "r_theta_ja"
    assert registry.resolve_parameter_name("ΨJT").key == "r_theta_jt"
    assert registry.resolve_parameter_name("Tj.max").key == "tj_max"
    assert registry.resolve_parameter_name("Tc.max").key == "tc_max"
    assert registry.resolve_parameter_name("封装高度").key == "package_height"
    assert registry.resolve_parameter_name("高度公差").key == "package_height_tolerance"

    # Thermal resistance units (°C/W, K/W, inline °C/W) normalize to canonical C/W.
    rjc_spec = registry.get_spec("r_theta_jc")
    assert rjc_spec is not None
    vtype, norm, warnings = parse_and_normalize_values(
        RawParameterValues(typ="3.7", unit="K/W"), rjc_spec
    )
    assert vtype is ValueType.NUMERIC and norm.typ == pytest.approx(3.7) and norm.unit == "C/W"
    assert not warnings

    _, norm_inline, warnings_inline = parse_and_normalize_values(
        RawParameterValues(typ="2.1 °C/W"), rjc_spec
    )
    assert norm_inline.typ == pytest.approx(2.1) and norm_inline.unit == "C/W"
    assert not warnings_inline

    # Length units (mm, mil, inch) normalize to canonical mm.
    len_spec = registry.get_spec("package_length")
    assert len_spec is not None
    _, norm_in, warnings_in = parse_and_normalize_values(
        RawParameterValues(nominal="1.0", unit="inch"), len_spec
    )
    assert norm_in.nominal == pytest.approx(25.4) and norm_in.unit == "mm"
    assert not warnings_in

    # Height tolerance supports both numeric ±mm and qualitative "MAX".
    tol_spec = registry.get_spec("package_height_tolerance")
    assert tol_spec is not None
    v_tol, n_tol, w_tol = parse_and_normalize_values(
        RawParameterValues(nominal="±0.06", unit="mm"), tol_spec
    )
    assert v_tol is ValueType.RANGE
    assert n_tol.min == pytest.approx(-0.06) and n_tol.max == pytest.approx(0.06)
    assert n_tol.unit == "mm" and not w_tol

    v_max, n_max, w_max = parse_and_normalize_values(
        RawParameterValues(nominal="MAX"), tol_spec
    )
    assert v_max is ValueType.TEXT and n_max.expression_nominal == "MAX" and not w_max

    # LaTeX \times expression and redundant symmetric nominal cleanup.
    vil_spec = registry.get_spec("vil")
    assert vil_spec is not None
    _, norm_expr, _ = parse_and_normalize_values(
        RawParameterValues(max=r"0.3 \times V_{CC}", unit="V"), vil_spec
    )
    assert norm_expr.expression_max == "0.3 * VCC"

    vgs_spec = registry.get_spec("vgs_max")
    assert vgs_spec is not None
    _, norm_vgs, _ = parse_and_normalize_values(
        RawParameterValues(min="-20", max="20", nominal="±20", unit="V"), vgs_spec
    )
    assert norm_vgs.min == pytest.approx(-20.0) and norm_vgs.max == pytest.approx(20.0)
    assert norm_vgs.nominal is None

    # Thermal and package outline heading/header classification.
    assert (
        classify_section_domain(["6.4 Thermal Metrics"])
        is SectionDomain.THERMAL_CHARACTERISTICS
    )
    assert (
        classify_section_domain(["10 Package Outline and Mechanical Drawings"])
        is SectionDomain.PACKAGE_ORDERING
    )
    assert (
        classify_section_domain(
            ["Overview"],
            column_headers=["Thermal Metric", "RGY (VQFN)", "Unit"],
        )
        is SectionDomain.THERMAL_CHARACTERISTICS
    )


def test_quote_grounding_suppresses_table_markup_noise_but_flags_invented_quote(
    tmp_path: Path,
) -> None:
    registry = ProfileRegistry()
    spec = registry.get_spec("supply_voltage_operating")
    assert spec is not None
    chunk = Chunk(
        chunk_id="c-vin",
        document_id="doc-test-1",
        element_type=ElementType.TABLE_ROW,
        page=5,
        heading_path=["Recommended Operating Conditions"],
        text=(
            "column_1: V_{IN} | column_2: Input supply voltage range | "
            "MIN: 1.1 | MAX: 6.5 | UNIT: V"
        ),
        retrieval_text="VIN Input supply voltage range 1.1 6.5 V",
    )
    document, catalog = _build_catalog(tmp_path, [chunk])

    grounded = validate_and_merge_candidates(
        document=document,
        catalog=catalog,
        specs=[spec],
        candidates=[
            RawCandidateFact(
                parameter_key="supply_voltage_operating",
                raw_name="Input supply voltage range",
                raw_symbol="VIN",
                section_domain=SectionDomain.RECOMMENDED_OPERATING,
                status=ExtractionStatus.FOUND,
                value_min="1.1",
                value_max="6.5",
                raw_unit="V",
                evidence_chunk_ids=["c-vin"],
                evidence_quote="VIN Input supply voltage range 1.1 to 6.5 V",
            )
        ],
        known_symbols=registry.all_known_symbols(),
    )
    assert grounded[0].evidence[0].quote == chunk.text
    assert "evidence_quote_replaced_with_source" not in grounded[0].warnings

    invented = validate_and_merge_candidates(
        document=document,
        catalog=catalog,
        specs=[spec],
        candidates=[
            RawCandidateFact(
                parameter_key="supply_voltage_operating",
                raw_name="Input supply voltage range",
                raw_symbol="VIN",
                section_domain=SectionDomain.RECOMMENDED_OPERATING,
                status=ExtractionStatus.FOUND,
                value_min="1.1",
                value_max="6.5",
                raw_unit="V",
                evidence_chunk_ids=["c-vin"],
                evidence_quote="invented quote is not source",
            )
        ],
        known_symbols=registry.all_known_symbols(),
    )
    assert invented[0].evidence[0].quote == chunk.text
    assert "evidence_quote_replaced_with_source" in invented[0].warnings


def test_quote_grounding_handles_abbreviations_greek_and_table_title(tmp_path: Path) -> None:
    registry = ProfileRegistry()
    rja_spec = registry.get_spec("r_theta_ja")
    len_spec = registry.get_spec("package_length")
    assert rja_spec and len_spec

    chunks = [
        Chunk(
            chunk_id="c-dot",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=4,
            heading_path=["Simulation Result"],
            text=(
                "Flow velocity. (LFM): 0 | Junction Temp.: 111.599 | "
                "Ambient Temp.: 85 | Theta-Ja. (°C/W): 34.101"
            ),
            retrieval_text="Flow velocity 0 Theta-Ja 34.101",
        ),
        Chunk(
            chunk_id="c-greek",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=7,
            heading_path=["7.4 Thermal Information"],
            text=(
                r"$R_{\theta JA}$ | Junction-to-ambient thermal resistance | "
                "LM5145: 36.8 | UNIT: °C/W"
            ),
            retrieval_text="RthetaJA Junction-to-ambient thermal resistance 36.8 C/W",
        ),
        Chunk(
            chunk_id="c-title",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=42,
            heading_path=["8 Ordering Information"],
            table_title="Table 8 Ordering Information",
            text="Part size: | CPR61664-A1-ACKY: 8.9 x 22.8 mm",
            retrieval_text="Ordering Information Part size 8.9 x 22.8 mm",
        ),
    ]
    document, catalog = _build_catalog(tmp_path, chunks)

    facts = validate_and_merge_candidates(
        document=document,
        catalog=catalog,
        specs=[rja_spec, len_spec],
        known_symbols=registry.all_known_symbols(),
        candidates=[
            RawCandidateFact(
                parameter_key="r_theta_ja",
                raw_symbol="Theta-Ja",
                section_domain=SectionDomain.THERMAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_typ="34.101",
                raw_unit="°C/W",
                conditions={"airflow": "0 LFM"},
                evidence_chunk_ids=["c-dot"],
                evidence_quote="Flow velocity (LFM): 0 | Theta-Ja: 34.101 °C/W",
            ),
            RawCandidateFact(
                parameter_key="r_theta_ja",
                raw_symbol="RθJA",
                section_domain=SectionDomain.THERMAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_typ="36.8",
                raw_unit="°C/W",
                conditions={"package": "VQFN"},
                evidence_chunk_ids=["c-greek"],
                evidence_quote="RθJA | Junction-to-ambient thermal resistance | 36.8 °C/W",
            ),
            RawCandidateFact(
                parameter_key="package_length",
                raw_name="Part size",
                section_domain=SectionDomain.PACKAGE_ORDERING,
                status=ExtractionStatus.FOUND,
                value_nominal="22.8",
                raw_unit="mm",
                evidence_chunk_ids=["c-title"],
                evidence_quote="Table 8 Ordering Information — Part size: 8.9 x 22.8 mm",
            ),
        ],
    )
    assert len(facts) == 3
    for fact in facts:
        assert "evidence_quote_replaced_with_source" not in fact.warnings


def test_pure_text_variants_do_not_conflict_while_numeric_freeform_still_does(
    tmp_path: Path,
) -> None:
    registry = ProfileRegistry()
    pkg_spec = registry.get_spec("package_type")
    free_spec = registry.resolve_parameter_name("关断电流 (ISD)")
    assert pkg_spec is not None

    chunks = [
        Chunk(
            chunk_id="c-p1",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=1,
            heading_path=["Device Information"],
            text="PART NUMBER: LM5145 | PACKAGE: VQFN (20) | BODY SIZE (NOM): 4.50 mm x 3.50 mm",
            retrieval_text="LM5145 VQFN 20 4.50 3.50",
        ),
        Chunk(
            chunk_id="c-p64",
            document_id="doc-test-1",
            element_type=ElementType.PARAGRAPH,
            page=64,
            heading_path=["Package Outline"],
            text="RGY0020B PLASTIC QUAD FLATPACK - NO LEAD VQFN - 1 mm max height",
            retrieval_text="RGY0020B PLASTIC QUAD FLATPACK NO LEAD VQFN 1 mm max height",
        ),
        Chunk(
            chunk_id="c-isd1",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=8,
            heading_path=["Electrical Characteristics"],
            text="ISD | Shutdown current | MAX: 1 uA",
            retrieval_text="ISD Shutdown current 1 uA",
        ),
        Chunk(
            chunk_id="c-isd2",
            document_id="doc-test-1",
            element_type=ElementType.TABLE_ROW,
            page=9,
            heading_path=["Electrical Characteristics"],
            text="ISD | Shutdown current | MAX: 5 uA",
            retrieval_text="ISD Shutdown current 5 uA",
        ),
    ]
    document, catalog = _build_catalog(tmp_path, chunks)

    facts = validate_and_merge_candidates(
        document=document,
        catalog=catalog,
        specs=[pkg_spec, free_spec],
        known_symbols=registry.all_known_symbols(),
        candidates=[
            RawCandidateFact(
                parameter_key="package_type",
                section_domain=SectionDomain.OTHER,
                status=ExtractionStatus.FOUND,
                value_nominal="VQFN (20)",
                evidence_chunk_ids=["c-p1"],
            ),
            RawCandidateFact(
                parameter_key="package_type",
                section_domain=SectionDomain.PACKAGE_ORDERING,
                status=ExtractionStatus.FOUND,
                value_nominal="PLASTIC QUAD FLATPACK - NO LEAD",
                evidence_chunk_ids=["c-p64"],
            ),
            RawCandidateFact(
                parameter_key=free_spec.key,
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_max="1",
                raw_unit="uA",
                evidence_chunk_ids=["c-isd1"],
            ),
            RawCandidateFact(
                parameter_key=free_spec.key,
                section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
                status=ExtractionStatus.FOUND,
                value_max="5",
                raw_unit="uA",
                evidence_chunk_ids=["c-isd2"],
            ),
        ],
    )
    pkg_facts = [f for f in facts if f.parameter_key == "package_type"]
    isd_facts = [f for f in facts if f.parameter_key == free_spec.key]
    assert len(pkg_facts) == 2
    assert all(not f.conflict for f in pkg_facts)
    assert len(isd_facts) == 2
    assert all(f.conflict for f in isd_facts)


def test_locator_scans_long_other_prose_by_keyword_and_preserves_short_sections() -> None:
    from types import SimpleNamespace

    from datasheet_agent.extraction.locator import CandidateLocator

    registry = ProfileRegistry()
    pkg_spec = registry.get_spec("package_type")
    len_spec = registry.get_spec("package_length")
    height_spec = registry.get_spec("package_height")
    assert pkg_spec and len_spec and height_spec
    assert SectionDomain.OTHER in len_spec.allowed_domains
    assert SectionDomain.OTHER in height_spec.allowed_domains
    assert "Body size" in len_spec.aliases
    assert "Max height" in height_spec.aliases

    long_overview = SectionRecord(
        section_id="sec-overview",
        ordinal=0,
        parent_section_id=None,
        title="1 Overview",
        level=1,
        heading_path=("1 Overview",),
        chunk_seq_from=0,
        chunk_seq_to=19,
        page_from=7,
        page_to=7,
        element_counts={"text": 20},
    )
    short_info = SectionRecord(
        section_id="sec-short",
        ordinal=1,
        parent_section_id=None,
        title="General Info",
        level=1,
        heading_path=("General Info",),
        chunk_seq_from=20,
        chunk_seq_to=21,
        page_from=1,
        page_to=1,
        element_counts={"text": 2},
    )

    def _wrap_block(chunk_id: str, page: int, heading: str, text: str, seq: int) -> SimpleNamespace:
        chunk = Chunk(
            chunk_id=chunk_id,
            document_id="doc-1",
            element_type=ElementType.PARAGRAPH,
            page=page,
            heading_path=[heading],
            text=text,
            retrieval_text=text,
        )
        return SimpleNamespace(chunk=chunk, entry=SimpleNamespace(seq=seq))

    overview_blocks = [
        _wrap_block(f"ov-{i}", 7, "1 Overview", f"Supports PCIe feature bullet {i}", i)
        for i in range(19)
    ]
    overview_blocks.append(
        _wrap_block(
            "ov-fccsp",
            7,
            "1 Overview",
            "x16 Configuration, 8.9mm x 22.8mm FCCSP package based on Intel spec",
            19,
        )
    )
    short_blocks = [
        _wrap_block("sh-1", 1, "General Info", "Compact spec note A", 20),
        _wrap_block("sh-2", 1, "General Info", "Compact spec note B", 21),
    ]

    class _FakeReading:
        def read_sections(self, _doc_id, *, section_ids, element_types, cursor=None, limit=200):
            blocks = overview_blocks if section_ids == ["sec-overview"] else short_blocks
            return SimpleNamespace(blocks=blocks, truncated=False, next_cursor=None)

    locator = CandidateLocator(reading=_FakeReading(), retrieval=None)  # type: ignore[arg-type]
    found = locator._traverse_sections("doc-1", [long_overview, short_info], [pkg_spec, len_spec])
    found_ids = {b.chunk_id for b in found}
    # Long OTHER prose (>15 blocks) keeps ONLY the keyword-matching line, dropping 19 noise rows.
    assert "ov-fccsp" in found_ids
    assert all(not cid.startswith("ov-") or cid == "ov-fccsp" for cid in found_ids)
    # Existing short OTHER prose (<=15 blocks) behavior remains completely untouched.
    assert {"sh-1", "sh-2"} <= found_ids


def test_unrestricted_spec_filters_tables_by_keyword_and_falls_back_on_miss() -> None:
    from types import SimpleNamespace

    from datasheet_agent.extraction.locator import CandidateLocator

    registry = ProfileRegistry()
    isd_spec = registry.resolve_parameter_name("关断电流 (ISD)")
    esd_spec = registry.resolve_parameter_name("ESD HBM")
    zh_only_spec = registry.resolve_parameter_name("关断电流")
    voh_spec = registry.get_spec("voh")
    assert voh_spec is not None

    def _sec(sec_id: str, ordinal: int, title: str, page: int) -> SectionRecord:
        return SectionRecord(
            section_id=sec_id,
            ordinal=ordinal,
            parent_section_id=None,
            title=title,
            level=1,
            heading_path=(title,),
            chunk_seq_from=ordinal * 10,
            chunk_seq_to=ordinal * 10 + 1,
            page_from=page,
            page_to=page,
            element_counts={"table": 2},
        )

    def _row(chunk_id: str, page: int, heading: str, text: str, seq: int) -> SimpleNamespace:
        chunk = Chunk(
            chunk_id=chunk_id,
            document_id="doc-1",
            element_type=ElementType.TABLE_ROW,
            page=page,
            heading_path=[heading],
            table_title=heading,
            column_headers=["Symbol", "Parameter", "Max", "Unit"],
            row_text=text,
            text=text,
            retrieval_text=text,
        )
        return SimpleNamespace(chunk=chunk, entry=SimpleNamespace(seq=seq))

    sec_elec = _sec("sec-elec", 0, "Electrical Characteristics", 8)
    sec_therm = _sec("sec-therm", 1, "Thermal Information", 7)
    sec_abs = _sec("sec-abs", 2, "Absolute Maximum Ratings", 6)
    sections = [sec_elec, sec_therm, sec_abs]

    blocks_by_sec = {
        "sec-elec": [
            _row("e-isd", 8, "Electrical Characteristics", "ISD | Shutdown current | 1 uA", 0),
            _row("e-voh", 8, "Electrical Characteristics", "VOH | High output | 3.0 V", 1),
        ],
        "sec-therm": [
            _row("t-rja", 7, "Thermal Information", "RthetaJA | Junction to ambient | 36 C/W", 10),
        ],
        "sec-abs": [
            _row("a-esd", 6, "Absolute Maximum Ratings", "VESD | ESD HBM rating | 2000 V", 20),
            _row("a-voh", 6, "Absolute Maximum Ratings", "VOH | Abs max pin voltage | 6.5 V", 21),
        ],
    }

    class _FakeReading:
        def read_sections(self, _doc_id, *, section_ids, element_types, cursor=None, limit=200):
            return SimpleNamespace(
                blocks=blocks_by_sec[section_ids[0]], truncated=False, next_cursor=None
            )

    locator = CandidateLocator(reading=_FakeReading(), retrieval=None)  # type: ignore[arg-type]

    # 1. Pure unrestricted spec filters tables by keyword and skips unrelated thermal/abs tables.
    isd_blocks = locator._traverse_sections("doc-1", sections, [isd_spec])
    isd_ids = {b.chunk_id for b in isd_blocks}
    assert "e-isd" in isd_ids
    assert "t-rja" not in isd_ids and "a-esd" not in isd_ids
    assert isd_blocks[0].column_headers == ("Symbol", "Parameter", "Max", "Unit")

    # 2. Restricted VOH never pulls Abs Max rows, while unrestricted ESD matches Abs Max rows.
    voh_only_ids = {b.chunk_id for b in locator._traverse_sections("doc-1", sections, [voh_spec])}
    assert "e-voh" in voh_only_ids and "a-voh" not in voh_only_ids and "t-rja" not in voh_only_ids
    mixed_ids = {
        b.chunk_id for b in locator._traverse_sections("doc-1", sections, [voh_spec, esd_spec])
    }
    assert {"e-voh", "a-esd"} <= mixed_ids and "t-rja" not in mixed_ids

    # 3. Pure Chinese unrestricted spec with 0 keyword hits is rescued by Stage-2 core table scan.
    assert locator._traverse_sections("doc-1", sections, [zh_only_spec]) == []
    fb_blocks = locator._traverse_fallback_sections("doc-1", sections, [zh_only_spec], set())
    assert "e-isd" in {b.chunk_id for b in fb_blocks}
