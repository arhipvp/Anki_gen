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
from anki_client import add_note_to_anki

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LANGS = os.getenv("SUPPORTED_LANGUAGES", "ru,de").split(",")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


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

    if not card.get("front") or not card.get("back"):
        logger.warning("Invalid card structure: %s", card)
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось создать карточку. Проверь структуру или промт."
        )
        return

    message = f"{card.get('front', '')}\n{card.get('back', '')}"
    await update.message.reply_text(message)
    if add_note_to_anki(card):
        await update.message.reply_text("\u2705 Карточка добавлена в Anki")
    else:
        logger.warning("Failed to add card to Anki")
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось добавить карточку в Anki"
        )


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.run_polling()


if __name__ == "__main__":
    main()
