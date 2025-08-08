import logging
import asyncio
import argparse
import subprocess
import platform
from pathlib import Path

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

    def start_anki_if_needed() -> None:
        """Start Anki if it's not already running."""
        if _is_anki_running():
            logger.info("Anki is already running.")
            return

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
                return

            subprocess.Popen([anki_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            logger.info("Anki started.")
        except Exception as e:
            logger.error("Failed to start Anki: %s", e)


def setup_logging(debug: bool = False) -> None:
    """Configure root logging handlers."""
    level_name = "DEBUG" if debug else str(getattr(settings, "LOG_LEVEL", "INFO")).upper()
    logging.basicConfig(
        level=level_name,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler("bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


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

    setup_logging(debug=args.debug)
    start_anki_if_needed()

    import nest_asyncio
    nest_asyncio.apply()

    asyncio.run(main())
