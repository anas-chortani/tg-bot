"""Test fixtures: an offline Telegram API and a harness that feeds real update JSON
through pyTelegramBotAPI's dispatcher, so handler registration, filters and callback
routing are exercised exactly as in production — without any network access."""

from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime
from typing import Any

import pytest
from telebot import TeleBot, apihelper

from src.bot import build_app
from src.config import Settings
from src.services import DemoSubscriptionProvider, PreferenceStore, SessionStore

FAKE_TOKEN = "123456:" + "A" * 35
USER = 4242


class FakeResponse:
    def __init__(self, payload: dict[str, Any], status: int = 200) -> None:
        self.status_code = status
        self.reason = "OK" if status == 200 else "Bad Request"
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeTelegram:
    """Records every Bot API call and returns minimal valid results."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail_edits = False
        self.fail_status: int | None = None  # make every call fail with this code
        self._ids = itertools.count(1000)

    def __call__(self, method, url, params=None, files=None, timeout=None, proxies=None):
        name = url.rsplit("/", 1)[-1]
        params = dict(params or {})
        self.calls.append((name, params))
        if self.fail_status:
            return FakeResponse(
                {"ok": False, "error_code": self.fail_status, "description": "Simulated error"},
                status=self.fail_status,
            )
        if name == "editMessageText" and self.fail_edits:
            return FakeResponse(
                {
                    "ok": False,
                    "error_code": 400,
                    "description": "Bad Request: message to edit not found",
                },
                status=400,
            )
        if name in ("sendMessage", "editMessageText"):
            message_id = next(self._ids) if name == "sendMessage" else int(params["message_id"])
            result: Any = {
                "message_id": message_id,
                "date": 0,
                "chat": {"id": int(params["chat_id"]), "type": "private"},
                "text": params.get("text", ""),
            }
        elif name == "getMe":
            result = {"id": 1, "is_bot": True, "first_name": "Test", "username": "test_bot"}
        else:
            result = True
        return FakeResponse({"ok": True, "result": result})

    # --- inspection helpers -------------------------------------------------
    def screens(self) -> list[dict[str, Any]]:
        return [p for n, p in self.calls if n in ("sendMessage", "editMessageText")]

    def last_text(self) -> str:
        return self.screens()[-1]["text"]

    def all_text(self) -> str:
        return "\n".join(s["text"] for s in self.screens())

    def last_buttons(self) -> list[dict[str, str]]:
        for screen in reversed(self.screens()):
            if "reply_markup" in screen:
                markup = json.loads(screen["reply_markup"])
                return [b for row in markup.get("inline_keyboard", []) for b in row]
            return []
        return []

    def last_callbacks(self) -> list[str]:
        return [b["callback_data"] for b in self.last_buttons() if "callback_data" in b]

    def answers(self) -> list[dict[str, Any]]:
        return [p for n, p in self.calls if n == "answerCallbackQuery"]

    def reset(self) -> None:
        self.calls.clear()


class Clock:
    def __init__(self, start: float = 1_800_000_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds

    def utc(self) -> datetime:
        return datetime.fromtimestamp(self.now, UTC)


class Harness:
    def __init__(self, app, telegram: FakeTelegram, clock: Clock) -> None:
        self.app = app
        self.tg = telegram
        self.clock = clock
        self._ids = itertools.count(1)

    def _user(self, uid: int) -> dict[str, Any]:
        return {"id": uid, "is_bot": False, "first_name": "Test", "language_code": "en"}

    def send(self, text: str, uid: int = USER, chat_type: str = "private") -> None:
        n = next(self._ids)
        message: dict[str, Any] = {
            "message_id": n,
            "date": 0,
            "chat": {"id": uid, "type": chat_type},
            "from": self._user(uid),
            "text": text,
        }
        if text.startswith("/"):
            message["entities"] = [
                {"type": "bot_command", "offset": 0, "length": len(text.split()[0])}
            ]
        self._process({"update_id": n, "message": message})

    def send_photo(self, uid: int = USER) -> None:
        n = next(self._ids)
        photo = [{"file_id": "x", "file_unique_id": "y", "width": 1, "height": 1}]
        message = {
            "message_id": n,
            "date": 0,
            "chat": {"id": uid, "type": "private"},
            "from": self._user(uid),
            "photo": photo,
        }
        self._process({"update_id": n, "message": message})

    def press(self, data: str, uid: int = USER, message_id: int = 777) -> None:
        n = next(self._ids)
        query = {
            "id": str(n),
            "from": self._user(uid),
            "chat_instance": "ci",
            "data": data,
            "message": {
                "message_id": message_id,
                "date": 0,
                "chat": {"id": uid, "type": "private"},
                "from": {"id": 1, "is_bot": True, "first_name": "Bot"},
                "text": "previous screen",
            },
        }
        self._process({"update_id": n, "callback_query": query})

    def _process(self, update: dict[str, Any]) -> None:
        from telebot.types import Update

        self.app.bot.process_new_updates([Update.de_json(update)])

    def sign_in(
        self, user_id: str = "100002", email: str = "pro.demo@example.com", uid: int = USER
    ):
        self.app.prefs.set_language(uid, self.app.prefs.get(uid).language or "en")
        self.press("auth:start", uid)
        self.send(user_id, uid)
        self.send(email, uid)


@pytest.fixture
def telegram(monkeypatch) -> FakeTelegram:
    fake = FakeTelegram()
    monkeypatch.setattr(apihelper, "CUSTOM_REQUEST_SENDER", fake)
    return fake


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def make_harness(telegram, clock):
    def factory(settings: Settings | None = None, **overrides) -> Harness:
        settings = settings or Settings()
        sessions = SessionStore(
            timeout_seconds=settings.session_timeout,
            max_failed_attempts=settings.max_failed_attempts,
            lockout_seconds=settings.lockout_minutes * 60,
            clock=clock,
        )
        app = build_app(
            settings,
            bot=TeleBot(FAKE_TOKEN, threaded=False),
            provider=overrides.get("provider") or DemoSubscriptionProvider(clock=clock.utc),
            prefs=overrides.get("prefs") or PreferenceStore(None),
            sessions=sessions,
        )
        return Harness(app, telegram, clock)

    return factory


@pytest.fixture
def h(make_harness) -> Harness:
    return make_harness()
