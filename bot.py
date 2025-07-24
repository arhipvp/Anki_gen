import logging
import os
import re
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    ContextTypes,
    filters,
)

from generator import generate_card
import anki_client

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LANGS = os.getenv("SUPPORTED_LANGUAGES", "ru,de").split(",")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
MODEL_FIELDS = anki_client.get_model_fields()

ANKI_INSTRUCTION = (
    "\U0001F6D1 Anki не подключен\n\n"
    "Не удалось подключиться к Anki через AnkiConnect.\n\n"
    "\U0001F4CC Убедитесь, что:\n"
    "- Anki запущен\n"
    "- Установлен AnkiConnect\n"
    "- В настройках Anki включено разрешение на API (порт 8765)\n\n"
    "Перезапустите Anki и повторите попытку."
)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /check_anki command."""
    if anki_client.check_anki_connect():
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


async def handle_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    word = update.message.text.strip()
    logger.info("Received word: %s", word)

    lang = LANGS[0]
    if re.search(r"[а-яА-Я]", word) and "ru" in LANGS:
        lang = "ru"
    elif re.search(r"[a-zA-Z]", word) and "de" in LANGS:
        lang = "de"

    card = generate_card(word, lang)
    logger.info("Generated card: %s", card)

    if not card:
        logger.warning("Invalid card structure: %s", card)
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось создать карточку. Проверь структуру или промт."
        )
        return

    for field in MODEL_FIELDS:
        if not card.get(field):
            logger.warning("Field '%s' missing in card: %s", field, card)
            await update.message.reply_text(
                "\u26A0\uFE0F Не удалось создать карточку. Проверь структуру или промт."
            )
            return

    message = "\n".join(card.get(f, "") for f in MODEL_FIELDS)
    await update.message.reply_text(message)

    if not anki_client.anki_available:
        await update.message.reply_text(ANKI_INSTRUCTION)
        return

    if anki_client.add_note_to_anki(card):
        await update.message.reply_text("\u2705 Карточка добавлена в Anki")
    else:
        logger.warning("Failed to add card to Anki")
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось добавить карточку в Anki"
        )


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    anki_client.check_anki_connect()
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("check_anki", check_anki))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.run_polling()


if __name__ == "__main__":
    main()
