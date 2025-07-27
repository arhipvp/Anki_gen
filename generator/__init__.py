from prompt_manager import PromptManager

from . import prompts
from .llm import (
    generate_card,
    generate_image_prompt,
    generate_translation_card,
    translate_text,
    RateLimitException,
)

# keep reference for tests
_get_prompt = prompts._get_prompt
get_prompt = prompts.get_prompt
reload_prompts = prompts.reload_prompts
validate_prompts = prompts.validate_prompts
detect_prompt_key = prompts.detect_prompt_key


def init(prompt_manager: PromptManager) -> None:
    prompts.init(prompt_manager)
