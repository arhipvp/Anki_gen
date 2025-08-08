import os
import logging
import asyncio
import argparse
from pathlib import Path
from bot import run_bot, init as bot_init
from prompt_manager import PromptManager
from anki_launcher import start_anki_if_needed


def setup_logging(debug: bool = False) -> None:
    """Configure root logging handlers."""
    log_level = "DEBUG" if debug else os.getenv("LOG_LEVEL", "DEBUG").upper()
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler("bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


logger = logging.getLogger(__name__)


async def main() -> None:
    prompts_path = Path(os.getenv("PROMPTS_FILE", "prompts.json"))
    pm = PromptManager(prompts_path)
    bot_init(pm)
    app = await run_bot()
    await app.run_polling()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Telegram Anki bot")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    setup_logging(debug=args.debug)
    start_anki_if_needed()
    import nest_asyncio

    nest_asyncio.apply()
    asyncio.run(main())
