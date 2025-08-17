from telegram import Update
from telegram.ext import ContextTypes

import anki_client
from anki_client import refresh_model_fields_async
import bot as bot_pkg
from .constants import ANKI_INSTRUCTION


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Стартовое сообщение бота."""
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Проверить подключение к Anki и обновить поля модели."""
    if await anki_client.check_anki_connect():
        bot_pkg.MODEL_FIELDS = await refresh_model_fields_async() or bot_pkg.MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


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

