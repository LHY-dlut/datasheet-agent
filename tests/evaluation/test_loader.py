from pathlib import Path

import pytest

from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import DataSource, Difficulty, ReviewStatus


@pytest.mark.skipif(
    not (Path(__file__).parents[2] / "dataset/golden/eval_golden.yaml").is_file(),
    reason="历史34题金标未随当前仓库发布；不生成替代文件冒充历史数据",
)
def test_repository_golden_dataset_loads() -> None:
    path = Path(__file__).parents[2] / "dataset" / "golden" / "eval_golden.yaml"
    dataset = load_golden_dataset(path)

    assert 30 <= len(dataset.cases) <= 40
    # id=16 was disabled (runnable=false) to retire its end-to-end question; its
    # retrieval requirements still feed the atomic benchmark.  Two cases are now
    # non-runnable out of 34.
    assert sum(case.runnable for case in dataset.cases) == 32
    assert {case.difficulty for case in dataset.cases} == set(Difficulty)
    assert {case.data_source for case in dataset.cases} == set(DataSource)
    page_counts = {case.datasheet_name: case.document_page_count for case in dataset.cases}
    assert sum(count for count in page_counts.values() if count is not None) == 652

    case_45 = next(case for case in dataset.cases if case.id == 45)
    assert case_45.difficulty is Difficulty.HARD
    assert case_45.data_source is DataSource.GENERATED
    assert case_45.document_page_count == 18
    assert case_45.source_review.status is ReviewStatus.HUMAN_VERIFIED
    assert {value.value for group in case_45.answer_values for value in group.values} == {"1085"}

    docx_cases = [
        case for case in dataset.cases if case.datasheet_name.startswith("Spec20260727005")
    ]
    assert {case.document_page_count for case in docx_cases} == {15}


def test_published_external90_golden_dataset_loads() -> None:
    path = Path(__file__).parents[2] / "dataset/external/datasheet-rag/eval_golden.yaml"
    dataset = load_golden_dataset(path)
    cases = [case for case in dataset.cases if case.split.value == "test" and case.runnable]
    assert len(cases) == 90
    assert len({case.id for case in cases}) == 90
    assert len({case.datasheet_name for case in cases}) == 37
