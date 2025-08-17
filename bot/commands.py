from telegram import Update
from telegram.ext import ContextTypes

import anki_client
from anki_client import refresh_model_fields
import bot as bot_pkg
from .constants import ANKI_INSTRUCTION
from .utils import handle_telegram_errors


@handle_telegram_errors
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Стартовое сообщение бота."""
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


@handle_telegram_errors
async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Проверить подключение к Anki и обновить поля модели."""
    if anki_client.check_anki_connect():
        bot_pkg.MODEL_FIELDS = refresh_model_fields() or bot_pkg.MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


@handle_telegram_errors
async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Отправить список доступных команд."""
    commands = [
        "/check_anki - проверить Anki",
        "/prompts - список промптов",
        "/settings - редактирование промптов",
        "/prompt_menu - меню промптов",
        "/reload_prompts - перечитать prompts.json",
    ]
    await update.message.reply_text("\n".join(commands))

