import logging
from typing import Iterable

import requests

from settings import settings

logger = logging.getLogger(__name__)

_TOKEN = settings.TELEGRAM_BOT_TOKEN
_ADMIN_IDS = [str(x) for x in settings.ADMIN_IDS]
_ENABLE_LOGS = getattr(settings, "ENABLE_ADMIN_LOGS", False)


def notify_admins(
    text: str,
    extra: str | None = None,
    chat_ids: Iterable[str] | str | None = None,
) -> None:
    """Send a notification message to Telegram admins if configured.

    ``extra`` allows passing additional details which will be appended to
    ``text``. ``chat_ids`` can be a single chat id, an iterable of chat ids or
    ``None`` to use the default admin list.
    """

    if not _TOKEN or not _ENABLE_LOGS:
        return

    if isinstance(chat_ids, str):
        ids = [chat_ids]
    else:
        ids = list(chat_ids) if chat_ids else _ADMIN_IDS

    if not ids:
        return

    message = f"{text}\n{extra}" if extra else text
    url = f"https://api.telegram.org/bot{_TOKEN}/sendMessage"
    for cid in ids:
        try:
            response = requests.post(url, data={"chat_id": cid, "text": message})
            response.raise_for_status()
            logger.debug(
                "Notified %s successfully with status code %s",
                cid,
                response.status_code,
            )
        except requests.RequestException as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "unknown")
            logger.warning(
                "Failed to notify %s (status code %s): %s",
                cid,
                status,
                exc,
            )
