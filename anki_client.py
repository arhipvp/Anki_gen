import logging
import os
from typing import Dict, List

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

ANKI_CONNECT_URL = os.getenv("ANKI_CONNECT_URL", "http://localhost:8765")
ANKI_MODEL_NAME = os.getenv("ANKI_MODEL_NAME", "Basic")


def _fetch_model_fields() -> List[str]:
    """Fetch field names for the configured model from AnkiConnect."""
    payload = {
        "action": "modelFieldNames",
        "version": 6,
        "params": {"modelName": ANKI_MODEL_NAME},
    }
    try:
        response = requests.post(ANKI_CONNECT_URL, json=payload, timeout=5)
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


MODEL_FIELDS = _fetch_model_fields() or ["Front", "Back"]


def get_model_fields() -> List[str]:
    """Return cached model field names."""
    return MODEL_FIELDS


def add_note_to_anki(card: Dict[str, str]) -> bool:
    """Add a new note to Anki via AnkiConnect."""

    deck_name = os.getenv("ANKI_DECK_NAME", "MyAnkiDeck")

    fields = {name: card.get(name, "") for name in MODEL_FIELDS}
    note = {
        "deckName": deck_name,
        "modelName": ANKI_MODEL_NAME,
        "fields": fields,
    }

    logger.info("Sending note to Anki: %s", note)

    payload = {"action": "addNote", "version": 6, "params": {"note": note}}

    try:
        response = requests.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        response.raise_for_status()
        data = response.json()
        if data.get("error"):
            logger.error(
                "AnkiConnect returned error for deck '%s': %s",
                deck_name,
                data.get("error"),
            )
            return False
        return True
    except Exception as exc:
        logger.error("Failed to add note to Anki: %s", exc)
        return False

