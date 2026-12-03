from pathlib import Path

from datasheet_agent.evaluation.loader import load_golden_dataset
from datasheet_agent.evaluation.models import DataSource, ReviewStatus


def test_repository_golden_dataset_loads() -> None:
    root = Path(__file__).resolve().parents[2] / "dataset/eval_20"
    qids = []
    for filename, expected in (("single_manual_3", 3), ("multi_manual_17", 17)):
        dataset = load_golden_dataset(root / f"{filename}.eval_golden.yaml")
        assert len(dataset.cases) == expected
        for case in dataset.cases:
            meta = dataset.metadata["cases"][str(case.id)]
            qids.append(meta["question_id"])
            assert case.runnable and case.evidence
            assert case.data_source is DataSource.TRAJECTORY
            assert case.source_review.status is ReviewStatus.AI_VERIFIED
            assert len(meta["document_ids"]) == meta["manual_count"]
            if expected == 3:
                assert meta["manual_count"] == 1
            else:
                assert meta["manual_count"] > 1
    assert sorted(qids) == [f"q{i:03d}" for i in range(1, 21)]
