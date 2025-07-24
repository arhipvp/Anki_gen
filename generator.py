import os
import json
import logging
import re
from typing import Dict, Optional

import openai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

CARD_PROMPT_TEMPLATE = os.getenv(
    "CARD_GENERATION_PROMPT",
    'Создай ANKI-карточку для слова "{word}" на языке "{lang}". '
    'Верни результат в формате JSON с полями: word, translation, definition, example, lang.'
)

SYSTEM_PROMPT = (
    "Ты помогаешь создавать простые карточки ANKI. "
    "Отвечай строго в JSON со следующими ключами: "
    "word, translation, definition, example, lang."
)


def generate_card(word: str) -> Optional[Dict[str, str]]:
    """Generate a card using OpenRouter and return it as a dict."""

    lang = "ru" if re.search(r"[а-яА-Я]", word) else "de"
    user_prompt = CARD_PROMPT_TEMPLATE.format(word=word.strip(), lang=lang)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_prompt},
    ]
    try:
        response = openai.ChatCompletion.create(model="gpt-3.5-turbo", messages=messages)
        content = response.choices[0].message.content.strip()
        return json.loads(content)
    except Exception as e:
        logger.error("Failed to generate or parse card: %s", e)
        return None

