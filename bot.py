import logging
import os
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
from anki_client import add_note

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


async def handle_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    word = update.message.text.strip()
    logger.info("Received word: %s", word)
    card = generate_card(word)
    if add_note(card):
        logger.info("Card added to Anki")
    else:
        logger.warning("Failed to add card to Anki")
    message = (
        f"\U0001F4D8 Слово: {card.get('word', word)}\n"
        f"\U0001F3F7️ Перевод: {card.get('translation', '')}\n"
        f"\U0001F4D6 Определение: {card.get('definition', '')}\n"
        f"\u270D\uFE0F Пример: {card.get('example', '')}\n"
        f"\U0001F5E3️ Язык: {card.get('lang', '')}"
    )
    await update.message.reply_text(message)


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.run_polling()


if __name__ == "__main__":
    main()
