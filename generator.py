import os
import json
import logging
from typing import Dict, Optional

import openai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

CARD_PROMPT_TEMPLATE = os.getenv(
    "CARD_PROMPT_TEMPLATE",
    'Сгенерируй немецкое предложение с использованием слова "{word}". '
    'Выдели это слово жирным. Затем сделай точный перевод предложения на русский. '
    'Верни JSON с полями: front, back'
)

SYSTEM_PROMPT = (
    "Ты помогаешь создавать простые карточки ANKI. "
    "Отвечай строго в JSON со следующими ключами: front, back."
)


def generate_card(word: str, lang: str) -> Optional[Dict[str, str]]:
    """Generate a card using OpenRouter and return it as a dict."""

    user_prompt = CARD_PROMPT_TEMPLATE.format(word=word.strip())
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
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
        return parsed
    except Exception as e:
        logger.error("Failed to generate or parse card: %s", e)
        return None

