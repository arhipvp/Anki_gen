"""Helpers for generating images via GenAPI."""

import logging
import json
import os
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
import mimetypes  # may be unused, kept for future use

import asyncio
import httpx
from urllib.parse import quote
from dotenv import load_dotenv

from generator import generate_image_prompt

# --- настройка логгера ---
logger = logging.getLogger(__name__)

# --- конфиг ---
load_dotenv()

# Пытаемся импортировать settings (pydantic-конфиг); если его нет — используем .env
try:
    from settings import settings  # type: ignore
except Exception:
    settings = None  # fallback


def _env_bool(val: Optional[str], default: bool = False) -> bool:
    if val is None:
        return default
    return str(val).strip().lower() in {"1", "true", "yes", "y", "on"}


def _conf(name: str, default=None):
    """Берём значение из settings.<NAME>, иначе из переменной окружения, иначе default."""
    if settings and hasattr(settings, name):
        return getattr(settings, name)
    return os.getenv(name, default)


# GenAPI / провайдеры
GENAPI_URL = _conf("GENAPI_URL")
# флаг включения генерации изображений берём из конфигурации/окружения
# и корректно интерпретируем строковые значения вроде "false"
ENABLE = _env_bool(_conf("ENABLE_IMAGE_GENERATION", True), True)
IMAGE_GEN_PROVIDER = _conf("IMAGE_GEN_PROVIDER", "genapi")

ANKI_MEDIA_DIR = Path(_conf("ANKI_MEDIA_DIR", "anki_media"))

GENAPI_API_KEY = _conf("GENAPI_API_KEY", None)


def _to_int(name: str, default: int) -> int:
    try:
        return int(_conf(name, default))
    except Exception:
        return default


def _to_float(name: str, default: float) -> float:
    try:
        return float(_conf(name, default))
    except Exception:
        return default


GENAPI_WIDTH = _to_int("GENAPI_WIDTH", 1024)
GENAPI_HEIGHT = _to_int("GENAPI_HEIGHT", 1024)
GENAPI_STEPS = _to_int("GENAPI_STEPS", 20)
GENAPI_GUIDANCE_SCALE = _to_float("GENAPI_GUIDANCE_SCALE", 5.0)
GENAPI_NUM_IMAGES = _to_int("GENAPI_NUM_IMAGES", 1)
GENAPI_STATUS_URL = _conf("GENAPI_STATUS_URL", "")
GENAPI_POLL_DELAY = _to_float("GENAPI_POLL_DELAY", 1.0)
GENAPI_MAX_POLLS = _to_int("GENAPI_MAX_POLLS", 60)
GENAPI_TIMEOUT = _to_float("GENAPI_TIMEOUT", 60.0)

# Midas API
MIDAS_URL = _conf("MIDAS_URL", "https://gen-api.ru/model/midas/api")
MIDAS_API_KEY = _conf("MIDAS_API_KEY", None)
MIDAS_TIMEOUT = _to_float("MIDAS_TIMEOUT", 60.0)


@dataclass
class ImageResult:
    """Result of an image generation request."""
    path: Optional[str]
    error: Optional[str] = None


def _sanitize(word: str) -> str:
    """Return a safe filename fragment derived from ``word``."""
    sanitized = re.sub(r"[^\w\-]", "_", word.lower())
    return sanitized[:100]


async def _download_and_save(client: httpx.AsyncClient, url: str, prompt: str) -> ImageResult:
    """Download image from ``url`` and save it using ``prompt`` as filename."""
    try:
        logger.debug("Downloading image from %s", url)
        resp = await client.get(url)
        resp.raise_for_status()

        content_type = resp.headers.get("Content-Type", "")
        ext = os.path.splitext(url.split("?")[0])[1]
        if not ext and content_type:
            ext = mimetypes.guess_extension(content_type.split(";")[0].strip()) or ""
        if not ext:
            ext = ".png"

        filename = _sanitize(prompt) + ext
        ANKI_MEDIA_DIR.mkdir(exist_ok=True)
        path = ANKI_MEDIA_DIR / filename
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("Failed to download/save image from %s: %s", url, exc)
        return ImageResult(None, str(exc))


