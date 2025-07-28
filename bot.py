import logging
import os
import re
import asyncio
from pathlib import Path
from dotenv import load_dotenv
from functools import wraps
from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    BotCommand,
    constants,
)
from telegram.ext import (
    Application,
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
from config import OPTIONAL_FIELD_PATTERNS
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
    int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()
}

PROMPT_MANAGER: PromptManager | None = None


def _sanitize_html(text: str) -> str:
    """Remove HTML tags unsupported by Telegram."""
    return re.sub(r"</?(?:div|table|tr|td|span)[^>]*>", "", text, flags=re.IGNORECASE)


def _md_to_html(text: str) -> str:
    """Convert simple Markdown bold (**text**) to HTML."""
    html = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    return _sanitize_html(html)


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
    "\U0001f6d1 Превышен лимит запросов к модели. "
    "Попробуйте повторить запрос позднее."
)

ANKI_INSTRUCTION = (
    "\U0001f6d1 Anki не подключен\n\n"
    "Не удалось подключиться к Anki через AnkiConnect.\n\n"
    "\U0001f4cc Убедитесь, что:\n"
    "- Anki запущен\n"
    "- Установлен AnkiConnect\n"
    "- В настройках Anki включено разрешение на API (порт 8765)\n\n"
    "Перезапустите Anki и повторите попытку."
)


async def _edit_message(
    query, text: str, reply_markup: InlineKeyboardMarkup | None = None
) -> None:
    """Edit the callback message regardless of its type."""
    if query.message and query.message.photo:
        await query.edit_message_caption(text, reply_markup=reply_markup)
    else:
        await query.edit_message_text(text, reply_markup=reply_markup)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info("/start command from %s", update.effective_user.id if update.effective_user else "unknown")
    await update.message.reply_text(
        "Отправь мне одно слово, и я сгенерирую карточку ANKI"
    )


async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.info("/check_anki command from %s", update.effective_user.id if update.effective_user else "unknown")
    if anki_client.check_anki_connect():
        global MODEL_FIELDS
        MODEL_FIELDS = refresh_model_fields() or MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show available bot commands."""
    logger.info("/menu command from %s", update.effective_user.id if update.effective_user else "unknown")
    commands = [
        "/check_anki - проверить Anki",
        "/prompts - список промптов",
        "/settings - редактирование промптов",
        "/prompt_menu - меню промптов",
        "/reload_prompts - перечитать prompts.json",
    ]
    await update.message.reply_text("\n".join(commands))


# ────────────────────────────── #
#  Админ-команды для промптов    #
# ────────────────────────────── #


@admin_only
async def list_prompts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/prompts command from %s", update.effective_user.id if update.effective_user else "unknown")
    data = PROMPT_MANAGER.list_langs()
    lines = [f"{lang}: {', '.join(keys)}" for lang, keys in data.items()]
    await update.message.reply_text("\n".join(lines) if lines else "Нет промптов")


@admin_only
async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/settings command from %s", update.effective_user.id if update.effective_user else "unknown")
    data = PROMPT_MANAGER.list_langs()
    buttons = []
    for lang, keys in data.items():
        for key in keys:
            buttons.append(
                [
                    InlineKeyboardButton(
                        f"{lang}.{key}", callback_data=f"show|{lang}|{key}"
                    )
                ]
            )
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await update.message.reply_text(
        "Выберите промпт для просмотра/редактирования:", reply_markup=markup
    )


@admin_only
async def prompt_menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show languages for prompt selection."""
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/prompt_menu command from %s", update.effective_user.id if update.effective_user else "unknown")
    langs = list(PROMPT_MANAGER.list_langs().keys())
    buttons = [[InlineKeyboardButton(lang, callback_data=f"menu|{lang}")] for lang in langs]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await update.message.reply_text("Выберите язык:", reply_markup=markup)


