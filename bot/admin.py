from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import ContextTypes, ConversationHandler
import logging
from generator import reload_prompts as generator_reload_prompts
import bot as bot_pkg
from .utils import admin_only, edit_message
logger = logging.getLogger(__name__)



@admin_only
async def list_prompts(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not bot_pkg.PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/prompts command from %s", update.effective_user.id if update.effective_user else "unknown")
    data = bot_pkg.PROMPT_MANAGER.list_langs()
    lines = [f"{lang}: {', '.join(keys)}" for lang, keys in data.items()]
    await update.message.reply_text("\n".join(lines) if lines else "Нет промптов")


@admin_only
async def settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not bot_pkg.PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/settings command from %s", update.effective_user.id if update.effective_user else "unknown")
    data = bot_pkg.PROMPT_MANAGER.list_langs()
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
    if not bot_pkg.PROMPT_MANAGER:
        await update.message.reply_text("Prompt manager not initialized")
        return
    logger.info("/prompt_menu command from %s", update.effective_user.id if update.effective_user else "unknown")
    langs = list(bot_pkg.PROMPT_MANAGER.list_langs().keys())
    buttons = [[InlineKeyboardButton(lang, callback_data=f"menu|{lang}")] for lang in langs]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await update.message.reply_text("Выберите язык:", reply_markup=markup)


@admin_only
async def get_prompt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not bot_pkg.PROMPT_MANAGER:
        return
    logger.info("/prompt_get from %s", update.effective_user.id if update.effective_user else "unknown")
    try:
        lang, key = context.args[0], context.args[1]
    except Exception:
        await update.message.reply_text("Использование: /prompt_get <lang> <key>")
        return
    text = bot_pkg.PROMPT_MANAGER.get(lang, key)
    await update.message.reply_text(text or "Не найдено")


@admin_only
async def del_prompt_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not bot_pkg.PROMPT_MANAGER:
        return
    logger.info("/prompt_del from %s", update.effective_user.id if update.effective_user else "unknown")
    try:
        lang, key = context.args[0], context.args[1]
    except Exception:
        await update.message.reply_text("Использование: /prompt_del <lang> <key>")
        return
    bot_pkg.PROMPT_MANAGER.delete(lang, key)
    await update.message.reply_text("✅ Промпт удалён")


@admin_only
async def reload_prompts_cmd(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """
    Перечитывает prompts.json с диска и обновляет кэш как в PromptManager,
    так и в генераторе.
    """
    if bot_pkg.PROMPT_MANAGER:
        bot_pkg.PROMPT_MANAGER._load()
    logger.info("Prompts reloaded via command")
    generator_reload_prompts()
    await update.message.reply_text("\U0001f504 Prompts reloaded")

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
    if not bot_pkg.PROMPT_MANAGER:
        await edit_message(query, "Промпт не найден")
        return
    text = bot_pkg.PROMPT_MANAGER.get(lang, key)
    if text is None:
        await edit_message(query, "Промпт не найден")
        return
    if action == "show":
        keyboard = [
            [
                InlineKeyboardButton("✏️ Изменить", callback_data=f"edit|{lang}|{key}"),
                InlineKeyboardButton("🗑️ Удалить", callback_data=f"delete|{lang}|{key}"),
            ]
        ]
        await edit_message(query, text, InlineKeyboardMarkup(keyboard))
    elif action == "edit":
        context.user_data["prompt_lang"] = lang
        context.user_data["prompt_key"] = key
        context.user_data["awaiting_prompt_edit"] = True
        await edit_message(query, f"Отправьте новый текст для {lang}.{key}")
    elif action == "delete":
        bot_pkg.PROMPT_MANAGER.delete(lang, key)
        await edit_message(query, "✅ Промпт удалён")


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
    if not bot_pkg.PROMPT_MANAGER:
        await edit_message(query, "Промпт не найден")
        return
    data = bot_pkg.PROMPT_MANAGER.list_langs()
    keys = data.get(lang, [])
    buttons = [[InlineKeyboardButton(k, callback_data=f"show|{lang}|{k}")] for k in keys]
    markup = InlineKeyboardMarkup(buttons) if buttons else None
    await edit_message(query, f"{lang}:", markup)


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
    if not lang or not key or not bot_pkg.PROMPT_MANAGER:
        await update.message.reply_text("Ошибка")
        return ConversationHandler.END
    bot_pkg.PROMPT_MANAGER.set(lang, key, update.message.text)
    await update.message.reply_text("✅ Промпт сохранён")
    return ConversationHandler.END


