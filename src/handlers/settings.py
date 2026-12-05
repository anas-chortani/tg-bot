"""Settings: language, notification preference, profile, logout."""

from __future__ import annotations

import html

from telebot import types

from src import keyboards
from src.app import App, CallbackReply
from src.handlers import auth, menu
from src.utils.privacy import mask_email, mask_user_id


def show_settings(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    text = f"{app.t(tid, 'settings_title')}\n\n{app.t(tid, 'notifications_note')}"
    app.show(chat_id, text, keyboards.settings(app, tid), message_id)


def profile_text(app: App, tid: int) -> str:
    session = app.sessions.get(tid)
    return app.t(
        tid,
        "profile",
        user_id=mask_user_id(session.user_id or ""),
        email=html.escape(mask_email(session.email or "")),
        tier=menu.tier_name(app, tid, session.subscription.tier if session.subscription else None),
        expiry=menu.expiry_text(app, tid, session.subscription),
    )


def on_callback(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    tid, chat_id, message_id = call.from_user.id, call.message.chat.id, call.message.message_id
    action = args[0] if args else ""
    if action == "main":
        show_settings(app, chat_id, tid, message_id)
    elif action == "notif":
        enabled = app.prefs.toggle_notifications(tid)
        show_settings(app, chat_id, tid, message_id)
        return CallbackReply(
            app.t(tid, "btn_notifications_on" if enabled else "btn_notifications_off")
        )
    elif action == "profile":
        app.show(
            chat_id, profile_text(app, tid), keyboards.back_to(app, tid, "set:main"), message_id
        )
    elif action == "logout":
        auth.logout(app, chat_id, tid, message_id)
    else:
        return CallbackReply(app.t(tid, "unknown_action"))
    return None
