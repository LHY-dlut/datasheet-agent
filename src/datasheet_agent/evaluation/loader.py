from pathlib import Path
from typing import Any

import yaml

from datasheet_agent.evaluation.models import GoldenDataset


def load_golden_dataset(path: Path) -> GoldenDataset:
    raw: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    return GoldenDataset.model_validate(raw)
