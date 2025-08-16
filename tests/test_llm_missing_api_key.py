import pytest
import generator.llm as llm


def test_ask_requires_api_key(monkeypatch):
    monkeypatch.setattr(llm.openai, "api_key", None)
    with pytest.raises(RuntimeError, match="API key is not configured"):
        llm.ask([{"role": "user", "content": "hi"}])
