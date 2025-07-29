import generator

def test_detect_prompt_key_noun():
    fields = ["artikel_d", "plural_d", "something"]
    assert generator.detect_prompt_key(fields) == "prompt_noun_card"

def test_detect_prompt_key_translation():
    fields = ["base_d", "other", "base_e"]
    assert generator.detect_prompt_key(fields) == "prompt_basic_translation"

def test_detect_prompt_key_fallback():
    fields = ["field1", "field2"]
    assert generator.detect_prompt_key(fields) == "prompt_json_fallback"

def test_detect_prompt_key_rich_card():
    fields = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]
    assert generator.detect_prompt_key(fields) == "prompt_rich_card"
