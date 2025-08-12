import json
import logging
import re
import time

from . import llm, metrics
from .prompts import get_prompt, get_system_prompt

# use internal helper to guarantee bold highlighting
from .llm import _ensure_bold, GROUP_PROMPTS
from anki_gen.card import Card

logger = logging.getLogger(__name__)


class ParsingError(Exception):
    """Проблемы с извлечением/валидностью JSON-ответа LLM."""
    pass


# ──────────────────────────── helpers ──────────────────────────── #

def safe_json(raw: str) -> dict:
    """Извлечь первый валидный JSON из строки даже при шуме."""
    if not raw or not raw.strip():
        raise ParsingError("Empty response from LLM")

    # Прямая попытка парсинга
    try:
        return json.loads(raw, strict=False)
    except json.JSONDecodeError:
        pass

    # Ищем первую подстроку вида {...}
    m = re.search(r"\{.*\}", raw, flags=re.S)
    if not m:
        raise ParsingError("No JSON object found in response")

    try:
        return json.loads(m.group(0), strict=False)
    except Exception as exc:
        raise ParsingError(str(exc)) from exc


def detect_language(text: str) -> str:
    """Грубое определение языка по алфавиту (ru/de)."""
    return "ru" if re.search(r"[А-Яа-я]", text) else "de"


# ─────────────────────── нормализация слова ─────────────────────── #

