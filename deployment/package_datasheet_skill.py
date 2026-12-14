"""把项目Skill打包成可复制到公司Harness的单目录ZIP；不打包配置或凭据。"""

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/datasheet-reader"


def package(output):
    files = [
        p
        for p in sorted(SKILL.rglob("*"))
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    ]
    assert (SKILL / "SKILL.md") in files
    assert all(p.suffix in {".md", ".py", ".json", ".yaml"} for p in files)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "x", zipfile.ZIP_DEFLATED) as archive:
        for file in files:
            info = zipfile.ZipInfo(
                "datasheet-reader/" + file.relative_to(SKILL).as_posix(),
                date_time=(2026, 12, 10, 0, 0, 0),
            )
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, file.read_bytes())
    return {
        "file": str(output.resolve()),
        "files": len(files),
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(package(args.output), ensure_ascii=False, indent=2))
