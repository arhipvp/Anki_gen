import builtins
import importlib
import logging

import generator.llm as llm


def test_missing_group_prompts(monkeypatch, caplog):
    real_open = builtins.open

    def fake_open(path, *args, **kwargs):
        if str(path).endswith("group_prompts.json"):
            raise FileNotFoundError
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)
    with caplog.at_level(logging.ERROR):
        importlib.reload(llm)
    assert llm.GROUP_PROMPTS == {}
    assert any("group_prompts.json" in r.message for r in caplog.records)
    monkeypatch.setattr(builtins, "open", real_open)
    importlib.reload(llm)


def test_missing_field_groups(monkeypatch, caplog):
    real_open = builtins.open

    def fake_open(path, *args, **kwargs):
        if str(path).endswith("field_groups.json"):
            raise FileNotFoundError
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(builtins, "open", fake_open)
    with caplog.at_level(logging.ERROR):
        importlib.reload(llm)
    assert llm.FIELD_GROUPS == {}
    assert any("field_groups.json" in r.message for r in caplog.records)
    monkeypatch.setattr(builtins, "open", real_open)
    importlib.reload(llm)
