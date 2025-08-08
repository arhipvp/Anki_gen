import logging
from typing import Iterable

import requests

from settings import settings

logger = logging.getLogger(__name__)

_TOKEN = settings.TELEGRAM_BOT_TOKEN
_ADMIN_IDS = [str(x) for x in settings.ADMIN_IDS]


def notify_admins(text: str, chat_ids: Iterable[str] | None = None) -> None:
    """Send a notification message to Telegram admins if configured."""
    if not _TOKEN:
        return
    ids = list(chat_ids) if chat_ids else _ADMIN_IDS
    if not ids:
        return
    url = f"https://api.telegram.org/bot{_TOKEN}/sendMessage"
    for cid in ids:
        try:
            requests.post(url, data={"chat_id": cid, "text": text})
        except Exception as exc:
            logger.debug("Failed to notify %s: %s", cid, exc)
