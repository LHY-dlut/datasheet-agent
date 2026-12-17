from langchain_core.messages import ToolMessage

from datasheet_agent.domain import Evidence
from datasheet_agent.evaluation.agent import (
    cites_evidence,
    collected_evidence,
    section_title_variants,
)


def ev(chunk_id: str, title: str | None, text: str = "x", document_id: str = "d1") -> Evidence:
    return Evidence(
        chunk_id=chunk_id,
        document_id=document_id,
        text=text,
        section_title=title,
    )


def test_cites_by_chunk_id() -> None:
    evidence = ev("chunk-abc", "A > B")
    assert cites_evidence("见 chunk-abc", evidence)
    assert not cites_evidence("见 chunk-xyz", evidence)


def test_cites_short_leaf_against_full_path() -> None:
    evidence = ev("c1", "OPAx620 250MHz > 8.3.1 Operating Voltage")
    assert cites_evidence("per Section 8.3.1 Operating Voltage", evidence)


def test_cites_with_markdown_emphasis_and_section_sign() -> None:
    evidence = ev("c1", "OPAx620 > 8.3.1 Operating Voltage")
    assert cites_evidence("§8.3.1 *Operating Voltage*", evidence)


def test_cites_continued_section_without_suffix() -> None:
    evidence = ev("c1", "Doc > 5.6 Electrical Characteristics (continued)")
    assert cites_evidence("见 5.6 Electrical Characteristics", evidence)
    assert "5.6 Electrical Characteristics" in section_title_variants(evidence.section_title)


def test_does_not_match_neighbour_section_number() -> None:
    evidence = ev("c1", "Doc > 5.7 Typical Characteristics")
    assert not cites_evidence("见 5.6 Electrical Characteristics", evidence)


def test_duplicate_leaf_titles_both_selected() -> None:
    first = ev("c1", "Doc > 1 Features")
    second = ev("c2", "Doc > 2 Overview > 1 Features")
    answer = "见 1 Features"
    assert cites_evidence(answer, first) and cites_evidence(answer, second)


def test_collected_evidence_prefers_richer_section_and_longer_text() -> None:
    search = {
        "document_id": "d1",
        "results": [
            {
                "query_id": "q",
                "evidence": [
                    {"chunk_id": "c1", "excerpt": "short", "section_title": "1 Features"},
                ],
            }
        ],
    }
    detail = {
        "document_id": "d1",
        "evidence": {
            "chunk_id": "c1",
            "content": "much longer body text",
            "section_title": "Doc > 8.3.1 Operating Voltage",
        },
    }
    messages = [
        ToolMessage(
            content=[{"type": "text", "text": __import__("json").dumps(search)}],
            tool_call_id="t1",
            name="search_evidence",
        ),
        ToolMessage(
            content=[{"type": "text", "text": __import__("json").dumps(detail)}],
            tool_call_id="t2",
            name="get_evidence",
        ),
    ]
    evidence = collected_evidence(messages, "d1")
    assert len(evidence) == 1
    merged = evidence[0]
    assert merged.section_title == "Doc > 8.3.1 Operating Voltage"
    assert merged.section_leaf == "8.3.1 Operating Voltage"
    assert merged.text == "much longer body text"
    assert merged.source == "search_evidence"


def test_collected_evidence_ignores_other_documents() -> None:
    payload = {
        "document_id": "d2",
        "results": [{"query_id": "q", "evidence": [{"chunk_id": "c9", "excerpt": "x"}]}],
    }
    messages = [
        ToolMessage(
            content=[{"type": "text", "text": __import__("json").dumps(payload)}],
            tool_call_id="t1",
        )
    ]
    assert collected_evidence(messages, "d1") == []


def test_evidence_relevance_prefers_explicit_chunk_id() -> None:
    from datasheet_agent.evaluation.agent import evidence_relevance

    explicit = ev("chunk-abc", "Doc > 1 Features", "x")
    other = ev("chunk-xyz", "Doc > 1 Features", "1 2 3")
    answer = "见 chunk-abc，数值 1 2 3"
    assert evidence_relevance(answer, explicit) > evidence_relevance(answer, other)


def test_ambiguous_sections_flags_leaf_across_pages() -> None:
    from datasheet_agent.evaluation.agent import ambiguous_sections

    first = ev("c1", "Doc > 1 Features", document_id="d1")
    first = first.model_copy(update={"page": 3, "section_leaf": "1 Features"})
    second = ev("c2", "Doc > 1 Features", document_id="d1")
    second = second.model_copy(update={"page": 9, "section_leaf": "1 Features"})
    third = ev("c3", "Doc > 2 Overview", document_id="d1")
    third = third.model_copy(update={"page": 4, "section_leaf": "2 Overview"})
    assert ambiguous_sections([first, second, third]) == ["1 Features"]


def test_page_reference_boosts_matching_page() -> None:
    from datasheet_agent.evaluation.agent import evidence_relevance, page_references

    assert page_references("见 p.13 与第 27 页，另见 page 5") == {13, 27, 5}
    same = ev("c1", "Doc > 5.5 Electrical Characteristics").model_copy(update={"page": 13})
    other = ev("c2", "Doc > 5.5 Electrical Characteristics").model_copy(update={"page": 3})
    answer = "见 p.13 的 5.5 节"
    assert evidence_relevance(answer, same) > evidence_relevance(answer, other)
