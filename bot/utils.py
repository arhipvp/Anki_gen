import re
from functools import wraps

from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import bot as bot_pkg
from utils.text import md_to_html, sanitize_html


def clean_caption(text: str) -> str:
    """Заменяет <br> → \n, убирает другие HTML-теги."""
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    return text


def admin_only(func):
    @wraps(func)
    async def wrapper(
        update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs
    ):
        user_id = update.effective_user.id if update.effective_user else None
        if user_id not in bot_pkg.ADMIN_IDS:
            return
        return await func(update, context, *args, **kwargs)

    return wrapper


async def edit_message(
    query, text: str, reply_markup: InlineKeyboardMarkup | None = None
) -> None:
    """Edit the callback message regardless of its type."""
    if query.message and getattr(query.message, "photo", None):
        await query.edit_message_caption(text, reply_markup=reply_markup)
    else:
        await query.edit_message_text(text, reply_markup=reply_markup)


__all__ = [
    "md_to_html",
    "sanitize_html",
    "clean_caption",
    "admin_only",
    "edit_message",
]
