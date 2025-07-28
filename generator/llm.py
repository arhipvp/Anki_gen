import json
import logging
import os
import re
from typing import Dict, List, Optional

from telegram_logger import notify_admins

import openai
from openai.error import RateLimitError
from dotenv import load_dotenv

from anki_client import get_model_fields, refresh_model_fields
from . import prompts

load_dotenv()
logger = logging.getLogger(__name__)

openai.api_key = os.getenv("OPENROUTER_API_KEY")
openai.api_base = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
MODEL_NAME = os.getenv("LLM_MODEL", "gpt-3.5-turbo")

REQUEST_COUNT = 0

class RateLimitException(Exception):
    """Raised when the LLM API rate limit is exceeded."""


MODEL_FIELDS: List[str] = get_model_fields()
FIELD_MAPPING: Dict[str, str] = {}


def _build_field_mapping(model_fields: List[str]) -> Dict[str, str]:
    mapping: Dict[str, str] = {}
    if not model_fields:
        return mapping

    mapping["FrontText"] = model_fields[0]
    mapping["BackText"] = model_fields[1] if len(model_fields) > 1 else model_fields[0]

    grammar_field = next((f for f in model_fields if "gram" in f.lower()), None) or model_fields[-1]
    mapping["GrammarTable"] = grammar_field

    image_field = next(
        (f for f in model_fields if any(x in f.lower() for x in ["image", "img", "picture"])),
        None,
    ) or model_fields[-1]
    mapping["Image"] = image_field

    if "artikel_d" in model_fields:
        mapping["Artikel"] = "artikel_d"
    if "plural_d" in model_fields:
        mapping["Plural"] = "plural_d"
    return mapping


def _postprocess_grammar(value: str) -> str:
    """Convert plain-text grammar info into HTML."""
    if "<table" not in value.lower():
        value = "<div class='gramm'>" + value.replace("\n", "<br>") + "</div>"
    return value


def _ensure_bold(word: str, text: str) -> str:
    """Wrap the first occurrence of ``word`` in ``text`` with **bold**."""
    if "**" in text or "<b>" in text:
        return text
    pattern = re.compile(re.escape(word), re.IGNORECASE)
    return pattern.sub(lambda m: f"**{m.group(0)}**", text, count=1)


FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)
logger.info("Loaded Anki model fields: %s", MODEL_FIELDS)


