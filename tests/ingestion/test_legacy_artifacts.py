import json

from datasheet_agent.ingestion.legacy import _structured_artifacts


def test_structured_artifacts_missing_returns_none(tmp_path):
    parse = tmp_path / "parse"
    parse.mkdir()
    assert _structured_artifacts(parse) == (None, None)


def test_structured_artifacts_invalid_json_returns_none(tmp_path):
    parse = tmp_path / "parse"
    parse.mkdir()
    (parse / "middle_json.json").write_text("{}", encoding="utf-8")
    (parse / "structured_content.json").write_text("{bad", encoding="utf-8")
    assert _structured_artifacts(parse) == (None, None)


def test_structured_artifacts_requires_pages(tmp_path):
    parse = tmp_path / "parse"
    parse.mkdir()
    (parse / "middle_json.json").write_text("{}", encoding="utf-8")
    (parse / "structured_content.json").write_text(json.dumps({"blocks": []}), encoding="utf-8")
    assert _structured_artifacts(parse) == (None, None)


def test_structured_artifacts_accepts_valid_pair(tmp_path):
    parse = tmp_path / "parse"
    parse.mkdir()
    (parse / "middle_json.json").write_text("{}", encoding="utf-8")
    (parse / "structured_content.json").write_text(
        json.dumps({"pages": [{"page_idx": 0, "blocks": []}]}), encoding="utf-8"
    )
    middle, structured = _structured_artifacts(parse)
    assert middle is not None and structured is not None
    assert middle.name == "middle_json.json"
    assert structured.name == "structured_content.json"
