import os
import subprocess
import psutil
import platform
import logging
import asyncio
import argparse
from pathlib import Path
from bot import run_bot, init as bot_init
from prompt_manager import PromptManager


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

def is_anki_running() -> bool:
    """Check if Anki is already running."""
    for proc in psutil.process_iter(['name']):
        try:
            if proc.info['name'] and "anki" in proc.info['name'].lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False

def start_anki_if_needed():
    """Start Anki if it's not already running."""
    if is_anki_running():
        logger.info("Anki is already running.")
        return

    logger.info("Anki is not running. Attempting to start it...")

    system = platform.system()
    try:
        if system == "Windows":
            anki_path = os.getenv("ANKI_PATH", r"C:\Users\Володенька\AppData\Local\Programs\Anki\anki.exe")
        elif system == "Darwin":
            anki_path = "/Applications/Anki.app/Contents/MacOS/Anki"
        elif system == "Linux":
            anki_path = "anki"  # Assume it's in PATH
        else:
            logger.warning("Unsupported OS for auto-starting Anki.")
            return

        subprocess.Popen([anki_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        logger.info("Anki started.")
    except Exception as e:
        logger.error("Failed to start Anki: %s", e)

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
