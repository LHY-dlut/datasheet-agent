import copy

import pytest

from datasheet_agent.evaluation.internal_split import reviewed_case, split_manual_cases


def manual(sha="a" * 64, model="M1", answer="one", path="manual.pdf"):
    return {
        "attachment_path": f"answer_artifacts/documents/{sha}/{path}",
        "sources": [{"brand_style": model}],
        "answer": answer,
        "原文引用": ["reference only"],
    }


def parent(*manuals, name="q001"):
    return {
        "question_id": name,
        "question": "If input, report VIH; if output, report VOH.",
        "answer": "cross-manual summary",
        "document_answers": list(manuals),
    }


def test_each_child_has_one_source_and_only_its_reference_without_mutating_parent():
    records = [parent(manual(), manual("b" * 64, "M2", "two", "manual.docx"))]
    saved = copy.deepcopy(records)
    result = split_manual_cases(records, "source")
    assert records == saved
    assert result["metadata"]["child_count"] == 2
    assert [c["gold_answer"] for c in result["cases"]] == ["one", "two"]
    for child in result["cases"]:
        assert child["question"].endswith(records[0]["question"])
        assert "reference only" not in child["question"]
        assert "cross-manual summary" not in child["gold_answer"]
        assert child["review_status"] == "candidate"
        assert child["expected_response"] == "needs_review"


def test_same_pdf_multiple_models_and_names_is_one_child_with_all_models():
    result = split_manual_cases([parent(manual(), manual(model="M2", path="alias.pdf"))], "s")
    child = result["cases"][0]
    assert result["metadata"]["child_count"] == 1
    assert child["target_models"] == ["M1", "M2"]
    assert "M1、M2" in child["question"]
    assert len(child["attachment_paths"]) == 2


def test_same_manual_in_different_parents_keeps_task_identity():
    result = split_manual_cases([parent(manual()), parent(manual(), name="q002")], "s")
    assert result["metadata"]["unique_manuals"] == 1
    assert len({c["child_id"] for c in result["cases"]}) == 2


def test_scoping_removes_parent_routing_without_changing_reference_or_branches():
    row = parent(manual(model="ALT"))
    row["question"] = (
        "器件代码为123456789012，Device ORIGINAL. If input, query VIH; else query VOH."
    )
    edit = {"old": "Device ORIGINAL.", "new": "", "reason": "scope to target metadata"}
    output = split_manual_cases([row], "s", {"q001": [edit]})
    question = output["cases"][0]["question"]
    assert "ORIGINAL" not in question and "123456789012" not in question
    assert "ALT" in question and "If input, query VIH; else query VOH." in question
    assert output["parents"][0]["original_question"] == row["question"]
    assert output["cases"][0]["gold_answer"] == "one"
    assert output["cases"][0]["review_status"] == "candidate"
    with pytest.raises(ValueError, match="scope edit"):
        split_manual_cases([row], "s", {"q001": [{**edit, "old": "does not exist"}]})


def test_conflicting_same_file_answers_require_review_not_silent_merge():
    with pytest.raises(ValueError, match="conflicting"):
        split_manual_cases([parent(manual(), manual(answer="different"))], "s")


def test_missing_reference_stays_in_denominator_and_is_flagged():
    row = parent(manual())
    row["document_answers"][0]["原文引用"] = []
    result = split_manual_cases([row], "s")
    assert result["metadata"]["child_count"] == 1
    assert "reference_quotes_missing" in result["cases"][0]["review_flags"]
    assert result["cases"][0]["reference_quotes"] == []


@pytest.mark.parametrize("review_status", ["ai_verified", "human_verified"])
def test_approval_requires_explicit_question_and_reuses_per_manual_gold(review_status):
    child = split_manual_cases([parent(manual())], "s")["cases"][0]
    with pytest.raises(ValueError, match="question"):
        reviewed_case(child, {})
    review = {
        "question": "For M1, what is VIH?",
        "category": "pinout",
        "expected_response": "answer",
        "review_status": review_status,
        "reviewed_by": "test reviewer",
        "reviewed_at": "2026-12-08",
        "notes": "fixture",
    }
    case = reviewed_case(child, review)
    assert case.gold_answer == "one"
    assert "reference only" not in case.question
    assert case.document_id.startswith("legacy:internal_")
    assert case.source_review.status.value == review_status
    missing_kind = {key: value for key, value in review.items() if key != "review_status"}
    with pytest.raises(ValueError, match="review requires review_status"):
        reviewed_case(child, missing_kind)
    with pytest.raises(ValueError, match="explicitly identify AI or human"):
        reviewed_case(child, {**review, "review_status": "candidate"})


@pytest.mark.parametrize("change", ["duplicate_parent", "missing_answer", "invalid_path"])
def test_invalid_source_is_rejected(change):
    records = [parent(manual())]
    if change == "duplicate_parent":
        records *= 2
    elif change == "missing_answer":
        records[0]["document_answers"][0]["answer"] = ""
    else:
        records[0]["document_answers"][0]["attachment_path"] = "wrong/manual.pdf"
    with pytest.raises(ValueError):
        split_manual_cases(records, "s")
