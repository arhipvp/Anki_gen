import re
from functools import wraps
from telegram import Update, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from bs4 import BeautifulSoup

import bot as bot_pkg


def _table_to_text(soup: BeautifulSoup) -> None:
    """Convert HTML tables to plain text using BeautifulSoup."""
    for table in soup.find_all("table"):
        lines = []
        rows = table.find_all("tr")
        header = None
        for idx, row in enumerate(rows):
            cells = [
                cell.get_text(" ", strip=True)
                for cell in row.find_all(["th", "td"])
            ]
            if not cells:
                continue
            if idx == 0 and len(cells) >= 2:
                header = " | ".join(cells[1:])
            else:
                if len(cells) >= 3:
                    case = cells[0]
                    rest = " | ".join(cells[1:])
                    lines.append(f"{case}: {rest}")
                else:
                    lines.append(" | ".join(cells))
        if header:
            lines.insert(0, header)
        table.replace_with("\n".join(lines))


def sanitize_html(text: str) -> str:
    """Convert tables to plain text and remove unsupported HTML tags."""
    soup = BeautifulSoup(text, "html.parser")
    _table_to_text(soup)
    for tag in soup.find_all(["div", "table", "tr", "td", "span"]):
        tag.unwrap()
    return soup.decode_contents()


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
