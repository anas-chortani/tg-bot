"""User preferences (language, notifications) with optional JSON-file persistence."""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)


@dataclass
class Preferences:
    language: str | None = None
    notifications: bool = True


class PreferenceStore:
    """Stores only non-sensitive preferences keyed by Telegram ID.

    With ``path=None`` everything stays in memory (used by tests).
    """

    def __init__(self, path: Path | None = None) -> None:
        self._path = path
        self._lock = threading.Lock()
        self._data: dict[int, Preferences] = {}
        self._load()

    def get(self, telegram_id: int) -> Preferences:
        with self._lock:
            prefs = self._data.get(telegram_id)
            return Preferences(**asdict(prefs)) if prefs else Preferences()

    def set_language(self, telegram_id: int, language: str) -> None:
        self._update(telegram_id, language=language)

    def toggle_notifications(self, telegram_id: int) -> bool:
        with self._lock:
            prefs = self._data.setdefault(telegram_id, Preferences())
            prefs.notifications = not prefs.notifications
            self._save()
            return prefs.notifications

    def _update(self, telegram_id: int, **changes: object) -> None:
        with self._lock:
            prefs = self._data.setdefault(telegram_id, Preferences())
            for key, value in changes.items():
                setattr(prefs, key, value)
            self._save()

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            self._data = {
                int(k): Preferences(
                    language=v.get("language"), notifications=bool(v.get("notifications", True))
                )
                for k, v in raw.items()
            }
        except (OSError, ValueError, AttributeError) as exc:
            log.error("Preferences file unreadable, starting empty: %s", exc.__class__.__name__)
            self._data = {}

    def _save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".tmp")
            payload = {str(k): asdict(v) for k, v in self._data.items()}
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as exc:
            log.error("Could not save preferences: %s", exc.__class__.__name__)
