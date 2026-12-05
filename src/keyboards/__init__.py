"""Inline keyboard builders.

Callback data format: ``<prefix>:<arg>[:<arg>]`` — see ``src/handlers/router.py``.
"""

from __future__ import annotations

from telebot.types import InlineKeyboardButton as Button
from telebot.types import InlineKeyboardMarkup

from src.app import App
from src.config.catalog import CATEGORIES, has_access
from src.locales import LANGUAGES
from src.models import Tier


def _kb(*rows: list[Button]) -> InlineKeyboardMarkup:
    markup = InlineKeyboardMarkup()
    for row in rows:
        if row:
            markup.row(*row)
    return markup


def welcome(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb(
        [Button(app.t(tid, "btn_start"), callback_data="auth:start")],
        [Button(app.t(tid, "btn_language"), callback_data="lang:pick")],
    )


def language_picker(app: App, tid: int) -> InlineKeyboardMarkup:
    current = app.lang(tid)
    buttons = [
        Button(("✅ " if code == current else "") + name, callback_data=f"lang:set:{code}")
        for code, name in LANGUAGES.items()
    ]
    rows = [buttons[i : i + 2] for i in range(0, len(buttons), 2)]
    rows.append(
        [
            Button(
                app.t(tid, "btn_continue_language", language=LANGUAGES[current]),
                callback_data="lang:ok",
            )
        ]
    )
    return _kb(*rows)


def credentials_prompt(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb(
        [
            Button(app.t(tid, "btn_language"), callback_data="lang:pick"),
            Button(app.t(tid, "btn_cancel"), callback_data="auth:cancel"),
        ]
    )


def cancel_only(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb([Button(app.t(tid, "btn_cancel"), callback_data="auth:cancel")])


def retry(app: App, tid: int, support: bool = False) -> InlineKeyboardMarkup:
    row = [Button(app.t(tid, "btn_try_again"), callback_data="auth:retry")]
    if support:
        row.append(Button(app.t(tid, "btn_support"), url=app.settings.support_url))
    return _kb(row)


def subscribe(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb(
        [Button(app.t(tid, "btn_subscribe"), url=app.settings.subscribe_url)],
        [Button(app.t(tid, "btn_try_again"), callback_data="auth:retry")],
    )


def support(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb(
        [Button(app.t(tid, "btn_support"), url=app.settings.support_url)],
        [Button(app.t(tid, "btn_try_again"), callback_data="auth:retry")],
    )


def sign_in(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb([Button(app.t(tid, "btn_sign_in"), callback_data="auth:start")])


def dashboard(app: App, tid: int) -> InlineKeyboardMarkup:
    cats = [Button(app.t(tid, f"cat_{c}"), callback_data=f"cat:{c}") for c in CATEGORIES]
    rows = [cats[i : i + 2] for i in range(0, len(cats), 2)]
    rows.append(
        [
            Button(app.t(tid, "btn_settings"), callback_data="set:main"),
            Button(app.t(tid, "btn_help"), callback_data="help:main"),
        ]
    )
    return _kb(*rows)


def category(app: App, tid: int, name: str, tier: Tier | None) -> InlineKeyboardMarkup:
    rows = []
    for feature in CATEGORIES[name]:
        label = app.t(tid, feature.label_key)
        if not has_access(tier, feature):
            label = "🔒 " + label
        rows.append([Button(label, callback_data=f"feat:{feature.category}:{feature.key}")])
    rows.append([Button(app.t(tid, "btn_main_menu"), callback_data="nav:main")])
    return _kb(*rows)


def feature(app: App, tid: int, category_name: str, link: str | None) -> InlineKeyboardMarkup:
    rows = []
    if link:
        rows.append([Button(app.t(tid, "btn_open_channel"), url=link)])
    rows.append(
        [
            Button(app.t(tid, "btn_back"), callback_data=f"cat:{category_name}"),
            Button(app.t(tid, "btn_main_menu"), callback_data="nav:main"),
        ]
    )
    return _kb(*rows)


def locked(app: App, tid: int, category_name: str) -> InlineKeyboardMarkup:
    return _kb(
        [Button(app.t(tid, "btn_upgrade"), url=app.settings.subscribe_url)],
        [Button(app.t(tid, "btn_back"), callback_data=f"cat:{category_name}")],
    )


def settings(app: App, tid: int) -> InlineKeyboardMarkup:
    notif_key = (
        "btn_notifications_on" if app.prefs.get(tid).notifications else "btn_notifications_off"
    )
    return _kb(
        [
            Button(app.t(tid, "btn_language"), callback_data="lang:pick"),
            Button(app.t(tid, notif_key), callback_data="set:notif"),
        ],
        [
            Button(app.t(tid, "btn_profile"), callback_data="set:profile"),
            Button(app.t(tid, "btn_logout"), callback_data="set:logout"),
        ],
        [Button(app.t(tid, "btn_main_menu"), callback_data="nav:main")],
    )


def back_to(app: App, tid: int, callback: str) -> InlineKeyboardMarkup:
    return _kb([Button(app.t(tid, "btn_back"), callback_data=callback)])


def main_menu(app: App, tid: int) -> InlineKeyboardMarkup:
    return _kb([Button(app.t(tid, "btn_main_menu"), callback_data="nav:main")])


def help_menu(app: App, tid: int, authenticated: bool) -> InlineKeyboardMarkup:
    nav = (
        Button(app.t(tid, "btn_main_menu"), callback_data="nav:main")
        if authenticated
        else Button(app.t(tid, "btn_sign_in"), callback_data="auth:start")
    )
    return _kb([Button(app.t(tid, "btn_faq"), callback_data="help:faq")], [nav])
