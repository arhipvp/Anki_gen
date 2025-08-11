import os
import re
import dataclasses
from pathlib import Path
import logging
import asyncio
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, constants
from telegram.ext import ContextTypes
from bot import RateLimitException, ParsingError
from image_generator import generate_image
from config import OPTIONAL_FIELD_PATTERNS
from . import LANGS, ENABLE_IMAGES, MODEL_FIELDS, RATE_LIMIT_MESSAGE, ANKI_INSTRUCTION
import bot as bot_pkg
from .utils import md_to_html as _md_to_html, sanitize_html as _sanitize_html, clean_caption, edit_message as _edit_message
import anki_client
from anki_client import add_note_to_anki, store_media_file

logger = logging.getLogger(__name__)

#        Генерация карточек      #
# ────────────────────────────── #


async def send_card_message(
    target,
    card: dict,
    reply_markup: InlineKeyboardMarkup,
    image_path: str | None = None,
    error: str | None = None,
    note: str | None = None,
) -> None:
    """Send the generated card to the user with an optional image."""
    img_field = next(
        (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
        None,
    )
    lines = []
    for f in MODEL_FIELDS:
        if f == img_field:
            continue
        value = card.get(f, "")
        if "grammar" in f.lower() and value:
            value = "\U0001F4D6 " + value  # 📖 open book symbol for grammar
        lines.append(_md_to_html(value))
    message = "\n".join(lines)
    if error:
        message = f"\u26a0\ufe0f {error}\n\n" + message
    if note:
        message = message + "\n\n" + note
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


def detect_language_and_phrase(word: str) -> tuple[str, bool]:
    """Определить язык слова и является ли оно фразой."""
    lang = LANGS[0]
    if re.search(r"[а-яА-Я]", word) and "ru" in LANGS:
        lang = "ru"
    elif re.search(r"[a-zA-Z]", word) and "de" in LANGS:
        lang = "de"
    is_phrase = len(re.findall(r"\b\w+\b", word)) > 2
    return lang, is_phrase


async def build_card_for_word(word: str, lang: str, is_phrase: bool) -> dict | None:
    """Сгенерировать карточку для слова или фразы."""
    if is_phrase:
        target_lang = "de" if lang == "ru" else "ru"
        return bot_pkg.generate_translation_card(word, lang, target_lang)

    card_obj = await asyncio.to_thread(bot_pkg.build_card, word)
    raw = dataclasses.asdict(card_obj)

    front_field = MODEL_FIELDS[0] if MODEL_FIELDS else "FrontText"
    back_field = MODEL_FIELDS[1] if len(MODEL_FIELDS) > 1 else front_field
    image_field = next(
        (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
        None,
    )
    grammar_field = next(
        (f for f in MODEL_FIELDS if "gram" in f.lower()),
        None,
    )
    card = {
        front_field: raw.get("front_text", ""),
        back_field: raw.get("back_text", ""),
    }
    if image_field:
        card[image_field] = raw.get("image_prompt", "")
    if grammar_field:
        card[grammar_field] = raw.get("grammar_table", "")
    return card


def attach_image(card: dict, word: str, lang: str, image_path: str | None) -> dict:
    """Добавить изображение к карточке.

    Возвращает обновлённую карточку с техническими полями ``_img_path`` и
    ``_img_error`` для дальнейшего использования.
    """
    img_error = None
    img_used: str | None = None

    if card and image_path:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            card[img_field] = image_path
        else:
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
        img_used = image_path
    elif ENABLE_IMAGES and card:
        img_prompt = bot_pkg.generate_image_prompt(word, lang)
        img_result = generate_image(img_prompt)
        img_path = img_result.path
        if img_path:
            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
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
            img_used = img_path
        else:
            img_error = img_result.error
            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
            )
            if img_field:
                card.pop(img_field, None)

    card["_img_path"] = img_used
    card["_img_error"] = img_error
    return card


def build_card_keyboard(img_error: bool) -> InlineKeyboardMarkup:
    """Создать клавиатуру для карточки."""
    keyboard = [
        [
            InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add"),
            InlineKeyboardButton("\u267b\ufe0f Перегенерировать", callback_data="regen"),
        ],
        [
            InlineKeyboardButton("\U0001f58a\ufe0f Описать картинку", callback_data="prompt"),
            InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
        ],
        [InlineKeyboardButton("\u274e Без картинки", callback_data="noimg")],
    ]
    _ = img_error  # зарезервировано на будущее
    return InlineKeyboardMarkup(keyboard)


def build_prompt_keyboard() -> InlineKeyboardMarkup:
    """Создать клавиатуру выбора способа генерации изображения."""
    keyboard = [
        [
            InlineKeyboardButton("\U0001f5bc\ufe0f Готовый промт", callback_data="img_auto"),
            InlineKeyboardButton("\U0001f4dd Свой промт", callback_data="prompt"),
        ],
        [
            InlineKeyboardButton("\u267b\ufe0f Перегенерировать", callback_data="regen"),
            InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
        ],
        [InlineKeyboardButton("\u274e Без картинки", callback_data="noimg")],
    ]
    return InlineKeyboardMarkup(keyboard)


async def process_word(
    word: str,
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    image_path: str | None = None,
) -> None:
    """Generate a card for ``word`` and show action buttons."""
    word = word.strip()
    logger.info("Processing word: %s", word)

    lang, is_phrase = detect_language_and_phrase(word)

    try:
        card = await build_card_for_word(word, lang, is_phrase)
    except ParsingError:
        logger.error("Failed to build card", exc_info=True)
        await update.message.reply_text(
            "\u26a0\ufe0f Не удалось создать эту карточку, попробуйте ещё раз"
        )
        return
    except RateLimitException as exc:
        logger.error("Rate limit hit: %s", exc)
        await update.message.reply_text(RATE_LIMIT_MESSAGE)
        return
    except Exception as exc:
        logger.error("Unexpected error while building card: %s", exc, exc_info=True)
        await update.message.reply_text(
            "\u26a0\ufe0f Не удалось создать карточку, попробуйте ещё раз позже"
        )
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

    img_error = None
    img_path_used = None
    prepared_prompt: str | None = None

    if image_path:
        card = attach_image(card, word, lang, image_path)
        img_error = card.pop("_img_error", None)
        img_path_used = card.pop("_img_path", None)
    elif ENABLE_IMAGES:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            prepared_prompt = card.get(img_field, "")
            card.pop(img_field, None)

    if img_error:
        context.user_data["img_error"] = img_error
    else:
        context.user_data.pop("img_error", None)
    if img_path_used:
        context.user_data["image_path"] = img_path_used
    else:
        context.user_data.pop("image_path", None)

    if not card:
        logger.warning("Invalid card structure: %s", card)
        await update.message.reply_text(
            "\u26a0\ufe0f Не удалось создать карточку. Проверь структуру или промт.",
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
                "\u26a0\ufe0f Не удалось создать карточку. Проверь структуру или промт.",
            )
            return

    context.user_data["generated_card"] = card
    context.user_data["word"] = word
    context.user_data["lang"] = lang
    if prepared_prompt:
        context.user_data["prepared_img_prompt"] = prepared_prompt
    else:
        context.user_data.pop("prepared_img_prompt", None)

    if image_path or not ENABLE_IMAGES:
        reply_markup = build_card_keyboard(bool(img_error))
        await send_card_message(
            update.message,
            card,
            reply_markup,
            img_path_used,
            img_error,
        )
    else:
        reply_markup = build_prompt_keyboard()
        await send_card_message(
            update.message,
            card,
            reply_markup,
            None,
            None,
            "Желаете использовать свой промт для изображения?",
        )
        return


async def handle_word(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text or ""
    logger.info("handle_word from %s: %s", update.effective_user.id if update.effective_user else "unknown", text)
    if context.user_data.get("awaiting_prompt_edit"):
        context.user_data.pop("awaiting_prompt_edit", None)
        lang = context.user_data.get("prompt_lang")
        key = context.user_data.get("prompt_key")
        if not bot_pkg.PROMPT_MANAGER or not lang or not key:
            await update.message.reply_text("Ошибка")
            return
        bot_pkg.PROMPT_MANAGER.set(lang, key, text)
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
        reply_markup = build_card_keyboard(False)
        await send_card_message(
            update.message,
            card,
            reply_markup,
            img_path,
            None,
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
                new_card = bot_pkg.generate_translation_card(word, lang, target_lang)
            else:
                card_obj = bot_pkg.build_card(word)
                logger.info("Built card object: %s", card_obj)
                new_card = dataclasses.asdict(card_obj)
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
            img_prompt = bot_pkg.generate_image_prompt(word, lang)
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

    elif action == "img_auto" and card:
        word = context.user_data.get("word")
        lang = context.user_data.get("lang", LANGS[0])
        prompt = context.user_data.get("prepared_img_prompt")
        if not prompt:
            prompt = bot_pkg.generate_image_prompt(word, lang)
        img_result = generate_image(prompt)
        img_path = img_result.path
        if img_path:
            img_field = next(
                (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
                None,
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
            context.user_data["image_path"] = img_path
            context.user_data.pop("img_error", None)
        else:
            context.user_data["img_error"] = img_result.error
        context.user_data.pop("prepared_img_prompt", None)
        reply_markup = build_card_keyboard(bool(img_result.error))
        await send_card_message(
            query.message,
            card,
            reply_markup,
            context.user_data.get("image_path"),
            context.user_data.get("img_error"),
        )
        await query.delete_message()

    elif action == "prompt":
        context.user_data["awaiting_image_prompt"] = True
        await _edit_message(query, "Опиши картинку текстом (можно несколькими предложениями)")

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
