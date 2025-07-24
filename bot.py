import os
from telegram import Update
from telegram.ext import ApplicationBuilder, ContextTypes, MessageHandler, filters
from generator import generate_sentence
from tts import text_to_speech

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    word = update.message.text.strip()
    sentence = generate_sentence(word)
    audio_path = f"/tmp/{word}.mp3"
    text_to_speech(sentence.replace("**", ""), audio_path)
    await update.message.reply_text(sentence, parse_mode="Markdown")
    with open(audio_path, "rb") as audio:
        await update.message.reply_audio(audio)
    os.remove(audio_path)


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    app = ApplicationBuilder().token(TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), handle_message))
    app.run_polling()

if __name__ == "__main__":
    main()
