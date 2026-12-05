"""Application factory and entry point for TG Bot."""

from __future__ import annotations

import logging
import sys

from telebot import TeleBot, types
from telebot.apihelper import ApiTelegramException

from src.app import App
from src.config import ConfigError, Settings
from src.config.catalog import load_channel_links
from src.handlers.router import register_handlers
from src.locales import FALLBACK, LANGUAGES, Translator
from src.services import (
    DemoSubscriptionProvider,
    HttpSubscriptionProvider,
    PreferenceStore,
    SessionStore,
    SubscriptionProvider,
)
from src.utils.logger import setup_logging

log = logging.getLogger("tg_bot")

COMMANDS = ("start", "menu", "status", "language", "help", "cancel", "logout")


def build_provider(settings: Settings) -> SubscriptionProvider:
    if settings.demo_mode:
        return DemoSubscriptionProvider()
    return HttpSubscriptionProvider(
        settings.api_base_url,
        settings.api_token,
        timeout=settings.api_timeout,
        max_retries=settings.api_max_retries,
    )


def build_app(
    settings: Settings,
    bot: TeleBot | None = None,
    provider: SubscriptionProvider | None = None,
    prefs: PreferenceStore | None = None,
    sessions: SessionStore | None = None,
) -> App:
    """Wire all components together. Every dependency can be replaced in tests."""
    app = App(
        bot=bot or TeleBot(settings.require_token(), num_threads=settings.worker_threads),
        settings=settings,
        sessions=sessions
        or SessionStore(
            timeout_seconds=settings.session_timeout,
            max_failed_attempts=settings.max_failed_attempts,
            lockout_seconds=settings.lockout_minutes * 60,
        ),
        prefs=prefs or PreferenceStore(settings.data_dir / "preferences.json"),
        provider=provider or build_provider(settings),
        i18n=Translator(),
        channel_links=load_channel_links(settings.channels_file),
    )
    register_handlers(app)
    return app


def publish_commands(app: App) -> None:
    """Register the command menu in every supported language."""
    for code in LANGUAGES:
        commands = [types.BotCommand(c, app.i18n.t(code, f"cmd_{c}")) for c in COMMANDS]
        app.bot.set_my_commands(commands, language_code=None if code == FALLBACK else code)


def main() -> None:
    try:
        settings = Settings.from_env()
        setup_logging(settings.log_level, settings.log_dir)
        settings.require_token()
    except ConfigError as exc:
        logging.basicConfig()
        log.error("Configuration error: %s", exc)
        sys.exit(2)

    app = build_app(settings)
    mode = "DEMO (fictional accounts)" if settings.demo_mode else "HTTP subscription API"
    log.info("TG Bot starting - subscription backend: %s", mode)
    try:
        me = app.bot.get_me()
    except ApiTelegramException as exc:
        if exc.error_code == 401:
            log.error("Telegram rejected BOT_TOKEN (401 Unauthorized). Update .env.")
            sys.exit(2)
        raise
    log.info("Connected to Telegram as @%s", me.username)
    publish_commands(app)
    app.bot.infinity_polling(timeout=20, long_polling_timeout=20)
    log.info("TG Bot stopped")


if __name__ == "__main__":
    main()
