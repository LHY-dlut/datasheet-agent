#!/usr/bin/env python3
"""把 langfuse_dataset.csv 中的 material_codes 与 query 合成为题目，
并按 dataset/题目模板.csv 的表头（题目,答案,文档,原文）导出。

合成规则：
    题目 = "器件代码为<material_codes>，<query>\\n"

答案/文档/原文 从 expectedOutput（轨迹执行结果）派生：
    答案   = 各物料代码对应的 conclusion（失败时用 notes）
    文档   = 各物料代码对应的手册名（优先取黄金集映射，其次从摘要中的手册名提取）
    原文   = 各物料代码对应的 abstract 摘要（原文摘要）

用法:
    python dataset/traj/build_langfuse_questions.py [输入csv] [输出csv]
"""

import csv
import json
import re
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_SRC = Path(__file__).resolve().parent / "langfuse_dataset.csv"
DEFAULT_DST = Path(__file__).resolve().parent / "langfuse_questions.csv"

DATASHEET_DIR = BASE_DIR / "dataset" / "datasheets"
GOLDEN_PATH = BASE_DIR / "dataset" / "golden" / "eval_golden.yaml"
FIELDNAMES = ["题目", "答案", "文档", "原文"]

# 摘要中引用手册 Markdown 文件名的形式，如 201308127388809.md
MD_NAME_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9_\-\.]{3,})\.md\b")
# 手册命名规律：Spec/SPEC/SPT/NewItemSSCM/FTS 等前缀 + 数字，或长数字串
DOC_NAME_PATTERNS = (
    re.compile(r"^(?:Spec|SPEC|SPT|NewItemSSCM|FDS)\d{6,}", re.IGNORECASE),
    re.compile(r"^\d{10,}$"),
)


def load_golden_mapping() -> dict[str, str]:
    """material_code -> datasheet_name（来自黄金集，缺失时为空）。"""
    if not GOLDEN_PATH.exists():
        return {}
    try:
        import yaml
    except ImportError:  # pragma: no cover - 环境缺少 yaml 时忽略
        return {}
    data = yaml.safe_load(GOLDEN_PATH.read_text(encoding="utf-8")) or {}
    mapping: dict[str, str] = {}
    for case in data.get("cases") or []:
        code = case.get("material_code")
        name = case.get("datasheet_name")
        if code and name:
            mapping[str(code)] = str(name)
    return mapping


def local_datasheet_file(name: str) -> str:
    """手册名 -> 本地文件（优先 pdf，其次 docx）；不存在时返回手册名本身。"""
    folder = DATASHEET_DIR / name
    for ext in (".pdf", ".docx"):
        if (folder / f"{name}{ext}").exists():
            return f"{name}{ext}"
    return name


def extract_datasheet_names(text: str, known: set[str]) -> list[str]:
    """从摘要文本中提取手册名。

    仅保留与本地手册目录同名，或符合仓库内手册命名规律的条目，
    过滤掉型号名（如 BSS138LT1-D）之类的噪声。
    """
    found: list[str] = []
    for raw in MD_NAME_RE.findall(text):
        name = raw.strip()
        if not name or name in found:
            continue
        if name in known or any(p.match(name) for p in DOC_NAME_PATTERNS):
            found.append(name)
    return found


def build_rows(src: Path) -> list[dict[str, str]]:
    golden_map = load_golden_mapping()
    known_names = {p.name for p in DATASHEET_DIR.iterdir() if p.is_dir()} if DATASHEET_DIR.exists() else set()

    rows: list[dict[str, str]] = []
    with src.open(encoding="utf-8-sig", newline="") as f:
        for item in csv.DictReader(f):
            codes = [c for c in (item.get("material_codes") or "").split(";") if c]
            query = (item.get("query") or "").strip()
            question = f"器件代码为{item.get('material_codes') or ''}，{query}\n"

            answers: list[str] = []
            docs: list[str] = []
            sources: list[str] = []

            try:
                payload = json.loads(item.get("expectedOutput") or "{}")
            except json.JSONDecodeError:
                payload = {}

            for summary in payload.get("summaries") or []:
                code = str(summary.get("material_code") or "")
                sub = summary.get("subagent_output") or {}
                abstract = [str(a).strip() for a in (sub.get("abstract") or []) if str(a).strip()]
                conclusion = str(sub.get("conclusion") or "").strip()
                notes = str(summary.get("notes") or "").strip()

                if summary.get("status") == "success":
                    answer = conclusion or "\n".join(abstract)
                else:
                    answer = notes or "执行失败，未产出结论"
                answers.append(f"{code}：{answer}" if code else answer)

                names: list[str] = []
                if code and code in golden_map:
                    names.append(golden_map[code])
                for name in extract_datasheet_names(json.dumps(sub, ensure_ascii=False), known_names):
                    if name not in names:
                        names.append(name)
                docs.extend(local_datasheet_file(n) for n in names)

                if abstract:
                    sources.append("原文摘要：\n" + "\n".join(abstract))

            rows.append(
                {
                    "题目": question,
                    "答案": "\n".join(a for a in answers if a),
                    "文档": "；".join(dict.fromkeys(docs)),
                    "原文": "\n\n".join(sources),
                }
            )
    return rows


def main() -> None:
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_SRC
    dst = Path(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_DST

    rows = build_rows(src)
    with dst.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)

    with_doc = sum(1 for r in rows if r["文档"])
    print(f"完成: 共 {len(rows)} 条 -> {dst}（含手册名 {with_doc} 条）")


if __name__ == "__main__":
    main()
