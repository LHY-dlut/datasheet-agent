from datasheet_agent.agent.chat import STRICT_ANSWER_SUFFIX, system_prompt


def test_strict_prompt_is_default(monkeypatch):
    monkeypatch.delenv("DATASHEET_STRICT_ANSWER", raising=False)
    prompt = system_prompt()
    assert prompt.endswith(STRICT_ANSWER_SUFFIX)
    assert "chunk_id" in prompt


def test_strict_prompt_can_be_disabled(monkeypatch):
    monkeypatch.setenv("DATASHEET_STRICT_ANSWER", "0")
    assert STRICT_ANSWER_SUFFIX not in system_prompt()


def test_strict_prompt_enabled_explicitly(monkeypatch):
    monkeypatch.setenv("DATASHEET_STRICT_ANSWER", "1")
    assert system_prompt().endswith(STRICT_ANSWER_SUFFIX)