@admin_only
async def get_prompt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        return
    logger.info("/prompt_get from %s", update.effective_user.id if update.effective_user else "unknown")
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
    logger.info("/prompt_del from %s", update.effective_user.id if update.effective_user else "unknown")
    try:
        lang, key = context.args[0], context.args[1]
    except Exception:
        await update.message.reply_text("Использование: /prompt_del <lang> <key>")
        return
    PROMPT_MANAGER.delete(lang, key)
    await update.message.reply_text("✅ Промпт удалён")


@admin_only
async def reload_prompts_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """
    Перечитывает prompts.json с диска и обновляет кэш как в PromptManager,
    так и в генераторе.
    """
    if PROMPT_MANAGER:
        PROMPT_MANAGER._load()
    logger.info("Prompts reloaded via command")
    generator_reload_prompts()
    await update.message.reply_text("\U0001f504 Prompts reloaded")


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
    lines = [_md_to_html(card.get(f, "")) for f in MODEL_FIELDS if f != img_field]
    message = "\n".join(lines)
    if error:
        message = f"\u26a0\ufe0f {error}\n\n" + message
    message = _sanitize_html(message)

    # caption with only front and back fields
    front_field = MODEL_FIELDS[0] if MODEL_FIELDS else next(iter(card.keys()))
    back_field = MODEL_FIELDS[1] if len(MODEL_FIELDS) > 1 else front_field
    front_text = str(card.get(front_field, ""))
    back_text = str(card.get(back_field, ""))
    caption_raw = f"{front_text}\n\n{back_text}"
    caption = clean_caption(caption_raw)[:1024]
    logger.debug("Photo caption (clean): %s", caption[:200])

    img_path = None
    if img_field and card.get(img_field):
        img_path = card[img_field]
    elif image_path:
        img_path = image_path

    if img_path:
        if not (
            os.path.isfile(img_path)
            or img_path.startswith("http://")
            or img_path.startswith("https://")
        ):
            logger.warning("Ignoring invalid image path: %s", img_path)
            img_path = None

    if img_path:
        try:
            if os.path.isfile(img_path):
                with open(img_path, "rb") as photo:
                    logger.debug("Sending local image %s", img_path)
                    await target.reply_photo(
                        photo=photo,
                        caption=caption,
                        reply_markup=reply_markup,
                        parse_mode=None,
                    )
            else:
                logger.debug("Sending image URL %s", img_path)
                await target.reply_photo(
                    photo=img_path,
                    caption=caption,
                    reply_markup=reply_markup,
                    parse_mode=None,
                )
        except Exception as exc:
            logger.error("Failed to send image %s: %s", img_path, exc)
            await target.reply_text(
                message,
                reply_markup=reply_markup,
                parse_mode=constants.ParseMode.HTML,
            )
    else:
        await target.reply_text(
            message,
            reply_markup=reply_markup,
            parse_mode=constants.ParseMode.HTML,
        )


