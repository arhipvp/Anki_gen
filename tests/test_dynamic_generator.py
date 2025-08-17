import json
import asyncio
import generator.llm as llm
import anki_client


def test_generate_card_collects_fields(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(
        llm,
        "refresh_model_fields",
        lambda: [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ],
    )
    llm.MODEL_FIELDS = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]

    responses = [
        {"word": "front"},
        {"translation": "back"},
        {"sentence": "one two three **front** four five"},
        {"sentence_translation": "один два три **back** четыре пять"},
        {"grammar_table": "<table>table</table>"},
        {"image_prompt": "img"},
    ]

    def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = llm.generate_card("Apfel", "de")
    assert card.word == "front"
    assert card.translation == "back"
    assert "table" in card.grammar_table
    assert card.image_prompt == "img"
    # ensure all groups used
    assert len(calls) == 6


def test_generate_card_integration(monkeypatch):
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(
        llm,
        "refresh_model_fields",
        lambda: [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ],
    )
    llm.MODEL_FIELDS = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]

    def fake_ask(prompt):
        if "word" in prompt:
            return {"word": "w"}
        if "translation" in prompt and "sentence_translation" not in prompt:
            return {"translation": "t"}
        if "sentence_translation" in prompt:
            return {"sentence_translation": "один два три **t** четыре пять"}
        if "sentence" in prompt:
            return {"sentence": "one two three **w** four five"}
        if "grammar_table" in prompt:
            return {"grammar_table": "<table>g</table>"}
        return {"image_prompt": "i"}

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)
    async def fake_add(card):
        return True

    monkeypatch.setattr(anki_client, "add_note_to_anki", fake_add)

    card = llm.generate_card("Apfel", "de")
    fields = llm.card_to_anki_fields(card)
    assert asyncio.run(anki_client.add_note_to_anki(fields))


def test_generate_card_ru_uses_translation_for_grammar(monkeypatch):
    calls = []
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(llm, "refresh_model_fields", lambda: ["FrontText", "BackText", "GrammarTable", "Image"])
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    monkeypatch.setattr(llm, "translate_text", lambda w, s, t: "Apfel")

    responses = [
        {"word": "front"},
        {"translation": "Apfel"},
        {},
        {},
        {"grammar_table": "<table>table</table>"},
        {"image_prompt": "img"},
    ]

    def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = llm.generate_card("\u044f\u0431\u043b\u043e\u043a\u043e", "ru")

    assert card.translation == "Apfel"
    grammar_prompt = calls[4]
    assert "Apfel" in grammar_prompt


def test_generate_card_adj(monkeypatch):
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "adj")
    monkeypatch.setattr(
        llm,
        "refresh_model_fields",
        lambda: ["FrontText", "BackText", "GrammarTable", "Image"],
    )
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    responses = [
        {"word": "front"},
        {"translation": "back"},
        {"sentence": "one two three **front** four five"},
        {"sentence_translation": "один два три **back** четыре пять"},
        {"grammar_table": "<table>adjtable</table>"},
        {"image_prompt": "img"},
    ]

    monkeypatch.setattr(llm, "ask_llm_json", lambda prompt: responses.pop(0))

    card = llm.generate_card("schnell", "de")

    assert "adjtable" in card.grammar_table


def test_generate_card_skips_grammar_when_disabled(monkeypatch):
    from types import SimpleNamespace

    calls = []
    monkeypatch.setattr(llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(
        llm,
        "refresh_model_fields",
        lambda: [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ],
    )
    llm.MODEL_FIELDS = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]

    responses = [
        {"word": "front"},
        {"translation": "back"},
        {"sentence": "one two three **front** four five"},
        {"sentence_translation": "один два три **back** четыре пять"},
        {"image_prompt": "img"},
    ]

    def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)
    monkeypatch.setattr(llm, "settings", SimpleNamespace(ENABLE_GRAMMAR=False))

    card = llm.generate_card("Apfel", "de")

    assert card.grammar_table == ""
    assert len(calls) == 5
