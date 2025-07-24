import os
import requests
from typing import Dict, Any
from dotenv import load_dotenv

load_dotenv()

ANKI_CONNECT_URL = os.getenv("ANKI_CONNECT_URL", "http://localhost:8765")
ANKI_DECK_NAME = os.getenv("ANKI_DECK_NAME", "Default")


def add_note(card: Dict[str, str]) -> bool:
    """Send a note to Anki via AnkiConnect."""
    fields = {
        "Front": card.get("word", ""),
        "Back": "\n".join(
            filter(None, [card.get("translation"), card.get("definition"), card.get("example")])
        ),
    }
    note: Dict[str, Any] = {
        "deckName": ANKI_DECK_NAME,
        "modelName": "Basic",
        "fields": fields,
        "options": {"allowDuplicate": False},
        "tags": ["auto-generated"],
    }
    payload = {"action": "addNote", "version": 6, "params": {"note": note}}

    try:
        response = requests.post(ANKI_CONNECT_URL, json=payload, timeout=5)
        if response.status_code != 200:
            return False
        data = response.json()
    except Exception:
        return False

    return data.get("error") is None

