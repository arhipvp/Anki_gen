import json
import logging
import re
from typing import Any, Dict

logger = logging.getLogger(__name__)

JSON_RE = re.compile(r"\{[^{}]*?(?:\{[^{}]*?\}[^{}]*?)*\}", re.DOTALL)


class JSONParseError(ValueError):
    """Raised when a JSON object cannot be extracted from text."""


def parse_json(raw: str) -> Dict[str, Any]:
    """Extract and parse the first JSON object found in ``raw``.

    Strips code fences like ```json and uses several fallbacks.
    Raises ``JSONParseError`` if no JSON object can be parsed.
    """
    if not raw or not raw.strip():
        raise JSONParseError("Empty response")

    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.DOTALL).strip()

    try:
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass

    try:
        from jsonfinder import jsonfinder
        for _, _, obj in jsonfinder(text, json_only=True):
            if isinstance(obj, dict):
                logger.warning("Parsed JSON after jsonfinder fallback")
                return obj
    except Exception:
        pass

    match = JSON_RE.search(text)
    if match:
        logger.warning("Parsed JSON after regex fallback")
        return json.loads(match.group(0), strict=False)

    raise JSONParseError("No JSON found")
