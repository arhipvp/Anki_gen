import json
import logging
import re
from . import llm
from anki_gen.card import Card

logger = logging.getLogger(__name__)

class ParsingError(Exception):
    pass


def safe_json(raw: str) -> dict:
    try:
        return json.loads(raw, strict=False)
    except Exception as exc:
        raise ParsingError(str(exc)) from exc


def detect_language(text: str) -> str:
    """Rough language detection based on alphabet."""
    return "ru" if re.search(r"[А-Яа-я]", text) else "de"


def translate_word(card: Card) -> None:
    """Ask LLM to translate word and return JSON with key 'translation'."""
    prompt = (
        f"Translate the word '{card.word}' to Russian. "
        "Return JSON {\"translation\": \"<translation>\"}"
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    try:
        translation = data["translation"].strip()
    except Exception as exc:
        raise ParsingError("Missing 'translation'") from exc
    card.set_translation(translation)


def generate_sentence(card: Card) -> None:
    """Generate example sentence and expect JSON with 'front_text'."""
    prompt = (
        f"Create a sentence with the word '{card.word}'. "
        "Return JSON {\"front_text\": \"<sentence>\"}"
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_front_text(data["front_text"].strip())


def translate_sentence(card: Card) -> None:
    """Translate sentence and expect JSON with 'back_text'."""
    prompt = (
        f"Translate the sentence '{card.front_text}' to Russian. "
        "Return JSON {\"back_text\": \"<translation>\"}"
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_back_text(data["back_text"].strip())


def generate_grammar(card: Card, pos_meta: dict | None = None) -> None:
    pos = pos_meta.get("pos") if pos_meta else None
    if pos:
        prompt = (
            f"Provide grammar info for the {pos} '{card.word}'. "
            'Return JSON {"grammar_table": "..."}'
        )
    else:
        prompt = (
            f"Provide grammar info for '{card.word}'. "
            'Return JSON {"grammar_table": "..."}'
        )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_grammar_table(data.get("grammar_table", "").strip())


def generate_image_prompt(card: Card) -> None:
    prompt = f"Image prompt for '{card.word}'"
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_image_prompt(data["image_prompt"].strip())


def build_card(word: str) -> Card:
    card = Card(word=word)
    src_lang = detect_language(word)
    pos = llm.detect_part_of_speech(card.word, src_lang)
    translate_word(card)
    generate_sentence(card)
    translate_sentence(card)
    generate_grammar(card, {"pos": pos, "lang": src_lang})
    generate_image_prompt(card)
    return card
