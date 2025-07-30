import json
import logging
import re

from . import llm
from anki_gen.card import Card

logger = logging.getLogger(__name__)


class ParsingError(Exception):
    """Проблемы с извлечением/валидностью JSON-ответа LLM."""
    pass


# ──────────────────────────── helpers ──────────────────────────── #

def safe_json(raw: str) -> dict:
    """Пытаемся распарсить первый валидный JSON во входной строке."""
    try:
        return json.loads(raw, strict=False)
    except Exception as exc:
        raise ParsingError(str(exc)) from exc


def detect_language(text: str) -> str:
    """Грубое определение языка по алфавиту (ru/de)."""
    return "ru" if re.search(r"[А-Яа-я]", text) else "de"


# ───────────────────────── генераторы шагов ─────────────────────── #

def translate_word(card: Card, src_lang: str, tgt_lang: str) -> None:
    """Перевод слова; ожидаем JSON с ключом 'translation'."""
    prompt = (
        f"Translate the word '{card.word}' from {src_lang} to {tgt_lang}. "
        'Return JSON {"translation": "<translation>"}'
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    data = safe_json(raw)
    try:
        card.set_translation(data["translation"].strip())
    except KeyError as exc:
        raise ParsingError("Missing 'translation'") from exc


def generate_sentence(card: Card) -> None:
    """Пример предложения; ожидаем JSON с 'front_text'."""
    prompt = (
        f"Create a sentence with the word '{card.word}'. "
        'Return JSON {"front_text": "<sentence>"}'
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_front_text(data["front_text"].strip())


def translate_sentence(card: Card, src_lang: str, tgt_lang: str) -> None:
    """Перевод предложения; ожидаем JSON с 'back_text'."""
    prompt = (
        f"Translate the sentence '{card.front_text}' from {src_lang} to {tgt_lang}. "
        'Return JSON {"back_text": "<translation>"}'
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_back_text(data["back_text"].strip())


def generate_grammar(card: Card, pos_meta: dict | None = None) -> None:
    """Запрашиваем мини-грамматику; учитываем определённую часть речи."""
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
    data = safe_json(raw)
    card.set_grammar_table(data.get("grammar_table", "").strip())


def generate_image_prompt(card: Card) -> None:
    """Короткий англ. промпт для генерации изображения; JSON с 'image_prompt'."""
    prompt = (
        f"Write an English image prompt (≤12 words) for the word '{card.word}'. "
        'Return JSON {"image_prompt": "<prompt>"}'
    )
    logger.debug("LLM prompt: %s", prompt[:200])
    raw = llm.ask(prompt)
    data = safe_json(raw)
    card.set_image_prompt(data["image_prompt"].strip())


# ───────────────────────── сборщик карточки ─────────────────────── #

def build_card(word: str) -> Card:
    """Полный пятишаговый конвейер создания Card."""
    card = Card(word=word)

    # определяем направление перевода
    src_lang = detect_language(word)          # 'ru' или 'de'
    tgt_lang = "de" if src_lang == "ru" else "ru"

    # часть речи понадобится для грамматической таблицы
    pos = llm.detect_part_of_speech(card.word, src_lang)

    translate_word(card, src_lang, tgt_lang)
    generate_sentence(card)
    translate_sentence(card, src_lang, tgt_lang)
    generate_grammar(card, {"pos": pos, "lang": src_lang})
    generate_image_prompt(card)

    return card
