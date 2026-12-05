"""Application container shared by all handlers (dependency injection, no globals)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from telebot import TeleBot, types
from telebot.apihelper import ApiTelegramException

from src.config import Settings
from src.locales import FALLBACK, Translator
from src.services import PreferenceStore, SessionStore, SubscriptionProvider

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CallbackReply:
    """Toast/alert shown when answering a callback query."""

    text: str | None = None
    alert: bool = False


@dataclass
class App:
    bot: TeleBot
    settings: Settings
    sessions: SessionStore
    prefs: PreferenceStore
    provider: SubscriptionProvider
    i18n: Translator
    channel_links: dict[str, str] = field(default_factory=dict)

    def lang(self, telegram_id: int) -> str:
        chosen = self.prefs.get(telegram_id).language
        if self.i18n.supports(chosen):
            return chosen  # type: ignore[return-value]
        default = self.settings.default_language
        return default if self.i18n.supports(default) else FALLBACK

    def t(self, telegram_id: int, key: str, **kwargs: object) -> str:
        return self.i18n.t(self.lang(telegram_id), key, **kwargs)

    def show(
        self,
        chat_id: int,
        text: str,
        markup: types.InlineKeyboardMarkup | None = None,
        message_id: int | None = None,
    ) -> None:
        """Edit ``message_id`` in place when given, otherwise send a new message.

        If the edit fails (message too old, deleted, ...) a new message is sent so the
        user is never left without a working keyboard.
        """
        if message_id is not None:
            try:
                self.bot.edit_message_text(
                    text, chat_id, message_id, parse_mode="HTML", reply_markup=markup
                )
                return
            except ApiTelegramException as exc:
                if "message is not modified" in str(exc):
                    return
                log.info("Edit failed (%s); sending a new message", exc.error_code)
        self.bot.send_message(chat_id, text, parse_mode="HTML", reply_markup=markup)
