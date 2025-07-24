import logging
import os
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
from urllib.parse import quote_plus

import requests
import openai
from openai.error import OpenAIError
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

IMAGE_API_URL = os.getenv("IMAGE_API_URL", "https://image.pollinations.ai/prompt/").rstrip("/") + "/"
ENABLE = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
IMAGES_DIR = Path("images")

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

IMAGE_PROMPT_SYSTEM = os.getenv(
    "IMAGE_PROMPT_SYSTEM",
    "You generate short English prompts for AI image generation."
)
IMAGE_PROMPT_TEMPLATE = os.getenv(
    "IMAGE_PROMPT_TEMPLATE",
    "Generate a short English prompt describing the word '{word}'. Mention the subject, style or context. Return one line only."
)

@dataclass
class ImageResult:
    """Result of an image generation request."""
    path: Optional[str]
    error: Optional[str] = None

def _sanitize(word: str) -> str:
    """Return a safe filename fragment derived from ``word``."""
    sanitized = re.sub(r"[^\w\-]", "_", word.lower())
    return sanitized[:100]

def generate_image_prompt(word: str) -> Optional[str]:
    """Return an English image prompt for ``word`` using the LLM."""
    if not word:
        logger.error("Empty word for prompt generation")
        return None
    user_prompt = IMAGE_PROMPT_TEMPLATE.format(word=word.strip())
    messages = [
        {"role": "system", "content": IMAGE_PROMPT_SYSTEM},
        {"role": "user", "content": user_prompt},
    ]
    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        prompt = response.choices[0].message.content.strip()
        logger.info("Image prompt generated: %s", prompt)
        return prompt
    except OpenAIError as exc:
        logger.error("LLM error while creating image prompt: %s", exc)
    except Exception as exc:
        logger.error("Failed to create image prompt: %s", exc)
    return None

def generate_with_pollinations(prompt: str) -> ImageResult:
    """Generate an image using the Pollinations API."""
    filename = _sanitize(prompt) + ".jpg"
    url = f"{IMAGE_API_URL}{quote_plus(prompt)}"
    logger.debug("Pollinations URL: %s", url)
    logger.info("Final image prompt: %s", prompt)
    logger.info("Requesting image: %s -> %s", url, filename)
    logger.info("Sending request to Pollinations...")

    try:
        resp = requests.get(url, timeout=60)
        if resp.status_code >= 400:
            logger.error(
                "Pollinations response status: %s - %s",
                resp.status_code,
                resp.text,
            )
            return ImageResult(None, f"HTTP {resp.status_code}")
        path = IMAGES_DIR / filename
        IMAGES_DIR.mkdir(exist_ok=True)
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("Pollinations image generation failed: %s", exc)
        return ImageResult(None, str(exc))

def search_lexica_image(prompt: str) -> Optional[str]:
    """Return image URL from Lexica search."""
    logger.debug("Trying Lexica search with prompt: %s", prompt)
    url = f"https://lexica.art/api/v1/search?q={quote_plus(prompt)}"
    try:
        resp = requests.get(url, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        images = data.get("images") or data.get("results") or []
        if not images:
            logger.warning("Lexica returned no results for: %s", prompt)
            return None
        first = images[0]
        image_url = first.get("src") or first.get("srcSmall") or first.get("url")
        logger.info("Lexica returned image URL: %s", image_url)
        return image_url
    except Exception as exc:
        logger.error("Lexica search failed: %s", exc)
        return None

def generate_image(prompt: str) -> ImageResult:
    """Generate an image using Pollinations with Lexica fallback."""
    logger.debug("Starting image generation for prompt: %s", prompt)
    if not ENABLE:
        logger.info("Image generation disabled")
        return ImageResult(None, "Генерация изображений отключена")

    if not prompt:
        logger.error("Empty prompt for image generation")
        return ImageResult(None, "Пустой промт для генерации изображения")

    pollinations = generate_with_pollinations(prompt)
    if pollinations.path:
        return pollinations

    logger.warning("Pollinations failed, trying Lexica fallback")
    url = search_lexica_image(prompt)
    if not url:
        logger.error("All image sources failed for prompt: %s", prompt)
        return pollinations

    filename = _sanitize(prompt) + "_lexica.jpg"
    try:
        resp = requests.get(url, timeout=60)
        resp.raise_for_status()
        path = IMAGES_DIR / filename
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Lexica image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("Lexica image download failed: %s", exc)
        return ImageResult(None, str(exc))

def generate_image_for_word(word: str) -> ImageResult:
    """Generate an image for ``word`` using an LLM-created prompt."""
    prompt = generate_image_prompt(word)
    logger.debug("Image generation prompt: %s", prompt)
    if not prompt:
        logger.error("Unable to generate prompt for word '%s'", word)
        return ImageResult(None, f"Не удалось создать промт для '{word}'")
    return generate_image(prompt)
