import os
import json
import logging
from typing import Dict, Optional, List
import re

import openai
from openai.error import RateLimitError
from dotenv import load_dotenv

from anki_client import get_model_fields, refresh_model_fields

PROMPTS_FILE = os.getenv("PROMPTS_FILE", "prompts.json")

load_dotenv()

logger = logging.getLogger(__name__)


class RateLimitException(Exception):
    """Raised when the LLM API rate limit is exceeded."""


def _load_prompts() -> Dict[str, Dict[str, str]]:
    """Load prompt templates from ``PROMPTS_FILE``."""
    try:
        with open(PROMPTS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            logger.debug("Prompts loaded from %s: %s", PROMPTS_FILE, data)
            return data
    except FileNotFoundError:
        logger.warning("Prompts file %s not found", PROMPTS_FILE)
        return {}
    except Exception as exc:
        logger.error("Failed to read prompts file %s: %s", PROMPTS_FILE, exc)
        return {}

PROMPTS = _load_prompts()

MODEL_FIELDS: List[str] = get_model_fields()
LLM_FIELDS: List[str] = ["FrontText", "BackText", "GrammarTable"]
LLM_FIELDS_CSV = ", ".join(LLM_FIELDS)


def _build_field_mapping(model_fields: List[str]) -> Dict[str, str]:
    """Return mapping from LLM fields to Anki model fields."""

    mapping: Dict[str, str] = {}
    if not model_fields:
        return mapping

    # Front and Back are mapped by order
    mapping["FrontText"] = model_fields[0]
    if len(model_fields) > 1:
        mapping["BackText"] = model_fields[1]
    else:
        mapping["BackText"] = model_fields[0]

    # Try to find a dedicated field for the grammar table
    grammar_field = next(
        (f for f in model_fields if "gram" in f.lower()), None
    )
    if not grammar_field:
        grammar_field = model_fields[-1]
    mapping["GrammarTable"] = grammar_field
    return mapping


FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

IMAGE_PROMPT_SYSTEM = os.getenv(
    "IMAGE_PROMPT_SYSTEM",
    "You generate short English prompts for AI image generation.",
)
IMAGE_PROMPT_TEMPLATE = os.getenv(
    "IMAGE_PROMPT_TEMPLATE",
    "Generate a short English prompt describing the word '{word}'. Mention the subject, style or context. Return one line only.",
)

# Helper to access prompts from the loaded JSON
def _get_prompt(lang: str, key: str) -> Optional[str]:
    value = PROMPTS.get(lang, {}).get(key)
    if value and "{fields}" in value:
        value = value.format(fields=LLM_FIELDS_CSV)
    return value

# Global counter of OpenAI requests for debugging
REQUEST_COUNT = 0


def generate_card(word: str, lang: str) -> Optional[Dict[str, str]]:
    """Generate a card using OpenRouter and return it as a dict."""

    global REQUEST_COUNT, MODEL_FIELDS, FIELD_MAPPING
    # Refresh model fields in case Anki became available after startup
    fresh_fields = refresh_model_fields()
    if fresh_fields:
        MODEL_FIELDS = fresh_fields
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)
    prompt_template = _get_prompt(lang, "prompt_template")
    system_prompt = _get_prompt(lang, "system_prompt")

    if not prompt_template or not system_prompt:
        logger.error("Prompts for language '%s' not found", lang)
        return None

    user_prompt = (
        prompt_template.format(word=word.strip())
        + f" Верни плоский JSON с полями: {LLM_FIELDS_CSV}, где значения — строки. "
        "Не используй вложенные объекты."
    )
    logger.info("System prompt: %s", system_prompt)
    logger.info("Final prompt: %s", user_prompt)

    logger.debug(
        "Using API key ...%s, model=%s, base_url=%s",
        (openai.api_key or "")[-4:],
        MODEL_NAME,
        openai.api_base,
    )

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    try:
        REQUEST_COUNT += 1
        headers = openai.util.api_key_to_header(openai, openai.api_key or "")
        logger.debug(
            "Request #%s to OpenAI: model=%s, base_url=%s, headers=%s, payload=%s",
            REQUEST_COUNT,
            MODEL_NAME,
            openai.api_base,
            headers,
            messages,
        )
        response = openai.ChatCompletion.create(
            model=MODEL_NAME,
            messages=messages,
        )
        logger.debug("OpenAI raw response: %s", response)
        content = response.choices[0].message.content.strip()
        logger.info("Raw LLM response: %s", content)

        # Remove surrounding code fences if present
        if content.startswith("```"):
            content = content[3:]
            if content.lstrip().startswith("json"):
                content = content.lstrip()[4:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()

        parsed = json.loads(content)
        logger.info("Parsed JSON from LLM: %s", parsed)
        mapped: Dict[str, str] = {}
        for llm_key, anki_key in FIELD_MAPPING.items():
            value = parsed.get(llm_key)
            if value is None:
                logger.error("Field '%s' missing in LLM response", llm_key)
                return None
            if isinstance(value, str) and (value.strip() == "" or value.strip().startswith("{")):
                logger.warning(
                    "Field '%s' seems empty or contains JSON: %s",
                    llm_key,
                    value,
                )
            if isinstance(value, str):
                nested = value.strip()
                if nested.startswith("{"):
                    try:
                        nested_obj = json.loads(nested)
                        if isinstance(nested_obj, dict):
                            logger.info(
                                "Parsed nested JSON for field '%s': %s",
                                llm_key,
                                nested_obj,
                            )
                            value = "\n".join(f"{k}: {v}" for k, v in nested_obj.items())
                    except Exception as parse_exc:
                        logger.warning(
                            "Failed to parse nested JSON in field '%s': %s",
                            llm_key,
                            parse_exc,
                        )
            if isinstance(value, dict):
                extracted = value.get("definition") or value.get("example")
                if extracted:
                    value = extracted
                    logger.warning(
                        "Extracted '%s' from nested dict for field '%s'", extracted, llm_key
                    )
                else:
                    logger.warning(
                        "\u274C Формат ответа от ИИ некорректен. Проверь промт или шаблон."
                    )
                    return None
            if not isinstance(value, str):
                try:
                    value = str(value)
                except Exception as conv_exc:
                    logger.error(
                        "Failed to convert field '%s' to str: %s", llm_key, conv_exc
                    )
                    return None
            mapped[anki_key] = value
        logger.info("Mapped card JSON: %s", mapped)
        return mapped
    except RateLimitError as rl_exc:
        logger.warning(
            "Rate limit error for model %s after %s requests: %s",
            MODEL_NAME,
            REQUEST_COUNT,
            rl_exc,
        )
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        logger.error("OpenAI API error %s: %s", status, api_exc)
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        return None
    except Exception as e:
        logger.error("Failed to generate or parse card: %s", e)
        return None


def translate_text(text: str, source_lang: str, target_lang: str) -> Optional[str]:
    """Translate ``text`` from ``source_lang`` to ``target_lang`` using the LLM."""

    messages = [
        {
            "role": "system",
            "content": (
                f"You are a translator from {source_lang} to {target_lang}."
                " Respond only with the translated text."
            ),
        },
        {"role": "user", "content": text},
    ]

    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        translation = response.choices[0].message.content.strip()
        logger.info("Translation result: %s", translation)
        return translation
    except RateLimitError as rl_exc:
        logger.warning(
            "Rate limit error for model %s after %s requests: %s",
            MODEL_NAME,
            REQUEST_COUNT,
            rl_exc,
        )
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        logger.error("OpenAI API error %s: %s", status, api_exc)
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        return None
    except Exception as exc:
        logger.error("Failed to translate text: %s", exc)
        return None


def generate_translation_card(
    text: str, source_lang: str, target_lang: str
) -> Optional[Dict[str, str]]:
    """Create a card with ``text`` translated from ``source_lang`` to ``target_lang``."""

    global MODEL_FIELDS, FIELD_MAPPING
    fresh_fields = refresh_model_fields()
    if fresh_fields:
        MODEL_FIELDS = fresh_fields
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    translation = translate_text(text, source_lang, target_lang)
    if translation is None:
        return None

    if len(MODEL_FIELDS) < 2:
        logger.error("Not enough model fields to build a translation card: %s", MODEL_FIELDS)
        return None

    card = {
        MODEL_FIELDS[0]: text,
        MODEL_FIELDS[1]: translation,
    }
    logger.info("Generated translation card: %s", card)
    return card


def generate_image_prompt(word: str, lang: str) -> str:
    """Generate an English prompt for image creation.

    If the LLM fails to return a prompt, the original ``word`` is returned.
    """

    if not word:
        return word

    user_prompt = IMAGE_PROMPT_TEMPLATE.format(word=word.strip(), lang=lang)
    messages = [
        {"role": "system", "content": IMAGE_PROMPT_SYSTEM},
        {"role": "user", "content": user_prompt},
    ]

    try:
        response = openai.ChatCompletion.create(
            model=MODEL_NAME,
            messages=messages,
        )
        prompt = response.choices[0].message.content.strip()
        if not prompt:
            return word
        logger.info("Image prompt generated: %s", prompt)
        return prompt
    except Exception as exc:
        logger.error("Failed to generate image prompt: %s", exc)
        return word

