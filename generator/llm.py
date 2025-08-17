import json
import logging
import os
import re
import time
from pathlib import Path
from functools import lru_cache
from typing import Dict, List, Optional

from telegram_logger import notify_admins

import openai
from openai.error import (
    APIConnectionError,
    APIError,
    RateLimitError,
    ServiceUnavailableError,
    Timeout,
)
from dotenv import load_dotenv

from anki_client import get_model_fields, refresh_model_fields
from anki_gen.card import Card
from utils.json import JSONParseError, parse_json
from utils import grammar
from . import metrics, prompts

# --- конфиг ---
load_dotenv()
logger = logging.getLogger(__name__)

# Пытаемся импортировать settings (если проект использует pydantic-настройки)
try:
    from settings import settings  # type: ignore
except Exception:
    settings = None  # fallback на .env

# Единая точка конфигурации с приоритетом settings, затем .env/дефолты
openai.api_key = (getattr(settings, "OPENROUTER_API_KEY", None)
                  or os.getenv("OPENROUTER_API_KEY"))
openai.api_base = (getattr(settings, "OPENROUTER_BASE_URL", None)
                   or os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"))
MODEL_NAME = (getattr(settings, "LLM_MODEL", None)
              or os.getenv("LLM_MODEL"))
if not MODEL_NAME:
    raise RuntimeError("LLM_MODEL is not configured")
REQUEST_TIMEOUT = (getattr(settings, "OPENAI_REQUEST_TIMEOUT", None)
                   or float(os.getenv("OPENAI_REQUEST_TIMEOUT", "30")))
MAX_RETRIES = (getattr(settings, "LLM_MAX_RETRIES", None)
               or int(os.getenv("LLM_MAX_RETRIES", "3")))
RETRY_BACKOFF = (getattr(settings, "LLM_RETRY_BACKOFF", None)
                 or float(os.getenv("LLM_RETRY_BACKOFF", "1")))

REQUEST_COUNT = 0


def _ensure_api_key() -> None:
    """Убедиться, что настроен ключ для OpenAI."""
    if not openai.api_key:
        msg = (
            "OpenAI API key is not configured. "
            "Set OPENROUTER_API_KEY environment variable or settings.OPENROUTER_API_KEY"
        )
        logger.critical(msg)
        raise RuntimeError(msg)

# --- загрузка вспомогательных файлов ---
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent

try:
    with open(ROOT / "group_prompts.json", encoding="utf-8") as f:
        GROUP_PROMPTS = json.load(f)
except Exception as exc:  # noqa: BLE001 - log and fallback
    logger.error("Failed to load group_prompts.json: %s", exc)
    GROUP_PROMPTS = {}

try:
    with open(ROOT / "field_groups.json", encoding="utf-8") as f:
        FIELD_GROUPS = json.load(f)
except Exception as exc:  # noqa: BLE001 - log and fallback
    logger.error("Failed to load field_groups.json: %s", exc)
    FIELD_GROUPS = {}


class RateLimitException(Exception):
    """Raised when the LLM API rate limit is exceeded."""


def _chat_completion_with_retries(**kwargs):
    """Call OpenAI ChatCompletion with retries and exponential backoff."""
    _ensure_api_key()
    delay = RETRY_BACKOFF
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return openai.ChatCompletion.create(**kwargs)
        except (RateLimitError, Timeout, APIError, APIConnectionError, ServiceUnavailableError) as exc:
            is_rate = (
                isinstance(exc, RateLimitError)
                or getattr(exc, "http_status", None) == 429
                or "rate limit" in str(exc).lower()
            )
            if attempt == MAX_RETRIES:
                if is_rate:
                    raise RateLimitException(str(exc)) from exc
                raise
            logger.warning("LLM request failed (%s/%s): %s", attempt, MAX_RETRIES, exc)
            time.sleep(delay)
            delay *= 2


MODEL_FIELDS: List[str] = get_model_fields()
FIELD_MAPPING: Dict[str, str] = {}


def _build_field_mapping(model_fields: List[str]) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    if not model_fields:
        return mapping

    mapping["word"] = model_fields[0]
    mapping["translation"] = model_fields[1] if len(model_fields) > 1 else model_fields[0]

    sentence_field = next((f for f in model_fields if "sentence" in f.lower()), None) or model_fields[-1]
    mapping["sentence"] = sentence_field

    sentence_tr_field = next((f for f in model_fields if "sentence_translation" in f.lower()), None) or model_fields[-1]
    mapping["sentence_translation"] = sentence_tr_field

    image_field = next(
        (f for f in model_fields if any(x in f.lower() for x in ["image", "img", "picture"])),
        None,
    ) or model_fields[-1]
    mapping["image_prompt"] = image_field

    grammar_field = next((f for f in model_fields if "gram" in f.lower()), None) or model_fields[-1]
    mapping["grammar_table"] = grammar_field

    if "artikel_d" in model_fields:
        mapping["Artikel"] = "artikel_d"
    if "plural_d" in model_fields:
        mapping["Plural"] = "plural_d"
    return mapping


def _postprocess_grammar(value: str) -> str:
    """Convert plain-text grammar info into HTML."""
    if "<table" not in value.lower():
        value = "<div class='gramm'>" + value.replace("\n", "<br>") + "</div>"
    return value


def _ensure_bold(word: str, text: str) -> str:
    """Wrap the first occurrence of ``word`` in ``text`` with **bold**."""
    if "**" in text or "<b>" in text:
        return text
    # сначала пробуем подсветить артикль вместе со словом
    article_re = (
        r"\b(der|die|das|den|dem|des|ein|eine|einen|einem|einer|eines|"
        r"kein|keine|keinen|keinem|keiner|keines)\s+" + re.escape(word) + r"\b"
    )
    compiled_article = re.compile(article_re, re.IGNORECASE)
    match = compiled_article.search(text)
    if match:
        return compiled_article.sub(lambda m: f"**{m.group(0)}**", text, count=1)

    pattern = re.compile(re.escape(word), re.IGNORECASE)
    return pattern.sub(lambda m: f"**{m.group(0)}**", text, count=1)


def _map_to_model_fields(fields: Dict[str, str]) -> Dict[str, str]:
    """Map universal keys to actual Anki model fields."""
    mapped: Dict[str, str] = {}
    for key, value in fields.items():
        dest = FIELD_MAPPING.get(key, key)
        mapped[dest] = value
    return mapped


FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)


