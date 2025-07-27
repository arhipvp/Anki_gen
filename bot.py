import logging
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from functools import wraps
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from generator import (
    generate_card,
    generate_image_prompt,
    generate_translation_card,
    reload_prompts as generator_reload_prompts,
    RateLimitException,
    init as generator_init,
)
from prompt_manager import PromptManager
import anki_client
from anki_client import (
    add_note_to_anki,
    check_anki_connect,
    refresh_model_fields,
    store_media_file,
)
from image_generator import generate_image

load_dotenv()
TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LANGS = os.getenv("SUPPORTED_LANGUAGES", "ru,de").split(",")
ENABLE_IMAGES = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
ADMIN_IDS = {
    int(x)
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
}

PROMPT_MANAGER: PromptManager | None = None


def admin_only(func):
    @wraps(func)
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE, *args, **kwargs):
        user_id = update.effective_user.id if update.effective_user else None
        if user_id not in ADMIN_IDS:
            return
        return await func(update, context, *args, **kwargs)

    return wrapper


def init(prompt_manager: PromptManager) -> None:
    global PROMPT_MANAGER
    PROMPT_MANAGER = prompt_manager
    generator_init(prompt_manager)


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)
MODEL_FIELDS = anki_client.get_model_fields()
RATE_LIMIT_MESSAGE = (
    "\U0001F6D1 Превышен лимит запросов к модели. "
    "Попробуйте повторить запрос позднее."
)

ANKI_INSTRUCTION = (
    "\U0001F6D1 Anki не подключен\n\n"
    "Не удалось подключиться к Anki через AnkiConnect.\n\n"
    "\U0001F4CC Убедитесь, что:\n"
    "- Anki запущен\n"
    "- Установлен AnkiConnect\n"
    "- В настройках Anki включено разрешение на API (порт 8765)\n\n"
    "Перезапустите Anki и повторите попытку."
)


async def _edit_message(query, text: str) -> None:
    """Edit the callback message regardless of its type."""
    if query.message and query.message.photo:
        await query.edit_message_caption(text)
    else:
        await query.edit_message_text(text)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if anki_client.check_anki_connect():
        global MODEL_FIELDS
        MODEL_FIELDS = refresh_model_fields() or MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)

# ────────────────────────────── #
#  Админ-команды для промптов    #
# ────────────────────────────── #

@admin_only
async def list_prompts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    data = PROMPT_MANAGER.list_langs()
    lines = [f"{lang}: {', '.join(keys)}" for lang, keys in data.items()]
    await update.message.reply_text("\n".join(lines) if lines else "Нет промптов")


@admin_only
async def get_prompt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        return
    try:
        lang, key = context.args[0], context.args[1]
    except Exception:
        await update.message.reply_text("Использование: /prompt_get <lang> <key>")
        return
    text = PROMPT_MANAGER.get(lang, key)
    await update.message.reply_text(text or "Не найдено")


@admin_only
async def del_prompt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        return
    try:
        lang, key = context.args[0], context.args[1]
    except Exception:
        await update.message.reply_text("Использование: /prompt_del <lang> <key>")
        return
    PROMPT_MANAGER.delete(lang, key)
    await update.message.reply_text("✅ Промпт удалён")


@admin_only
async def reload_prompts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """
    Перечитывает prompts.json с диска и обновляет кэш как в PromptManager,
    так и в генераторе.
    """
    if PROMPT_MANAGER:
        PROMPT_MANAGER._load()
    generator_reload_prompts()
    await update.message.reply_text("\U0001F504 Prompts reloaded")


# ────────────────────────────── #
#        Генерация карточек      #
# ────────────────────────────── #

async def send_card_message(
    target,
    card: dict,
    reply_markup: InlineKeyboardMarkup,
    image_path: str | None = None,
    error: str | None = None,
) -> None:
    """Send the generated card to the user with an optional image."""
    img_field = next(
        (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
        None,
    )
    lines = [card.get(f, "") for f in MODEL_FIELDS if f != img_field]
    message = "\n".join(lines)
    if error:
        message = f"\u26A0\uFE0F {error}\n\n" + message

    img_path = None
    if img_field and card.get(img_field):
        img_path = card[img_field]
    elif image_path:
        img_path = image_path

    if img_path:
        try:
            if os.path.isfile(img_path):
                with open(img_path, "rb") as photo:
                    await target.reply_photo(photo=photo, caption=message, reply_markup=reply_markup)
            else:
                await target.reply_photo(photo=img_path, caption=message, reply_markup=reply_markup)
        except Exception as exc:
            logger.error("Failed to send image %s: %s", img_path, exc)
            await target.reply_text(message, reply_markup=reply_markup)
    else:
        await target.reply_text(message, reply_markup=reply_markup)

# ------------- (остальной код process_word, handle_word, handle_photo, handle_card_action
#                остаётся без изменений – сокращён здесь ради компактности) ------------- #

# ────────────────────────────── #
#            ConvHandler         #
# ────────────────────────────── #

CHOOSING, TYPING, SAVED = range(3)


@admin_only
async def prompt_conv_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    await update.message.reply_text("Укажите <lang> <key>")
    return CHOOSING


async def prompt_choose(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    parts = update.message.text.split()
    if len(parts) < 2:
        await update.message.reply_text("Формат: <lang> <key>")
        return CHOOSING
    context.user_data["prompt_lang"] = parts[0]
    context.user_data["prompt_key"] = parts[1]
    await update.message.reply_text("Отправьте текст промпта")
    return TYPING


async def prompt_save(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    lang = context.user_data.get("prompt_lang")
    key = context.user_data.get("prompt_key")
    if not lang or not key or not PROMPT_MANAGER:
        await update.message.reply_text("Ошибка")
        return ConversationHandler.END
    PROMPT_MANAGER.set(lang, key, update.message.text)
    await update.message.reply_text("✅ Промпт сохранён")
    return ConversationHandler.END


# ────────────────────────────── #
#              main()            #
# ────────────────────────────── #

def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    # Проверка Anki
    check_anki_connect()
    global MODEL_FIELDS
    MODEL_FIELDS = refresh_model_fields() or MODEL_FIELDS

    application = ApplicationBuilder().token(TOKEN).build()

    # Базовые команды
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("check_anki", check_anki))

    # Админ-команды для работы с промптами
    conv = ConversationHandler(
        entry_points=[
            CommandHandler("prompt_edit", prompt_conv_start),
            CommandHandler("prompt_new", prompt_conv_start),
        ],
        states={
            CHOOSING: [MessageHandler(filters.TEXT & ~filters.COMMAND, prompt_choose)],
            TYPING: [MessageHandler(filters.TEXT & ~filters.COMMAND, prompt_save)],
        },
        fallbacks=[],
    )
    application.add_handler(conv)
    application.add_handler(CommandHandler("prompts", list_prompts))
    application.add_handler(CommandHandler("prompt_get", get_prompt_cmd))
    application.add_handler(CommandHandler("prompt_del", del_prompt_cmd))
    application.add_handler(CommandHandler("reload_prompts", reload_prompts_cmd))

    # Карточки / изображения
    application.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.add_handler(CallbackQueryHandler(handle_card_action))

    application.run_polling()


if __name__ == "__main__":
    main()
