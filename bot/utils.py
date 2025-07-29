import re
from functools import wraps
from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes

import bot as bot_pkg


def _table_to_text(html: str) -> str:
    """Convert simple HTML table of German cases to plain text."""
    if "<table" not in html.lower():
        return html

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html, flags=re.I | re.S)
    lines = []
    header = None
    for idx, row in enumerate(rows):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, flags=re.I | re.S)
        cleaned = [re.sub(r"<[^>]+>", "", c).strip() for c in cells]
        if not cleaned:
            continue
        if idx == 0 and len(cleaned) >= 2:
            header = " | ".join(cleaned[1:])
        else:
            if len(cleaned) >= 3:
                case = cleaned[0]
                rest = " | ".join(cleaned[1:])
                lines.append(f"{case}: {rest}")
            else:
                lines.append(" | ".join(cleaned))
    if header:
        lines.insert(0, header)
    return "\n".join(lines)


def sanitize_html(text: str) -> str:
    """Convert tables to plain text and remove unsupported HTML tags."""
    text = _table_to_text(text)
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
