import logging
import os
import re
from pathlib import Path
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

from generator import (
    generate_card,
    generate_image_prompt,
    generate_translation_card,
    reload_prompts,
    RateLimitException,
)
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


async def reload_prompts_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    reload_prompts()
    await update.message.reply_text("\U0001F504 Prompts reloaded")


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


async def process_word(
    word: str,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    image_path: str | None = None,
) -> None:
    """Generate a card for ``word`` and show action buttons."""
    word = word.strip()
    logger.info("Processing word: %s", word)

    lang = LANGS[0]
    if re.search(r"[а-яА-Я]", word) and "ru" in LANGS:
        lang = "ru"
    elif re.search(r"[a-zA-Z]", word) and "de" in LANGS:
        lang = "de"

    is_phrase = len(re.findall(r"\b\w+\b", word)) > 2

    if is_phrase:
        target_lang = "de" if lang == "ru" else "ru"
        try:
            card = generate_translation_card(word, lang, target_lang)
        except RateLimitException as exc:
            logger.error("Rate limit hit: %s", exc)
            await update.message.reply_text(RATE_LIMIT_MESSAGE)
            return
    else:
        try:
            card = generate_card(word, lang)
        except RateLimitException as exc:
            logger.error("Rate limit hit: %s", exc)
            await update.message.reply_text(RATE_LIMIT_MESSAGE)
            return

    logger.info("Generated card: %s", card)

    if not card:
        logger.warning("Card is None. Likely due to API error.")
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось создать карточку. Возможно, превышен лимит OpenAI API."
        )
        return

    if card and image_path:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            card[img_field] = image_path
            logger.info("Added user image to card field '%s'", img_field)
            context.user_data.pop("img_error", None)
        else:
            logger.warning("No image field found in model to store user photo")
            if os.path.isfile(image_path):
                store_media_file(image_path)
                img_tag = f"<img src=\"{os.path.basename(image_path)}\" />"
            else:
                img_tag = f"<img src=\"{image_path}\" />"
            back_field = (
                next((f for f in MODEL_FIELDS if f.lower().startswith("back")), MODEL_FIELDS[-1])
            )
            card[back_field] = card.get(back_field, "") + "\n" + img_tag
        # Skip AI image generation if user already provided a picture
        logger.info("User image supplied. Skipping AI image generation")
        context.user_data.pop("img_error", None)
    elif ENABLE_IMAGES and card:
        img_prompt = generate_image_prompt(word, lang)
        img_result = generate_image(img_prompt)
        img_path = img_result.path
        if img_path:
            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
            )
            if img_field:
                card[img_field] = img_path
                logger.info("Image added to card field '%s'", img_field)
                context.user_data.pop("img_error", None)
            else:
                logger.warning("No image field found in model")
                if os.path.isfile(img_path):
                    store_media_file(img_path)
                    img_tag = f"<img src=\"{os.path.basename(img_path)}\" />"
                else:
                    img_tag = f"<img src=\"{img_path}\" />"
                back_field = (
                    next((f for f in MODEL_FIELDS if f.lower().startswith("back")), MODEL_FIELDS[-1])
                )
                card[back_field] = card.get(back_field, "") + "\n" + img_tag
        else:
            logger.warning("Image generation failed, proceeding without it")
            context.user_data["img_error"] = img_result.error

    if not card:
        logger.warning("Invalid card structure: %s", card)
        await update.message.reply_text(
            "\u26A0\uFE0F Не удалось создать карточку. Проверь структуру или промт."
        )
        return

    optional = {
        f
        for f in MODEL_FIELDS
        if any(x in f.lower() for x in ("image", "picture", "img", "grammar"))
    }
    for field in MODEL_FIELDS:
        if field in optional:
            continue
        if not card.get(field):
            logger.warning("Field '%s' missing in card: %s", field, card)
            await update.message.reply_text(
                "\u26A0\uFE0F Не удалось создать карточку. Проверь структуру или промт."
            )
            return

    context.user_data["generated_card"] = card
    context.user_data["word"] = word
    context.user_data["lang"] = lang
    if image_path:
        context.user_data["image_path"] = image_path
    else:
        context.user_data.pop("image_path", None)

    keyboard = [
        [
            InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
            InlineKeyboardButton("\u267B\uFE0F Перегенерировать", callback_data="regen"),
        ],
        [
            InlineKeyboardButton("\U0001F58A\uFE0F Описать картинку", callback_data="prompt"),
            InlineKeyboardButton("\u274C Отменить", callback_data="cancel"),
        ],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await send_card_message(
        update.message,
        card,
        reply_markup,
        context.user_data.get("image_path"),
        context.user_data.get("img_error"),
    )


async def handle_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    if context.user_data.get("awaiting_image_prompt"):
        context.user_data.pop("awaiting_image_prompt", None)
        if not ENABLE_IMAGES:
            await update.message.reply_text("\u26A0\uFE0F Генерация изображений отключена")
            return
        prompt = text.strip()
        if not prompt:
            await update.message.reply_text("Опиши картинку текстом")
            return
        img_result = generate_image(prompt)
        img_path = img_result.path
        if not img_path:
            await update.message.reply_text(
                f"\u26A0\uFE0F Не удалось создать изображение: {img_result.error}"
            )
            return
        card = context.user_data.get("generated_card")
        if not card:
            await update.message.reply_text("Сначала сгенерируй карточку")
            return
        img_field = next((f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")), None)
        if img_field:
            card[img_field] = img_path
        else:
            if os.path.isfile(img_path):
                store_media_file(img_path)
                img_tag = f"<img src=\"{os.path.basename(img_path)}\" />"
            else:
                img_tag = f"<img src=\"{img_path}\" />"
            back_field = next((f for f in MODEL_FIELDS if f.lower().startswith("back")), MODEL_FIELDS[-1])
            card[back_field] = card.get(back_field, "") + "\n" + img_tag
        context.user_data["generated_card"] = card
        context.user_data["image_path"] = img_path
        context.user_data.pop("img_error", None)
        keyboard = [
            [
                InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
                InlineKeyboardButton("\u267B\uFE0F Перегенерировать", callback_data="regen"),
            ],
            [
                InlineKeyboardButton("\U0001F58A\uFE0F Описать картинку", callback_data="prompt"),
                InlineKeyboardButton("\u274C Отменить", callback_data="cancel"),
            ],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await send_card_message(
            update.message,
            card,
            reply_markup,
            img_path,
            context.user_data.get("img_error"),
        )
        return

    word = text
    await process_word(word, update, context)


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle a photo with a caption used as the word."""
    if not update.message.photo:
        return
    word = update.message.caption or ""
    if not word.strip():
        await update.message.reply_text("Добавь подпись к фото со словом")
        return

    photo = update.message.photo[-1]
    tg_file = await photo.get_file()
    images_dir = Path("images")
    images_dir.mkdir(exist_ok=True)
    file_path = images_dir / f"tg_{tg_file.file_unique_id}.jpg"
    await tg_file.download_to_drive(str(file_path))
    logger.info("Photo saved to %s", file_path)
    await process_word(word, update, context, image_path=str(file_path))


async def handle_card_action(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    action = query.data
    card = context.user_data.get("generated_card")

    if action == "add" and card:
        if not anki_client.anki_available:
            await _edit_message(query, ANKI_INSTRUCTION)
            return
        if add_note_to_anki(card):
            await _edit_message(query, "\u2705 Карточка добавлена в Anki")
        else:
            await _edit_message(
                query,
                "\u26A0\uFE0F Не удалось добавить карточку в Anki",
            )
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)

    elif action == "regen":
        word = context.user_data.get("word")
        lang = context.user_data.get("lang", LANGS[0])
        img_path_saved = context.user_data.get("image_path")
        if not word:
            await _edit_message(query, "\u26A0\uFE0F Предыдущее слово не найдено")
            return
        is_phrase = len(re.findall(r"\b\w+\b", word)) > 2
        try:
            if is_phrase:
                target_lang = "de" if lang == "ru" else "ru"
                new_card = generate_translation_card(word, lang, target_lang)
            else:
                new_card = generate_card(word, lang)
        except RateLimitException as exc:
            logger.error("Rate limit hit on regen: %s", exc)
            await _edit_message(query, RATE_LIMIT_MESSAGE)
            return
        if not new_card:
            await _edit_message(
                query,
                "\u26A0\uFE0F Не удалось создать карточку. Попробуйте снова.",
            )
            return

        if img_path_saved and new_card:

            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
            )
            if img_field:
                new_card[img_field] = img_path_saved
                logger.info("Using user provided image for regen")
            else:
                logger.warning("No image field found in model to store user photo")
            logger.info("User image supplied. Skipping AI image generation")
            context.user_data.pop("img_error", None)
        elif ENABLE_IMAGES and new_card:
            img_prompt = generate_image_prompt(word, lang)
            img_result = generate_image(img_prompt)
            img_path = img_result.path
            if img_path:
                img_field = next(
                    (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                    None,
                )
                if img_field:
                    new_card[img_field] = img_path
                    logger.info("Image added to card field '%s'", img_field)
                    context.user_data["image_path"] = img_path
                else:
                    logger.warning("No image field found in model")
            else:
                logger.warning("Image generation failed, proceeding without it")
                context.user_data["img_error"] = img_result.error
        context.user_data["generated_card"] = new_card
        if img_path_saved:
            context.user_data["image_path"] = img_path_saved
        keyboard = [
            [
                InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
                InlineKeyboardButton("\u267B\uFE0F Перегенерировать", callback_data="regen"),
            ],
            [
                InlineKeyboardButton("\U0001F58A\uFE0F Описать картинку", callback_data="prompt"),
                InlineKeyboardButton("\u274C Отменить", callback_data="cancel"),
            ],
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await send_card_message(
            query.message,
            new_card,
            reply_markup,
            context.user_data.get("image_path"),
            context.user_data.get("img_error"),
        )
        await query.delete_message()

    elif action == "prompt":
        context.user_data["awaiting_image_prompt"] = True
        await _edit_message(query, "Опиши картинку одним предложением")

    else:
        await _edit_message(query, "\u274C Отменено")
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)


def main() -> None:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")
    check_anki_connect()
    global MODEL_FIELDS
    MODEL_FIELDS = refresh_model_fields() or MODEL_FIELDS
    application = ApplicationBuilder().token(TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("check_anki", check_anki))
    application.add_handler(CommandHandler("reload_prompts", reload_prompts_cmd))
    application.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.add_handler(CallbackQueryHandler(handle_card_action))
    application.run_polling()


if __name__ == "__main__":
    main()
