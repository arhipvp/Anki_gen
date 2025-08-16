import asyncio
import argparse
import subprocess
import platform
from pathlib import Path

import logging
from logging_config import setup_logging
from bot import run_bot, init as bot_init
from prompt_manager import PromptManager

# --- настройки ---
try:
    from settings import settings  # pydantic-конфиг
except Exception:
    class _FallbackSettings:
        LOG_LEVEL = "INFO"
        PROMPTS_FILE = "prompts.json"
        ANKI_PATH = r"C:\Program Files\Anki\anki.exe"
        ANKI_BINARY = "anki"
    settings = _FallbackSettings()  # type: ignore


# Пытаемся взять готовую функцию запуска Anki из внешнего модуля
try:
    from anki_launcher import start_anki_if_needed  # type: ignore
except Exception:
    # --- fallback: локальная реализация ---
    import psutil  # type: ignore

    def _is_anki_running() -> bool:
        """Check if Anki is already running."""
        for proc in psutil.process_iter(["name"]):
            try:
                if proc.info["name"] and "anki" in proc.info["name"].lower():
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
        return False

    def start_anki_if_needed() -> bool:
        """Start Anki if it's not already running.

        Returns:
            True if Anki is running or was started successfully, otherwise False.
        """
        if _is_anki_running():
            logger.info("Anki is already running.")
            return True

        logger.info("Anki is not running. Attempting to start it...")
        system = platform.system()
        try:
            if system == "Windows":
                anki_path = getattr(settings, "ANKI_PATH", None) or r"C:\Users\Володенька\AppData\Local\Programs\Anki\anki.exe"
            elif system == "Darwin":
                anki_path = "/Applications/Anki.app/Contents/MacOS/Anki"
            elif system == "Linux":
                anki_path = getattr(settings, "ANKI_BINARY", None) or "anki"
            else:
                logger.warning("Unsupported OS for auto-starting Anki.")
                return False

            subprocess.Popen([anki_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info("Anki started.")
            return True
        except Exception as e:
            logger.error("Failed to start Anki: %s", e)
            return False
logger = logging.getLogger(__name__)


async def main() -> None:
    prompts_path = Path(getattr(settings, "PROMPTS_FILE", "prompts.json"))
    pm = PromptManager(prompts_path)
    bot_init(pm)
    app = await run_bot()
    await app.run_polling()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run Telegram Anki bot")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    args = parser.parse_args()

    setup_logging("DEBUG" if args.debug else None)
    if not start_anki_if_needed():
        logger.warning("Failed to start Anki automatically.")

    import nest_asyncio
    nest_asyncio.apply()

    asyncio.run(main())
