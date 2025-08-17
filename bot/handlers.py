import os
import re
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
from .utils import md_to_html as _md_to_html, sanitize_html as _sanitize_html, edit_message as _edit_message
from anki_gen.card import Card
import anki_client
from anki_client import async_add_note_to_anki, store_media_file, card_to_anki_fields

logger = logging.getLogger(__name__)

#        Генерация карточек      #
# ────────────────────────────── #


async def send_card_message(
    target,
    card: Card,
    reply_markup: InlineKeyboardMarkup | None,
    image_path: str | None = None,
    error: str | None = None,
) -> None:
    """Send the generated card to the user with optional image."""
    mapped = card_to_anki_fields(card, model_fields=MODEL_FIELDS)
    img_field = next(
        (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
        None,
    )
    lines: list[str] = []
    for f in MODEL_FIELDS:
        value = mapped.get(f, "")
        if not value:
            continue
        if f == img_field:
            prompt = card.image_prompt or value
            value = "\U0001F5BC " + prompt  # 🖼 image prompt
        elif "grammar" in f.lower():
            value = "\U0001F4D6 " + value  # 📖 grammar table
        lines.append(_md_to_html(value))
    message = "\n\n".join(lines)
    if error:
        message = f"\u26a0\ufe0f {error}\n\n" + message
    message = _sanitize_html(message)
    if image_path:
        try:
            if os.path.isfile(image_path):
                with open(image_path, "rb") as img:
                    await target.reply_photo(
                        img,
                        caption=message,
                        reply_markup=reply_markup,
                        parse_mode=constants.ParseMode.HTML,
                    )
            else:
                await target.reply_photo(
                    image_path,
                    caption=message,
                    reply_markup=reply_markup,
                    parse_mode=constants.ParseMode.HTML,
                )
            return
        except Exception:
            pass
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


async def build_card_for_word(word: str, lang: str, is_phrase: bool) -> Card | None:
    """Сгенерировать карточку для слова или фразы."""
    if is_phrase:
        target_lang = "de" if lang == "ru" else "ru"
        data = bot_pkg.generate_translation_card(word, lang, target_lang)
        if not data:
            return None
        values = list(data.values())
        front = values[0] if values else ""
        back = values[1] if len(values) > 1 else ""
        card = Card(word=word, translation=back)
        card.__dict__["front_text"] = front
        card.__dict__["back_text"] = back
        return card

    card_obj = await asyncio.to_thread(bot_pkg.build_card, word)
    return card_obj


def attach_image(card: Card, image_path: str | None) -> tuple[Card, str | None, str | None]:
    """Добавить изображение к карточке.

    Возвращает кортеж ``(card, used_path, error)``.
    """
    img_error: str | None = None
    img_used: str | None = None

    if card and image_path:
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        if img_field:
            img_used = image_path
        else:
            if os.path.isfile(image_path):
                store_media_file(image_path)
                img_tag = f'<img src="{os.path.basename(image_path)}" />'
            else:
                img_tag = f'<img src="{image_path}" />'
            card.back_text = (card.back_text + "\n" + img_tag).strip()
            img_used = image_path

    return card, img_used, img_error


def build_card_keyboard(img_error: bool) -> InlineKeyboardMarkup:
    """Создать клавиатуру для карточки.

    Если при генерации изображения произошла ошибка, кнопка
    ``\u2705 Добавить в Anki`` скрывается, чтобы пользователь мог сначала
    повторить попытку. В противном случае показываются все кнопки.
    """
    keyboard: list[list[InlineKeyboardButton]] = []

    first_row: list[InlineKeyboardButton] = []
    if not img_error:
        first_row.append(
            InlineKeyboardButton("\u2705 Добавить в Anki", callback_data="add")
        )
    first_row.append(
        InlineKeyboardButton("\u267b\ufe0f Перегенерировать", callback_data="regen")
    )
    keyboard.append(first_row)

    keyboard.append(
        [
            InlineKeyboardButton(
                "\ud83e\udd16 Сгенерировать автоматически", callback_data="autoimg"
            ),
            InlineKeyboardButton(
                "\U0001f58a\ufe0f Описать картинку", callback_data="prompt"
            ),
        ]
    )
    keyboard.append(
        [
            InlineKeyboardButton("\u274c Отменить", callback_data="cancel"),
            InlineKeyboardButton("\u274e Без картинки", callback_data="noimg"),
        ]
    )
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
    context.user_data.pop("awaiting_image_prompt", None)
    _ = image_path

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

    optional_patterns = {"image", "picture", "img", "grammar"} | set(
        OPTIONAL_FIELD_PATTERNS
    )
    mapped = card_to_anki_fields(card, model_fields=MODEL_FIELDS)
    optional = {
        f
        for f in MODEL_FIELDS
        if any(pattern in f.lower() for pattern in optional_patterns)
        or re.fullmatch(r"s\d+e?", f.lower())
    }
    for field in MODEL_FIELDS:
        if not mapped.get(field):
            if field in optional:
                logger.warning("Optional field '%s' missing in card: %s", field, card)
                continue
            logger.warning("Field '%s' missing in card: %s", field, card)
            await update.message.reply_text(
                "\u26a0\ufe0f Не удалось создать карточку. Проверь структуру или промт."
            )
            return

    img_path_used = None
    if image_path:
        card, img_path_used, _ = attach_image(card, image_path)
        if img_path_used:
            context.user_data["image_path"] = img_path_used
        else:
            context.user_data.pop("image_path", None)
        context.user_data.pop("img_error", None)
    else:
        context.user_data.pop("image_path", None)
        context.user_data.pop("img_error", None)

    context.user_data["generated_card"] = card
    context.user_data["word"] = word
    context.user_data["lang"] = lang

    reply_markup = build_card_keyboard(bool(context.user_data.get("img_error")))
    await send_card_message(
        update.message,
        card,
        reply_markup,
        img_path_used,
    )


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
        if not ENABLE_IMAGES:
            await update.message.reply_text(
                "\u26a0\ufe0f Генерация изображений отключена"
            )
            return
        prompt = text.strip()
        if not prompt:
            await update.message.reply_text("Опиши картинку текстом")
            return
        img_result = await generate_image(prompt)
        img_path = img_result.path
        if not img_path:
            await update.message.reply_text(
                f"\u26a0\ufe0f Не удалось создать изображение: {img_result.error}"
            )
            return
        card = context.user_data.get("generated_card")
        if not isinstance(card, Card):
            await update.message.reply_text("Сначала сгенерируй карточку")
            return
        card.image_prompt = prompt
        card, img_path, _ = attach_image(card, img_path)
        context.user_data["generated_card"] = card
        if img_path:
            context.user_data["image_path"] = img_path
        context.user_data.pop("img_error", None)
        context.user_data["awaiting_image_prompt"] = True
        reply_markup = build_card_keyboard(bool(context.user_data.get("img_error")))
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
    context.user_data.pop("awaiting_image_prompt", None)
    action = query.data
    card = context.user_data.get("generated_card")

    if action == "add" and isinstance(card, Card):
        if not anki_client.anki_available:
            await _edit_message(query, ANKI_INSTRUCTION)
            return
        if await async_add_note_to_anki(card, context.user_data.get("image_path")):
            await _edit_message(query, "\u2705 Карточка добавлена в Anki")
        else:
            await _edit_message(query, "\u26a0\ufe0f Не удалось добавить карточку в Anki")
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)

    elif action == "autoimg" and isinstance(card, Card):
        if not ENABLE_IMAGES:
            await _edit_message(query, "\u26a0\ufe0f Генерация изображений отключена")
            return
        word = context.user_data.get("word")
        lang = context.user_data.get("lang", LANGS[0])
        img_prompt = card.image_prompt
        if not img_prompt:
            img_prompt = bot_pkg.generate_image_prompt(word, lang)
            card.image_prompt = img_prompt
        img_result = await generate_image(img_prompt)
        img_path = img_result.path
        img_error = img_result.error
        if img_path:
            card, img_path, _ = attach_image(card, img_path)
            context.user_data["image_path"] = img_path
            img_error = None
        if img_error:
            context.user_data["img_error"] = img_error
        else:
            context.user_data.pop("img_error", None)
        reply_markup = build_card_keyboard(bool(img_error))
        context.user_data["generated_card"] = card
        await send_card_message(
            query.message, card, reply_markup, img_path, img_error
        )
        await query.delete_message()

    elif action == "prompt":
        context.user_data["awaiting_image_prompt"] = True
        await _edit_message(query, "Опиши картинку текстом (можно несколькими предложениями)")

    elif action == "noimg" and isinstance(card, Card):
        context.user_data.pop("image_path", None)
        if not anki_client.anki_available:
            await _edit_message(query, ANKI_INSTRUCTION)
            return
        if await async_add_note_to_anki(card):
            await _edit_message(query, "\u2705 Карточка без картинки добавлена в Anki")
        else:
            await _edit_message(query, "\u26a0\ufe0f Не удалось добавить карточку в Anki")
        context.user_data.pop("generated_card", None)

    else:
        await _edit_message(query, "\u274c Отменено")
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)
