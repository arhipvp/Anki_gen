"""Helpers for generating images via GenAPI."""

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
from urllib.parse import quote

from generator import generate_image_prompt
from settings import settings

# --- настройка логгера ---
logger = logging.getLogger(__name__)

# --- конфиг ---
GENAPI_URL = settings.GENAPI_URL
ENABLE = settings.ENABLE_IMAGE_GENERATION
IMAGE_GEN_PROVIDER = settings.IMAGE_GEN_PROVIDER

ANKI_MEDIA_DIR = Path(settings.ANKI_MEDIA_DIR)

GENAPI_API_KEY = settings.GENAPI_API_KEY

GENAPI_MODEL = settings.GENAPI_MODEL
GENAPI_IS_SYNC = settings.GENAPI_IS_SYNC
GENAPI_IMAGE_SIZE = settings.GENAPI_IMAGE_SIZE
GENAPI_GUIDANCE_SCALE = settings.GENAPI_GUIDANCE_SCALE
GENAPI_NUM_IMAGES = settings.GENAPI_NUM_IMAGES
GENAPI_NEGATIVE_PROMPT = settings.GENAPI_NEGATIVE_PROMPT
GENAPI_TRANSLATE_INPUT = settings.GENAPI_TRANSLATE_INPUT
GENAPI_PROMPT_EXPANSION = settings.GENAPI_PROMPT_EXPANSION
GENAPI_NUM_INFERENCE_STEPS = settings.GENAPI_NUM_INFERENCE_STEPS
GENAPI_ENABLE_SAFETY_CHECKER = settings.GENAPI_ENABLE_SAFETY_CHECKER
GENAPI_STATUS_URL = settings.GENAPI_STATUS_URL
GENAPI_POLL_DELAY = settings.GENAPI_POLL_DELAY
GENAPI_MAX_POLLS = settings.GENAPI_MAX_POLLS
GENAPI_TIMEOUT = settings.GENAPI_TIMEOUT

# Midas API
MIDAS_URL = settings.MIDAS_URL
MIDAS_API_KEY = settings.MIDAS_API_KEY
MIDAS_TIMEOUT = settings.MIDAS_TIMEOUT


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

async def generate_with_genapi(prompt: str, base: Optional[Path] = None) -> ImageResult:
    """Generate an image using the GenAPI SDXL Lightning API."""
    if not GENAPI_API_KEY:
        logger.error("GENAPI_API_KEY not configured")
        return ImageResult(None, "GENAPI key missing")

    if base is None:
        base = _cache_base(prompt)

    headers = {"Authorization": f"Bearer {GENAPI_API_KEY}"}
    payload = {
        "model": GENAPI_MODEL,
        "prompt": prompt,
        "is_sync": GENAPI_IS_SYNC,
        "image_size": GENAPI_IMAGE_SIZE,
        "num_images": GENAPI_NUM_IMAGES,
        "guidance_scale": GENAPI_GUIDANCE_SCALE,
        "negative_prompt": GENAPI_NEGATIVE_PROMPT,
        "translate_input": GENAPI_TRANSLATE_INPUT,
        "prompt_expansion": GENAPI_PROMPT_EXPANSION,
        "num_inference_steps": GENAPI_NUM_INFERENCE_STEPS,
        "enable_safety_checker": GENAPI_ENABLE_SAFETY_CHECKER,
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

            # Достаём URL картинки из разных форматов ответа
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
            return await _download_and_save(client, image_url, base)
    except Exception as exc:
        logger.error("GenAPI image generation failed: %s", exc)
        return ImageResult(None, str(exc))


async def generate_with_midas(prompt: str, base: Path) -> ImageResult:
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
            return await _download_and_save(client, image_url, base)
    except Exception as exc:
        logger.error("Midas image generation failed: %s", exc)
        return ImageResult(None, str(exc))


async def generate_with_pollinations(prompt: str, base: Path) -> ImageResult:
    """Generate an image using the Pollinations service."""
    try:
        url = "https://image.pollinations.ai/prompt/" + quote(prompt)
        logger.debug("Polling Pollinations URL %s", url)
        async with httpx.AsyncClient(timeout=60) as client:
            return await _download_and_save(client, url, base)
    except Exception as exc:
        logger.error("Pollinations image generation failed: %s", exc)
        return ImageResult(None, str(exc))


# -------- фасад --------

async def generate_image(prompt: str) -> ImageResult:
    """Generate an image using selected provider (с кэшированием)."""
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
    provider = IMAGE_GEN_PROVIDER

    if provider == "pollinations":
        result = await generate_with_pollinations(prompt, cache_path)
    elif provider == "midas":
        if not MIDAS_API_KEY:
            logger.error("MIDAS_API_KEY not configured")
            return ImageResult(None, "MIDAS key missing")
        result = await generate_with_midas(prompt, cache_path)
    else:
        if not GENAPI_API_KEY:
            logger.error("GENAPI_API_KEY not configured")
            return ImageResult(None, "GENAPI key missing")
        result = await generate_with_genapi(prompt, cache_path)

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
