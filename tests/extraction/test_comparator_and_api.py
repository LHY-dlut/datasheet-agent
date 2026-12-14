"""Tests for ComparisonService, RESTful parameter endpoints, and MCP parameter tools."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastmcp import Client

from datasheet_agent.api.parameters import router as parameters_router
from datasheet_agent.domain import Document, DocumentStatus
from datasheet_agent.errors import register_error_handlers
from datasheet_agent.extraction.comparator import ComparisonService
from datasheet_agent.extraction.models import (
    AlignmentStatus,
    ComparisonMode,
    DocumentExtractionResult,
    DocumentParametersPage,
    ExtractedParameterFact,
    ExtractionJobRecord,
    ExtractionStatus,
    FactEvidence,
    JobStatus,
    NormalizedParameterValues,
    RawParameterValues,
    SectionDomain,
    ValueType,
)
from datasheet_agent.extraction.profiles import ProfileRegistry
from datasheet_agent.mcp.server import create_mcp_server


def _doc(doc_id: str, name: str, *, code: str | None = "003010200242") -> Document:
    now = datetime.now(timezone.utc)
    return Document(
        document_id=doc_id,
        sha256="a" * 64 if doc_id == "doc-a" else "b" * 64,
        component_code=code,
        source_name=name,
        source_path=Path(f"/tmp/{name}"),
        source_type="application/pdf",
        status=DocumentStatus.READY,
        created_at=now,
        updated_at=now,
    )


def _fact(
    *,
    doc_id: str,
    key: str,
    name: str,
    status: ExtractionStatus = ExtractionStatus.FOUND,
    raw_min: str | None = None,
    raw_max: str | None = None,
    raw_typ: str | None = None,
    raw_unit: str | None = None,
    norm_min: float | None = None,
    norm_max: float | None = None,
    norm_typ: float | None = None,
    norm_unit: str | None = None,
    conditions: dict[str, str] | None = None,
    chunk_id: str = "c-1",
) -> ExtractedParameterFact:
    now = datetime.now(timezone.utc)
    return ExtractedParameterFact(
        fact_id=f"fact-{doc_id}-{key}",
        document_id=doc_id,
        artifact_version="0123456789abcdef",
        component_code="003010200242",
        parameter_key=key,
        parameter_name=name,
        section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
        status=status,
        value_type=ValueType.NUMERIC,
        raw_values=RawParameterValues(min=raw_min, typ=raw_typ, max=raw_max, unit=raw_unit),
        normalized_values=NormalizedParameterValues(
            min=norm_min, typ=norm_typ, max=norm_max, unit=norm_unit
        ),
        conditions=conditions or {},
        evidence=[FactEvidence(chunk_id=chunk_id, page=5, quote="sample")]
        if status is ExtractionStatus.FOUND
        else [],
        created_at=now,
        updated_at=now,
    )


def test_same_component_verify_distinguishes_units_conditions_and_conflicts() -> None:
    registry = ProfileRegistry()
    specs = registry.resolve_parameters(
        parameter_keys=["supply_voltage_operating", "quiescent_current", "dropout_voltage"]
    )
    docs = [_doc("doc-a", "vendor_a.pdf"), _doc("doc-b", "vendor_b.pdf")]
    results = [
        DocumentExtractionResult(
            document_id="doc-a",
            source_name="vendor_a.pdf",
            artifact_version="aaa",
            status=JobStatus.COMPLETED,
            facts=[
                # 2700 mV ~ 5500 mV == 2.7 V ~ 5.5 V -> consistent
                _fact(
                    doc_id="doc-a",
                    key="supply_voltage_operating",
                    name="Supply Voltage",
                    raw_min="2700",
                    raw_max="5500",
                    raw_unit="mV",
                    norm_min=2.7,
                    norm_max=5.5,
                    norm_unit="V",
                    conditions={"TA": "25°C"},
                    chunk_id="a-c1",
                ),
                # Same condition, different values -> conflict
                _fact(
                    doc_id="doc-a",
                    key="quiescent_current",
                    name="Quiescent Current",
                    raw_typ="50",
                    raw_unit="uA",
                    norm_typ=5e-5,
                    norm_unit="A",
                    conditions={"TA": "25°C"},
                    chunk_id="a-c2",
                ),
                # Different load conditions -> conditional_difference
                _fact(
                    doc_id="doc-a",
                    key="dropout_voltage",
                    name="Dropout Voltage",
                    raw_max="120",
                    raw_unit="mV",
                    norm_max=0.12,
                    norm_unit="V",
                    conditions={"IOUT": "100 mA"},
                    chunk_id="a-c3",
                ),
            ],
        ),
        DocumentExtractionResult(
            document_id="doc-b",
            source_name="vendor_b.pdf",
            artifact_version="bbb",
            status=JobStatus.COMPLETED,
            facts=[
                _fact(
                    doc_id="doc-b",
                    key="supply_voltage_operating",
                    name="Supply Voltage",
                    raw_min="2.7",
                    raw_max="5.5",
                    raw_unit="V",
                    norm_min=2.7,
                    norm_max=5.5,
                    norm_unit="V",
                    conditions={"TA": "25 C"},
                    chunk_id="b-c1",
                ),
                _fact(
                    doc_id="doc-b",
                    key="quiescent_current",
                    name="Quiescent Current",
                    raw_typ="120",
                    raw_unit="uA",
                    norm_typ=1.2e-4,
                    norm_unit="A",
                    conditions={"TA": "25°C"},
                    chunk_id="b-c2",
                ),
                _fact(
                    doc_id="doc-b",
                    key="dropout_voltage",
                    name="Dropout Voltage",
                    raw_max="280",
                    raw_unit="mV",
                    norm_max=0.28,
                    norm_unit="V",
                    conditions={"IOUT": "500 mA"},
                    chunk_id="b-c3",
                ),
            ],
        ),
    ]

    comparison = ComparisonService().compare(
        mode=ComparisonMode.SAME_COMPONENT_VERIFY,
        specs=specs,
        documents=docs,
        extraction_results=results,
    )
    by_key = {row.parameter_key: row for row in comparison.rows}
    assert by_key["supply_voltage_operating"].alignment_status is AlignmentStatus.CONSISTENT
    assert by_key["quiescent_current"].alignment_status is AlignmentStatus.CONFLICT
    assert len(comparison.conflicts) == 1
    assert comparison.conflicts[0].parameter_key == "quiescent_current"
    assert by_key["dropout_voltage"].alignment_status is AlignmentStatus.CONDITIONAL_DIFFERENCE


class _FakeExtractionService:
    def __init__(self) -> None:
        self.registry = ProfileRegistry()
        now = datetime.now(timezone.utc)
        self.sample_fact = _fact(
            doc_id="doc-a",
            key="voh",
            name="High-level output voltage",
            raw_min="3.1",
            raw_unit="V",
            norm_min=3.1,
            norm_unit="V",
        )
        self.sample_job = ExtractionJobRecord(
            job_id="ext-1234567890abcdef",
            request_fingerprint="fp-1",
            document_ids=["doc-a"],
            profile_id="logic_interface",
            parameter_keys=["voh"],
            status=JobStatus.COMPLETED,
            results=[
                DocumentExtractionResult(
                    document_id="doc-a",
                    source_name="logic.pdf",
                    artifact_version="0123456789abcdef",
                    status=JobStatus.COMPLETED,
                    cached=False,
                    facts=[self.sample_fact],
                )
            ],
            created_at=now,
            updated_at=now,
        )

    def list_profiles(self, *, device_type: str | None = None) -> Any:
        return self.registry.list_profiles(device_type=device_type)

    async def start_extraction(self, **_kwargs: Any) -> ExtractionJobRecord:
        return self.sample_job

    async def get_job(self, job_id: str) -> ExtractionJobRecord | None:
        return self.sample_job if job_id == self.sample_job.job_id else None

    async def get_document_parameters(
        self, document_id: str, **_kwargs: Any
    ) -> DocumentParametersPage:
        return DocumentParametersPage(
            document_id=document_id,
            revision="Rev A",
            artifact_version="0123456789abcdef",
            parameter_keys_covered=["voh"],
            facts=[self.sample_fact],
            truncated=False,
            next_cursor=None,
        )

    async def compare_parameters(self, **kwargs: Any) -> Any:
        specs = self.registry.resolve_parameters(parameter_keys=["voh"])
        return ComparisonService().compare(
            mode=kwargs["mode"],
            specs=specs,
            documents=[_doc("doc-a", "a.pdf"), _doc("doc-b", "b.pdf")],
            extraction_results=[
                DocumentExtractionResult(
                    document_id="doc-a",
                    source_name="a.pdf",
                    artifact_version="aaa",
                    status=JobStatus.COMPLETED,
                    facts=[self.sample_fact],
                ),
                DocumentExtractionResult(
                    document_id="doc-b",
                    source_name="b.pdf",
                    artifact_version="bbb",
                    status=JobStatus.COMPLETED,
                    facts=[self.sample_fact.model_copy(update={"document_id": "doc-b"})],
                ),
            ],
        )


@pytest.mark.asyncio
async def test_rest_and_mcp_parameter_endpoints_round_trip() -> None:
    fake_service = _FakeExtractionService()
    app = FastAPI()
    register_error_handlers(app)
    app.state.extraction_service = fake_service
    app.include_router(parameters_router)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app), base_url="http://testserver"
    ) as client:
        profiles = await client.get("/v1/parameter-profiles", params={"device_type": "ldo"})
        assert profiles.status_code == 200
        assert profiles.json()["total_count"] == 1

        extracted = await client.post(
            "/v1/parameter-extractions",
            json={"document_ids": ["doc-a"], "parameter_keys": ["voh"], "wait": True},
        )
        assert extracted.status_code == 200
        assert extracted.json()["job_id"] == fake_service.sample_job.job_id

        extracted_by_name = await client.post(
            "/v1/parameter-extractions",
            json={
                "document_ids": ["doc-a"],
                "parameter_names": ["VOH", "关断电流 (ISD)"],
                "wait": True,
            },
        )
        assert extracted_by_name.status_code == 200

        fetched = await client.get("/v1/documents/doc-a/parameters")
        assert fetched.status_code == 200
        assert len(fetched.json()["facts"]) == 1

        compared = await client.post(
            "/v1/parameters:compare",
            json={
                "mode": "same_component_verify",
                "document_ids": ["doc-a", "doc-b"],
                "parameter_keys": ["voh"],
            },
        )
        assert compared.status_code == 200
        assert compared.json()["rows"][0]["alignment_status"] == "consistent"

    # Exercise MCP tool through FastMCP in-process client (only extract tool exposed on MCP)
    state = SimpleNamespace(extraction_service=fake_service)
    server = create_mcp_server(fixed_state=state)
    async with Client(server) as session:
        tools = {tool.name for tool in await session.list_tools()}
        assert "extract_datasheet_parameters" in tools
        assert "list_parameter_profiles" not in tools
        assert "get_structured_parameters" not in tools
        assert "compare_datasheet_parameters" not in tools

        res_extract = await session.call_tool_mcp(
            "extract_datasheet_parameters",
            {"document_ids": ["doc-a"], "parameter_keys": ["voh"]},
        )
        assert res_extract.is_error is False
        assert res_extract.structured_content["status"] == "completed"  # type: ignore[index]

        res_extract_name = await session.call_tool_mcp(
            "extract_datasheet_parameters",
            {"document_ids": ["doc-a"], "parameter_names": ["VOH", "关断电流 (ISD)"]},
        )
        assert res_extract_name.is_error is False
        assert res_extract_name.structured_content["status"] == "completed"  # type: ignore[index]


def test_comparator_aligns_keyless_text_power_rail_expressions_and_dual_sides() -> None:
    registry = ProfileRegistry()
    specs = registry.resolve_parameters(parameter_keys=["body_material", "vil", "vol"])
    docs = [_doc("doc-a", "vendor_a.pdf"), _doc("doc-b", "vendor_b.pdf")]
    now = datetime.now(timezone.utc)

    def _expr_fact(
        doc_id: str,
        key: str,
        *,
        expr_max: str | None = None,
        expr_nom: str | None = None,
        unit: str | None = "V",
        conditions: dict[str, str] | None = None,
    ) -> ExtractedParameterFact:
        return ExtractedParameterFact(
            fact_id=f"fact-{doc_id}-{key}",
            document_id=doc_id,
            artifact_version="v1",
            component_code="009050100047",
            parameter_key=key,
            parameter_name=key,
            section_domain=SectionDomain.ELECTRICAL_CHARACTERISTICS,
            status=ExtractionStatus.FOUND,
            value_type=ValueType.EXPRESSION if unit else ValueType.TEXT,
            raw_values=RawParameterValues(max=expr_max, nominal=expr_nom, unit=unit),
            normalized_values=NormalizedParameterValues(
                expression_max=expr_max, expression_nominal=expr_nom, unit=unit
            ),
            conditions=conditions or {},
            evidence=[FactEvidence(chunk_id=f"{doc_id}-c1", page=5, quote="sample")],
            created_at=now,
            updated_at=now,
        )

    results = [
        DocumentExtractionResult(
            document_id="doc-a",
            source_name="vendor_a.pdf",
            artifact_version="aaa",
            status=JobStatus.COMPLETED,
            facts=[
                _expr_fact(
                    "doc-a",
                    "body_material",
                    expr_nom="Ceramic",
                    unit=None,
                    conditions={"part_number": "0324025"},
                ),
                _expr_fact("doc-a", "vil", expr_max="0.3 * VDD", unit="V"),
                _fact(
                    doc_id="doc-a",
                    key="vol",
                    name="VOL",
                    raw_max="0.60",
                    raw_unit="V",
                    norm_max=0.60,
                    norm_unit="V",
                    conditions={"side": "B-side", "IOL": "13 mA", "VCCB": "2.2 V"},
                    chunk_id="a-vol",
                ),
            ],
        ),
        DocumentExtractionResult(
            document_id="doc-b",
            source_name="vendor_b.pdf",
            artifact_version="bbb",
            status=JobStatus.COMPLETED,
            facts=[
                _expr_fact(
                    "doc-b",
                    "body_material",
                    expr_nom="Ceramic Tube Current Fuse",
                    unit=None,
                    conditions={},
                ),
                _expr_fact("doc-b", "vil", expr_max="0.3VCC", unit="V"),
                _fact(
                    doc_id="doc-b",
                    key="vol",
                    name="VOL",
                    raw_max="0.62",
                    raw_unit="V",
                    norm_max=0.62,
                    norm_unit="V",
                    conditions={"pin": "SDA_B", "IOL": "13mA", "VREF2": "2.25V"},
                    chunk_id="b-vol",
                ),
            ],
        ),
    ]

    comparison = ComparisonService().compare(
        mode=ComparisonMode.SAME_COMPONENT_VERIFY,
        specs=specs,
        documents=docs,
        extraction_results=results,
    )
    by_key = {row.parameter_key: row for row in comparison.rows}
    assert by_key["body_material"].alignment_status is AlignmentStatus.CONSISTENT
    assert by_key["vil"].alignment_status is AlignmentStatus.CONSISTENT
    assert by_key["vol"].alignment_status is AlignmentStatus.CONFLICT
