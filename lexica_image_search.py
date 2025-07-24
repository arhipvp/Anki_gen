import logging
import os
from typing import Optional
from urllib.parse import quote_plus

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

LEXICA_SEARCH_URL = os.getenv(
    "LEXICA_SEARCH_URL", "https://lexica.art/api/v1/search?q="
)


def search_lexica_image(prompt: str) -> Optional[str]:
    """Поиск изображения через Lexica API. Возвращает URL картинки или None."""
    if not prompt:
        logger.error("Empty prompt for Lexica search")
        return None
    url = f"{LEXICA_SEARCH_URL}{quote_plus(prompt)}"
    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        images = data.get("images") or []
        if not images:
            logger.info("No images found on Lexica for '%s'", prompt)
            return None
        first = images[0] or {}
        return first.get("srcSmall") or first.get("src")
    except requests.RequestException as exc:
        logger.error("Lexica request failed: %s", exc)
        return None
    except Exception as exc:
        logger.error("Failed to parse Lexica response: %s", exc)
        return None
