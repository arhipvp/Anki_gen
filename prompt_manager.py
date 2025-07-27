import json
import logging
from pathlib import Path
from typing import Dict, Optional

logger = logging.getLogger(__name__)


class PromptManager:
    def __init__(self, path: Path):
        self.path = path
        self._load()
        logger.debug("Prompts loaded from %s", self.path)

    def _load(self) -> None:
        try:
            self.prompts = json.loads(self.path.read_text(encoding="utf-8"))
            logger.debug("Loaded prompts: %s", self.prompts)
        except FileNotFoundError:
            self.prompts = {}
            logger.warning("Prompts file %s not found", self.path)
        except Exception as exc:
            logger.error("Failed to read prompts file %s: %s", self.path, exc)
            self.prompts = {}

    def save(self) -> None:
        text = json.dumps(self.prompts, ensure_ascii=False, indent=2)
        self.path.write_text(text, encoding="utf-8")
        logger.debug("Prompts saved to %s", self.path)

    def get(self, lang: str, key: str) -> Optional[str]:
        value = self.prompts.get(lang, {}).get(key)
        logger.debug("Get prompt %s.%s -> %s", lang, key, value)
        return value

    def set(self, lang: str, key: str, text: str) -> None:
        self.prompts.setdefault(lang, {})[key] = text
        logger.info("Set prompt %s.%s", lang, key)
        self.save()

    def delete(self, lang: str, key: str) -> None:
        if lang in self.prompts and key in self.prompts[lang]:
            del self.prompts[lang][key]
            if not self.prompts[lang]:
                del self.prompts[lang]
            self.save()
            logger.info("Deleted prompt %s.%s", lang, key)

    def list_langs(self) -> Dict[str, list[str]]:
        langs = {lang: list(keys.keys()) for lang, keys in self.prompts.items()}
        logger.debug("Available prompt languages: %s", langs)
        return langs
