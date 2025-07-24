import os
import json
from typing import Dict

import openai
from dotenv import load_dotenv

load_dotenv()

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

SYSTEM_PROMPT = (
    "Ты помогаешь создавать простые карточки ANKI. "
    "Отвечай строго в JSON со следующими ключами: "
    "word, translation, definition, example, lang."
)


def generate_card(word: str) -> Dict[str, str]:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": word.strip()},
    ]
    response = openai.ChatCompletion.create(
        model="gpt-3.5-turbo",
        messages=messages,
    )
    content = response.choices[0].message.content.strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        # Если модель вернула невалидный JSON, попытаемся извлечь его между ```
        if "```" in content:
            start = content.find("{")
            end = content.rfind("}") + 1
            try:
                return json.loads(content[start:end])
            except Exception:
                pass
        return {}

