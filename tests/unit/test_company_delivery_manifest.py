"""交付清理不能漏掉新系统依赖和正式验收，也不能带入个人材料和认证文件。"""

import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[2] / "deployment/curate_company_delivery.py"
spec = importlib.util.spec_from_file_location("company_delivery", path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.mark.parametrize(
    "name,group",
    [
        ("Dockerfile", "core"),
        ("README.md", "docs"),
        ("src/datasheet_agent/normalization/pdf_columns.py", "core"),
        ("src/datasheet_agent/agent/source_policy.py", "agent"),
        ("deployment/evaluate_workflow_case.py", "evaluation"),
        ("reports/acceptance/company-release-2026-12-11/README.md", "evaluation"),
        (".env", None),
        ("gpt_api.txt", None),
        ("local-notes/internship/summary.md", None),
        ("reports/agent/old-debug.json", None),
        ("reports/acceptance/company-release-2026-12-11/.env", None),
        ("reports/acceptance/company-release-2026-12-11/manual.pdf", None),
    ],
)
def test_delivery_groups_include_runtime_requirements_and_only_final_report(name, group):
    assert module.group_for(name) == group
