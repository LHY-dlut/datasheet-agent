from __future__ import annotations

import pytest
from llama_index.core.schema import NodeWithScore, QueryBundle, TextNode

from datasheet_agent.adapters.xinference import RerankResult
from datasheet_agent.domain import Chunk, ElementType, Evidence, ParameterKind, ParameterValue
from datasheet_agent.qa import RerankPostprocessor
from datasheet_agent.qa.service import DatasheetQAService


class FakeModels:
    async def rerank(
        self, query: str, documents: list[str], model: str, *, top_n: int
    ) -> list[RerankResult]:
        return [RerankResult(index=1, score=0.9), RerankResult(index=0, score=0.2)]


@pytest.mark.asyncio
async def test_rerank_postprocessor_reorders_and_records_score() -> None:
    processor = RerankPostprocessor(
        models=FakeModels(),  # type: ignore[arg-type]
        model="reranker",
        top_n=2,
    )
    nodes = [
        NodeWithScore(node=TextNode(id_="a", text="A"), score=0.1),
        NodeWithScore(node=TextNode(id_="b", text="B"), score=0.2),
    ]

    ranked = await processor.apostprocess_nodes(nodes, QueryBundle("q"))

    assert [item.node.node_id for item in ranked] == ["b", "a"]
    assert ranked[0].node.metadata["rerank_score"] == 0.9


def test_numeric_validator_accepts_range_with_unit_in_value() -> None:
    parameters = [
        ParameterValue(
            name="range",
            value="375mA - 30A",
            unit="A",
            kind=ParameterKind.SOURCE,
        )
    ]
    evidence = [Evidence(chunk_id="c", document_id="d", text="Ampere Range: 375mA - 30A")]

    assert DatasheetQAService._unsupported_source_values(parameters, evidence) == []


def test_numeric_validator_rejects_unsupported_value() -> None:
    parameters = [ParameterValue(name="voltage", value="12", unit="V")]
    evidence = [Evidence(chunk_id="c", document_id="d", text="Supply voltage: 5 V")]

    assert DatasheetQAService._unsupported_source_values(parameters, evidence) == ["voltage=12V"]


def test_conclusion_validator_allows_derived_but_rejects_hallucinated_numbers() -> None:
    evidence = [Evidence(chunk_id="c", document_id="d", text="Voltage is 5 V")]
    parameters = [
        ParameterValue(
            name="double",
            value="10",
            unit="V",
            kind=ParameterKind.DERIVED,
            formula="5 * 2",
            operands={"input": "5 V"},
        )
    ]

    assert (
        DatasheetQAService._unsupported_conclusion_numbers(
            "5 V doubled is 10 V", parameters, evidence
        )
        == []
    )
    assert DatasheetQAService._unsupported_conclusion_numbers("Maximum is 12 V", [], evidence) == [
        "12"
    ]


def test_register_sibling_selection_keeps_only_relevant_bit_families() -> None:
    def chunk(chunk_id: str, text: str) -> Chunk:
        return Chunk(
            chunk_id=chunk_id,
            document_id="doc",
            element_type=ElementType.TABLE_ROW,
            text=text,
            retrieval_text=text,
        )

    selected = DatasheetQAService._select_register_siblings(
        "默认连续模式下的总线电压和分流电压转换时间",
        [
            chunk("config", "Configuration Register POR VALUE"),
            chunk("vbus", "VBUSCT 1 0 0 1085"),
            chunk("vsh", "VSHCT 1 0 0 1085"),
            chunk("mode", "MODE 1 1 1 continuous"),
            chunk("address", "A0 A1 slave address"),
        ],
    )

    assert [item.chunk_id for item in selected] == ["config", "vbus", "vsh", "mode"]


def test_json_parser_ignores_reasoning_and_earlier_objects() -> None:
    payload = DatasheetQAService._parse_json(
        '<think>format is {"example": true}</think>\n'
        '{"answerable": true, "conclusion": "1085 us", '
        '"conditions": {"mode": "continuous"}}'
    )

    assert payload == {
        "answerable": True,
        "conclusion": "1085 us",
        "conditions": {"mode": "continuous"},
    }


def test_parameter_validation_keeps_valid_items_and_normalizes_qualifier() -> None:
    parameters, warnings = DatasheetQAService._validated_parameters(
        [
            {"name": "delay", "value": "3.5", "unit": "ns", "qualifier": "typical"},
            {"name": "broken", "value": ""},
        ]
    )

    assert len(parameters) == 1
    assert parameters[0].qualifier.value == "typ"
    assert warnings == ["parameter_values[1] 结构无效，已忽略。"]
