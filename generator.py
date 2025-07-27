import os
import json
import logging
import re
from typing import Dict, Optional, List
from pathlib import Path

import openai
from openai.error import RateLimitError
from dotenv import load_dotenv

from anki_client import get_model_fields, refresh_model_fields
from prompt_manager import PromptManager

# ────────────────────────────── #
#      Глобальные объекты        #
# ────────────────────────────── #

PROMPT_MANAGER: PromptManager | None = None     # инициализируется через init()
load_dotenv()
logger = logging.getLogger(__name__)

MODEL_FIELDS: List[str] = get_model_fields()
LLM_FIELDS: List[str] = ["FrontText", "BackText", "GrammarTable", "Image"]
LLM_FIELDS_CSV = ", ".join(LLM_FIELDS)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

DEFAULT_IMAGE_SYSTEM = "You generate short English prompts for AI image generation."
DEFAULT_IMAGE_TEMPLATE = (
    "Generate a short English prompt describing the word '{word}'. "
    "Mention the subject, style or context. Return one line only."
)
DEFAULT_TRANSLATION_SYSTEM = (
    "You are a translator from {source_lang} to {target_lang}. "
    "Respond only with the translated text."
)

REQUEST_COUNT = 0  # счётчик вызовов LLM


class RateLimitException(Exception):
    """Raised when the LLM API rate limit is exceeded."""


def init(prompt_manager: PromptManager) -> None:
    """Inject `PromptManager` instance (вызывается из bot.py)."""
    global PROMPT_MANAGER
    PROMPT_MANAGER = prompt_manager


# ────────────────────────────── #
#     Привязка полей Anki/LLM    #
# ────────────────────────────── #

def _build_field_mapping(model_fields: List[str]) -> Dict[str, str]:
    """Return mapping from LLM fields to Anki model fields."""
    mapping: Dict[str, str] = {}
    if not model_fields:
        return mapping

    mapping["FrontText"] = model_fields[0]
    mapping["BackText"] = model_fields[1] if len(model_fields) > 1 else model_fields[0]

    grammar_field = next((f for f in model_fields if "gram" in f.lower()), None) or model_fields[-1]
    mapping["GrammarTable"] = grammar_field

    image_field = next(
        (f for f in model_fields if any(x in f.lower() for x in ["image", "img", "picture"])),
        None,
    ) or model_fields[-1]
    mapping["Image"] = image_field

    # Support noun specific fields returned by the LLM
    if "artikel_d" in model_fields:
        mapping["Artikel"] = "artikel_d"
    if "plural_d" in model_fields:
        mapping["Plural"] = "plural_d"
    return mapping


FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)


# ────────────────────────────── #
#        Работа с промптами      #
# ────────────────────────────── #

def _get_prompt(lang: str, key: str) -> Optional[str]:
    """Точка доступа к PromptManager с подстановкой {fields}."""
    if PROMPT_MANAGER is None:
        return None
    value = PROMPT_MANAGER.get(lang, key)
    if value and "{fields}" in value:
        value = value.format(fields=LLM_FIELDS_CSV)
    return value


def _available_langs() -> List[str]:
    """Список языковых блоков, присутствующих в PromptManager."""
    if PROMPT_MANAGER:
        return list(PROMPT_MANAGER.list_langs().keys())
    return []


def get_prompt(lang: str, key: str) -> Optional[str]:
    """
    Многоступенчатый поиск промпта:
    1) exact lang + key
    2) lang + fallback-key (template / json_fallback)
    3) другие языки + key / fallback-key
    """
    value = _get_prompt(lang, key)
    if value:
        return value

    fallback_keys = ("prompt_template", "prompt_json_fallback")
    for fk in fallback_keys:
        if key != fk:
            value = _get_prompt(lang, fk)
            if value:
                return value

    for other_lang in _available_langs():
        if other_lang in (lang, "image", "translation"):
            continue
        value = _get_prompt(other_lang, key)
        if value:
            return value
        for fk in fallback_keys:
            value = _get_prompt(other_lang, fk)
            if value:
                return value
    return None


def reload_prompts() -> None:
    """
    Вызывается из bot `/reload_prompts`.
    Здесь достаточно перечитать данные через PromptManager,
    поэтому просто логируем (PromptManager уже обновился в боте).
    """
    logger.info("Prompts reloaded (generator cache remains dynamic)")


REQUIRED_KEYS = [
    "prompt_template",
    "prompt_noun_card",
    "prompt_basic_translation",
    "prompt_json_fallback",
    "prompt_rich_card",
    "system_prompt",
]


def validate_prompts(langs: List[str]) -> bool:
    """Проверка, что у каждого `lang` есть все `REQUIRED_KEYS`."""
    manager = PROMPT_MANAGER
    if manager is None:
        path = Path(os.getenv("PROMPTS_FILE", "prompts.json"))
        if path.exists():
            manager = PromptManager(path)
        else:
            return False
    for lang in langs:
        for key in REQUIRED_KEYS:
            if manager.get(lang, key) is None:
                # try reload from default prompts if current manager lacks data
                path = Path(os.getenv("PROMPTS_FILE", "prompts.json"))
                if path.exists():
                    manager = PromptManager(path)
                    if manager.get(lang, key) is None:
                        return False
                else:
                    return False
    return True


