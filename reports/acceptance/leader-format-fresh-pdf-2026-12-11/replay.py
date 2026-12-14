"""固定历史查证结果，仅回放程序渲染，不启动Agent、Judge或网络请求。"""

import hashlib
import json
import subprocess
import types
from pathlib import Path

from datasheet_agent.agent.review_models import ReviewResponse
from datasheet_agent.agent.review_synthesis import render_comparison

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
SOURCE = ROOT / "reports/agent/workflow-convergence-2026-12-09"


def digest(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def main():
    old_source = subprocess.check_output(
        ["git", "show", "8a0594c:src/datasheet_agent/agent/review_synthesis.py"], cwd=ROOT
    ).decode("utf-8")
    old = types.ModuleType("frozen_project_renderer")
    exec(compile(old_source, "git:8a0594c/review_synthesis.py", "exec"), old.__dict__)
    inputs = json.loads((SOURCE / "input.json").read_text(encoding="utf-8"))
    qdocs = json.loads((SOURCE / "q017-input.json").read_text(encoding="utf-8"))["cases"][0][
        "documents"
    ]
    results, examples = [], []
    for case in [f"M{i:02}" for i in range(1, 13)] + ["q017"]:
        path = SOURCE / "raw/after" / (case + ".json")
        raw = path.read_bytes()
        result = json.loads(raw)
        response = ReviewResponse.model_validate(result["response"])
        before_data = response.model_dump(exclude={"answer"})
        files = {entry.document_id: entry.file_name for entry in response.evidence}
        docs = (
            qdocs
            if case == "q017"
            else [
                {
                    "document_id": doc["document_id"],
                    "file_name": files.get(doc["document_id"], ""),
                    "sources": [{"brand_style": name, "brand_name": ""}],
                }
                for name, doc in inputs["documents"].items()
            ]
        )
        before = old.render_comparison(response.items, response.evidence, response.warnings)
        after = render_comparison(
            response.items, response.evidence, response.warnings, documents=docs
        )
        assert before_data == response.model_dump(exclude={"answer"})
        assert all(item.question in after for item in response.items)
        assert all(warning in after for warning in response.warnings)
        assert all(
            set(item.evidence_ids) <= {e.id for e in response.evidence} for item in response.items
        )
        row = {
            "case": case,
            "input_sha256": hashlib.sha256(raw).hexdigest(),
            "structured_payload_sha256": digest(before_data),
            "items": len(response.items),
            "evidence": len(response.evidence),
            "service_status_preserved": response.status,
            "structured_payload_unchanged": True,
            "before_sections": [s for s in before.splitlines() if s.startswith("##")],
            "after_sections": [s for s in after.splitlines() if s.startswith("##")],
        }
        results.append(row)
        examples.append(f"## {case}\n\n### 修改前\n\n{before}\n\n### 修改后\n\n{after}")
    summary = {
        "run_type": "offline_renderer_replay",
        "before_renderer": "8a0594c",
        "agent_calls": 0,
        "judge_calls": 0,
        "cases": results,
        "limitations": [
            "复用历史多册12题及q017的Item/Evidence，不是重新查证或新Judge评分。",
            "历史未保存厂家时明确标未知，不从常识或文件名补造厂家。",
            "复杂单册12题是普通Chat文本，未伪造Item用于本渲染器对照。",
        ],
    }
    (OUT / "replay.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "replay-examples.md").write_text(
        "# 冻结事实的格式回放\n\n只检查展示和结构保真，不代表回答质量提升。\n\n"
        + "\n\n".join(examples),
        encoding="utf-8",
    )
    print(f"{len(results)} cases replayed; structured results preserved; Agent/Judge calls 0")


if __name__ == "__main__":
    main()
