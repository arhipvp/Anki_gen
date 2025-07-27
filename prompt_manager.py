import json
from pathlib import Path
from typing import Dict, Optional


class PromptManager:
    def __init__(self, path: Path):
        self.path = path
        self._load()

    def _load(self) -> None:
        try:
            self.prompts = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.prompts = {}
        except Exception:
            self.prompts = {}

    def save(self) -> None:
        text = json.dumps(self.prompts, ensure_ascii=False, indent=2)
        self.path.write_text(text, encoding="utf-8")

    def get(self, lang: str, key: str) -> Optional[str]:
        value = self.prompts.get(lang, {}).get(key)
        return value

    def set(self, lang: str, key: str, text: str) -> None:
        self.prompts.setdefault(lang, {})[key] = text
        self.save()

    def delete(self, lang: str, key: str) -> None:
        if lang in self.prompts and key in self.prompts[lang]:
            del self.prompts[lang][key]
            if not self.prompts[lang]:
                del self.prompts[lang]
            self.save()

    def list_langs(self) -> Dict[str, list[str]]:
        return {lang: list(keys.keys()) for lang, keys in self.prompts.items()}
