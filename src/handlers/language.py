"""Language picker. Choices are persisted per user and apply to every screen."""

from __future__ import annotations

import logging

from telebot import types

from src import keyboards
from src.app import App, CallbackReply
from src.locales import LANGUAGES
from src.utils.privacy import anon

log = logging.getLogger(__name__)


def show_picker(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    app.show(
        chat_id, app.t(tid, "choose_language"), keyboards.language_picker(app, tid), message_id
    )


def on_callback(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    # Imported here to avoid a circular import (auth -> language -> auth).
    from src.handlers import auth, settings

    tid, chat_id, message_id = call.from_user.id, call.message.chat.id, call.message.message_id
    action = args[0] if args else ""

    if action == "pick":
        show_picker(app, chat_id, tid, message_id)
        return None
    if action == "set" and len(args) == 2 and args[1] in LANGUAGES:
        app.prefs.set_language(tid, args[1])
        log.info("User %s selected language %s", anon(tid), args[1])
        show_picker(app, chat_id, tid, message_id)
        return CallbackReply(app.t(tid, "language_saved", language=LANGUAGES[args[1]]))
    if action == "ok":
        if app.prefs.get(tid).language is None:
            app.prefs.set_language(tid, app.lang(tid))
        if app.sessions.is_authenticated(tid):
            settings.show_settings(app, chat_id, tid, message_id)
        else:
            auth.begin_credentials(app, chat_id, tid, message_id)
        return None
    return CallbackReply(app.t(tid, "unknown_action"))
