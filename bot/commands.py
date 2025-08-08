from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler

import anki_client
from anki_client import refresh_model_fields

from .constants import PROMPT_MANAGER, ANKI_INSTRUCTION, MODEL_FIELDS
from .utils import admin_only, edit_message

CHOOSING, TYPING, SAVED = range(3)


@admin_only
async def list_prompts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    data = PROMPT_MANAGER.list_langs()
    lines = [f"{lang}: {', '.join(keys)}" for lang, keys in data.items()]
    await update.message.reply_text("\n".join(lines) if lines else "Нет промптов")


@admin_only
async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    data = PROMPT_MANAGER.list_langs()
    buttons = []
    for lang, keys in data.items():
        for key in keys:
            buttons.append([
                InlineKeyboardButton(
                    f"{lang}.{key}", callback_data=f"show|{lang}|{key}"
                )
            ])
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await update.message.reply_text(
        "Выберите промпт для просмотра/редактирования:", reply_markup=markup
    )


@admin_only
async def prompt_menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    langs = list(PROMPT_MANAGER.list_langs().keys())
    buttons = [[InlineKeyboardButton(lang, callback_data=f"menu|{lang}")] for lang in langs]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await update.message.reply_text("Выберите язык:", reply_markup=markup)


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
    if PROMPT_MANAGER:
        PROMPT_MANAGER._load()
    from generator import reload_prompts as generator_reload_prompts

    generator_reload_prompts()
    await update.message.reply_text("\U0001f504 Prompts reloaded")


@admin_only
async def handle_settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data.split("|")
    if len(data) < 3:
        return
    action, lang, key = data
    if not PROMPT_MANAGER:
        await edit_message(query, "Промпт не найден")
        return
    text = PROMPT_MANAGER.get(lang, key)
    if text is None:
        await edit_message(query, "Промпт не найден")
        return
    if action == "show":
        keyboard = [[
            InlineKeyboardButton("✏️ Изменить", callback_data=f"edit|{lang}|{key}"),
            InlineKeyboardButton("🗑️ Удалить", callback_data=f"delete|{lang}|{key}"),
        ]]
        await edit_message(query, text, InlineKeyboardMarkup(keyboard))
    elif action == "edit":
        context.user_data["prompt_lang"] = lang
        context.user_data["prompt_key"] = key
        context.user_data["awaiting_prompt_edit"] = True
        await edit_message(query, f"Отправьте новый текст для {lang}.{key}")
    elif action == "delete":
        PROMPT_MANAGER.delete(lang, key)
        await edit_message(query, "✅ Удалено")


@admin_only
async def handle_prompt_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    parts = query.data.split("|")
    if len(parts) < 2:
        return
    _, lang = parts[0], parts[1]
    if not PROMPT_MANAGER:
        await edit_message(query, "Промпт не найден")
        return
    data = PROMPT_MANAGER.list_langs()
    keys = data.get(lang, [])
    buttons = [[InlineKeyboardButton(k, callback_data=f"show|{lang}|{k}")] for k in keys]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await edit_message(query, f"{lang}:", markup)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Отправь мне одно слово, и я сгенерирую карточку ANKI")


async def check_anki(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if await anki_client.check_anki_connect():
        global MODEL_FIELDS
        MODEL_FIELDS[:] = await refresh_model_fields() or MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


async def menu_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    commands = [
        "/check_anki - проверить Anki",
        "/prompts - список промптов",
        "/settings - редактирование промптов",
        "/prompt_menu - меню промптов",
        "/reload_prompts - перечитать prompts.json",
    ]
    await update.message.reply_text("\n".join(commands))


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
