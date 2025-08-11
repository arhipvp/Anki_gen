import logging
from settings import settings


def setup_logging(level: str | None = None) -> None:
    """Configure root logging handlers."""
    level_name = (level or settings.LOG_LEVEL).upper()
    logging.basicConfig(
        level=level_name,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler("bot.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
        force=True,
    )

    # Reduce verbosity of third-party libraries
    logging.getLogger("telegram").setLevel(logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
