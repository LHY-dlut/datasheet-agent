"""leader模板的固定事实回放；所有值均为格式样例，不是新模型评测。"""

import pytest

from datasheet_agent.agent.review_models import Evidence, Item
from datasheet_agent.agent.review_synthesis import render_comparison


def fixture():
    docs = [
        {
            "document_id": key,
            "file_name": key + ".pdf",
            "sources": [
                {"brand_name": brand, "brand_style": model},
            ],
        }
        for key, brand, model in [("a", "甲厂", "ABC123A"), ("b", "乙厂", "ABC123B")]
    ]
    rows = []
    refs = []
    for key, model in [("a", "ABC123A"), ("b", "ABC123B")]:
        for question, fact in [("供电电压", "2.7～5.5 V"), ("最高工作温度", "85 ℃")]:
            ident = key + question
            rows.append(
                Item(
                    id=ident,
                    target=model,
                    document_ids=[key],
                    question=question,
                    status="supported",
                    fact=fact,
                    conditions=["规定工作条件"],
                    evidence_ids=[ident],
                )
            )
            refs.append(
                Evidence(
                    id=ident,
                    document_id=key,
                    file_name=key + ".pdf",
                    chunk_id="chunk-" + ident,
                    page=4,
                    quote="仅格式样例",
                )
            )
    return docs, rows, refs


def render(rows, refs, docs):
    return render_comparison(rows, refs, [], documents=docs)


def test_common_and_different_values_follow_template_without_repeating_common_value():
    docs, rows, refs = fixture()
    rows[-1].fact = "125 ℃"
    text = render(rows, refs, docs)
    assert "共同结论" in text and "差异项" in text and "差异点" in text
    assert "甲厂 ABC123A" in text and "乙厂 ABC123B" in text
    assert text.count("2.7～5.5 V") == 1
    assert "85 ℃" in text and "125 ℃" in text
    assert "规定工作条件" in text and "第 4 页" in text


def test_all_common_values_are_merged_once():
    docs, rows, refs = fixture()
    text = render(rows, refs, docs)
    assert "共同结论" in text and "一致" in text
    assert "差异项" not in text
    assert text.count("2.7～5.5 V") == 1 and text.count("85 ℃") == 1


@pytest.mark.parametrize("change", ["condition", "unit", "qualifier"])
def test_different_conditions_units_or_value_types_cannot_be_asserted_equal_or_different(change):
    docs, rows, refs = fixture()
    rows = [rows[0], rows[2]]
    if change == "condition":
        rows[1].conditions = ["不同工作条件"]
    elif change == "unit":
        rows[1].fact = "2700～5500 mV"
    else:
        rows[0].fact = "Typ 3.3 V"
        rows[1].fact = "Max 3.3 V"
    text = render(rows, refs, docs)
    assert "不可直接比较" in text and "差异点" not in text
    assert all(row.fact in text for row in rows)


@pytest.mark.parametrize("status", ["not_found", "failed", "ambiguous", "not_applicable"])
def test_missing_and_failed_items_are_visible_and_never_filled_with_zero(status):
    docs, rows, refs = fixture()
    rows = [rows[0], rows[2]]
    rows[1] = rows[1].model_copy(
        update={
            "status": status,
            "fact": "",
            "conclusion": "原始原因",
            "conditions": [],
            "evidence_ids": [],
        }
    )
    text = render(rows, refs, docs)
    assert "原始原因" in text and "乙厂 ABC123B" in text
    assert "未完成" in text or "不适用" in text
    assert "0 V" not in text


def test_unknown_manufacturer_or_model_is_explicit_without_guessing_from_filename():
    docs, rows, refs = fixture()
    docs[0]["sources"][0]["brand_name"] = ""
    text = render(rows[:1], refs, docs)
    assert "厂家未注明" in text and "ABC123A" in text
    docs[0]["sources"] = []
    rows[0].target = docs[0]["file_name"]
    text = render(rows[:1], refs, docs)
    assert "型号未确认" in text and "a.pdf" in text


def test_no_page_uses_actual_section_and_chunk_without_fabricated_page():
    docs, rows, refs = fixture()
    refs[0].page = None
    refs[0].section = "Electrical characteristics"
    text = render(rows[:1], refs, docs)
    assert "Electrical characteristics" in text and refs[0].chunk_id in text
    assert "第 4 页" not in text


def test_document_metadata_manufacturer_and_mpn_are_used_when_srm_sources_are_absent():
    docs, rows, refs = fixture()
    docs[0].update(sources=[], manufacturer="甲厂", mpn=["ABC123A"])
    assert "甲厂 ABC123A" in render(rows[:1], refs, docs)


def test_same_filename_and_page_do_not_collapse_distinct_document_sources():
    docs, rows, refs = fixture()
    rows = [rows[0], rows[2]]
    refs[0].file_name = refs[2].file_name = "manual.pdf"
    text = render(rows, refs, docs)
    assert "manual.pdf，第 4 页（a）" in text
    assert "manual.pdf，第 4 页（b）" in text
