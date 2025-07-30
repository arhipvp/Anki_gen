import json
from . import llm
from anki_gen.card import Card

class ParsingError(Exception):
    pass


def safe_json(raw: str) -> dict:
    try:
        return json.loads(raw, strict=False)
    except Exception as exc:
        raise ParsingError(str(exc)) from exc


def translate_word(card: Card) -> None:
    prompt = f"Translate the word '{card.word}' to Russian and return JSON"
    raw = llm.ask(prompt)
    data = safe_json(raw)
    try:
        translation = data["translation"].strip()
    except Exception as exc:
        raise ParsingError("Missing 'translation'") from exc
    card.set_translation(translation)


def generate_sentence(card: Card) -> None:
    prompt = f"Create a sentence with the word '{card.word}'"
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_front_text(data["front_text"].strip())


def translate_sentence(card: Card) -> None:
    prompt = f"Translate the sentence '{card.front_text}' to Russian"
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_back_text(data["back_text"].strip())


def generate_grammar(card: Card, pos_meta: dict | None = None) -> None:
    prompt = f"Provide grammar info for '{card.word}'"
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_grammar_table(data.get("grammar_table", "").strip())


def generate_image_prompt(card: Card) -> None:
    prompt = f"Image prompt for '{card.word}'"
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_image_prompt(data["image_prompt"].strip())


def build_card(word: str) -> Card:
    card = Card(word=word)
    translate_word(card)
    generate_sentence(card)
    translate_sentence(card)
    generate_grammar(card, {})
    generate_image_prompt(card)
    return card