def generate_card(word: str, lang: str) -> Optional[Dict[str, str]]:
    global MODEL_FIELDS, FIELD_MAPPING, REQUEST_COUNT

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    logger.info('Generating card for word "%s"', word)

    prompt_key = prompts.detect_prompt_key(MODEL_FIELDS)
    prompt_template = prompts.get_prompt(lang, prompt_key)
    system_prompt = prompts.get_prompt(lang, "system_prompt")

    if not prompt_template or not system_prompt:
        logger.error("Prompt '%s' for lang '%s' not found", prompt_key, lang)
        return None

    user_prompt = (
        prompt_template.format(word=word.strip())
        + f" Верни плоский JSON с полями: {prompts.LLM_FIELDS_CSV}, где значения — строки. "
        "Не используй вложенные объекты."
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    logger.debug("Prompt key: %s", prompt_key)
    logger.debug("Final user prompt:\n%s", user_prompt)
    logger.debug(
        "Messages to LLM:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    notify_admins(
        "\u27A1\uFE0F \u041Eбращение к LLM"
        f" {MODEL_NAME}:\n"
        + json.dumps(messages, indent=2, ensure_ascii=False)
    )

    try:
        REQUEST_COUNT += 1
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        content = response.choices[0].message.content.strip()

        logger.debug("Raw LLM response:\n%s", content)
        notify_admins(
            "\u2B05\uFE0F \u041Eтвет LLM"
            f" {MODEL_NAME}:\n" + content
        )

        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?|```$", "", content, flags=re.DOTALL).strip()

        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            logger.error("JSON decode error: %s", exc)
            logger.debug("Unparsed LLM response:\n%s", content)
            return None
        logger.debug(
            "Parsed LLM result:\n%s",
            json.dumps(parsed, indent=2, ensure_ascii=False),
        )

        if prompt_key == "prompt_noun_card":
            required_fields = [
                "base_d",
                "artikel_d",
                "plural_d",
                "base_e",
                "full_d",
                "s1",
                "s1e",
                "s2",
                "s2e",
                "s3",
                "s3e",
                "base_a",
                "s1a",
                "s2a",
                "s3a",
            ]
            missing = [f for f in required_fields if f not in parsed]
            if missing:
                logger.error("Missing fields: %s", missing)
                logger.debug(
                    "Parsed LLM response (incomplete):\n%s",
                    json.dumps(parsed, indent=2, ensure_ascii=False),
                )
                return None

        mapped: Dict[str, str] = {}
        for llm_key, anki_key in FIELD_MAPPING.items():
            try:
                value = parsed[llm_key]
            except KeyError:
                logger.error("Field '%s' missing in LLM response", llm_key)
                return None

            if isinstance(value, str) and value.strip().startswith("{"):
                try:
                    nested = json.loads(value)
                    if isinstance(nested, dict):
                        value = "\n".join(f"{k}: {v}" for k, v in nested.items())
                except Exception:
                    pass
            elif isinstance(value, dict):
                value = next(iter(value.values()), "")

            value = str(value)
            if anki_key == "GrammarTable":
                value = _postprocess_grammar(value)
                logger.debug("Final GrammarTable: %s", value[:150])

            mapped[anki_key] = value

        for key in (FIELD_MAPPING.get("FrontText"), FIELD_MAPPING.get("BackText")):
            if key and mapped.get(key):
                mapped[key] = _ensure_bold(word, mapped[key])

        logger.info(
            "✅ Valid card generated:\n%s",
            json.dumps(mapped, indent=2, ensure_ascii=False),
        )
        return mapped

    except RateLimitError as rl_exc:
        logger.warning("Rate limit (%s) after %s requests", MODEL_NAME, REQUEST_COUNT)
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        logger.error("OpenAI API error %s: %s", status, api_exc)
        return None
    except Exception as exc:
        logger.error("Failed to generate or parse card: %s", exc)
        return None


def translate_text(text: str, source_lang: str, target_lang: str) -> Optional[str]:
    system_prompt = prompts._translation_system().format(
        source_lang=source_lang, target_lang=target_lang
    )
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": text},
    ]

    logger.debug(
        "Translation messages:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    notify_admins(
        "\u27A1\uFE0F \u041Eбращение к LLM"
        f" {MODEL_NAME}:\n" + json.dumps(messages, indent=2, ensure_ascii=False)
    )

    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        translation = response.choices[0].message.content.strip()
        logger.debug("Translation LLM response: %s", translation)
        notify_admins(
            "\u2B05\uFE0F \u041Eтвет LLM"
            f" {MODEL_NAME}:\n" + translation
        )
        return translation
    except RateLimitError as rl_exc:
        raise RateLimitException(str(rl_exc)) from rl_exc
    except openai.error.OpenAIError as api_exc:
        status = getattr(api_exc, "http_status", "n/a")
        if status == 429 or "rate limit" in str(api_exc).lower():
            raise RateLimitException(str(api_exc)) from api_exc
        logger.error("OpenAI API error %s: %s", status, api_exc)
        return None
    except Exception as exc:
        logger.error("Failed to translate text: %s", exc)
        return None


def generate_translation_card(text: str, source_lang: str, target_lang: str) -> Optional[Dict[str, str]]:
    global MODEL_FIELDS, FIELD_MAPPING

    fresh = refresh_model_fields()
    if fresh:
        MODEL_FIELDS = fresh
        FIELD_MAPPING = _build_field_mapping(MODEL_FIELDS)

    translation = translate_text(text, source_lang, target_lang)
    if translation is None or len(MODEL_FIELDS) < 2:
        return None

    logger.debug(
        "Translation card: %s -> %s",
        text,
        translation,
    )

    card = {MODEL_FIELDS[0]: _ensure_bold(text, text), MODEL_FIELDS[1]: translation}
    return card


def generate_image_prompt(word: str, lang: str) -> str:
    if not word:
        return word

    user_prompt = prompts._image_template().format(word=word.strip(), lang=lang)
    system_prompt = prompts._image_system()
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_prompt},
    ]

    logger.debug(
        "Image prompt messages:\n%s",
        json.dumps(messages, indent=2, ensure_ascii=False),
    )
    notify_admins(
        "\u27A1\uFE0F \u041Eбращение к LLM"
        f" {MODEL_NAME}:\n" + json.dumps(messages, indent=2, ensure_ascii=False)
    )

    try:
        response = openai.ChatCompletion.create(model=MODEL_NAME, messages=messages)
        prompt = response.choices[0].message.content.strip()
        logger.debug("Image prompt LLM response: %s", prompt)
        notify_admins(
            "\u2B05\uFE0F \u041Eтвет LLM"
            f" {MODEL_NAME}:\n" + prompt
        )
        return prompt or word
    except Exception as exc:
        logger.error("Failed to generate image prompt: %s", exc)
        return word
