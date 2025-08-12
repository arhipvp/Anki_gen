import logging
from pathlib import Path
from typing import List, Optional

from prompt_manager import PromptManager
from settings import settings

logger = logging.getLogger(__name__)

PROMPT_MANAGER: PromptManager | None = None

# Defaults for image and translation helpers
DEFAULT_IMAGE_SYSTEM = (
    "Ты генерируешь очень короткие промты (2–3 слова) для создания изображений. Отвечай на языке исходного слова (русский или немецкий). Промт должен описывать действие или предмет, соответствующий этому слову."
)
DEFAULT_IMAGE_TEMPLATE = (
    "Сформулируй очень короткий промт (не более 3 слов) для генерации изображения по слову '{word}'. Включи в описание действие или предмет, раскрывающий значение слова, и по возможности используй само слово. Ответь одной строкой на языке этого слова."
)
DEFAULT_TRANSLATION_SYSTEM = (
    "Ты переводчик с {source_lang} на {target_lang}. Ответь только переводом."
)


def init(prompt_manager: PromptManager) -> None:
    """Store PromptManager instance for other modules."""
    global PROMPT_MANAGER
    PROMPT_MANAGER = prompt_manager


LLM_FIELDS = [
    "word",
    "translation",
    "sentence",
    "sentence_translation",
    "image_prompt",
    "grammar_table",
]
LLM_FIELDS_CSV = ", ".join(LLM_FIELDS)


def get_system_prompt(lang: str, fields: List[str] | None = None) -> Optional[str]:
    """Return system prompt formatted with a custom list of fields."""
    if PROMPT_MANAGER is None:
        return None
    value = PROMPT_MANAGER.get(lang, "system_prompt")
    if value and "{fields}" in value:
        field_list = ", ".join(fields) if fields else LLM_FIELDS_CSV
        value = value.format(fields=field_list)
    return value


def _get_prompt(lang: str, key: str) -> Optional[str]:
    """Access prompt by language/key with field substitution."""
    if PROMPT_MANAGER is None:
        return None
    value = PROMPT_MANAGER.get(lang, key)
    if value and "{fields}" in value:
        value = value.format(fields=LLM_FIELDS_CSV)
    return value


def _available_langs() -> List[str]:
    if PROMPT_MANAGER:
        return list(PROMPT_MANAGER.list_langs().keys())
    return []


def get_prompt(lang: str, key: str) -> Optional[str]:
    value = _get_prompt(lang, key)
    if value:
        return value

    fallback_keys = ("prompt_template", "prompt_json_fallback")
    for fk in fallback_keys:
        if key != fk:
            value = _get_prompt(lang, fk)
            if value:
                return value

    for other_lang in _available_langs():
        if other_lang in (lang, "image", "translation"):
            continue
        value = _get_prompt(other_lang, key)
        if value:
            return value
        for fk in fallback_keys:
            value = _get_prompt(other_lang, fk)
            if value:
                return value
    return None


def reload_prompts() -> None:
    logger.info("Prompts reloaded (generator cache remains dynamic)")


REQUIRED_KEYS = [
    "prompt_template",
    "prompt_noun_card",
    "prompt_basic_translation",
    "prompt_json_fallback",
    "prompt_rich_card",
    "system_prompt",
]


def validate_prompts(langs: List[str]) -> bool:
    manager = PROMPT_MANAGER
    if manager is None:
        path = Path(settings.PROMPTS_FILE)
        if path.exists():
            manager = PromptManager(path)
        else:
            return False
    for lang in langs:
        for key in REQUIRED_KEYS:
            if manager.get(lang, key) is None:
                path = Path(settings.PROMPTS_FILE)
                if path.exists():
                    manager = PromptManager(path)
                    if manager.get(lang, key) is None:
                        return False
                else:
                    return False
    return True


def detect_prompt_key(fields: List[str]) -> str:
    if all(
        k in fields
        for k in [
            "word",
            "translation",
            "sentence",
            "sentence_translation",
            "image_prompt",
            "grammar_table",
        ]
    ):
        key = "prompt_rich_card"
    elif "artikel_d" in fields and "plural_d" in fields:
        key = "prompt_noun_card"
    elif "base_d" in fields and "base_e" in fields:
        key = "prompt_basic_translation"
    else:
        key = "prompt_json_fallback"
    logger.info("Detected prompt key: %s", key)
    return key


def _image_system() -> str:
    return _get_prompt("image", "system_prompt") or DEFAULT_IMAGE_SYSTEM


def _image_template() -> str:
    return _get_prompt("image", "prompt_template") or DEFAULT_IMAGE_TEMPLATE


def _translation_system() -> str:
    return _get_prompt("translation", "system_prompt") or DEFAULT_TRANSLATION_SYSTEM
