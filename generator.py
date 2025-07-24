import os
import json
import logging
from typing import Dict, Optional, List

import openai
from openai.error import RateLimitError
from dotenv import load_dotenv

from anki_client import get_model_fields

PROMPTS_FILE = os.getenv("PROMPTS_FILE", "prompts.json")

load_dotenv()

logger = logging.getLogger(__name__)


class RateLimitException(Exception):
    """Raised when the LLM API rate limit is exceeded."""


def _load_prompts() -> Dict[str, Dict[str, str]]:
    """Load prompt templates from ``PROMPTS_FILE``."""
    try:
        with open(PROMPTS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        logger.warning("Prompts file %s not found, using defaults", PROMPTS_FILE)
        return {}
    except Exception as exc:
        logger.error("Failed to read prompts file %s: %s", PROMPTS_FILE, exc)
        return {}

PROMPTS = _load_prompts()

MODEL_FIELDS: List[str] = get_model_fields()
LLM_FIELDS: List[str] = ["FrontText", "BackText"]
LLM_FIELDS_CSV = ", ".join(LLM_FIELDS)
FIELD_MAPPING = dict(zip(LLM_FIELDS, MODEL_FIELDS))
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

# Prompt templates for different languages. Can be overridden via environment
# variables. LLM answers using the standard keys defined in ``LLM_FIELDS``.
DEFAULT_PROMPT_TEMPLATE_DE = (
    "Сгенерируй немецкое предложение с использованием слова \"{word}\". "
    "Выдели это слово жирным. Затем сделай точный перевод предложения на русский."
)
DEFAULT_PROMPT_TEMPLATE_RU = (
    "Сгенерируй перевод, определение и пример использования слова \"{word}\"."
)
DEFAULT_SYSTEM_PROMPT_DE = (
    "Ты помогаешь создавать простые карточки ANKI. "
    "Отвечай строго в JSON со следующими ключами: {fields}."
)
DEFAULT_SYSTEM_PROMPT_RU = (
    "Ты помогаешь изучать русские слова. "
    "Отвечай строго в JSON со следующими ключами: {fields}."
)

PROMPT_TEMPLATE_DE = PROMPTS.get("de", {}).get(
    "prompt_template",
    DEFAULT_PROMPT_TEMPLATE_DE,
)
PROMPT_TEMPLATE_RU = PROMPTS.get("ru", {}).get(
    "prompt_template",
    DEFAULT_PROMPT_TEMPLATE_RU,
)

SYSTEM_PROMPT_DE = (
    PROMPTS.get("de", {}).get("system_prompt", DEFAULT_SYSTEM_PROMPT_DE)
).format(fields=LLM_FIELDS_CSV)
SYSTEM_PROMPT_RU = (
    PROMPTS.get("ru", {}).get("system_prompt", DEFAULT_SYSTEM_PROMPT_RU)
).format(fields=LLM_FIELDS_CSV)


def generate_card(word: str, lang: str) -> Optional[Dict[str, str]]:
    """Generate a card using OpenRouter and return it as a dict."""

    if lang == "de":
        prompt_template = PROMPT_TEMPLATE_DE
        system_prompt = SYSTEM_PROMPT_DE
    elif lang == "ru":
        prompt_template = PROMPT_TEMPLATE_RU
        system_prompt = SYSTEM_PROMPT_RU
    else:
        prompt_template = PROMPT_TEMPLATE_DE
        system_prompt = SYSTEM_PROMPT_DE

    user_prompt = (
        prompt_template.format(word=word.strip())
        + f" Верни плоский JSON с полями: {LLM_FIELDS_CSV}, где значения — строки. "
        "Не используй вложенные объекты."
    )
    logger.info("System prompt: %s", system_prompt)
    logger.info("Final prompt: %s", user_prompt)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    try:
        response = openai.ChatCompletion.create(
            model=MODEL_NAME,
            messages=messages,
        )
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
        logger.error("OpenAI API rate limit exceeded: %s", rl_exc)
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

