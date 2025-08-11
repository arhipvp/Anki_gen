from generator.llm import GROUP_PROMPTS


def test_group_prompts_format():
    for tmpl in GROUP_PROMPTS.values():
        tmpl.replace("{word}", "тест").replace("{lang}", "ru").replace(
            "{target_lang}", "de"
        ).replace("{front_text}", "front").replace("{sentence_text}", "front")
