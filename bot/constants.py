import logging
import os
from dotenv import load_dotenv
from prompt_manager import PromptManager
import anki_client

from generator import init as generator_init

load_dotenv()

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
LANGS = os.getenv("SUPPORTED_LANGUAGES", "ru,de").split(",")
ENABLE_IMAGES = os.getenv("ENABLE_IMAGE_GENERATION", "false").lower() == "true"
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()}

PROMPT_MANAGER: PromptManager | None = None

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MODEL_FIELDS = anki_client.get_model_fields()
RATE_LIMIT_MESSAGE = (
    "\U0001f6d1 Превышен лимит запросов к модели. "
    "Попробуйте повторить запрос позднее."
)

ANKI_INSTRUCTION = (
    "\U0001f6d1 Anki не подключен\n\n"
    "Не удалось подключиться к Anki через AnkiConnect.\n\n"
    "\U0001f4cc Убедитесь, что:\n"
    "- Anki запущен\n"
    "- Установлен AnkiConnect\n"
    "- В настройках Anki включено разрешение на API (порт 8765)\n\n"
    "Перезапустите Anki и повторите попытку."
)


def init(prompt_manager: PromptManager) -> None:
    """Initialize prompt manager for the bot and generator."""
    global PROMPT_MANAGER
    PROMPT_MANAGER = prompt_manager
    generator_init(prompt_manager)
