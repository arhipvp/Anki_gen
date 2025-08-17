import re
import dataclasses
import logging
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes
from bot import RateLimitException
from image_generator import generate_image
import bot as bot_pkg
from .. import LANGS, ENABLE_IMAGES, MODEL_FIELDS, RATE_LIMIT_MESSAGE, ANKI_INSTRUCTION
from ..utils import edit_message as _edit_message
import anki_client
from anki_client import async_add_note_to_anki
from .image import attach_image
from .message import send_card_message

logger = logging.getLogger(__name__)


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

    if action == "add" and card:
        if not anki_client.anki_available:
            await _edit_message(query, ANKI_INSTRUCTION)
            return
        if await async_add_note_to_anki(card):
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
            img_result = await generate_image(img_prompt)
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

    elif action == "autoimg" and card:
        if not ENABLE_IMAGES:
            await _edit_message(query, "\u26a0\ufe0f Генерация изображений отключена")
            return
        word = context.user_data.get("word")
        lang = context.user_data.get("lang", LANGS[0])
        img_field = next(
            (f for f in MODEL_FIELDS if f.lower() in ("image", "picture", "img")),
            None,
        )
        img_prompt = card.get(img_field) if img_field else None
        if not img_prompt:
            img_prompt = bot_pkg.generate_image_prompt(word, lang)
            if img_field:
                card[img_field] = img_prompt
        img_result = await generate_image(img_prompt)
        img_path = img_result.path
        img_error = img_result.error
        if img_path:
            card = attach_image(card, word, lang, img_path)
            img_error = None
            img_path = card.pop("_img_path", None)
            card.pop("_img_error", None)
        if img_error:
            context.user_data["img_error"] = img_error
        else:
            context.user_data.pop("img_error", None)
        if img_path:
            context.user_data["image_path"] = img_path
        reply_markup = build_card_keyboard(bool(img_error))
        context.user_data["generated_card"] = card
        await send_card_message(
            query.message,
            card,
            reply_markup,
            img_path,
            img_error,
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
        if await async_add_note_to_anki(card):
            await _edit_message(query, "\u2705 Карточка без картинки добавлена в Anki")
        else:
            await _edit_message(query, "\u26a0\ufe0f Не удалось добавить карточку в Anki")
        context.user_data.pop("generated_card", None)

    else:
        await _edit_message(query, "\u274c Отменено")
        context.user_data.pop("generated_card", None)
        context.user_data.pop("image_path", None)
