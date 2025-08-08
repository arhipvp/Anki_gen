import json
import generator.llm as llm
import anki_client
import pytest


@pytest.mark.asyncio
async def test_generate_card_collects_fields(monkeypatch):
    calls = []
    async def fake_detect(w, l):
        return "noun"
    monkeypatch.setattr(llm, "detect_part_of_speech", fake_detect)
    async def fake_refresh():
        return [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ]
    monkeypatch.setattr(llm, "refresh_model_fields", fake_refresh)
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
        {"sentence": "s"},
        {"sentence_translation": "se"},
        {"grammar_table": "table"},
        {"image_prompt": "img"},
    ]

    async def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = await llm.generate_card("Apfel", "de")
    assert card["word"] == "front"
    assert card["translation"] == "back"
    assert "table" in card["grammar_table"]
    assert card["image_prompt"] == "img"
    # ensure all groups used
    assert len(calls) == 6


@pytest.mark.asyncio
async def test_generate_card_integration(monkeypatch):
    async def fake_detect(w, l):
        return "noun"
    monkeypatch.setattr(llm, "detect_part_of_speech", fake_detect)
    async def fake_refresh():
        return [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ]
    monkeypatch.setattr(llm, "refresh_model_fields", fake_refresh)
    llm.MODEL_FIELDS = [
        "word",
        "translation",
        "sentence",
        "sentence_translation",
        "image_prompt",
        "grammar_table",
    ]

    async def fake_ask(prompt):
        if "word" in prompt:
            return {"word": "w"}
        if "translation" in prompt and "sentence_translation" not in prompt:
            return {"translation": "t"}
        if "sentence_translation" in prompt:
            return {"sentence_translation": "st"}
        if "sentence" in prompt:
            return {"sentence": "s"}
        if "grammar_table" in prompt:
            return {"grammar_table": "g"}
        return {"image_prompt": "i"}

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)
    async def fake_add(card):
        return True
    monkeypatch.setattr(anki_client, "add_note_to_anki", fake_add)

    card = await llm.generate_card("Apfel", "de")
    assert await anki_client.add_note_to_anki(card)


@pytest.mark.asyncio
async def test_generate_card_ru_uses_translation_for_grammar(monkeypatch):
    calls = []
    async def fake_detect(w, l):
        return "noun"
    monkeypatch.setattr(llm, "detect_part_of_speech", fake_detect)
    async def fake_refresh():
        return ["FrontText", "BackText", "GrammarTable", "Image"]
    monkeypatch.setattr(llm, "refresh_model_fields", fake_refresh)
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    async def fake_translate(w, s, t):
        return "Apfel"
    monkeypatch.setattr(llm, "translate_text", fake_translate)

    responses = [
        {"FrontText": "front"},
        {"BackText": "back"},
        {},
        {},
        {"GrammarTable": "table"},
        {"Image": "img"},
    ]

    async def fake_ask(prompt):
        calls.append(prompt)
        return responses.pop(0)

    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = await llm.generate_card("\u044f\u0431\u043b\u043e\u043a\u043e", "ru")

    assert card["Translation"] == "Apfel"
    grammar_prompt = calls[4]
    assert "Apfel" in grammar_prompt


@pytest.mark.asyncio
async def test_generate_card_adj(monkeypatch):
    async def fake_detect(w, l):
        return "adj"
    monkeypatch.setattr(llm, "detect_part_of_speech", fake_detect)
    async def fake_refresh():
        return ["FrontText", "BackText", "GrammarTable", "Image"]
    monkeypatch.setattr(llm, "refresh_model_fields", fake_refresh)
    llm.MODEL_FIELDS = ["FrontText", "BackText", "GrammarTable", "Image"]

    responses = [
        {"FrontText": "front"},
        {"BackText": "back"},
        {"sentence": "s"},
        {"sentence_translation": "se"},
        {"grammar_table": "adjtable"},
        {"Image": "img"},
    ]

    async def fake_ask(prompt):
        return responses.pop(0)
    monkeypatch.setattr(llm, "ask_llm_json", fake_ask)

    card = await llm.generate_card("schnell", "de")

    assert card["GrammarTable"] == "adjtable"