TRUNCATE = 2000
TRUNCATE_RESPONSE = 1500
SYSTEM_JSON_ONLY = (
    "Ты ассистент, который отвечает только плоским JSON без пояснений и без ```."
    " Никакого markdown или текста вне JSON."
)

def ask(messages: List[Dict[str, str]]) -> str:
    """Отправить список ``messages`` в LLM и вернуть необработанный ответ."""
    dump = json.dumps(messages, ensure_ascii=False)
    logger.debug("LLM messages: %s", dump[:200])
    notify_admins("\u27A1\uFE0F \u041Eтправка в LLM", f"{MODEL_NAME}:\n{dump[:TRUNCATE]}")
    try:
        response = _chat_completion_with_retries(
            model=MODEL_NAME,
            messages=messages,
            response_format={"type": "json_object"},
            request_timeout=REQUEST_TIMEOUT,
        )
        raw = response.choices[0].message.content.strip()
    except RateLimitException:
        raise
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        logger.error("OpenAI API error %s: %s", status, api_exc)
        raise
    except Exception as exc:
        logger.error("Failed to call LLM: %s", exc)
        raise
    logger.debug("LLM raw: %s", raw[:500])
    notify_admins("\u2B05\uFE0F \u041Eтвет LLM", f"{MODEL_NAME}:\n{raw[:TRUNCATE_RESPONSE]}")
    return raw
