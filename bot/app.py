import bot as bot_pkg
from telegram import BotCommand
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters,
)
from anki_client import check_anki_connect, refresh_model_fields

from .commands import start, check_anki, menu_cmd
from .handlers.message import handle_word, handle_photo
from .handlers.actions import handle_card_action
from .admin import (
    list_prompts,
    settings_cmd,
    prompt_menu_cmd,
    get_prompt_cmd,
    del_prompt_cmd,
    reload_prompts_cmd,
    handle_settings_callback,
    handle_prompt_menu_callback,
    prompt_conv_start,
    prompt_choose,
    prompt_save,
    CHOOSING,
    TYPING,
    SAVED,
)
from .constants import TOKEN


async def run_bot() -> Application:
    """Создать и настроить экземпляр приложения Telegram."""
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    check_anki_connect()
    bot_pkg.MODEL_FIELDS = refresh_model_fields() or bot_pkg.MODEL_FIELDS

    application = ApplicationBuilder().token(TOKEN).build()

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

    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("check_anki", check_anki))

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

    application.add_handler(MessageHandler(filters.PHOTO & ~filters.COMMAND, handle_photo))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_word))
    application.add_handler(
        CallbackQueryHandler(
            handle_card_action, pattern="^(add|regen|prompt|cancel|noimg|autoimg)$"
        )
    )
    application.add_handler(
        CallbackQueryHandler(handle_settings_callback, pattern="^(show|edit|delete)")
    )
    application.add_handler(CallbackQueryHandler(handle_prompt_menu_callback, pattern="^menu"))

    return application


async def main() -> None:
    """Запустить бота в режиме polling."""
    app = await run_bot()
    await app.run_polling()
