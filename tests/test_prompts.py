from pathlib import Path

import generator
from prompt_manager import PromptManager


def test_validate_prompts():
    assert generator.validate_prompts(['ru', 'de'])


def test_get_prompt_fallback():
    missing = generator.get_prompt('ru', 'unknown_key')
    assert missing == generator.get_prompt('ru', 'prompt_template') or missing == generator.get_prompt('ru', 'prompt_json_fallback')


def test_system_prompt_omits_json_instruction():
    phrase = "Ответь только плоским JSON без пояснений и без ```"
    generator.init(PromptManager(Path("prompts.json")))
    for lang in ['ru', 'de']:
        sys_prompt = generator._get_prompt(lang, 'system_prompt')
        assert sys_prompt is not None and phrase not in sys_prompt

