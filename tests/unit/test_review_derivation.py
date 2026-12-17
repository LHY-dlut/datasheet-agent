import pytest

from datasheet_agent.agent.review_derivation import (
    DerivedFinding,
    IntervalOperand,
    derived_item,
    direct_intersection,
    intersection,
)
from datasheet_agent.agent.review_models import Item
from datasheet_agent.agent.review_planning import ComparisonTask


def source(ident, low, high):
    return Item(
        id=ident,
        target=ident,
        document_ids=[ident],
        question="recommended supply",
        status="supported",
        fact=f"{low}–{high} V",
        evidence_ids=[ident + ":c1"],
    )


def interval(ident, low, high, unit="V", scope="recommended single supply"):
    return {
        "lower": {"item_id": ident, "value": str(low), "quote": f"{low}–{high} V"},
        "upper": {"item_id": ident, "value": str(high), "quote": f"{low}–{high} V"},
        "unit": unit,
        "scope": scope,
    }


def make_finding(intervals=None):
    return DerivedFinding(
        task_id="common",
        status="supported",
        operation="interval_intersection",
        source_item_ids=["a", "b"],
        conclusion="",
        conditions=[],
        intervals=intervals or [interval("a", 4, 36), interval("b", 4.5, 36)],
    )


def test_common_range_is_computed_and_bound_to_both_sources():
    task = ComparisonTask(id="common", question="common supply?", field_ids=["a", "b"])
    item = derived_item(task, [source("a", 4, 36), source("b", 4.5, 36)], make_finding())
    assert item.status == "supported"
    assert "4.5–36 V" in item.conclusion
    assert item.evidence_ids == ["a:c1", "b:c1"]
    assert item.document_ids == ["a", "b"]


@pytest.mark.parametrize("change", ["forged_number", "foreign_id", "unit", "scope"])
def test_invalid_or_incompatible_operands_do_not_produce_supported_conclusion(change):
    finding = make_finding()
    if change == "forged_number":
        finding.intervals[0].lower.value = "1"
    elif change == "foreign_id":
        finding.intervals[0].lower.item_id = "c"
    elif change == "unit":
        finding.intervals[0].unit = "mV"
    else:
        finding.intervals[0].scope = "absolute maximum"
    task = ComparisonTask(id="common", question="q", field_ids=["a", "b"])
    item = derived_item(task, [source("a", 4, 36), source("b", 4.5, 36)], finding)
    assert item.status == "ambiguous" and not item.evidence_ids


def test_empty_intersection_and_unconfirmed_premise():
    finding = make_finding([interval("a", 1, 2), interval("b", 3, 4)])
    sources = {"a": source("a", 1, 2), "b": source("b", 3, 4)}
    assert "没有共同交集" in intersection(finding.intervals, sources)
    sources["b"].status = "ambiguous"
    task = ComparisonTask(id="common", question="q", field_ids=["a", "b"])
    assert derived_item(task, list(sources.values()), finding).status == "ambiguous"


@pytest.mark.parametrize(
    "question",
    [
        "intersection of operating ranges",
        "What single-supply voltage interval is common to both recommended operating ranges?",
        "common operating range",
    ],
)
def test_explicit_min_max_intersection_needs_no_model_to_transcribe_operands(question):
    sources = []
    for doc, low in [("a", "4"), ("b", "4.5")]:
        for role, value in [("minimum", low), ("maximum", "36")]:
            sources.append(
                Item(
                    id=f"{doc}:{role}",
                    target=doc,
                    document_ids=[doc],
                    question=f"{role} recommended single supply, not absolute maximum ratings",
                    status="supported",
                    fact=f"{value} V ({role})",
                    conditions=["Single supply"],
                    evidence_ids=[doc + ":c"],
                )
            )
    task = ComparisonTask(
        id="intersection",
        question=question,
        field_ids=[i.id for i in sources],
    )
    finding = direct_intersection(task, sources)
    assert finding is not None
    assert "4.5–36 V" in derived_item(task, sources, finding).conclusion
    sources[-1].conditions = ["TA=85 °C"]
    assert direct_intersection(task, sources) is None


def test_direct_interval_keeps_unicode_negative_sign():
    sources = [source("a", "−40", 85), source("b", "−20", 125)]
    task = ComparisonTask(id="overlap", question="range overlap", field_ids=["a", "b"])
    finding = direct_intersection(task, sources)
    assert finding is not None
    assert "-20–85 V" in derived_item(task, sources, finding).conclusion


