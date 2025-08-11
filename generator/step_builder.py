import json
import logging
import re
import time

from . import llm, metrics

# use internal helper to guarantee bold highlighting
from .llm import _ensure_bold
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


# ───────────────────────── генераторы шагов ─────────────────────── #

def translate_word(card: Card, src_lang: str, tgt_lang: str, retries: int = 2) -> None:
    """Перевод слова; ожидаем JSON с ключом 'translation'."""
    if src_lang == "de" and tgt_lang == "ru":
        base_prompt = (
            f"Übersetze das Wort '{card.word}' ins Russische. "
            'Gib JSON {"translation": "<übersetzung>"} zurück'
        )
    elif src_lang == "ru" and tgt_lang == "de":
        base_prompt = (
            f"Переведи слово '{card.word}' на немецкий. "
            'Верни JSON {"translation": "<перевод>"}'
        )
    else:
        base_prompt = (
            f"Translate the word '{card.word}' from {src_lang} to {tgt_lang}. "
            'Return JSON {"translation": "<translation>"}'
        )
    for attempt in range(retries + 1):
        prompt = base_prompt if attempt == 0 else base_prompt + " NO EXTRA TEXT."
        logger.debug("LLM prompt: %s", prompt[:200])
        start = time.perf_counter()
        raw = llm.ask(prompt)
        duration = time.perf_counter() - start
        logger.debug("RAW LLM response: %r", raw)
        status = "ok"
        try:
            data = safe_json(raw)
            card.translation = data["translation"].strip()
            metrics.log("translate_word", prompt, raw, duration, status)
            return
        except (ParsingError, KeyError) as exc:
            status = f"error:{exc}"
            metrics.log("translate_word", prompt, raw, duration, status)
            logger.warning("Bad JSON (%s), attempt %s/%s", exc, attempt + 1, retries + 1)
    raise ParsingError("Exceeded retries while translating word")


def generate_sentence(card: Card) -> None:
    """Пример предложения; ожидаем JSON с 'front_text'."""
    lang = detect_language(card.word)
    if lang == "ru":
        prompt = (
            f"Составь русское предложение со словом '{card.word}' (не менее пяти слов). "
            'Верни JSON {"front_text": "<предложение>"}'
        )
    else:
        prompt = (
            f"Erstelle einen deutschen Satz mit dem Wort '{card.word}' (mindestens fünf Wörter). "
            'Gib JSON {"front_text": "<Satz>"} zurück'
        )
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(prompt)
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
        metrics.log("generate_sentence", prompt, raw, duration, status)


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

    templates = {
        "noun": (
            "For the noun '{word}' create an HTML table with definite and"
            " indefinite articles in Nominativ, Akkusativ and Dativ cases.\n"
            "The table must have the form:\n"
            "<table>\n"
            "  <tr><th></th><th>der</th><th>ein</th></tr>\n"
            "  <tr><td>Nominativ</td><td>der {word}</td><td>ein {word}</td></tr>\n"
            "  <tr><td>Akkusativ</td><td>den {word}</td><td>einen {word}</td></tr>\n"
            "  <tr><td>Dativ</td><td>dem {word}</td><td>einem {word}</td></tr>\n"
            "</table>.\n"
            "Return JSON {{\"grammar_table\": \"<table>...</table>\"}}"
        ),
        "verb": (
            "List Infinitiv, Pr\u00e4teritum and Partizip II forms of the verb '{word}'. "
            "Return JSON {{\"grammar_table\": \"<ul>...</ul>\"}}"
        ),
        "adj": (
            "List Positiv, Komparativ and Superlativ forms of the adjective '{word}'. "
            "Return JSON {{\"grammar_table\": \"<ul>...</ul>\"}}"
        ),
        "adv": (
            "List Positiv, Komparativ and Superlativ forms of the adverb '{word}' if available. "
            "Return JSON {{\"grammar_table\": \"<ul>...</ul>\"}}"
        ),
        "num": (
            "Give cardinal and ordinal forms of the number '{word}' and a short declension table for numbers 1-19 in Nominativ, Akkusativ and Dativ. "
            "Return JSON {{\"grammar_table\": \"<table>...</table>\"}}"
        ),
        "pron": (
            "Provide the case paradigm of the pronoun '{word}'. "
            "Return JSON {{\"grammar_table\": \"<table>...</table>\"}}"
        ),
        "det": (
            "Show declension of definite, indefinite and negative articles for '{word}' in all cases. "
            "Return JSON {{\"grammar_table\": \"<table>...</table>\"}}"
        ),
        "prep": (
            "List the cases governed by the preposition '{word}' and give an example phrase. "
            "Return JSON {{\"grammar_table\": \"<div>...</div>\"}}"
        ),
        "conj": (
            "Indicate whether '{word}' is coordinating or subordinating and provide an example word order. "
            "Return JSON {{\"grammar_table\": \"<div>...</div>\"}}"
        ),
        "part": (
            "Give a short meaning of the particle or modal word '{word}' and typical sentence positions. "
            "Return JSON {{\"grammar_table\": \"<div>...</div>\"}}"
        ),
        "intj": (
            "Describe a usage situation for the interjection '{word}' and punctuation. "
            "Return JSON {{\"grammar_table\": \"<div>...</div>\"}}"
        ),
        "sepverb": (
            "Provide Präsens, Präteritum and Partizip II forms of the separable verb '{word}' with prefix separated. "
            "Return JSON {{\"grammar_table\": \"<table>...</table>\"}}"
        ),
    }

    if pos in templates:
        prompt = templates[pos].format(word=card.word)
    else:
        prompt = (
            f"Provide grammar info for '{card.word}'. "
            'Return JSON {"grammar_table": "..."}'
        )
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(prompt)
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
        metrics.log("generate_grammar", prompt, raw, duration, status)


def generate_image_prompt(card: Card) -> None:
    """Короткий промт на языке слова; JSON с 'image_prompt'."""
    word = card.word
    lang = detect_language(word)
    if lang == "ru":
        prompt = (
            "Составь короткий промт для генерации изображения по слову '{w}' (не более 12 слов). "
            'Верни JSON {{"image_prompt": "<промт>"}}'
        ).format(w=word)
    else:
        prompt = (
            "Formuliere einen kurzen Prompt zur Bildgenerierung für das Wort '{w}' (höchstens 12 Wörter). "
            'Gib JSON {{"image_prompt": "<Prompt>"}} zurück'
        ).format(w=word)
    logger.debug("LLM prompt: %s", prompt[:200])
    start = time.perf_counter()
    raw = llm.ask(prompt)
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
        metrics.log("generate_image_prompt", prompt, raw, duration, status)


# ───────────────────────── сборщик карточки ─────────────────────── #

def build_card(word: str) -> Card:
    """Полный пятишаговый конвейер создания Card."""
    metrics.reset()
    card = Card(word=word)

    # определяем направление перевода
    src_lang = detect_language(word)          # 'ru' или 'de'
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