# ------------- функции обработки слова и изображений ------------- #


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
        logger.error(
            "Card generation failed \u2014 possible missing field or malformed JSON from LLM."
        )
        await update.message.reply_text(
            "\u26a0\ufe0f Не удалось сгенерировать карточку. Возможно, слово слишком редкое или произошла ошибка в генерации. Попробуйте снова или используйте команду /menu."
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
                img_tag = f'<img src="{os.path.basename(image_path)}" />'
            else:
                img_tag = f'<img src="{image_path}" />'
            back_field = next(
                (f for f in MODEL_FIELDS if f.lower().startswith("back")),
                MODEL_FIELDS[-1],
            )
            card[back_field] = card.get(back_field, "") + "\n" + img_tag
        # Skip AI image generation if user already provided a picture
        logger.info("User image supplied. Skipping AI image generation")
        context.user_data.pop("img_error", None)
    elif ENABLE_IMAGES and card:
        logger.info("Requesting AI image for '%s' (%s)", word, lang)
        img_prompt = generate_image_prompt(word, lang)
        logger.debug("Image prompt: %s", img_prompt)
        img_result = generate_image(img_prompt)
        logger.debug("Image generation result: %s", img_result)
        img_path = img_result.path
        if img_path:
            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
            )
            if img_field:
                card[img_field] = img_path
                logger.info("Image added to card field '%s': %s", img_field, img_path)
                context.user_data.pop("img_error", None)
            else:
                logger.warning("No image field found in model")
                if os.path.isfile(img_path):
                    store_media_file(img_path)
                    img_tag = f'<img src="{os.path.basename(img_path)}" />'
                else:
                    img_tag = f'<img src="{img_path}" />'
                back_field = next(
                    (f for f in MODEL_FIELDS if f.lower().startswith("back")),
                    MODEL_FIELDS[-1],
                )
                card[back_field] = card.get(back_field, "") + "\n" + img_tag
        else:
            logger.warning("Image generation failed, proceeding without it")
            if img_result.error:
                logger.error("Image generation error: %s", img_result.error)
            context.user_data["img_error"] = img_result.error
            img_field = next(
                (
                    f
                    for f in MODEL_FIELDS
                    if f.lower() in ("image", "picture", "img")
                ),
                None,
            )
            if img_field:
                card.pop(img_field, None)

    if not card:
        logger.warning("Invalid card structure: %s", card)
        await update.message.reply_text(
            "\u26a0\ufe0f Не удалось создать карточку. Проверь структуру или промт."
        )
        return

    optional_patterns = {"image", "picture", "img", "grammar"} | set(
        OPTIONAL_FIELD_PATTERNS
    )
    optional = {
        f
        for f in MODEL_FIELDS
        if any(pattern in f.lower() for pattern in optional_patterns)
        or re.fullmatch(r"s\d+e?", f.lower())
    }
    for field in MODEL_FIELDS:
        if not card.get(field):
            if field in optional:
                logger.warning("Optional field '%s' missing in card: %s", field, card)
                continue
            logger.warning("Field '%s' missing in card: %s", field, card)
            await update.message.reply_text(
                "\u26a0\ufe0f Не удалось создать карточку. Проверь структуру или промт."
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
            InlineKeyboardButton(
                "\u267b\ufe0f Перегенерировать", callback_data="regen"
            ),
        ],
        [
            InlineKeyboardButton(
                "\U0001f58a\ufe0f Описать картинку", callback_data="prompt"
            ),
            InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
        ],
        [InlineKeyboardButton("\u274e Без картинки", callback_data="noimg")],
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
    logger.info("handle_word from %s: %s", update.effective_user.id if update.effective_user else "unknown", text)
    if context.user_data.get("awaiting_prompt_edit"):
        context.user_data.pop("awaiting_prompt_edit", None)
        lang = context.user_data.get("prompt_lang")
        key = context.user_data.get("prompt_key")
        if not PROMPT_MANAGER or not lang or not key:
            await update.message.reply_text("Ошибка")
            return
        PROMPT_MANAGER.set(lang, key, text)
        await update.message.reply_text("✅ Сохранено")
        return
    if context.user_data.get("awaiting_image_prompt"):
        context.user_data.pop("awaiting_image_prompt", None)
        if not ENABLE_IMAGES:
            await update.message.reply_text(
                "\u26a0\ufe0f Генерация изображений отключена"
            )
            return
        prompt = text.strip()
        if not prompt:
            await update.message.reply_text("Опиши картинку текстом")
            return
        img_result = generate_image(prompt)
        img_path = img_result.path
        if not img_path:
            await update.message.reply_text(
                f"\u26a0\ufe0f Не удалось создать изображение: {img_result.error}"
            )
            return
        card = context.user_data.get("generated_card")
        if not card:
            await update.message.reply_text("Сначала сгенерируй карточку")
            return
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")), None
        )
        if img_field:
            card[img_field] = img_path
        else:
            if os.path.isfile(img_path):
                store_media_file(img_path)
                img_tag = f'<img src="{os.path.basename(img_path)}" />'
            else:
                img_tag = f'<img src="{img_path}" />'
            back_field = next(
                (f for f in MODEL_FIELDS if f.lower().startswith("back")),
                MODEL_FIELDS[-1],
            )
            card[back_field] = card.get(back_field, "") + "\n" + img_tag
        context.user_data["generated_card"] = card
        context.user_data["image_path"] = img_path
        context.user_data.pop("img_error", None)
        keyboard = [
            [
                InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
                InlineKeyboardButton(
                    "\u267b\ufe0f Перегенерировать", callback_data="regen"
                ),
            ],
            [
                InlineKeyboardButton(
                    "\U0001f58a\ufe0f Описать картинку", callback_data="prompt"
                ),
                InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
            ],
            [InlineKeyboardButton("\u274e Без картинки", callback_data="noimg")],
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
    logger.info("handle_photo from %s", update.effective_user.id if update.effective_user else "unknown")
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


async def handle_card_action(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    logger.info(
        "handle_card_action from %s: %s",
        update.effective_user.id if update.effective_user else "unknown",
        query.data,
    )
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
                "\u26a0\ufe0f Не удалось добавить карточку в Anki",
            )
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)

    elif action == "regen":
        word = context.user_data.get("word")
        lang = context.user_data.get("lang", LANGS[0])
        img_path_saved = context.user_data.get("image_path")
        if not word:
            await _edit_message(query, "\u26a0\ufe0f Предыдущее слово не найдено")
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
            logger.error(
                "Card generation failed \u2014 possible missing field or malformed JSON from LLM."
            )
            await _edit_message(
                query,
                "\u26a0\ufe0f Не удалось сгенерировать карточку. Возможно, слово слишком редкое или произошла ошибка в генерации. Попробуйте снова или используйте команду /menu.",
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
            logger.info("Regenerating image for '%s' (%s)", word, lang)
            img_prompt = generate_image_prompt(word, lang)
            logger.debug("Image prompt: %s", img_prompt)
            img_result = generate_image(img_prompt)
            logger.debug("Image generation result: %s", img_result)
            img_path = img_result.path
            if img_path:
                img_field = next(
                    (
                        f
                        for f in MODEL_FIELDS
                        if f.lower() in ("image", "picture", "img")
                    ),
                    None,
                )
                if img_field:
                    new_card[img_field] = img_path
                    logger.info("Image added to card field '%s': %s", img_field, img_path)
                    context.user_data["image_path"] = img_path
                else:
                    logger.warning("No image field found in model")
            else:
                logger.warning("Image generation failed, proceeding without it")
                if img_result.error:
                    logger.error("Image generation error: %s", img_result.error)
                context.user_data["img_error"] = img_result.error
                img_field = next(
                    (
                        f
                        for f in MODEL_FIELDS
                        if f.lower() in ("image", "picture", "img")
                    ),
                    None,
                )
                if img_field:
                    new_card.pop(img_field, None)
        context.user_data["generated_card"] = new_card
        if img_path_saved:
            context.user_data["image_path"] = img_path_saved
        keyboard = [
            [
                InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
                InlineKeyboardButton(
                    "\u267b\ufe0f Перегенерировать", callback_data="regen"
                ),
            ],
            [
                InlineKeyboardButton(
                    "\U0001f58a\ufe0f Описать картинку", callback_data="prompt"
                ),
                InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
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

    elif action == "noimg" and card:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            card.pop(img_field, None)
        context.user_data.pop("image_path", None)
        if not anki_client.anki_available:
            await _edit_message(query, ANKI_INSTRUCTION)
            return
        if add_note_to_anki(card):
            await _edit_message(query, "\u2705 Карточка без картинки добавлена в Anki")
        else:
            await _edit_message(query, "\u26a0\ufe0f Не удалось добавить карточку в Anki")
        context.user_data.pop("generated_card", None)

    else:
        await _edit_message(query, "\u274c Отменено")
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)


@admin_only
async def handle_settings_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    query = update.callback_query
    logger.info(
        "handle_settings_callback from %s: %s",
        update.effective_user.id if update.effective_user else "unknown",
        query.data,
    )
    await query.answer()
    data = query.data.split("|")
    if len(data) < 3:
        return
    action, lang, key = data
    if not PROMPT_MANAGER:
        await _edit_message(query, "Промпт не найден")
        return
    text = PROMPT_MANAGER.get(lang, key)
    if text is None:
        await _edit_message(query, "Промпт не найден")
        return
    if action == "show":
        keyboard = [
            [
                InlineKeyboardButton("✏️ Изменить", callback_data=f"edit|{lang}|{key}"),
                InlineKeyboardButton("🗑️ Удалить", callback_data=f"delete|{lang}|{key}"),
            ]
        ]
        await _edit_message(query, text, InlineKeyboardMarkup(keyboard))
    elif action == "edit":
        context.user_data["prompt_lang"] = lang
        context.user_data["prompt_key"] = key
        context.user_data["awaiting_prompt_edit"] = True
        await _edit_message(query, f"Отправьте новый текст для {lang}.{key}")
    elif action == "delete":
        PROMPT_MANAGER.delete(lang, key)
        await _edit_message(query, "✅ Промпт удалён")


@admin_only
async def handle_prompt_menu_callback(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Handle language selection in /prompt_menu."""
    query = update.callback_query
    logger.info(
        "handle_prompt_menu_callback from %s: %s",
        update.effective_user.id if update.effective_user else "unknown",
        query.data,
    )
    await query.answer()
    parts = query.data.split("|")
    if len(parts) < 2:
        return
    _, lang = parts[0], parts[1]
    if not PROMPT_MANAGER:
        await _edit_message(query, "Промпт не найден")
        return
    data = PROMPT_MANAGER.list_langs()
    keys = data.get(lang, [])
    buttons = [[InlineKeyboardButton(k, callback_data=f"show|{lang}|{k}")] for k in keys]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await _edit_message(query, f"{lang}:", markup)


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


async def run_bot() -> Application:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    # Проверка Anki
    check_anki_connect()
    global MODEL_FIELDS
    MODEL_FIELDS = refresh_model_fields() or MODEL_FIELDS

    application = ApplicationBuilder().token(TOKEN).build()

    # Setup command menu for Telegram clients
    commands = [
        BotCommand("start", "Начать работу"),
        BotCommand("menu", "Меню команд"),
        BotCommand("check_anki", "Проверить Anki"),
        BotCommand("prompts", "Список промптов"),
        BotCommand("settings", "Настройки промптов"),
        BotCommand("prompt_menu", "Меню промптов"),
        BotCommand("reload_prompts", "Перезагрузить промпты"),
    ]
    await application.bot.set_my_commands(commands)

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
    application.add_handler(CommandHandler("settings", settings_cmd))
    application.add_handler(CommandHandler("prompt_menu", prompt_menu_cmd))
    application.add_handler(CommandHandler("menu", menu_cmd))
    application.add_handler(CommandHandler("prompt_get", get_prompt_cmd))
    application.add_handler(CommandHandler("prompt_del", del_prompt_cmd))
    application.add_handler(CommandHandler("reload_prompts", reload_prompts_cmd))

    # Карточки / изображения
    application.add_handler(
        MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo)
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word)
    )
    application.add_handler(
        CallbackQueryHandler(handle_card_action, pattern="^(add|regen|prompt|cancel|noimg)$")
    )
    application.add_handler(
        CallbackQueryHandler(handle_settings_callback, pattern="^(show|edit|delete)")
    )
    application.add_handler(
        CallbackQueryHandler(handle_prompt_menu_callback, pattern="^menu")
    )

    return application


async def main() -> None:
    app = await run_bot()
    await app.run_polling()


if __name__ == "__main__":
    import nest_asyncio

    nest_asyncio.apply()
    asyncio.run(main())