def detect_prompt_key(fields: List[str]) -> str:
    """Выбор ключа промпта по структуре модели."""
    if all(k in fields for k in ["FrontText", "BackText", "Image", "GrammarTable"]):
        key = "prompt_rich_card"
    elif "artikel_d" in fields and "plural_d" in fields:
        key = "prompt_noun_card"
    elif "base_d" in fields and "base_e" in fields:
        key = "prompt_basic_translation"
    else:
        key = "prompt_json_fallback"
    logger.info("Detected prompt key: %s", key)
    return key


# ────────────────────────────── #
#   Вспомогательные системные    #
#   промпты (image / translate)  #
# ────────────────────────────── #

def _image_system() -> str:
    return _get_prompt("image", "system_prompt") or DEFAULT_IMAGE_SYSTEM


def _image_template() -> str:
    return _get_prompt("image", "prompt_template") or DEFAULT_IMAGE_TEMPLATE


def _translation_system() -> str:
    return _get_prompt("translation", "system_prompt") or DEFAULT_TRANSLATION_SYSTEM


# ────────────────────────────── #
#          LLM-генерация         #
# ────────────────────────────── #

def generate_card(word: str, lang: str) -> Optional[Dict[str, str]]:
    """
    Создать карточку на основе одного слова.
    Возвращает mapping {AnkiField: value} или None.
    """
    global MODEL_FIELDS, FIELD_MAPPING, REQUEST_COUNT

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    logger.info('Generating card for word "%s"', word)

    prompt_key = detect_prompt_key(MODEL_FIELDS)
    logger.info("Detected prompt key: %s", prompt_key)
    prompt_template = get_prompt(lang, prompt_key)
    system_prompt = get_prompt(lang, "system_prompt")

    if not prompt_template or not system_prompt:
        logger.error("Prompt '%s' for lang '%s' not found", prompt_key, lang)
        return None

    user_prompt = (
        prompt_template.format(word=word.strip())
        + f" Верни плоский JSON с полями: {LLM_FIELDS_CSV}, где значения — строки. "
        "Не используй вложенные объекты."
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    logger.info("System prompt: %s", system_prompt)
    logger.debug("User prompt: %s", user_prompt)
    logger.debug("Messages: %s", messages)
    logger.info("Sending prompt to LLM: %s", user_prompt)

    try:
        REQUEST_COUNT += 1
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        content = response.choices[0].message.content.strip()
        logger.info("Raw LLM response: %s", content)

        # убрать ``` и ```json
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.DOTALL).strip()

        parsed = json.loads(content)
        logger.info("Parsed card JSON: %s", parsed)

        mapped: Dict[str, str] = {}
        for llm_key, anki_key in FIELD_MAPPING.items():
            try:
                value = parsed[llm_key]
            except KeyError:
                logger.error("Field '%s' missing in LLM response", llm_key)
                return None

            # попытка распаковать вложенный JSON или dict
            if isinstance(value, str) and value.strip().startswith("{"):
                try:
                    nested = json.loads(value)
                    if isinstance(nested, dict):
                        value = "\n".join(f"{k}: {v}" for k, v in nested.items())
                except Exception:
                    pass
            elif isinstance(value, dict):
                value = next(iter(value.values()), "")

            mapped[anki_key] = str(value)

        logger.info("Mapped card JSON: %s", mapped)
        return mapped

    except RateLimitError as rl_exc:
        logger.warning("Rate limit (%s) after %s requests", MODEL_NAME, REQUEST_COUNT)
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        logger.error("OpenAI API error %s: %s", status, api_exc)
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        return None
    except Exception as exc:
        logger.error("Failed to generate or parse card: %s", exc)
        return None


def translate_text(text: str, source_lang: str, target_lang: str) -> Optional[str]:
    """LLM-перевод текста."""
    logger.info(
        "Translating text from '%s' to '%s'", source_lang, target_lang
    )
    system_prompt = _translation_system().format(
        source_lang=source_lang, target_lang=target_lang
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": text},
    ]
    logger.debug("Translation system prompt: %s", system_prompt)
    logger.debug("Translation messages: %s", messages)

    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        translation = response.choices[0].message.content.strip()
        logger.info("Translation result: %s", translation)
        return translation
    except RateLimitError as rl_exc:
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        logger.error("OpenAI API error %s: %s", status, api_exc)
        return None
    except Exception as exc:
        logger.error("Failed to translate text: %s", exc)
        return None


def generate_translation_card(
    text: str, source_lang: str, target_lang: str
) -> Optional[Dict[str, str]]:
    """Карточка вида Front=оригинал, Back=перевод."""
    global MODEL_FIELDS, FIELD_MAPPING

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    translation = translate_text(text, source_lang, target_lang)
    if translation is None or len(MODEL_FIELDS) < 2:
        return None

    card = {MODEL_FIELDS[0]: text, MODEL_FIELDS[1]: translation}
    logger.info("Generated translation card: %s", card)
    return card


def generate_image_prompt(word: str, lang: str) -> str:
    """Создать короткий англ. промпт для генерации изображения."""
    if not word:
        return word

    logger.info("Generating image prompt for word '%s'", word)

    user_prompt = _image_template().format(word=word.strip(), lang=lang)
    system_prompt = _image_system()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    logger.debug("Image system prompt: %s", system_prompt)
    logger.debug("Image user prompt: %s", user_prompt)
    logger.debug("Image messages: %s", messages)

    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        prompt = response.choices[0].message.content.strip()
        logger.info("Image prompt generated: %s", prompt if prompt else word)
        return prompt or word
    except Exception as exc:
        logger.error("Failed to generate image prompt: %s", exc)
        return word
