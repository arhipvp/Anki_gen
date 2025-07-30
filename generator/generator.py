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


def translate_word(card: Card, src_lang: str, tgt_lang: str) -> None:
    prompt = (
        f"Translate the word '{card.word}' from {src_lang} to {tgt_lang}. "
        'Return JSON {"translation": "..."}'
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_translation(data["translation"].strip())


def generate_sentence(card: Card) -> None:
    prompt = f"Create a sentence with the word '{card.word}'"
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_front_text(data["front_text"].strip())


def translate_sentence(card: Card, src_lang: str, tgt_lang: str) -> None:
    prompt = (
        f"Translate the sentence '{card.front_text}' from {src_lang} to {tgt_lang}"
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    logger.debug("LLM raw: %s", raw[:500])
    data = safe_json(raw)
    card.set_back_text(data["back_text"].strip())


def generate_grammar(card: Card, pos_meta: dict | None = None) -> None:
    prompt = f"Provide grammar info for '{card.word}'"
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
    src_lang = "ru" if re.search(r"[а-яА-Я]", word) else "de"
    tgt_lang = "de" if src_lang == "ru" else "ru"
    translate_word(card, src_lang, tgt_lang)
    generate_sentence(card)
    translate_sentence(card, src_lang, tgt_lang)
    generate_grammar(card, {})
    generate_image_prompt(card)
    return card