def normalize_word(card: Card, lang: str, retries: int = 2) -> None:
    """Приводим слово к начальной форме; ожидаем JSON с ключом 'lemma'."""
    tmpl = get_prompt(lang, "normalize_word")
    system_prompt = get_system_prompt(lang, ["lemma"]) or ""
    if tmpl:
        base_prompt = tmpl.replace("{word}", card.word)
    else:
        if lang == "ru":
            base_prompt = (
                f"Укажи начальную форму русского слова '{card.word}'. "
                'Верни JSON {"lemma": "<lemma>"}'
            )
        else:
            base_prompt = (
                f"Nenne die Grundform des deutschen Wortes '{card.word}'. "
                'Gib JSON {"lemma": "<grundform>"} zurück'
            )
    for attempt in range(retries + 1):
        prompt = base_prompt if attempt == 0 else base_prompt + " NO EXTRA TEXT."
        messages = [
            {"role": "system", "content": llm.SYSTEM_JSON_ONLY},
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        logger.debug("LLM prompt: %s", prompt[:200])
        start = time.perf_counter()
        raw = llm.ask(messages)
        duration = time.perf_counter() - start
        logger.debug("RAW LLM response: %r", raw)
        status = "ok"
        try:
            data = safe_json(raw)
            card.word = data["lemma"].strip()
            metrics.log("normalize_word", json.dumps(messages, ensure_ascii=False), raw, duration, status)
            return
        except (ParsingError, KeyError) as exc:
            status = f"error:{exc}"
            metrics.log("normalize_word", json.dumps(messages, ensure_ascii=False), raw, duration, status)
            logger.warning("Bad JSON (%s), attempt %s/%s", exc, attempt + 1, retries + 1)
    raise ParsingError("Exceeded retries while normalizing word")


# ───────────────────────── генераторы шагов ─────────────────────── #

def translate_word(card: Card, src_lang: str, tgt_lang: str, retries: int = 2) -> None:
    """Перевод слова; ожидаем JSON с ключом 'translation'."""
    tmpl = get_prompt(src_lang, "translate_word")
    system_prompt = get_system_prompt(src_lang, ["translation"]) or ""
    if tmpl:
        base_prompt = tmpl.replace("{word}", card.word)
    else:
        base_prompt = (
            f"Translate the word '{card.word}' from {src_lang} to {tgt_lang}. "
            'Return JSON {"translation": "<translation>"}'
        )
    for attempt in range(retries + 1):
        prompt = base_prompt if attempt == 0 else base_prompt + " NO EXTRA TEXT."
        messages = [
            {"role": "system", "content": llm.SYSTEM_JSON_ONLY},
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ]
        logger.debug("LLM prompt: %s", prompt[:200])
        start = time.perf_counter()
        raw = llm.ask(messages)
        duration = time.perf_counter() - start
        logger.debug("RAW LLM response: %r", raw)
        status = "ok"
        try:
            data = safe_json(raw)
            card.translation = data["translation"].strip()
            metrics.log("translate_word", json.dumps(messages, ensure_ascii=False), raw, duration, status)
            return
        except (ParsingError, KeyError) as exc:
            status = f"error:{exc}"
            metrics.log("translate_word", json.dumps(messages, ensure_ascii=False), raw, duration, status)
            logger.warning("Bad JSON (%s), attempt %s/%s", exc, attempt + 1, retries + 1)
    raise ParsingError("Exceeded retries while translating word")


def generate_sentence(card: Card) -> None:
    """Пример предложения; ожидаем JSON с 'front_text'."""
    lang = detect_language(card.word)
    tmpl = get_prompt(lang, "generate_sentence")
    if tmpl is None:
        if lang == "ru":
            tmpl = (
                "Составь русское предложение со словом \"{word}\" (не менее пяти слов) и выдели это слово **жирным**. "
                'Верни JSON {"front_text": "<предложение>"}'
            )
        else:
            tmpl = (
                "Erstelle einen deutschen Satz mit dem Wort \"{word}\" (mindestens fünf Wörter) und markiere dieses Wort mit **. "
                'Gib JSON {"front_text": "<Satz>"} zurück'
            )
    prompt = tmpl.replace("{word}", card.word)
    system_prompt = get_system_prompt(lang, ["front_text"]) or ""
    messages = [
        {"role": "system", "content": llm.SYSTEM_JSON_ONLY},
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(messages)
    duration = time.perf_counter() - start
    logger.debug("RAW LLM response: %r", raw)
    status = "ok"
    try:
        data = safe_json(raw)
        text = _ensure_bold(card.word, data["front_text"].strip())
        card.front_text = text
    except ParsingError as exc:
        status = f"error:{exc}"
        raise
    finally:
        metrics.log("generate_sentence", json.dumps(messages, ensure_ascii=False), raw, duration, status)


def translate_sentence(card: Card, src_lang: str, tgt_lang: str) -> None:
    """Перевод предложения через ``llm.translate_text``."""
    start = time.perf_counter()
    status = "ok"
    try:
        translation = llm.translate_text(card.front_text, src_lang, tgt_lang)
        if translation is None:
            raise ParsingError("Empty translation")
        text = _ensure_bold(card.translation or card.word, translation.strip())
        card.back_text = text
        raw = translation
    except Exception as exc:
        status = f"error:{exc}"
        raw = str(exc)
        raise
    finally:
        duration = time.perf_counter() - start
        metrics.log("translate_sentence", card.front_text, raw, duration, status)


def generate_grammar(card: Card, pos_meta: dict | None = None) -> None:
    """Запрашиваем мини-грамматику в зависимости от части речи."""
    pos = pos_meta.get("pos") if pos_meta else None
    prompt_key = f"grammar_{pos}" if pos else "grammar_default"
    tmpl = GROUP_PROMPTS.get(prompt_key)
    if tmpl is None:
        tmpl = GROUP_PROMPTS.get("grammar_default") or (
            "Provide grammar info for '{word}'. Return JSON {\"grammar_table\": \"...\"}"
        )
    prompt = tmpl.replace("{word}", card.word)
    lang = pos_meta.get("lang") if pos_meta else detect_language(card.word)
    system_prompt = get_system_prompt(lang, ["grammar_table"]) or ""
    messages = [
        {"role": "system", "content": llm.SYSTEM_JSON_ONLY},
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(messages)
    duration = time.perf_counter() - start
    logger.debug("RAW LLM response: %r", raw)
    status = "ok"
    try:
        data = safe_json(raw)
        table = data.get("grammar_table", "")
        if isinstance(table, dict):
            table = "<ul>" + "".join(
                f"<li>{k}: {v}</li>" for k, v in table.items()
            ) + "</ul>"
        elif isinstance(table, list):
            table = "<ul>" + "".join(f"<li>{item}</li>" for item in table) + "</ul>"
        card.grammar_table = str(table).strip()
    except ParsingError as exc:
        status = f"error:{exc}"
        raise
    finally:
        metrics.log("generate_grammar", json.dumps(messages, ensure_ascii=False), raw, duration, status)


def generate_image_prompt(card: Card) -> None:
    """Короткий промт на языке слова; JSON с 'image_prompt'."""
    word = card.word
    lang = detect_language(word)
    tmpl = get_prompt(lang, "generate_image_prompt")
    if tmpl is None:
        if lang == "ru":
            tmpl = (
                "Составь короткий промт для генерации изображения по слову \"{word}\" (не более 12 слов). "
                'Верни JSON {"image_prompt": "<промт>"}'
            )
        else:
            tmpl = (
                "Formuliere einen kurzen Prompt zur Bildgenerierung für das Wort \"{word}\" (höchstens 12 Wörter). "
                'Gib JSON {"image_prompt": "<Prompt>"} zurück'
            )
    prompt = tmpl.replace("{word}", word)
    system_prompt = get_system_prompt(lang, ["image_prompt"]) or ""
    messages = [
        {"role": "system", "content": llm.SYSTEM_JSON_ONLY},
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": prompt},
    ]
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(messages)
    duration = time.perf_counter() - start
    logger.debug("RAW LLM response: %r", raw)
    status = "ok"
    try:
        data = safe_json(raw)
        card.image_prompt = data["image_prompt"].strip()
    except ParsingError as exc:
        status = f"error:{exc}"
        raise
    finally:
        metrics.log("generate_image_prompt", json.dumps(messages, ensure_ascii=False), raw, duration, status)


# ───────────────────────── сборщик карточки ─────────────────────── #

def build_card(word: str) -> Card:
    """Полный пятишаговый конвейер создания Card."""
    metrics.reset()
    card = Card(word=word)

    # определяем направление перевода
    src_lang = detect_language(word)          # 'ru' или 'de'
    normalize_word(card, src_lang)
    tgt_lang = "de" if src_lang == "ru" else "ru"

    # часть речи понадобится для грамматической таблицы
    pos = llm.detect_part_of_speech(card.word, src_lang)

    translate_word(card, src_lang, tgt_lang)
    if src_lang == "ru" and card.translation:
        original = card.word
        card.word = card.translation
        card.translation = original
        src_lang = "de"
        tgt_lang = "ru"
    generate_sentence(card)
    translate_sentence(card, src_lang, tgt_lang)
    generate_grammar(card, {"pos": pos, "lang": src_lang})
    generate_image_prompt(card)

    return card
