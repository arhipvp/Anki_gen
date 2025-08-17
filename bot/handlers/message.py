import os
import re
import dataclasses
from pathlib import Path
import logging
import asyncio
from telegram import Update, InlineKeyboardMarkup, constants
from telegram.ext import ContextTypes
from bot import RateLimitException, ParsingError
from image_generator import generate_image
from config import OPTIONAL_FIELD_PATTERNS
from .. import LANGS, ENABLE_IMAGES, MODEL_FIELDS, RATE_LIMIT_MESSAGE, ANKI_INSTRUCTION
import bot as bot_pkg
from ..utils import md_to_html as _md_to_html, sanitize_html as _sanitize_html
from .image import attach_image

logger = logging.getLogger(__name__)


async def send_card_message(
    target,
    card: dict,
    reply_markup: InlineKeyboardMarkup | None,
    image_path: str | None = None,
    error: str | None = None,
) -> None:
    """Send the generated card to the user with optional image."""
    img_field = next(
        (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
        None,
    )
    lines = []
    for f in MODEL_FIELDS:
        value = card.get(f, "")
        if not value:
            continue
        if f == img_field:
            prompt = card.get("_img_prompt")
            if prompt:
                value = "\U0001F5BC " + prompt  # 🖼 image prompt
            elif os.path.isfile(value):
                continue
            else:
                value = "\U0001F5BC " + value  # 🖼 image prompt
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

    img_path_used = None
    if image_path:
        card = attach_image(card, word, lang, image_path)
        img_path_used = card.pop("_img_path", None)
        card.pop("_img_error", None)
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

    from .actions import build_card_keyboard  # lazy import to avoid circular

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
        if not card:
            await update.message.reply_text("Сначала сгенерируй карточку")
            return
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")), None
        )
        if img_field:
            card[img_field] = prompt
        card = attach_image(card, "", "", img_path)
        img_path = card.pop("_img_path", None)
        card.pop("_img_error", None)
        context.user_data["generated_card"] = card
        if img_path:
            context.user_data["image_path"] = img_path
        context.user_data.pop("img_error", None)
        context.user_data["awaiting_image_prompt"] = True
        from .actions import build_card_keyboard  # lazy import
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