async def generate_with_genapi(prompt: str) -> ImageResult:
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
        async with httpx.AsyncClient(timeout=GENAPI_TIMEOUT) as client:
            resp = await client.post(GENAPI_URL, json=payload, headers=headers)
            resp.raise_for_status()
            logger.debug("GenAPI response status: %s", resp.status_code)
            try:
                data = resp.json()
            except Exception:
                logger.error("Failed to decode GenAPI JSON: %s", resp.text)
                return ImageResult(None, "Invalid JSON")

            # Асинхронный режим: приходит request_id, надо опрашивать статус
            if isinstance(data, dict) and "request_id" in data:
                req_id = data.get("request_id")
                logger.debug("GenAPI request id: %s", req_id)
                for _ in range(GENAPI_MAX_POLLS):
                    await asyncio.sleep(GENAPI_POLL_DELAY)
                    status = await client.get(f"{GENAPI_STATUS_URL}{req_id}", headers=headers)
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
                elif isinstance(data.get("full_response"), list) and data["full_response"]:
                    first = data["full_response"][0]
                    if isinstance(first, dict):
                        image_url = first.get("url") or first.get("image")
                    elif isinstance(first, str):
                        image_url = first

            if not image_url:
                logger.error("Unexpected GenAPI response: %s", data)
                return ImageResult(None, "No image URL")

            logger.info("GenAPI image URL: %s", image_url)
            result = await _download_and_save(client, image_url, prompt)
            if result.path:
                logger.info("GenAPI image saved to %s", result.path)
            return result
    except Exception as exc:
        logger.error("GenAPI image generation failed: %s", exc)
        return ImageResult(None, str(exc))


async def generate_with_midas(prompt: str) -> ImageResult:
    """Generate an image using the Midas API."""
    headers = {}
    if MIDAS_API_KEY:
        headers["Authorization"] = f"Bearer {MIDAS_API_KEY}"
    payload = {"prompt": prompt}
    try:
        logger.debug(
            "Requesting Midas API: %s payload=%s",
            MIDAS_URL,
            json.dumps(payload, ensure_ascii=False)
        )
        async with httpx.AsyncClient(timeout=MIDAS_TIMEOUT) as client:
            resp = await client.post(MIDAS_URL, json=payload, headers=headers)
            resp.raise_for_status()
            try:
                data = resp.json()
            except Exception:
                logger.error("Failed to decode Midas JSON: %s", resp.text)
                return ImageResult(None, "Invalid JSON")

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

            if not image_url:
                logger.error("Unexpected Midas response: %s", data)
                return ImageResult(None, "No image URL")

            logger.info("Midas image URL: %s", image_url)
            result = await _download_and_save(client, image_url, prompt)
            if result.path:
                logger.info("Midas image saved to %s", result.path)
            return result
    except Exception as exc:
        logger.error("Midas image generation failed: %s", exc)
        return ImageResult(None, str(exc))


async def generate_with_pollinations(prompt: str) -> ImageResult:
    """Generate an image using the Pollinations service."""
    try:
        url = "https://image.pollinations.ai/prompt/" + quote(prompt)
        logger.debug("Polling Pollinations URL %s", url)
        async with httpx.AsyncClient(timeout=60) as client:
            result = await _download_and_save(client, url, prompt)
            if result.path:
                logger.info("Pollinations image saved to %s", result.path)
            return result
    except Exception as exc:
        logger.error("Pollinations image generation failed: %s", exc)
        return ImageResult(None, str(exc))


async def generate_image(prompt: str) -> ImageResult:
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
        result = await generate_with_pollinations(prompt)
    elif provider == "midas":
        if not MIDAS_API_KEY:
            logger.error("MIDAS_API_KEY not configured")
            return ImageResult(None, "MIDAS key missing")
        result = await generate_with_midas(prompt)
    else:
        if not GENAPI_API_KEY:
            logger.error("GENAPI_API_KEY not configured")
            return ImageResult(None, "GENAPI key missing")
        result = await generate_with_genapi(prompt)

    if result.path:
        return result

    logger.error("Image generation failed for prompt: %s", prompt)
    return result


async def generate_image_for_word(word: str, lang: str) -> ImageResult:
    """Generate an image for ``word`` using an LLM-created prompt."""
    prompt = generate_image_prompt(word, lang)
    logger.debug("Image generation prompt: %s", prompt)
    if not prompt:
        logger.error("Unable to generate prompt for word '%s'", word)
        return ImageResult(None, f"Не удалось создать промт для '{word}'")
    return await generate_image(prompt)
