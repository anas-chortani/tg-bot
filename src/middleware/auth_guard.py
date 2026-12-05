"""Access control for protected screens (dashboard, channels, settings).

Every protected callback and command goes through ``check`` so that users cannot
bypass sign-in by replaying or crafting callback data.
"""

from __future__ import annotations

import logging

from src import keyboards
from src.app import App, CallbackReply
from src.services import AccessDenied
from src.utils.privacy import anon

log = logging.getLogger(__name__)

_MESSAGES = {
    AccessDenied.NOT_SIGNED_IN: "auth_required",
    AccessDenied.SESSION_EXPIRED: "session_expired",
    AccessDenied.SUBSCRIPTION_EXPIRED: "subscription_expired",
}


def check(app: App, chat_id: int, tid: int, message_id: int | None = None) -> CallbackReply | None:
    """Return None when access is allowed; otherwise show a sign-in screen and return a toast."""
    denied = app.sessions.check_access(tid)
    if denied is None:
        return None
    log.info("Access denied for %s: %s", anon(tid), denied.value)
    text = app.t(tid, _MESSAGES[denied])
    markup = (
        keyboards.subscribe(app, tid)
        if denied is AccessDenied.SUBSCRIPTION_EXPIRED
        else keyboards.sign_in(app, tid)
    )
    app.show(chat_id, text, markup, message_id)
    return CallbackReply(app.t(tid, _MESSAGES[denied]))
