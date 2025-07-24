import logging
import os
from typing import Optional

import openai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

ENABLE = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"

def generate_image(word: str, lang: str) -> Optional[str]:
    """Generate an image for given word and language.

    Returns URL to the generated image or None on failure.
    """
    if not ENABLE:
        logger.info("Image generation disabled")
        return None

    prompt = f"{word} in {lang} context"
    try:
        logger.info("Generating image with prompt: %s", prompt)
        resp = openai.Image.create(prompt=prompt, n=1, size="512x512")
        url = resp["data"][0]["url"]
        logger.info("Image generated: %s", url)
        return url
    except Exception as exc:
        logger.error("Image generation failed: %s", exc)
        return None
