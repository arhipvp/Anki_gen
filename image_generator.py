import logging
import os
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv
from urllib.parse import quote_plus

load_dotenv()

logger = logging.getLogger(__name__)

IMAGE_API_URL = os.getenv(
    "IMAGE_API_URL", "https://image.pollinations.ai/prompt="
)
ENABLE = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
IMAGES_DIR = Path("images")


def _sanitize(word: str) -> str:
    return "_".join(word.split()).lower()


def generate_image(prompt: str) -> Optional[str]:
    """Generate an image using the Pollinations API.

    Returns local file path to the saved image or ``None`` on failure.
    """

    if not ENABLE:
        logger.info("Image generation disabled")
        return None

    if not prompt:
        logger.error("Empty prompt for image generation")
        return None

    IMAGES_DIR.mkdir(exist_ok=True)
    url = f"{IMAGE_API_URL}{quote_plus(prompt)}"
    logger.info("Requesting image: %s", url)
    try:
        resp = requests.get(url, timeout=60)
        if resp.status_code >= 400:
            logger.error("Image API error %s: %s", resp.status_code, resp.text)
        resp.raise_for_status()
        filename = _sanitize(prompt)[:50] + ".jpg"
        path = IMAGES_DIR / filename
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Image saved to %s", path)
        return str(path)
    except requests.RequestException as exc:
        logger.error("Image download failed: %s", exc)
        return None
    except Exception as exc:
        logger.error("Image generation failed: %s", exc)
        return None