def ask_llm_json(prompt: str) -> Dict[str, str]:
    """Send prompt to LLM and parse JSON response."""
    logger.info("LLM prompt: %s", prompt)
    notify_admins("\u27A1\uFE0F \u041Eтправка в LLM", f"{MODEL_NAME}:\n{prompt[:TRUNCATE]}")

    messages = [
        {"role": "system", "content": SYSTEM_JSON_ONLY},
        {"role": "user", "content": prompt},
    ]

    for attempt in range(2):
        response = _chat_completion_with_retries(
            model=MODEL_NAME,
            messages=messages,
            response_format={"type": "json_object"},
            request_timeout=REQUEST_TIMEOUT,
        )
        content = response.choices[0].message.content.strip()
        logger.debug("LLM raw response: %s", content)
        notify_admins("\u2B05\uFE0F \u041Eтвет LLM", f"{MODEL_NAME}:\n{content[:TRUNCATE_RESPONSE]}")
        try:
            return parse_json(content)
        except JSONParseError:
            if attempt == 0:
                messages[1]["content"] += "\nОтветь снова, только JSON, без пояснений."
                continue
            logger.error("Failed to parse JSON after retry")
            logger.debug("LLM response content: %s", content)
            notify_admins("\u274C \u041Eшибка JSON", content[:TRUNCATE_RESPONSE])
            raise


@lru_cache(maxsize=128)
def detect_part_of_speech(word: str, lang: str) -> str:
    """Detect part of speech using LLM (cached)."""
    lang_display = {"ru": "русском", "de": "немецком"}.get(lang, lang)
    prompt = (
        f"Определи часть речи для слова '{word}' на {lang_display} языке. "
        "Ответь одним словом из списка: noun, verb, adj, adv, num, pron, det, "
        "prep, conj, part, modal, intj, sepverb или other."
    )
    start = time.perf_counter()
    status = "ok"
    try:
        resp = _chat_completion_with_retries(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": prompt}],
            request_timeout=REQUEST_TIMEOUT,
        )
        text = resp.choices[0].message.content.strip().lower()
    except Exception as exc:
        logger.error("Failed to detect part of speech: %s", exc)
        status = f"error:{exc}"
        metrics.log("detect_pos", prompt, str(exc), time.perf_counter() - start, status)
        return "other"
    metrics.log("detect_pos", prompt, text, time.perf_counter() - start, status)
    mapping = {
        "noun": "noun",
        "verb": "verb",
        "adj": "adj",
        "adv": "adv",
        "num": "num",
        "pron": "pron",
        "det": "det",
        "art": "det",
        "prep": "prep",
        "conj": "conj",
        "part": "part",
        "modal": "part",
        "intj": "intj",
        "sepverb": "sepverb",
    }
    for key, val in mapping.items():
        if key in text:
            return val
    return "other"


def card_to_anki_fields(card: Card) -> Dict[str, str]:
    """Convert a ``Card`` object to a dict mapped to the current Anki model fields."""
    data = {
        "word": card.word,
        "translation": card.translation,
        "sentence": card.front_text,
        "sentence_translation": card.back_text,
        "grammar_table": card.grammar_table,
        "image_prompt": card.image_prompt,
    }
    return _map_to_model_fields(data)


def generate_card(word: str, lang: str) -> Card:
    """Generate a :class:`~anki_gen.card.Card` using group prompts."""
    global MODEL_FIELDS, FIELD_MAPPING

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    collected: Dict[str, str] = {}

    pos = detect_part_of_speech(word, lang)

    word_de = word
    if lang == "ru":
        translated = translate_text(word, "ru", "de")
        if translated:
            word_de = translated

    target_lang = "ru" if lang == "de" else "de"
    lang_names = {"ru": "русский", "de": "немецкий"}
    target_lang_display = lang_names.get(target_lang, target_lang)
    lang_display = {"ru": "русском", "de": "немецком"}.get(lang, lang)

    for group, fields in FIELD_GROUPS.items():
        if group == "grammar":
            if not getattr(settings, "ENABLE_GRAMMAR", True):
                continue
            if pos == "noun":
                prompt_key = "grammar_noun"
            elif pos == "verb":
                prompt_key = "grammar_verb"
            elif pos == "adj":
                prompt_key = "grammar_adj"
            else:
                collected["grammar_table"] = ""
                continue
        else:
            prompt_key = group
        prompt_tmpl = GROUP_PROMPTS.get(prompt_key)
        if not prompt_tmpl:
            raise ValueError(f"Prompt for group '{prompt_key}' not found")

        sentence_text = collected.get("sentence", "")
        use_word = word_de if group == "grammar" else word

        prompt = prompt_tmpl.format(
            word=use_word,
            lang=lang_display,
            target_lang=target_lang_display,
            front_text=sentence_text,
            sentence_text=sentence_text,
        )
        logger.info("Prompt for %s: %s", group, prompt)
        data = ask_llm_json(prompt)
        logger.debug("Group %s -> fields %s -> response %s", group, fields, data)
        collected.update(data)

    if "sentence" in collected:
        collected["sentence"] = _ensure_bold(word, collected["sentence"])

    if getattr(settings, "ENABLE_GRAMMAR", True) and "grammar_table" in collected:
        table_raw = collected["grammar_table"]
        if pos == "verb" and not grammar.is_verb_table_complete(str(table_raw)):
            forms = grammar.fetch_verb_forms(word_de)
            table_raw = grammar.build_verb_table(forms)
        collected["grammar_table"] = _postprocess_grammar(str(table_raw))

    card = Card(
        word=collected.get("word", word),
        translation=collected.get("translation", ""),
        front_text=collected.get("sentence", ""),
        back_text=collected.get("sentence_translation", ""),
        grammar_table=collected.get("grammar_table", ""),
        image_prompt=collected.get("image_prompt", ""),
    )

    return card


