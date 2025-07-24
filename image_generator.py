import logging
import os
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

API_KEY = os.getenv("OPENROUTER_API_KEY")
API_BASE = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
IMAGE_MODEL = os.getenv("IMAGE_MODEL", "google/gemini-2.0-flash-exp:free")
ENABLE = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
IMAGES_DIR = Path("images")


def _sanitize(word: str) -> str:
    return "_".join(word.split()).lower()


def generate_image(word: str, lang: str) -> Optional[str]:
    """Generate an image for the given word using OpenRouter.

    Returns local file path to the saved image or ``None`` on failure.
    """
    if not ENABLE:
        logger.info("Image generation disabled")
        return None
    if not API_KEY:
        logger.error("OPENROUTER_API_KEY not set")
        return None

    IMAGES_DIR.mkdir(exist_ok=True)
    prompt = f"Создай изображение, иллюстрирующее слово '{word}'"
    payload = {
        "model": IMAGE_MODEL,
        "messages": [
            {
                "role": "user",
                "content": [{"type": "text", "text": prompt}],
            }
        ],
        "response_format": {"type": "image_url"},
    }
    headers = {"Authorization": f"Bearer {API_KEY}"}
    url = API_BASE.rstrip("/") + "/chat/completions"
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=60)
        if resp.status_code in (405, 429, 500):
            logger.error("Image API error %s: %s", resp.status_code, resp.text)
        resp.raise_for_status()
        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            logger.error("No choices in image response")
            return None
        content = choices[0].get("message", {}).get("content")
        image_url = None
        if isinstance(content, list):
            for item in content:
                if isinstance(item, dict) and "image_url" in item:
                    image_url = item["image_url"].get("url")
                    break
        elif isinstance(content, str):
            image_url = content.strip()
        if not image_url:
            logger.error("Image URL missing in response: %s", content)
            return None
        logger.info("Downloading generated image from %s", image_url)
        img_resp = requests.get(image_url, timeout=60)
        img_resp.raise_for_status()
        filename = _sanitize(word) + ".jpg"
        path = IMAGES_DIR / filename
        with open(path, "wb") as f:
            f.write(img_resp.content)
        logger.info("Image saved to %s", path)
        return str(path)
    except requests.RequestException as exc:
        logger.error("Image generation request failed: %s", exc)
        return None
    except Exception as exc:
        logger.error("Image generation failed: %s", exc)
        return None
