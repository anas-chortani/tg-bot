"""Main dashboard, category/channel screens and help."""

from __future__ import annotations

import logging

from telebot import types

from src import keyboards
from src.app import App, CallbackReply
from src.config.catalog import CATEGORIES, get_feature, has_access
from src.models import Subscription, Tier
from src.utils.privacy import anon

log = logging.getLogger(__name__)


def tier_name(app: App, tid: int, tier: Tier | None) -> str:
    return app.t(tid, f"tier_{tier.key}") if tier else "—"


def expiry_text(app: App, tid: int, subscription: Subscription | None) -> str:
    if subscription is None or subscription.expires_at is None:
        return app.t(tid, "no_expiry")
    return subscription.expires_at.strftime("%Y-%m-%d")


def _tier(app: App, tid: int) -> Tier | None:
    subscription = app.sessions.get(tid).subscription
    return subscription.tier if subscription else None


def show_dashboard(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    lines = [
        app.t(tid, "dashboard_title"),
        app.t(tid, "dashboard_plan", tier=tier_name(app, tid, _tier(app, tid))),
        "",
    ]
    lines += [
        f"<b>{app.t(tid, f'cat_{c}')}</b> — {app.t(tid, f'cat_{c}_desc')}" for c in CATEGORIES
    ]
    lines += ["", app.t(tid, "dashboard_prompt")]
    if app.settings.demo_mode:
        lines += ["", app.t(tid, "demo_banner")]
    app.show(chat_id, "\n".join(lines), keyboards.dashboard(app, tid), message_id)


def show_help(app: App, chat_id: int, tid: int, message_id: int | None = None) -> None:
    text = f"{app.t(tid, 'help_title')}\n\n{app.t(tid, 'help_text')}"
    authenticated = app.sessions.is_authenticated(tid)
    app.show(chat_id, text, keyboards.help_menu(app, tid, authenticated), message_id)


def on_nav(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    if args == ["main"]:
        show_dashboard(app, call.message.chat.id, call.from_user.id, call.message.message_id)
        return None
    return CallbackReply(app.t(call.from_user.id, "unknown_action"))


def on_category(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    tid = call.from_user.id
    if len(args) != 1 or args[0] not in CATEGORIES:
        return CallbackReply(app.t(tid, "unknown_action"))
    name = args[0]
    text = (
        f"<b>{app.t(tid, f'cat_{name}')}</b>\n{app.t(tid, f'cat_{name}_desc')}\n\n"
        f"{app.t(tid, 'category_prompt')}"
    )
    app.show(
        call.message.chat.id,
        text,
        keyboards.category(app, tid, name, _tier(app, tid)),
        call.message.message_id,
    )
    return None


def on_feature(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    tid, chat_id, message_id = call.from_user.id, call.message.chat.id, call.message.message_id
    feature = get_feature(*args) if len(args) == 2 else None
    if feature is None:
        return CallbackReply(app.t(tid, "unknown_action"))

    label = app.t(tid, feature.label_key)
    tier = _tier(app, tid)
    if not has_access(tier, feature):
        log.info("User %s hit locked feature %s", anon(tid), feature.id)
        text = app.t(
            tid,
            "feature_locked",
            feature=label,
            tier=tier_name(app, tid, tier),
            required=tier_name(app, tid, feature.min_tier),
        )
        app.show(chat_id, text, keyboards.locked(app, tid, feature.category), message_id)
        return CallbackReply(app.t(tid, "locked_toast"))

    link = app.channel_links.get(feature.id)
    parts = [f"<b>{label}</b>", "", app.t(tid, "feature_included")]
    if link is None:
        parts += ["", app.t(tid, "feature_demo" if app.settings.demo_mode else "feature_no_link")]
    app.show(
        chat_id, "\n".join(parts), keyboards.feature(app, tid, feature.category, link), message_id
    )
    return None


def on_help(app: App, call: types.CallbackQuery, args: list[str]) -> CallbackReply | None:
    tid, chat_id, message_id = call.from_user.id, call.message.chat.id, call.message.message_id
    if args == ["main"]:
        show_help(app, chat_id, tid, message_id)
    elif args == ["faq"]:
        app.show(chat_id, app.t(tid, "faq"), keyboards.back_to(app, tid, "help:main"), message_id)
    else:
        return CallbackReply(app.t(tid, "unknown_action"))
    return None
