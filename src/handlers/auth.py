"""Onboarding and sign-in conversation: /start -> language -> User ID -> email -> verify."""

from __future__ import annotations

import logging
import math

from telebot import types

from src import keyboards
from src.app import App, CallbackReply
from src.handlers import menu
from src.handlers.language import show_picker
from src.models import AuthState, VerificationOutcome
from src.utils.privacy import anon, is_valid_email, is_valid_user_id, mask_user_id

log = logging.getLogger(__name__)


def _with_demo_banner(app: App, tid: int, text: str) -> str:
    return f"{text}\n\n{app.t(tid, 'demo_banner')}" if app.settings.demo_mode else text


def cmd_start(app: App, message: types.Message) -> None:
    tid, chat_id = message.from_user.id, message.chat.id
    if app.sessions.is_authenticated(tid):
        app.bot.send_message(chat_id, app.t(tid, "welcome_back"))
        menu.show_dashboard(app, chat_id, tid)
        return
    app.sessions.reset(tid)
    text = _with_demo_banner(app, tid, app.t(tid, "welcome"))
    app.show(chat_id, text, keyboards.welcome(app, tid))


def _locked_out(app: App, chat_id: int, tid: int, message_id: int | None = None) -> bool:
    remaining = app.sessions.lockout_remaining(tid)
    if remaining <= 0:
        return False
    minutes = max(1, math.ceil(remaining / 60))
    app.show(chat_id, app.t(tid, "too_many_attempts", minutes=minutes), None, message_id)
    return True


def begin_credentials(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    if _locked_out(app, chat_id, tid, message_id):
        return
    with app.sessions.lock:
        session = app.sessions.get(tid)
        session.clear_credentials()
        session.state = AuthState.AWAITING_USER_ID
    app.sessions.touch(tid)
    app.show(chat_id, app.t(tid, "ask_user_id"), keyboards.credentials_prompt(app, tid), message_id)


def cancel(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    if app.sessions.is_authenticated(tid):
        app.show(
            chat_id, app.t(tid, "authenticated_hint"), keyboards.main_menu(app, tid), message_id
        )
        return
    app.sessions.reset(tid)
    app.show(chat_id, app.t(tid, "cancelled"), None, message_id)


def logout(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    app.sessions.reset(tid)
    log.info("User %s logged out", anon(tid))
    app.show(chat_id, app.t(tid, "logged_out"), keyboards.sign_in(app, tid), message_id)


def on_callback(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    tid, chat_id, message_id = call.from_user.id, call.message.chat.id, call.message.message_id
    action = args[0] if args else ""
    if action == "start":
        if app.sessions.is_authenticated(tid):
            menu.show_dashboard(app, chat_id, tid, message_id)
        elif app.prefs.get(tid).language is None:
            show_picker(app, chat_id, tid, message_id)
        else:
            begin_credentials(app, chat_id, tid, message_id)
    elif action == "retry":
        begin_credentials(app, chat_id, tid, message_id)
    elif action == "cancel":
        cancel(app, chat_id, tid, message_id)
    else:
        return CallbackReply(app.t(tid, "unknown_action"))
    return None


def on_text(app: App, message: types.Message) -> None:
    tid, chat_id = message.from_user.id, message.chat.id
    text = (message.text or "").strip()
    state = app.sessions.get(tid).state

    if state is AuthState.AWAITING_USER_ID:
        _handle_user_id(app, chat_id, tid, text)
    elif state is AuthState.AWAITING_EMAIL:
        _handle_email(app, chat_id, tid, text)
    elif state is AuthState.AUTHENTICATED and app.sessions.is_authenticated(tid):
        app.bot.send_message(
            chat_id, app.t(tid, "authenticated_hint"), reply_markup=keyboards.main_menu(app, tid)
        )
    else:
        app.bot.send_message(chat_id, app.t(tid, "idle_hint"))


def _handle_user_id(app: App, chat_id: int, tid: int, text: str) -> None:
    app.sessions.touch(tid)
    if not is_valid_user_id(text):
        app.show(chat_id, app.t(tid, "invalid_user_id"), keyboards.cancel_only(app, tid))
        return
    with app.sessions.lock:
        session = app.sessions.get(tid)
        session.pending_user_id = text
        session.state = AuthState.AWAITING_EMAIL
    app.show(chat_id, app.t(tid, "ask_email"), keyboards.cancel_only(app, tid))


def _handle_email(app: App, chat_id: int, tid: int, text: str) -> None:
    app.sessions.touch(tid)
    if not is_valid_email(text):
        app.show(chat_id, app.t(tid, "invalid_email"), keyboards.cancel_only(app, tid))
        return
    if _locked_out(app, chat_id, tid):
        return

    session = app.sessions.get(tid)
    user_id = session.pending_user_id
    if user_id is None:  # state lost (e.g. concurrent /cancel)
        begin_credentials(app, chat_id, tid)
        return

    status_msg = app.bot.send_message(chat_id, app.t(tid, "verifying"))
    result = app.provider.verify(user_id, text)
    log.info(
        "Verification for %s (user %s): %s",
        anon(tid),
        mask_user_id(user_id),
        result.outcome.value,
    )
    edit_id = status_msg.message_id

    if result.ok:
        with app.sessions.lock:
            session.state = AuthState.AUTHENTICATED
            session.user_id = user_id
            session.email = text.lower()
            session.subscription = result.subscription
            session.pending_user_id = None
            session.failed_attempts = 0
        app.sessions.touch(tid)
        sub = result.subscription
        app.show(
            chat_id,
            app.t(
                tid,
                "auth_success",
                tier=menu.tier_name(app, tid, sub.tier),
                expiry=menu.expiry_text(app, tid, sub),
            ),
            None,
            edit_id,
        )
        menu.show_dashboard(app, chat_id, tid)
        return

    app.sessions.reset(tid)
    outcome = result.outcome
    if outcome is VerificationOutcome.INVALID_CREDENTIALS:
        if app.sessions.register_failure(tid):
            log.warning("User %s locked out after repeated failures", anon(tid))
            _locked_out(app, chat_id, tid, edit_id)
        else:
            app.show(
                chat_id, app.t(tid, "auth_failed"), keyboards.retry(app, tid, support=True), edit_id
            )
    elif outcome is VerificationOutcome.NO_SUBSCRIPTION:
        app.show(chat_id, app.t(tid, "no_subscription"), keyboards.subscribe(app, tid), edit_id)
    elif outcome is VerificationOutcome.EXPIRED:
        app.show(
            chat_id, app.t(tid, "subscription_expired"), keyboards.subscribe(app, tid), edit_id
        )
    elif outcome is VerificationOutcome.INACTIVE:
        app.show(chat_id, app.t(tid, "subscription_inactive"), keyboards.support(app, tid), edit_id)
    else:
        app.show(chat_id, app.t(tid, "service_unavailable"), keyboards.retry(app, tid), edit_id)
