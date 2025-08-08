import asyncio
import anki_client
from . import constants as _c
from telegram import BotCommand
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)
TOKEN = _c.TOKEN

LANGS = _c.LANGS
ENABLE_IMAGES = _c.ENABLE_IMAGES
ADMIN_IDS = _c.ADMIN_IDS
PROMPT_MANAGER = _c.PROMPT_MANAGER
MODEL_FIELDS = _c.MODEL_FIELDS
RATE_LIMIT_MESSAGE = _c.RATE_LIMIT_MESSAGE
ANKI_INSTRUCTION = _c.ANKI_INSTRUCTION
logger = _c.logger
init = _c.init

from generator import (
    generate_card,
    generate_image_prompt,
    generate_translation_card,
    RateLimitException,
    build_card,
    ParsingError,
)

from .utils import (
    sanitize_html as _sanitize_html,
    md_to_html as _md_to_html,
    clean_caption,
    admin_only,
    edit_message as _edit_message,
)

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

from .handlers import (
    send_card_message,
    process_word,
    handle_word,
    handle_photo,
    handle_card_action,
)

from telegram import BotCommand
from telegram.ext import (
    Application,
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ConversationHandler,
    filters,
    ContextTypes,
)
from anki_client import check_anki_connect, refresh_model_fields
import anki_client
import asyncio

__all__ = [
    "run_bot",
    "main",
    "init",
    "process_word",
    "send_card_message",
    "handle_word",
    "generate_card",
    "generate_translation_card",
    "generate_image_prompt",
    "build_card",
    "ParsingError",
    "RateLimitException",
    "handle_photo",
    "handle_card_action",
    "handle_settings_callback",
    "handle_prompt_menu_callback",
    "clean_caption",
    "admin_only",
    "CHOOSING",
    "TYPING",
    "SAVED",
]


async def run_bot() -> Application:
    if not TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not set")

    await check_anki_connect()
    global MODEL_FIELDS
    MODEL_FIELDS = await refresh_model_fields() or MODEL_FIELDS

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
    application.add_handler(CallbackQueryHandler(handle_card_action, pattern="^(add|regen|prompt|cancel|noimg)$"))
    application.add_handler(CallbackQueryHandler(handle_settings_callback, pattern="^(show|edit|delete)"))
    application.add_handler(CallbackQueryHandler(handle_prompt_menu_callback, pattern="^menu"))

    return application


async def start(update: "Update", context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text("Отправь мне одно слово, и я сгенерирую карточку ANKI")


async def check_anki(update: "Update", context: ContextTypes.DEFAULT_TYPE) -> None:
    if await anki_client.check_anki_connect():
        global MODEL_FIELDS
        MODEL_FIELDS = await refresh_model_fields() or MODEL_FIELDS
        await update.message.reply_text("\u2705 Anki подключен")
    else:
        await update.message.reply_text(ANKI_INSTRUCTION)


async def menu_cmd(update: "Update", context: ContextTypes.DEFAULT_TYPE) -> None:
    commands = [
        "/check_anki - проверить Anki",
        "/prompts - список промптов",
        "/settings - редактирование промптов",
        "/prompt_menu - меню промптов",
        "/reload_prompts - перечитать prompts.json",
    ]
    await update.message.reply_text("\n".join(commands))


async def main() -> None:
    app = await run_bot()
    await app.run_polling()


if __name__ == "__main__":
    import nest_asyncio
    nest_asyncio.apply()
    asyncio.run(main())
