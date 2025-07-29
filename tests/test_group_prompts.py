from generator.llm import GROUP_PROMPTS


def test_group_prompts_format():
    for tmpl in GROUP_PROMPTS.values():
        tmpl.format(
            word="тест",
            lang="ru",
            target_lang="de",
            front_text="front",
            sentence_text="front",
        )
