"""Helpers for generating images via GenAPI."""

import logging
import json
import os
import re
import time
from pathlib import Path
from typing import Optional
from dataclasses import dataclass

import requests
import openai
from openai.error import OpenAIError
from generator import _get_prompt
from settings import settings

logger = logging.getLogger(__name__)

GENAPI_URL = settings.GENAPI_URL
ENABLE = settings.ENABLE_IMAGE_GENERATION
IMAGE_GEN_PROVIDER = settings.IMAGE_GEN_PROVIDER
ANKI_MEDIA_DIR = Path("anki_media")
GENAPI_API_KEY = settings.GENAPI_API_KEY
GENAPI_WIDTH = settings.GENAPI_WIDTH
GENAPI_HEIGHT = settings.GENAPI_HEIGHT
GENAPI_STEPS = settings.GENAPI_STEPS
GENAPI_GUIDANCE_SCALE = settings.GENAPI_GUIDANCE_SCALE
GENAPI_NUM_IMAGES = settings.GENAPI_NUM_IMAGES
GENAPI_STATUS_URL = settings.GENAPI_STATUS_URL
GENAPI_POLL_DELAY = settings.GENAPI_POLL_DELAY
GENAPI_MAX_POLLS = settings.GENAPI_MAX_POLLS

openai.api_key = settings.OPENROUTER_API_KEY
openai.api_base = settings.OPENROUTER_BASE_URL
MODEL_NAME = settings.LLM_MODEL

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
    logger.debug(
        "Image prompt messages:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        prompt = response.choices[0].message.content.strip()
        logger.debug("Image prompt LLM response: %s", prompt)
        logger.info("Image prompt generated: %s", prompt)
        return prompt
    except OpenAIError as exc:
        logger.error("LLM error while creating image prompt: %s", exc)
    except Exception as exc:
        logger.error("Failed to create image prompt: %s", exc)
    return None


def generate_with_genapi(prompt: str) -> ImageResult:
    """Generate an image using the GenAPI SDXL Lightning API."""
    if not GENAPI_API_KEY:
        logger.error("GENAPI_API_KEY not configured")
        return ImageResult(None, "GENAPI key missing")

    headers = {"Authorization": f"Bearer {GENAPI_API_KEY}"}
    payload = {
        "prompt": prompt,
        "width": GENAPI_WIDTH,
        "height": GENAPI_HEIGHT,
        "num_images": GENAPI_NUM_IMAGES,
        "guidance_scale": GENAPI_GUIDANCE_SCALE,
        "steps": GENAPI_STEPS,
    }

    try:
        logger.debug(
            "Requesting GenAPI: %s payload=%s",
            GENAPI_URL,
            json.dumps(payload, ensure_ascii=False),
        )
        resp = requests.post(GENAPI_URL, json=payload, headers=headers, timeout=30)
        resp.raise_for_status()
        logger.debug("GenAPI response status: %s", resp.status_code)
        try:
            data = resp.json()
        except Exception:
            logger.error("Failed to decode GenAPI JSON: %s", resp.text)
            return ImageResult(None, "Invalid JSON")

        # New async API returns request_id
        if isinstance(data, dict) and "request_id" in data:
            req_id = data.get("request_id")
            logger.debug("GenAPI request id: %s", req_id)
            result = None
            for _ in range(GENAPI_MAX_POLLS):
                time.sleep(GENAPI_POLL_DELAY)
                status = requests.get(
                    f"{GENAPI_STATUS_URL}{req_id}", headers=headers, timeout=30
                )
                status.raise_for_status()
                result = status.json()
                logger.debug("GenAPI poll result: %s", result)
                if result.get("status") == "success":
                    data = result.get("output", result)
                    break
                if result.get("status") == "error":
                    return ImageResult(None, str(result.get("result")))
            else:
                return ImageResult(None, "Timeout")

        image_url = None
        if isinstance(data, list) and data:
            image_url = data[0]
        elif isinstance(data, dict):
            if isinstance(data.get("images"), list) and data["images"]:
                image_url = data["images"][0]
            elif isinstance(data.get("image"), str):
                image_url = data["image"]
            elif isinstance(data.get("url"), str):
                image_url = data["url"]
            elif isinstance(data.get("result"), list) and data["result"]:
                image_url = data["result"][0]
            elif isinstance(data.get("result"), str):
                image_url = data["result"]
            elif (
                isinstance(data.get("full_response"), list)
                and data["full_response"]
            ):
                first = data["full_response"][0]
                if isinstance(first, dict):
                    image_url = first.get("url") or first.get("image")
                elif isinstance(first, str):
                    image_url = first

        if not image_url:
            logger.error("Unexpected GenAPI response: %s", data)
            return ImageResult(None, "No image URL")

        logger.info("GenAPI image URL: %s", image_url)

        logger.debug("Downloading image from %s", image_url)
        img_resp = requests.get(image_url, timeout=60)
        img_resp.raise_for_status()

        ext = os.path.splitext(image_url.split("?")[0])[1] or ".png"
        filename = _sanitize(prompt) + ext
        ANKI_MEDIA_DIR.mkdir(exist_ok=True)
        path = ANKI_MEDIA_DIR / filename
        with open(path, "wb") as f:
            f.write(img_resp.content)
        logger.info("GenAPI image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("GenAPI image generation failed: %s", exc)
        return ImageResult(None, str(exc))


def generate_with_pollinations(prompt: str) -> ImageResult:
    """Generate an image using the Pollinations service."""
    try:
        url = "https://image.pollinations.ai/prompt/" + requests.utils.quote(prompt)
        logger.debug("Polling Pollinations URL %s", url)
        resp = requests.get(url, timeout=60)
        resp.raise_for_status()
        ext = ".jpg"
        filename = _sanitize(prompt) + ext
        ANKI_MEDIA_DIR.mkdir(exist_ok=True)
        path = ANKI_MEDIA_DIR / filename
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Pollinations image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("Pollinations image generation failed: %s", exc)
        return ImageResult(None, str(exc))

def generate_image(prompt: str) -> ImageResult:
    """Generate an image using selected provider."""
    logger.debug("Starting image generation for prompt: %s", prompt)
    if not ENABLE:
        logger.info("Image generation disabled")
        return ImageResult(None, "Генерация изображений отключена")

    if not prompt:
        logger.error("Empty prompt for image generation")
        return ImageResult(None, "Пустой промт для генерации изображения")

    provider = IMAGE_GEN_PROVIDER

    if provider == "pollinations":
        result = generate_with_pollinations(prompt)
    else:
        result = generate_with_genapi(prompt)

    if result.path:
        return result

    logger.error("Image generation failed for prompt: %s", prompt)
    return result

def generate_image_for_word(word: str) -> ImageResult:
    """Generate an image for ``word`` using an LLM-created prompt."""
    prompt = generate_image_prompt(word)
    logger.debug("Image generation prompt: %s", prompt)
    if not prompt:
        logger.error("Unable to generate prompt for word '%s'", word)
        return ImageResult(None, f"Не удалось создать промт для '{word}'")
    return generate_image(prompt)
