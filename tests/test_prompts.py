import generator


def test_validate_prompts():
    assert generator.validate_prompts(['ru', 'de'])


def test_get_prompt_fallback():
    missing = generator.get_prompt('ru', 'unknown_key')
    assert missing == generator.get_prompt('ru', 'prompt_template') or missing == generator.get_prompt('ru', 'prompt_json_fallback')

