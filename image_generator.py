"""Helpers for generating images через API задач FLUX."""

import hashlib
import logging
import json
import os
from pathlib import Path
from typing import Optional
from dataclasses import dataclass
import mimetypes

import asyncio
import httpx

from generator import generate_image_prompt
from settings import settings

# --- настройка логгера ---
logger = logging.getLogger(__name__)

# --- конфиг ---
IMAGE_API_URL = settings.IMAGE_API_URL
IMAGE_API_KEY = settings.IMAGE_API_KEY
IMAGE_API_MODEL = settings.IMAGE_API_MODEL
IMAGE_API_POLL_DELAY = settings.IMAGE_API_POLL_DELAY
IMAGE_API_MAX_POLLS = settings.IMAGE_API_MAX_POLLS
IMAGE_API_TIMEOUT = settings.IMAGE_API_TIMEOUT
ENABLE = settings.ENABLE_IMAGE_GENERATION

ANKI_MEDIA_DIR = Path(settings.ANKI_MEDIA_DIR)


@dataclass
class ImageResult:
    """Result of an image generation request."""
    path: Optional[str]
    error: Optional[str] = None


# -------- кэширование --------

def _cache_base(prompt: str) -> Path:
    """Base path (без расширения) для файла-кэша по данному промпту."""
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    ANKI_MEDIA_DIR.mkdir(exist_ok=True)
    return ANKI_MEDIA_DIR / digest


def _cache_path(prompt: str) -> Path:
    """Полный путь к файлу-кэшу с расширением .png для данного промпта."""
    return _cache_base(prompt).with_suffix(".png")


_ALLOWED_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


def _find_existing_cache(base: Path) -> Optional[Path]:
    for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        p = base.with_suffix(ext)
        if p.exists():
            return p
    return None


def _normalize_ext(ext: str) -> str:
    ext = (ext or "").lower()
    if ext == ".jpe":  # иногда так возвращает mimetypes
        ext = ".jpg"
    if ext not in _ALLOWED_EXTS:
        ext = ".png"
    return ext


# -------- общие утилиты --------

async def _download_and_save(client: httpx.AsyncClient, url: str, base: Path) -> ImageResult:
    """Скачать картинку по ``url`` и сохранить в файл на основе ``base`` с корректным расширением."""
    try:
        logger.debug("Downloading image from %s", url)
        resp = await client.get(url)
        resp.raise_for_status()

        # Определяем расширение
        content_type = resp.headers.get("Content-Type", "")
        ext = os.path.splitext(url.split("?", 1)[0])[1]
        if (not ext) and content_type:
            ext = mimetypes.guess_extension(content_type.split(";")[0].strip()) or ""
        ext = _normalize_ext(ext)

        path = base.with_suffix(ext)
        path.parent.mkdir(exist_ok=True)
        with open(path, "wb") as f:
            f.write(resp.content)
        logger.info("Image saved to %s", path)
        return ImageResult(str(path))
    except Exception as exc:
        logger.error("Failed to download/save image from %s: %s", url, exc)
        return ImageResult(None, str(exc))


# -------- провайдеры --------

async def generate_with_tasks_api(prompt: str, base: Optional[Path] = None) -> ImageResult:
    """Generate an image using the FLUX tasks API."""
    if not IMAGE_API_KEY:
        logger.error("IMAGE_API_KEY not configured")
        return ImageResult(None, "IMAGE API key missing")

    if base is None:
        base = _cache_base(prompt)

    headers = {
        "Authorization": f"Api-Key {IMAGE_API_KEY}",
        "Content-Type": "application/json",
    }
    payload = {
        "model": IMAGE_API_MODEL,
        "input": prompt,
        "parameters": {"sync_mode": True},
    }

    try:
        logger.debug(
            "Requesting image API: %s payload=%s",
            IMAGE_API_URL,
            json.dumps(payload, ensure_ascii=False),
        )
        async with httpx.AsyncClient(timeout=IMAGE_API_TIMEOUT) as client:
            resp = await client.post(IMAGE_API_URL, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()

            if isinstance(data, dict) and data.get("status") not in {"succeeded", "success"} and data.get("id"):
                task_id = data["id"]
                for _ in range(IMAGE_API_MAX_POLLS):
                    await asyncio.sleep(IMAGE_API_POLL_DELAY)
                    status = await client.get(f"{IMAGE_API_URL}/{task_id}", headers=headers)
                    status.raise_for_status()
                    data = status.json()
                    if data.get("status") in {"succeeded", "success"}:
                        break
                    if data.get("status") in {"failed", "error"}:
                        return ImageResult(None, str(data.get("error") or data.get("last_error")))
                else:
                    return ImageResult(None, "Timeout")

            image_url = None
            if isinstance(data, dict):
                resp_obj = data.get("response") or data.get("result")
                if isinstance(resp_obj, dict):
                    output = resp_obj.get("output") or resp_obj.get("outputs")
                    if isinstance(output, list) and output:
                        first = output[0]
                        if isinstance(first, dict):
                            image_url = first.get("url") or first.get("image") or first.get("image_url")
                        elif isinstance(first, str):
                            image_url = first
                    if not image_url:
                        image_url = resp_obj.get("url") or resp_obj.get("image") or resp_obj.get("image_url")
                if not image_url:
                    image_url = data.get("url") or data.get("image") or data.get("image_url")

            if not image_url:
                logger.error("Unexpected image API response: %s", data)
                return ImageResult(None, "No image URL")

            logger.info("Image API image URL: %s", image_url)
            return await _download_and_save(client, image_url, base)
    except Exception as exc:
        logger.error("Image API generation failed: %s", exc)
        return ImageResult(None, str(exc))


# -------- фасад --------

async def generate_image(prompt: str) -> ImageResult:
    """Generate an image via tasks API (с кэшированием)."""
    logger.debug("Starting image generation for prompt: %s", prompt)
    if not ENABLE:
        logger.info("Image generation disabled")
        return ImageResult(None, "Генерация изображений отключена")

    if not prompt:
        logger.error("Empty prompt for image generation")
        return ImageResult(None, "Пустой промт для генерации изображения")

    base = _cache_base(prompt)
    cached = _find_existing_cache(base)
    if cached:
        logger.info("Using cached image for prompt: %s", prompt)
        return ImageResult(str(cached))

    cache_path = _cache_path(prompt)
    if not IMAGE_API_KEY:
        logger.error("IMAGE_API_KEY not configured")
        return ImageResult(None, "IMAGE API key missing")
    result = await generate_with_tasks_api(prompt, cache_path)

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
