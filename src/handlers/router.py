"""Registers all Telegram handlers once and routes callback queries.

Callback data is ``<prefix>:<args...>``. Prefixes in ``PROTECTED`` require a valid,
non-expired session with an active subscription (see middleware/auth_guard.py).
Unknown or malformed callbacks are answered safely instead of being ignored.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from telebot import types
from telebot.apihelper import ApiTelegramException

from src import keyboards
from src.app import App, CallbackReply
from src.handlers import auth, language, menu, settings
from src.middleware import auth_guard
from src.utils.privacy import anon

log = logging.getLogger(__name__)

CallbackHandler = Callable[[App, types.CallbackQuery, list[str]], CallbackReply | None]

ROUTES: dict[str, CallbackHandler] = {
    "auth": auth.on_callback,
    "lang": language.on_callback,
    "help": menu.on_help,
    "nav": menu.on_nav,
    "cat": menu.on_category,
    "feat": menu.on_feature,
    "set": settings.on_callback,
}
PROTECTED = frozenset({"nav", "cat", "feat", "set"})

PRIVATE = ["private"]
NON_TEXT = ["audio", "document", "photo", "sticker", "video", "voice", "contact", "location"]


def dispatch_callback(app: App, call: types.CallbackQuery) -> None:
    tid = call.from_user.id
    reply: CallbackReply | None = None
    try:
        prefix, *args = (call.data or "").split(":")
        handler = ROUTES.get(prefix)
        if call.message is None or handler is None:
            reply = CallbackReply(app.t(tid, "unknown_action"))
        elif prefix in PROTECTED and (
            denied := auth_guard.check(app, call.message.chat.id, tid, call.message.message_id)
        ):
            reply = denied
        else:
            reply = handler(app, call, args)
    except Exception:
        log.exception("Error handling callback %r for %s", call.data, anon(tid))
        reply = CallbackReply(app.t(tid, "error_generic"), alert=True)
    finally:
        reply = reply or CallbackReply()
        try:
            app.bot.answer_callback_query(call.id, reply.text, show_alert=reply.alert)
        except ApiTelegramException as exc:  # query too old, already answered, ...
            log.debug("answer_callback_query failed: %s", exc.error_code)


def _safe(app: App, fn: Callable[[App, types.Message], None]) -> Callable[[types.Message], None]:
    def wrapper(message: types.Message) -> None:
        try:
            fn(app, message)
        except Exception:
            log.exception("Error handling message for %s", anon(message.from_user.id))
            try:
                app.bot.send_message(message.chat.id, app.t(message.from_user.id, "error_generic"))
            except Exception:
                log.exception("Could not send error message")

    return wrapper


def _protected(fn: Callable[[App, int, int], None]) -> Callable[[App, types.Message], None]:
    def wrapper(app: App, message: types.Message) -> None:
        tid, chat_id = message.from_user.id, message.chat.id
        if auth_guard.check(app, chat_id, tid) is None:
            fn(app, chat_id, tid)

    return wrapper


def _status(app: App, chat_id: int, tid: int) -> None:
    app.show(chat_id, settings.profile_text(app, tid), keyboards.main_menu(app, tid))


def register_handlers(app: App) -> None:
    bot = app.bot

    def command(name: str, fn: Callable[[App, types.Message], None]) -> None:
        bot.register_message_handler(_safe(app, fn), commands=[name], chat_types=PRIVATE)

    command("start", auth.cmd_start)
    command("cancel", lambda a, m: auth.cancel(a, m.chat.id, m.from_user.id))
    command("logout", lambda a, m: auth.logout(a, m.chat.id, m.from_user.id))
    command("language", lambda a, m: language.show_picker(a, m.chat.id, m.from_user.id))
    command("help", lambda a, m: menu.show_help(a, m.chat.id, m.from_user.id))
    command("menu", _protected(menu.show_dashboard))
    command("status", _protected(_status))

    bot.register_message_handler(
        _safe(app, auth.on_text), content_types=["text"], chat_types=PRIVATE
    )
    bot.register_message_handler(
        _safe(app, lambda a, m: a.bot.send_message(m.chat.id, a.t(m.from_user.id, "idle_hint"))),
        content_types=NON_TEXT,
        chat_types=PRIVATE,
    )
    bot.register_callback_query_handler(
        lambda call: dispatch_callback(app, call), func=lambda _: True
    )
