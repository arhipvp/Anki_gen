import logging
import os
from typing import Dict

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

ANKI_CONNECT_URL = os.getenv("ANKI_CONNECT_URL", "http://localhost:8765")
ANKI_MODEL_NAME = os.getenv("ANKI_MODEL_NAME", "Basic")


def add_note_to_anki(card: Dict[str, str]) -> bool:
    """Add a new note to Anki via AnkiConnect."""

    deck_name = os.getenv("ANKI_DECK_NAME", "MyAnkiDeck")

    note = {
        "deckName": deck_name,
        "modelName": ANKI_MODEL_NAME,
        "fields": {
            "Front": f"{card.get('word', '')} — {card.get('translation', '')}",
            "Back": f"{card.get('definition', '')}\n\n{card.get('example', '')}",
        },
    }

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

