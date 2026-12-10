"""从实际FastAPI模型生成Skill REST快照；不启动lifespan或访问数据库。"""

import argparse
import hashlib
import json
from pathlib import Path

from datasheet_agent.config import Settings
from datasheet_agent.main import create_app

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / ".agents/skills/datasheet-reader/references/openapi.json"
PATHS = {
    "/health/live",
    "/health/ready",
    "/v1/components/{component_code}/documents",
    "/v1/srm/documents:ingest",
    "/v1/documents",
    "/v1/documents/{document_id}",
    "/v1/search",
    "/v1/search:batch",
    "/v1/evidence/{chunk_id}",
    "/v1/documents/{document_id}/outline",
    "/v1/documents/{document_id}/sections:read",
    "/v1/parameter-profiles",
    "/v1/parameter-extractions",
    "/v1/parameter-extractions/{job_id}",
    "/v1/documents/{document_id}/parameters",
    "/v1/parameters:compare",
    "/v1/ask",
}


def render():
    original = create_app(Settings(_env_file=None, environment="test"), mount_mcp=False).openapi()
    paths = {key: value for key, value in original["paths"].items() if key in PATHS}
    assert set(paths) == PATHS
    schemas = original["components"]["schemas"]
    found = set()

    def refs(node):
        if isinstance(node, dict):
            ref = node.get("$ref", "")
            if ref.startswith("#/components/schemas/"):
                name = ref.split("/")[-1]
                if name not in found:
                    found.add(name)
                    refs(schemas[name])
            for value in node.values():
                refs(value)
        elif isinstance(node, list):
            for value in node:
                refs(value)

    refs(paths)
    payload = {
        "openapi": original["openapi"],
        "info": original["info"],
        "paths": paths,
        "components": {"schemas": {key: schemas[key] for key in sorted(found)}},
    }
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = render()
    if args.check:
        if not DEST.exists() or DEST.read_text(encoding="utf8") != text:
            parser.exit(1, "Skill OpenAPI过期，请重新导出\n")
    else:
        DEST.write_text(text, encoding="utf8", newline="\n")
    print("Skill OpenAPI verified", hashlib.sha256(text.encode()).hexdigest())