def translate_text(text: str, source_lang: str, target_lang: str) -> Optional[str]:
    names_from = {"ru": "русского", "de": "немецкого", "en": "английского"}
    names_to = {"ru": "русский", "de": "немецкий", "en": "английский"}
    source_lang_name = names_from.get(source_lang, source_lang)
    target_lang_name = names_to.get(target_lang, target_lang)
    system_prompt = prompts._translation_system().format(
        source_lang=source_lang_name, target_lang=target_lang_name
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": text},
    ]

    logger.debug(
        "Translation messages:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    notify_admins(
        "\u27A1\uFE0F \u041Eбращение к LLM"
        f" {MODEL_NAME}:\n" + json.dumps(messages, indent=2, ensure_ascii=False)
    )

    try:
        response = _chat_completion_with_retries(
            model=MODEL_NAME,
            messages=messages,
            request_timeout=REQUEST_TIMEOUT,
        )
        translation = response.choices[0].message.content.strip()
        logger.debug("Translation LLM response: %s", translation)
        notify_admins(
            "\u2B05\uFE0F \u041Eтвет LLM"
            f" {MODEL_NAME}:\n" + translation
        )
        return translation
    except RateLimitException:
        raise
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        logger.error("OpenAI API error %s: %s", status, api_exc)
        return None
    except Exception as exc:
        logger.error("Failed to translate text: %s", exc)
        return None


def generate_translation_card(text: str, source_lang: str, target_lang: str) -> Optional[Dict[str, str]]:
    global MODEL_FIELDS, FIELD_MAPPING

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    translation = translate_text(text, source_lang, target_lang)
    if translation is None or len(MODEL_FIELDS) < 2:
        return None

    logger.debug("Translation card: %s -> %s", text, translation)

    card = {MODEL_FIELDS[0]: _ensure_bold(text, text), MODEL_FIELDS[1]: translation}
    return card


def generate_image_prompt(word: str, lang: str) -> str:
    if not word:
        return word

    user_prompt = prompts._image_template().format(word=word.strip())
    system_prompt = prompts._image_system()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    logger.debug(
        "Image prompt messages:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    notify_admins(
        "\u27A1\uFE0F \u041Eбращение к LLM"
        f" {MODEL_NAME}:\n" + json.dumps(messages, indent=2, ensure_ascii=False)
    )

    try:
        response = _chat_completion_with_retries(
            model=MODEL_NAME,
            messages=messages,
            request_timeout=REQUEST_TIMEOUT,
        )
        prompt = response.choices[0].message.content.strip()
        logger.debug("Image prompt LLM response: %s", prompt)
        notify_admins(
            "\u2B05\uFE0F \u041Eтвет LLM"
            f" {MODEL_NAME}:\n" + prompt
        )
        return prompt or word
    except Exception as exc:
        logger.error("Failed to generate image prompt: %s", exc)
        return word
