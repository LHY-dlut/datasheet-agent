from datasheet_agent.evaluation.judge import _evidence_limit


def test_default_window_is_24(monkeypatch):
    monkeypatch.delenv("DATASHEET_JUDGE_EVIDENCE_LIMIT", raising=False)
    assert _evidence_limit() == 24


def test_window_override(monkeypatch):
    monkeypatch.setenv("DATASHEET_JUDGE_EVIDENCE_LIMIT", "30")
    assert _evidence_limit() == 30


def test_invalid_window_falls_back(monkeypatch):
    monkeypatch.setenv("DATASHEET_JUDGE_EVIDENCE_LIMIT", "abc")
    assert _evidence_limit() == 24
