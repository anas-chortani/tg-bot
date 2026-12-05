"""JSON-based translations with English fallback."""

from __future__ import annotations

import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)

LOCALES_DIR = Path(__file__).parent
FALLBACK = "en"

# Display names, in the order shown in the language picker.
LANGUAGES: dict[str, str] = {
    "en": "🇬🇧 English",
    "ar": "🇸🇦 العربية",
    "es": "🇪🇸 Español",
    "fr": "🇫🇷 Français",
    "de": "🇩🇪 Deutsch",
    "pt": "🇵🇹 Português",
    "ru": "🇷🇺 Русский",
    "zh": "🇨🇳 中文",
    "hi": "🇮🇳 हिन्दी",
    "tr": "🇹🇷 Türkçe",
}


class Translator:
    def __init__(self, locales_dir: Path = LOCALES_DIR) -> None:
        self.catalogs: dict[str, dict[str, str]] = {}
        for code in LANGUAGES:
            path = locales_dir / f"{code}.json"
            self.catalogs[code] = json.loads(path.read_text(encoding="utf-8"))
        if FALLBACK not in self.catalogs:
            raise RuntimeError("English locale is required")

    def supports(self, lang: str | None) -> bool:
        return lang in self.catalogs

    def t(self, lang: str | None, key: str, **kwargs: object) -> str:
        catalog = self.catalogs.get(lang or FALLBACK, self.catalogs[FALLBACK])
        text = catalog.get(key)
        if text is None:
            text = self.catalogs[FALLBACK].get(key)
            if text is None:
                log.warning("Missing translation key: %s", key)
                return key
        if not kwargs:
            return text
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            log.warning("Bad placeholders in translation %s/%s", lang, key)
            return self.catalogs[FALLBACK].get(key, key).format(**kwargs)
