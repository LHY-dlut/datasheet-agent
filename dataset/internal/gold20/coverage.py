"""离线展示原题→逐册候选→实际结果覆盖；没有报告时明确显示未评测。"""

from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
from typing import Any

import yaml

from datasheet_agent.evaluation.internal_split import source_digest


def render(candidates: dict[str, Any], report: dict[str, Any]) -> str:
    expected = {row["child_id"] for row in candidates["cases"]}
    results = {}
    for row in report.get("cases", []):
        identity = row["child_id"]
        if identity not in expected or identity in results:
            raise ValueError("report contains unknown or duplicate child IDs")
        results[identity] = row
    if report and report.get("source_sha256") != candidates["metadata"]["source_sha256"]:
        raise ValueError("report uses a different source dataset")
    children = {row["child_id"]: row for row in candidates["cases"]}
    lines = []
    for parent in candidates["parents"]:
        rows = [results.get(identity, {}) for identity in parent["child_ids"]]
        executed = sum(bool(row.get("answer")) for row in rows)
        passed = sum((row.get("judge") or {}).get("verdict") == "pass" for row in rows)
        partial = sum((row.get("judge") or {}).get("verdict") == "partial" for row in rows)
        failed = sum((row.get("judge") or {}).get("verdict") == "fail" for row in rows)
        technical = sum(
            bool(row.get("agent_error") or row.get("judge_error"))
            and row.get("source_state") == "ready"
            for row in rows
        )
        detail = []
        for identity in parent["child_ids"]:
            child = children[identity]
            row = results.get(identity, {})
            status = (row.get("judge") or {}).get("verdict")
            if status is None:
                status = (
                    ("调用失败" if row.get("source_state") == "ready" else "未执行")
                    if row
                    else "未评测"
                )
            detail.append(
                "<li>"
                + html.escape(
                    f"{identity} | "
                    f"{'、'.join(child['target_models']) or child['file_name']} | {status}"
                )
                + "</li>"
            )
        cells = [
            html.escape(parent["parent_id"]),
            str(len(rows)),
            str(executed),
            str(passed),
            str(partial),
            str(failed),
            str(technical),
            "<details><summary>逐册状态</summary><ul>" + "".join(detail) + "</ul></details>",
        ]
        lines.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
    state = (
        "已有实际评测报告，按本次报告统计"
        if report
        else "尚未评测；下表的0表示没有模型结果，不表示回答错误或零风险"
    )
    return (
        '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<link rel="icon" href="data:,">'
        "<title>内部逐册题集覆盖</title><style>body{font:15px/1.7 system-ui;margin:30px;color:#234}"
        "table{border-collapse:collapse;width:100%}"
        "td,th{padding:9px;border:1px solid #ccd;text-align:left}"
        "th{background:#eaf2ef}.scroll{overflow:auto}</style><h1>内部gold20逐册覆盖</h1>"
        f"<p>{len(candidates['parents'])}道父题，{len(children)}个逐册候选。{state}。</p>"
        "<p>每父题保留独立分母；逐册查证覆盖与多册比较/合成正确性分别验收。"
        "候选尚需题干、参考答案及原件审核，不能把生成候选当作已建立可信金标。</p>"
        '<div class="scroll"><table><thead><tr>'
        + "".join(
            f"<th>{text}</th>"
            for text in [
                "父题",
                "预期子题",
                "有答案",
                "pass",
                "partial",
                "fail",
                "技术失败",
                "子题映射",
            ]
        )
        + "</tr></thead><tbody>"
        + "".join(lines)
        + "</tbody></table></div></html>"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--candidates", type=Path, default=Path(__file__).with_name("manual_candidates.yaml")
    )
    parser.add_argument("--report", type=Path)
    parser.add_argument("--output", type=Path, default=Path("runtime/internal75-coverage.html"))
    args = parser.parse_args()
    raw = args.candidates.read_bytes()
    candidates = yaml.safe_load(raw)
    report = json.loads(args.report.read_text(encoding="utf-8")) if args.report else {}
    # 原始父集相同，子题范围/规则仍可能变动；不能把旧结果悄悄挂到新版题干上。
    if args.report and report.get("candidate_sha256") != source_digest(raw):
        raise ValueError("report uses a different or unrecorded candidate snapshot")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render(candidates, report), encoding="utf-8")
    print(args.output)


if __name__ == "__main__":
    main()
