"""Image generation helpers with multiple fallbacks (Pollinations, Lexica, GenAPI)."""

import logging
import os
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
import base64
from urllib.parse import quote_plus
import time

import requests
import openai
from openai.error import OpenAIError
from dotenv import load_dotenv
from generator import _get_prompt

load_dotenv()

logger = logging.getLogger(__name__)

IMAGE_API_URL = os.getenv("IMAGE_API_URL", "https://image.pollinations.ai/prompt/").rstrip("/") + "/"
LEXICA_SEARCH_URL = os.getenv("LEXICA_SEARCH_URL", "https://lexica.art/api/v1/search?q=")
GENAPI_URL = os.getenv("GENAPI_URL", "https://api.gen-api.ru/img2img/text2img")
ENABLE = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
IMAGES_DIR = Path("images")
GENAPI_TOKEN = os.getenv("GENAPI_TOKEN")
GENAPI_API_KEY = os.getenv("GENAPI_API_KEY")
GENAPI_IMAGE_WIDTH = int(os.getenv("GENAPI_IMAGE_WIDTH", "512"))
GENAPI_IMAGE_HEIGHT = int(os.getenv("GENAPI_IMAGE_HEIGHT", "512"))
GENAPI_POLL_INTERVAL_SEC = int(os.getenv("GENAPI_POLL_INTERVAL_SEC", "2"))
GENAPI_TIMEOUT_SEC = int(os.getenv("GENAPI_TIMEOUT_SEC", "20"))

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

DEFAULT_IMAGE_SYSTEM = "You generate short English prompts for AI image generation."
DEFAULT_IMAGE_TEMPLATE = "Generate a short English prompt describing the word '{word}'. Mention the subject, style or context. Return one line only."
IMAGE_PROMPT_SYSTEM = _get_prompt("image", "system_prompt") or DEFAULT_IMAGE_SYSTEM
IMAGE_PROMPT_TEMPLATE = _get_prompt("image", "prompt_template") or DEFAULT_IMAGE_TEMPLATE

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
    url = f"{LEXICA_SEARCH_URL}{quote_plus(prompt)}"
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

def generate_image_genapi_sdxl(prompt: str) -> Optional[str]:
    """Generate image using GenAPI SDXL Lightning and save it."""
    if not GENAPI_API_KEY:
        logger.error("GENAPI_API_KEY not configured")
        return None

    post_url = "https://api.gen-api.ru/sdxl-lightning/generate"
    headers = {"Authorization": f"Bearer {GENAPI_API_KEY}"}
    payload = {
        "prompt": prompt,
        "width": GENAPI_IMAGE_WIDTH,
        "height": GENAPI_IMAGE_HEIGHT,
    }

    try:
        resp = requests.post(post_url, json=payload, headers=headers, timeout=10)
        resp.raise_for_status()
        task_id = resp.json().get("task_id")
        if not task_id:
            logger.error("SDXL Lightning: no task id returned")
            return None
    except Exception as exc:
        logger.error("SDXL Lightning request failed: %s", exc)
        return None

    deadline = time.time() + GENAPI_TIMEOUT_SEC
    result_url = f"https://api.gen-api.ru/sdxl-lightning/result/{task_id}"
    while time.time() < deadline:
        try:
            resp = requests.get(result_url, headers=headers, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            status = data.get("status")
            if status == "success":
                image_url = data.get("image_url")
                if not image_url:
                    logger.error("SDXL Lightning: success without image_url")
                    return None
                logger.info("✅ SDXL Lightning: image ready — %s", image_url)
                filename = _sanitize(prompt) + "_sdxl.jpg"
                try:
                    img_resp = requests.get(image_url, timeout=60)
                    img_resp.raise_for_status()
                    IMAGES_DIR.mkdir(exist_ok=True)
                    path = IMAGES_DIR / filename
                    with open(path, "wb") as f:
                        f.write(img_resp.content)
                    logger.info("SDXL Lightning image saved to %s", path)
                    return str(path)
                except Exception as exc:
                    logger.error("SDXL Lightning image download failed: %s", exc)
                    return None
            if status == "failed":
                logger.error("SDXL Lightning generation failed")
                return None
        except Exception as exc:
            logger.error("SDXL Lightning poll failed: %s", exc)
            return None
        time.sleep(GENAPI_POLL_INTERVAL_SEC)

    logger.error("SDXL Lightning timeout after %s sec", GENAPI_TIMEOUT_SEC)
    return None

def generate_with_genapi(prompt: str) -> ImageResult:
    """Generate an image using the GenAPI service."""
    if not GENAPI_TOKEN:
        logger.error("GENAPI token not configured")
        return ImageResult(None, "GENAPI token missing")

    url = GENAPI_URL
    headers = {"Authorization": f"Bearer {GENAPI_TOKEN}"}
    payload = {
        "model": "sdxl-lightning",
        "prompt": prompt,
        "params": {"width": 1024, "height": 1024},
    }
    filename = _sanitize(prompt) + "_genapi.jpg"
    logger.info("Requesting GenAPI image: %s", filename)
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=60)
        if resp.status_code >= 400:
            logger.error(
                "GenAPI response status: %s - %s", resp.status_code, resp.text
            )
            return ImageResult(None, f"HTTP {resp.status_code}")
        data = resp.json()
        image_data = data.get("image")
        if not image_data:
            logger.error("GenAPI returned no image")
            return ImageResult(None, "No image")
        if "base64," in image_data:
            image_data = image_data.split("base64,", 1)[1]
        img_bytes = base64.b64decode(image_data)
        IMAGES_DIR.mkdir(exist_ok=True)
        path = IMAGES_DIR / filename
        with open(path, "wb") as f:
            f.write(img_bytes)
        logger.info("GenAPI image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("GenAPI image generation failed: %s", exc)
        return ImageResult(None, str(exc))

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
    if url:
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
    else:
        logger.warning("Lexica search returned no results")

    logger.warning("Trying SDXL Lightning fallback")
    sdxl_path = generate_image_genapi_sdxl(prompt)
    if sdxl_path:
        return ImageResult(sdxl_path)

    logger.warning("Trying GenAPI fallback")
    genapi = generate_with_genapi(prompt)
    if genapi.path:
        return genapi

    logger.error("All image sources failed for prompt: %s", prompt)
    return genapi

def generate_image_for_word(word: str) -> ImageResult:
    """Generate an image for ``word`` using an LLM-created prompt."""
    prompt = generate_image_prompt(word)
    logger.debug("Image generation prompt: %s", prompt)
    if not prompt:
        logger.error("Unable to generate prompt for word '%s'", word)
        return ImageResult(None, f"Не удалось создать промт для '{word}'")
    return generate_image(prompt)
