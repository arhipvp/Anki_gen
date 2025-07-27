import json
from pathlib import Path
from prompt_manager import PromptManager


def test_crud_and_save(tmp_path):
    data = {"de": {"k1": "v1"}}
    path = tmp_path / "p.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    pm = PromptManager(path)
    assert pm.get("de", "k1") == "v1"

    pm.set("de", "k1", "v2")
    assert pm.get("de", "k1") == "v2"

    pm.delete("de", "k1")
    assert pm.get("de", "k1") is None

    pm2 = PromptManager(path)
    assert pm2.get("de", "k1") is None


def test_hot_reload(tmp_path):
    path = tmp_path / "p.json"
    path.write_text("{}", encoding="utf-8")
    pm = PromptManager(path)

    pm.set("de", "k1", "v1")
    assert pm.get("de", "k1") == "v1"

    # simulate external change
    path.write_text(json.dumps({"de": {"k1": "v2"}}), encoding="utf-8")
    pm._load()
    assert pm.get("de", "k1") == "v2"
