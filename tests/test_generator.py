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


def test_build_card(monkeypatch):
    responses = [
        '{"lemma": "Computer"}',
        '{"translation": "компьютер"}',
        '{"front_text": "**Computer** ist sehr gut Beispiel"}',
        '{"grammar_table": "<table>gramm</table>"}',
        '{"image_prompt": "computer on desk"}',
    ]

    def fake_ask(messages):
        return responses.pop(0)

    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    monkeypatch.setattr(generator.llm, "translate_text", lambda t, s, tg: "Перевод **Computer**")
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", lambda w, l: "noun")

    card = generator.build_card("Computer")

    assert card.translation == "компьютер"
    assert "**Computer**" in card.front_text
    assert "**Computer**" in card.back_text
    assert card.image_prompt == "computer on desk"


def test_build_card_bad_json(monkeypatch):
    monkeypatch.setattr(generator.llm, "ask", lambda m: "{")
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", lambda w, l: "noun")
    with pytest.raises(generator.ParsingError):
        generator.build_card("Computer")


def test_translate_word_missing_field(monkeypatch):
    monkeypatch.setattr(generator.llm, "ask", lambda m: '{"foo": "bar"}')
    card = Card(word="Computer")
    with pytest.raises(generator.ParsingError):
        generator.translate_word(card, "de", "ru")


def test_image_prompt_limit():
    card = Card(word="Computer")
    long_prompt = " ".join([f"w{i}" for i in range(4)])
    with pytest.raises(ValueError):
        Card(word="Computer", image_prompt=long_prompt)


def test_image_prompt_limit_allows_3_words():
    prompt = " ".join([f"w{i}" for i in range(3)])
    card = Card(word="Computer", image_prompt=prompt)
    assert card.image_prompt == prompt


def test_build_card_ru_swaps_word_and_translation(monkeypatch):
    responses = [
        '{"lemma": "яблоко"}',
        '{"translation": "Apfel"}',
        '{"front_text": "**Apfel** ist ein sehr gutes Beispiel"}',
        '{"grammar_table": "<table>g</table>"}',
        '{"image_prompt": "red apple"}',
    ]

    monkeypatch.setattr(generator.llm, "ask", lambda m: responses.pop(0))
    monkeypatch.setattr(generator.llm, "translate_text", lambda t, s, tg: "Перевод **Apfel**")
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", lambda w, l: "noun")

    card = generator.build_card("яблоко")

    assert card.word == "Apfel"
    assert card.translation == "яблоко"


def test_generate_grammar_handles_dict(monkeypatch):
    card = Card(word="platzen")
    response = (
        '{"grammar_table": {"Infinitiv": "platzen", "Präteritum": "platzte"}}'
    )
    monkeypatch.setattr(generator.llm, "ask", lambda m: response)
    generator.generate_grammar(card, {"pos": "verb"})
    assert "<ul>" in card.grammar_table
    assert "Infinitiv" in card.grammar_table


def test_generate_sentence_de(monkeypatch):
    card = Card(word="Hund")
    seen = {}

    def fake_ask(messages):
        seen["prompt"] = messages[-1]["content"]
        return '{"front_text": "**Hund** läuft sehr schnell im großen Park"}'

    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    generator.generate_sentence(card)
    assert "Erstelle einen deutschen Satz" in seen["prompt"]
    assert "**" in seen["prompt"]
    assert "**Hund**" in card.front_text


def test_generate_sentence_ru(monkeypatch):
    card = Card(word="собака")
    seen = {}

    def fake_ask(messages):
        seen["prompt"] = messages[-1]["content"]
        return '{"front_text": "Эта **собака** быстро бежит по парку"}'

    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    generator.generate_sentence(card)
    assert "Составь русское предложение" in seen["prompt"]
    assert "**" in seen["prompt"]
    assert "**собака**" in card.front_text


def test_build_card_skips_grammar_when_disabled(monkeypatch):
    from types import SimpleNamespace

    responses = [
        '{"lemma": "Computer"}',
        '{"translation": "компьютер"}',
        '{"front_text": "**Computer** ist sehr gut Beispiel"}',
        '{"image_prompt": "computer on desk"}',
    ]

    def fake_ask(messages):
        return responses.pop(0)

    monkeypatch.setattr(generator.llm, "ask", fake_ask)
    monkeypatch.setattr(
        generator.llm, "translate_text", lambda t, s, tg: "Перевод **Computer**"
    )
    monkeypatch.setattr(generator.llm, "detect_part_of_speech", lambda w, l: "noun")
    monkeypatch.setattr(
        generator.step_builder, "settings", SimpleNamespace(ENABLE_GRAMMAR=False)
    )

    def fail_generate_grammar(*args, **kwargs):
        raise AssertionError("should not call generate_grammar")

    monkeypatch.setattr(
        generator.step_builder, "generate_grammar", fail_generate_grammar
    )

    card = generator.build_card("Computer")

    assert card.grammar_table == ""
