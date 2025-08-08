import generator.llm as llm
import pytest


def test_extract_json_cases():
    cases = [
        ('{"a":1}', {"a": 1}),
        ('```json\n{"b":2}\n```', {"b": 2}),
        ('Here is result:\n{\n "c":3\n}', {"c": 3}),
    ]
    for raw, expected in cases:
        assert llm._extract_json(raw) == expected


@pytest.mark.asyncio
async def test_ask_llm_json_retry(monkeypatch):
    responses = ["oops", "{\"d\":4}"]
    calls = []

    class Dummy:
        def __init__(self, content):
            self.message = type("M", (), {"content": content})

    class Resp:
        def __init__(self, content):
            self.choices = [Dummy(content)]

    async def fake_acreate(model=None, messages=None, **kwargs):
        calls.append(messages)
        return Resp(responses.pop(0))

    monkeypatch.setattr(llm.openai.ChatCompletion, "acreate", fake_acreate)

    result = await llm.ask_llm_json("prompt")
    assert result == {"d": 4}
    assert len(calls) == 2

