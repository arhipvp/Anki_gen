import re
from functools import wraps
from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import bot as bot_pkg


def sanitize_html(text: str) -> str:
    """Remove HTML tags unsupported by Telegram."""
    return re.sub(r"</?(?:div|table|tr|td|span)[^>]*>", "", text, flags=re.IGNORECASE)


def md_to_html(text: str) -> str:
    """Convert simple Markdown bold (**text**) to HTML."""
    html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return sanitize_html(html)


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
