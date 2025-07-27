import json
from pathlib import Path
import generator
from prompt_manager import PromptManager


def test_generator_uses_updated_prompts(tmp_path):
    path = tmp_path / "p.json"
    path.write_text(json.dumps({"de": {"system_prompt": "one"}}), encoding="utf-8")
    pm = PromptManager(path)
    generator.init(pm)

    assert generator._get_prompt("de", "system_prompt") == "one"

    pm.set("de", "system_prompt", "two")
    assert generator._get_prompt("de", "system_prompt") == "two"
