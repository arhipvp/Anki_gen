import generator.llm as llm
from utils.json import parse_json


# Устанавливаем фиктивный ключ, чтобы функции LLM не падали
llm.openai.api_key = "test"


def test_parse_json_cases():
    cases = [
        ('{"a":1}', {"a": 1}),
        ('```json\n{"b":2}\n```', {"b": 2}),
        ('Here is result:\n{\n "c":3\n}', {"c": 3}),
        ('[{"front_text": "hi"}]', {"front_text": "hi"}),
    ]
    for raw, expected in cases:
        assert parse_json(raw) == expected


def test_ask_llm_json_retry(monkeypatch):
    responses = ["oops", "{\"d\":4}"]
    calls = []

    class Dummy:
        def __init__(self, content):
            self.message = type("M", (), {"content": content})

    class Resp:
        def __init__(self, content):
            self.choices = [Dummy(content)]

    def fake_create(model=None, messages=None, **kwargs):
        calls.append(messages)
        return Resp(responses.pop(0))

    monkeypatch.setattr(llm.openai.ChatCompletion, "create", fake_create)

    result = llm.ask_llm_json("prompt")
    assert result == {"d": 4}
    assert len(calls) == 2


def test_ask_llm_json_success(monkeypatch):
    class Dummy:
        def __init__(self, content):
            self.message = type("M", (), {"content": content})

    class Resp:
        def __init__(self, content):
            self.choices = [Dummy(content)]

    def fake_create(model=None, messages=None, **kwargs):
        return Resp('{"ok": 1}')

    monkeypatch.setattr(llm.openai.ChatCompletion, "create", fake_create)

    result = llm.ask_llm_json("prompt")
    assert result == {"ok": 1}