def threshold_case():
    sources = [
        Item(
            id=ident,
            target=doc,
            document_ids=[doc],
            question="supply",
            status="supported",
            fact=fact,
            evidence_ids=[ident + ":chunk"],
        )
        for ident, doc, fact in [
            ("a_min", "TMP117", "1.8 V"),
            ("a_max", "TMP117", "5.5 V"),
            ("b_min", "24LC256", "2.5 V"),
            ("b_max", "24LC256", "5.5 V"),
        ]
    ]
    task = ComparisonTask(
        id="at2v",
        question="Which model operates at 2.0 V?",
        field_ids=[item.id for item in sources],
    )
    finding = DerivedFinding(
        task_id="at2v",
        status="supported",
        operation="qualitative",
        source_item_ids=["a_min", "a_max", "b_min"],
        conclusion="TMP117 fits; 24LC256 does not because 2.0 V is below its 2.5 V minimum.",
        conditions=[],
    )
    return task, sources, finding


def test_threshold_rejection_needs_lower_bound_but_not_irrelevant_upper_bound():
    task, sources, finding = threshold_case()
    result = derived_item(task, sources, finding)
    assert result.status == "supported"
    assert result.evidence_ids == ["a_min:chunk", "a_max:chunk", "b_min:chunk"]


@pytest.mark.parametrize("refs", [[], ["a_min", "a_max"], ["a_min", "foreign"]])
def test_selective_citations_still_require_known_sources_and_all_compared_targets(refs):
    task, sources, finding = threshold_case()
    finding.source_item_ids = refs
    assert derived_item(task, sources, finding).status != "supported"


def test_selected_unverified_premise_does_not_become_supported():
    task, sources, finding = threshold_case()
    sources[2].status = "ambiguous"
    assert derived_item(task, sources, finding).status == "ambiguous"


def test_interval_intersection_still_requires_citing_every_bound():
    task, sources, finding = threshold_case()
    finding.operation = "interval_intersection"
    finding.intervals = [
        IntervalOperand.model_validate(
            {
                "lower": {"item_id": f"{doc}_min", "value": low, "quote": f"{low} V"},
                "upper": {"item_id": f"{doc}_max", "value": "5.5", "quote": "5.5 V"},
                "unit": "V",
                "scope": "operating supply",
            }
        )
        for doc, low in [("a", "1.8"), ("b", "2.5")]
    ]
    # 即使两个目标都已有引用，交集也不能省略任一端点的来源。
    assert derived_item(task, sources, finding).status == "ambiguous"


@pytest.mark.parametrize("same_document", [False, True])
def test_intersection_cannot_mix_bounds_between_different_targets(same_document):
    finding = make_finding()
    finding.intervals[0].upper.item_id = "b"
    finding.intervals[0].upper.quote = "4.5–36 V"
    finding.intervals[1].upper.item_id = "a"
    finding.intervals[1].upper.quote = "4–36 V"
    task = ComparisonTask(id="common", question="common range", field_ids=["a", "b"])
    sources = [source("a", 4, 36), source("b", 4.5, 36)]
    if same_document:
        sources[1].document_ids = ["a"]
    result = derived_item(task, sources, finding)
    assert result.status == "ambiguous"


def test_absolute_ratings_in_question_cannot_be_used_as_recommended_operating_range():
    sources = [source("a", 4, 36), source("b", 4.5, 36)]
    sources[1].question = "Absolute maximum supply voltage"
    task = ComparisonTask(id="common", question="common operating range", field_ids=["a", "b"])
    assert direct_intersection(task, sources) is None
    assert derived_item(task, sources, make_finding()).status == "ambiguous"


@pytest.mark.parametrize(
    "question",
    [
        "recommended supply, Exclude absolute maximum ratings",
        "supply limits excluding absolute maximum ratings",
        "operating supply other than absolute maximum ratings",
        "供电范围，排除绝对最大额定值",
        "工作电压，剔除绝对最大值",
    ],
)
def test_negative_absolute_maximum_phrases_resolve_to_operating(question):
    # M03 回归：题干写“Exclude absolute maximum ratings”时四端点均应识别为 operating，
    # 直接求交不应因 mixed 误拦；真正混用（无否定前缀）仍然必须拒绝。
    sources = []
    for doc, low in [("a", "4"), ("b", "4.5")]:
        for role, value in [("minimum", low), ("maximum", "36")]:
            sources.append(
                Item(
                    id=f"{doc}:{role}",
                    target=doc,
                    document_ids=[doc],
                    question=f"{role} {question}",
                    status="supported",
                    fact=f"{value} V ({role})",
                    conditions=["Single supply"],
                    evidence_ids=[doc + ":c"],
                )
            )
    task = ComparisonTask(
        id="intersection",
        question="common operating range",
        field_ids=[i.id for i in sources],
    )
    finding = direct_intersection(task, sources)
    assert finding is not None
    assert "4.5–36 V" in derived_item(task, sources, finding).conclusion


def test_unnegated_mixed_scope_is_still_rejected():
    sources = [source("a", 4, 36)]
    sources[0].question = "recommended supply; absolute maximum 36 V"
    task = ComparisonTask(id="common", question="common operating range", field_ids=["a"])
    assert direct_intersection(task, sources) is None
