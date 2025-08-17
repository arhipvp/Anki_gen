import asyncio
import base64
import logging
import os
from typing import Dict, List

import httpx
from dotenv import load_dotenv
from anki_launcher import start_anki_if_needed

from settings import settings
from utils.text import md_to_html

load_dotenv()

logger = logging.getLogger(__name__)




ANKI_CONNECT_URL = settings.ANKI_CONNECT_URL
ANKI_MODEL_NAME = settings.ANKI_MODEL_NAME

# Flag showing whether AnkiConnect is reachable
anki_available: bool = False


async def check_anki_connect() -> bool:
    """Check if AnkiConnect is reachable and cache the result."""
    global anki_available
    payload = {"action": "version", "version": 6}
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(ANKI_CONNECT_URL, json=payload, timeout=3)
        resp.raise_for_status()
        anki_available = True
        await refresh_model_fields_async()
        return True
    except Exception as exc:
        logger.error("Cannot connect to AnkiConnect: %s", exc)
        anki_available = False
        return False


async def ensure_anki_running(wait_seconds: int = 10) -> bool:
    """Start Anki if it's not running and ensure AnkiConnect is available."""
    if await check_anki_connect():
        return True

    if not start_anki_if_needed():
        return False

    for _ in range(wait_seconds):
        await asyncio.sleep(1)
        if await check_anki_connect():
            return True
    logger.error("Anki did not start within %s seconds", wait_seconds)
    return False


async def _fetch_model_fields() -> List[str]:
    """Fetch field names for the configured model from AnkiConnect."""
    payload = {
        "action": "modelFieldNames",
        "version": 6,
        "params": {"modelName": ANKI_MODEL_NAME},
    }
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            logger.error(
                "AnkiConnect returned error when fetching field names: %s",
                data.get("error"),
            )
            return []
        fields = data.get("result", [])
        logger.info("Fields for model '%s': %s", ANKI_MODEL_NAME, fields)
        return fields
    except Exception as exc:
        logger.error("Failed to fetch model fields: %s", exc)
        return []


MODEL_FIELDS: List[str] = ["Front", "Back"]


async def refresh_model_fields_async() -> List[str]:
    """Refresh cached field names from AnkiConnect if available."""
    global MODEL_FIELDS
    fields = await _fetch_model_fields()
    if fields:
        # mutate in place so references stay valid
        MODEL_FIELDS[:] = fields
    return MODEL_FIELDS


def refresh_model_fields() -> List[str]:
    """Synchronous wrapper for :func:`refresh_model_fields_async`."""
    return asyncio.run(refresh_model_fields_async())


def get_model_fields() -> List[str]:
    """Return cached model field names."""
    return MODEL_FIELDS


async def store_media_file(path: str) -> bool:
    """Upload a local file to Anki's media collection."""
    filename = os.path.basename(path)
    try:
        with open(path, "rb") as f:
            data_b64 = base64.b64encode(f.read()).decode("utf-8")
    except Exception as exc:
        logger.error("Failed to read media file %s: %s", path, exc)
        return False
    payload = {
        "action": "storeMediaFile",
        "version": 6,
        "params": {"filename": filename, "data": data_b64},
    }
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        resp.raise_for_status()
        result = resp.json()
        if result.get("error"):
            logger.error("AnkiConnect media error: %s", result.get("error"))
            return False
        logger.info("Stored media file %s", filename)
        return True
    except Exception as exc:
        logger.error("Failed to store media file: %s", exc)
        return False


async def add_note_to_anki(card: Dict[str, str]) -> bool:
    """Add a new note to Anki via AnkiConnect."""

    if not await ensure_anki_running():
        logger.error("Anki is not available and could not be started")
        return False

    deck_name = settings.ANKI_DECK_NAME

    fields = {}
    for name in MODEL_FIELDS:
        value = card.get(name, "")
        if name.lower() in {"image", "picture", "img"} and value:
            if os.path.isfile(value):
                if await store_media_file(value):
                    value = f"<img src=\"{os.path.basename(value)}\" />"
                else:
                    value = ""
            elif not value.startswith("<img"):
                value = f"<img src=\"{value}\" />"
        else:
            value = md_to_html(value)
        fields[name] = value
    note = {
        "deckName": deck_name,
        "modelName": ANKI_MODEL_NAME,
        "fields": fields,
    }

    logger.info("Sending note to Anki: %s", note)

    payload = {"action": "addNote", "version": 6, "params": {"note": note}}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            logger.error(
                "AnkiConnect returned error for deck '%s': %s",
                deck_name,
                data.get("error"),
            )
            return False
        await sync_anki()
        return True
    except Exception as exc:
        logger.error("Failed to add note to Anki: %s", exc)
        return False


async def sync_anki() -> bool:
    """Synchronize Anki decks via AnkiConnect."""
    if not anki_available:
        logger.warning("AnkiConnect is not available. Skipping sync")
        return False
    payload = {"action": "sync", "version": 6}
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            logger.error("AnkiConnect sync error: %s", data.get("error"))
            return False
        logger.info("Anki synchronized successfully")
        return True
    except Exception as exc:
        logger.error("Failed to sync Anki: %s", exc)
        return False
