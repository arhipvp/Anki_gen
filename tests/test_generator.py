import generator
import pytest
from anki_gen.card import Card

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


@pytest.mark.asyncio
async def test_build_card(monkeypatch):
    responses = [
        '{"translation": "компьютер"}',
        '{"front_text": "**Computer** ist sehr gut Beispiel"}',
        '{"grammar_table": "<table>gramm</table>"}',
        '{"image_prompt": "computer on desk"}',
    ]

    async def fake_ask(prompt):
        return responses.pop(0)

    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    async def fake_translate(t, s, tg):
        return "Перевод **Computer**"
    async def fake_detect(w, l):
        return "noun"
    monkeypatch.setattr(generator.llm, "translate_text", fake_translate)
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", fake_detect)

    card = await generator.build_card("Computer")

    assert card.translation == "компьютер"
    assert "**Computer**" in card.front_text
    assert "**Computer**" in card.back_text
    assert card.image_prompt == "computer on desk"


@pytest.mark.asyncio
async def test_build_card_bad_json(monkeypatch):
    async def fake_ask(p):
        return "{"
    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    async def fake_detect(w, l):
        return "noun"
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", fake_detect)
    with pytest.raises(generator.ParsingError):
        await generator.build_card("Computer")


@pytest.mark.asyncio
async def test_translate_word_missing_field(monkeypatch):
    async def fake_ask(p):
        return '{"foo": "bar"}'
    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    card = Card(word="Computer")
    with pytest.raises(generator.ParsingError):
        await generator.translate_word(card, "de", "ru")


def test_image_prompt_limit():
    card = Card(word="Computer")
    long_prompt = " ".join([f"w{i}" for i in range(13)])
    with pytest.raises(ValueError):
        card.set_image_prompt(long_prompt)


@pytest.mark.asyncio
async def test_build_card_ru_swaps_word_and_translation(monkeypatch):
    responses = [
        '{"translation": "Apfel"}',
        '{"front_text": "**Apfel** ist ein sehr gutes Beispiel"}',
        '{"grammar_table": "<table>g</table>"}',
        '{"image_prompt": "apple"}',
    ]

    async def fake_ask(p):
        return responses.pop(0)
    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    async def fake_translate_apfel(t, s, tg):
        return "Перевод **Apfel**"
    async def fake_detect2(w, l):
        return "noun"
    monkeypatch.setattr(generator.llm, "translate_text", fake_translate_apfel)
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", fake_detect2)

    card = await generator.build_card("яблоко")

    assert card.word == "Apfel"
    assert card.translation == "яблоко"
