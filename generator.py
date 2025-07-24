import os
import json
import logging
from typing import Dict, Optional, List

import openai
from dotenv import load_dotenv

from anki_client import get_model_fields

load_dotenv()

logger = logging.getLogger(__name__)

MODEL_FIELDS: List[str] = get_model_fields()
FIELDS_CSV = ", ".join(MODEL_FIELDS)
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# Prompt templates for different languages. Can be overridden via environment
# variables. The German template already returns the "front" and "back" fields
# expected by Anki, the Russian one provides a richer structure.
PROMPT_TEMPLATE_DE = os.getenv(
    "PROMPT_TEMPLATE_DE",
    'Сгенерируй немецкое предложение с использованием слова "{word}". '
    'Выдели это слово жирным. Затем сделай точный перевод предложения на русский.'
)

PROMPT_TEMPLATE_RU = os.getenv(
    "PROMPT_TEMPLATE_RU",
    'Сгенерируй перевод, определение и пример использования слова "{word}".'
)

SYSTEM_PROMPT_DE = (
    "Ты помогаешь создавать простые карточки ANKI. "
    f"Отвечай строго в JSON со следующими ключами: {FIELDS_CSV}."
)

SYSTEM_PROMPT_RU = (
    "Ты помогаешь изучать русские слова. "
    f"Отвечай строго в JSON со следующими ключами: {FIELDS_CSV}."
)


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
        + f" Верни JSON с полями: {FIELDS_CSV}"
    )
    logger.info("Final prompt: %s", user_prompt)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]
    try:
        response = openai.ChatCompletion.create(
            model="gpt-3.5-turbo", messages=messages
        )
        content = response.choices[0].message.content.strip()
        logger.info("Raw LLM response: %s", content)
        parsed = json.loads(content)
        logger.info("Parsed JSON from LLM: %s", parsed)
        for field in MODEL_FIELDS:
            if not parsed.get(field):
                raise ValueError(f"Field '{field}' missing or empty")
        return parsed
    except Exception as e:
        logger.error("Failed to generate or parse card: %s", e)
        return None

