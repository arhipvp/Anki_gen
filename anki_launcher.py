import os
import subprocess
import psutil
import platform
import logging

logger = logging.getLogger(__name__)


def is_anki_running() -> bool:
    """Check if Anki process is already running."""
    for proc in psutil.process_iter(['name']):
        try:
            if proc.info['name'] and "anki" in proc.info['name'].lower():
                return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return False


def _default_anki_path() -> str | None:
    system = platform.system()
    if system == "Windows":
        return os.getenv("ANKI_PATH", r"C:\\Users\\Володенька\\AppData\\Local\\Programs\\Anki\\anki.exe")
    if system == "Darwin":
        return "/Applications/Anki.app/Contents/MacOS/Anki"
    if system == "Linux":
        return "anki"
    logger.warning("Unsupported OS for auto-starting Anki.")
    return None


def start_anki() -> bool:
    """Launch Anki using configured or default executable path."""
    anki_path = os.getenv("ANKI_BINARY") or _default_anki_path()
    if not anki_path:
        return False
    try:
        subprocess.Popen([anki_path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        logger.info("Anki started.")
        return True
    except Exception as exc:
        logger.error("Failed to start Anki: %s", exc)
        return False


def start_anki_if_needed() -> bool:
    """Ensure Anki is running by starting it if necessary."""
    if is_anki_running():
        logger.info("Anki is already running.")
        return True
    logger.info("Anki is not running. Attempting to start it...")
    return start_anki()
