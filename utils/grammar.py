import re
from typing import Dict

import requests
from bs4 import BeautifulSoup

VERB_LABELS = ["Infinitiv", "Präteritum", "Partizip II"]


def is_verb_table_complete(table: str) -> bool:
    """Return ``True`` if all verb forms are present in ``table``."""
    for label in VERB_LABELS:
        m = re.search(rf"{label}\s*:\s*([^<\n]+)", table)
        if not m or not m.group(1).strip():
            return False
    return True


def fetch_verb_forms(word: str) -> Dict[str, str]:
    """Fetch basic German verb forms from Wiktionary.

    Returns a mapping with keys ``Infinitiv``, ``Präteritum`` and ``Partizip II``.
    Missing forms fall back to the original ``word``.
    """
    url = f"https://de.wiktionary.org/wiki/{word}"
    resp = requests.get(url, timeout=10)
    soup = BeautifulSoup(resp.text, "html.parser")

    forms: Dict[str, str] = {"Infinitiv": word}
    table = soup.find("table", {"class": "flextable"})
    if not table:
        return forms

    for row in table.find_all("tr"):
        head = row.find("th")
        cell = row.find("td")
        if not head or not cell:
            continue
        name = head.get_text(strip=True)
        val = cell.get_text(strip=True)
        if name.startswith("Präteritum") and val:
            forms["Präteritum"] = val
        elif name.startswith("Partizip II") and val:
            forms["Partizip II"] = val
    return forms


def build_verb_table(forms: Dict[str, str]) -> str:
    """Convert ``forms`` dict into an HTML unordered list."""
    items = "".join(f"<li>{k}: {v}</li>" for k, v in forms.items())
    return f"<ul>{items}</ul>"
