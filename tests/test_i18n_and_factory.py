"""Translation completeness, fallback behaviour and application factory/entry point."""

from __future__ import annotations

import json
import logging
import re
import string

import pytest
from telebot import TeleBot

from src import bot as bot_module
from src.config import Settings
from src.config.catalog import CATEGORIES
from src.locales import LANGUAGES, LOCALES_DIR, Translator
from src.services import DemoSubscriptionProvider, HttpSubscriptionProvider, PreferenceStore
from tests.conftest import FAKE_TOKEN

EN = json.loads((LOCALES_DIR / "en.json").read_text(encoding="utf-8"))


def _placeholders(text: str) -> list[str]:
    return sorted(f for _, f, _, _ in string.Formatter().parse(text) if f)


def _tags(text: str) -> list[str]:
    return sorted(re.findall(r"</?[a-z]+>", text))


@pytest.mark.parametrize("code", list(LANGUAGES))
def test_locale_is_complete_and_consistent(code):
    catalog = json.loads((LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))
    assert set(catalog) == set(EN)
    for key, text in catalog.items():
        assert text.strip(), f"{code}/{key} is empty"
        assert _placeholders(text) == _placeholders(EN[key]), f"{code}/{key} placeholders"
        assert _tags(text) == _tags(EN[key]), f"{code}/{key} HTML tags"


def test_ui_keys_exist():
    keys = {f.label_key for features in CATEGORIES.values() for f in features}
    keys |= {f"cat_{c}" for c in CATEGORIES} | {f"cat_{c}_desc" for c in CATEGORIES}
    keys |= {f"cmd_{c}" for c in bot_module.COMMANDS}
    assert keys <= set(EN)


def test_command_descriptions_fit_telegram_limit():
    t = Translator()
    for code in LANGUAGES:
        for c in bot_module.COMMANDS:
            assert 1 <= len(t.t(code, f"cmd_{c}")) <= 256


def test_fallbacks(caplog, tmp_path):
    t = Translator()
    assert t.t("xx", "btn_back") == EN["btn_back"]
    assert t.t(None, "btn_back") == EN["btn_back"]
    with caplog.at_level(logging.WARNING):
        assert t.t("de", "no_such_key") == "no_such_key"
    assert "Missing translation key" in caplog.text
    t.catalogs["de"] = {"dashboard_plan": "Tarif {wrong}"}
    assert t.t("de", "dashboard_plan", tier="Pro") == "Your plan: <b>Pro</b>"
    assert t.t("de", "btn_back") == EN["btn_back"]


def test_english_locale_required(tmp_path):
    for code in LANGUAGES:
        (tmp_path / f"{code}.json").write_text("{}", encoding="utf-8")
    assert Translator(tmp_path).t("en", "x") == "x"


def test_default_language_setting(make_harness):
    h = make_harness(Settings(default_language="fr"))
    h.send("/start")
    assert "Espace membres" in h.tg.last_text()
    h2 = make_harness(Settings(default_language="xx"))
    h2.send("/start")
    assert "Members Area" in h2.tg.last_text()


def test_build_provider_selects_backend():
    assert isinstance(bot_module.build_provider(Settings()), DemoSubscriptionProvider)
    http = Settings(subscription_backend="http", api_base_url="https://a.example", api_token="t")
    assert isinstance(bot_module.build_provider(http), HttpSubscriptionProvider)


def test_build_app_defaults(tmp_path, telegram):
    settings = Settings(bot_token=FAKE_TOKEN, data_dir=tmp_path)
    app = bot_module.build_app(settings)
    assert isinstance(app.provider, DemoSubscriptionProvider)
    assert len(app.bot.callback_query_handlers) == 1


def test_publish_commands_for_every_language(telegram):
    app = bot_module.build_app(
        Settings(), bot=TeleBot(FAKE_TOKEN, threaded=False), prefs=PreferenceStore(None)
    )
    bot_module.publish_commands(app)
    calls = [p for n, p in telegram.calls if n == "setMyCommands"]
    assert len(calls) == len(LANGUAGES)
    assert {c.get("language_code") for c in calls} == (set(LANGUAGES) - {"en"}) | {None}


def test_main_exits_cleanly_without_token(monkeypatch, caplog):
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, **kw: Settings()))
    monkeypatch.setattr(bot_module, "setup_logging", lambda *a, **k: None)
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit) as exc:
        bot_module.main()
    assert exc.value.code == 2
    assert "BOT_TOKEN is not set" in caplog.text


def test_main_starts_polling(monkeypatch, telegram, tmp_path):
    settings = Settings(bot_token=FAKE_TOKEN, data_dir=tmp_path)
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, **kw: settings))
    monkeypatch.setattr(bot_module, "setup_logging", lambda *a, **k: None)
    polled = {}
    monkeypatch.setattr(TeleBot, "infinity_polling", lambda self, **kw: polled.update(kw))
    bot_module.main()
    assert polled["timeout"] == 20
    assert any(n == "getMe" for n, _ in telegram.calls)


def test_main_exits_cleanly_when_token_is_revoked(monkeypatch, telegram, tmp_path, caplog):
    settings = Settings(bot_token=FAKE_TOKEN, data_dir=tmp_path)
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, **kw: settings))
    monkeypatch.setattr(bot_module, "setup_logging", lambda *a, **k: None)
    telegram.fail_status = 401
    with caplog.at_level(logging.ERROR), pytest.raises(SystemExit) as exc:
        bot_module.main()
    assert exc.value.code == 2
    assert "401" in caplog.text and FAKE_TOKEN not in caplog.text


def test_main_propagates_other_telegram_errors(monkeypatch, telegram, tmp_path):
    from telebot.apihelper import ApiTelegramException

    settings = Settings(bot_token=FAKE_TOKEN, data_dir=tmp_path)
    monkeypatch.setattr(Settings, "from_env", classmethod(lambda cls, **kw: settings))
    monkeypatch.setattr(bot_module, "setup_logging", lambda *a, **k: None)
    telegram.fail_status = 500
    with pytest.raises(ApiTelegramException):
        bot_module.main()


def test_setup_logging_writes_file(tmp_path):
    from src.utils.logger import setup_logging

    root = logging.getLogger()
    saved = list(root.handlers), root.level
    try:
        setup_logging("INFO", tmp_path / "logs")
        logging.getLogger("tg_bot.test").info("hello")
        for handler in root.handlers:
            handler.flush()
        assert "hello" in (tmp_path / "logs" / "tg-bot.log").read_text(encoding="utf-8")
        assert logging.getLogger("TeleBot").level == logging.WARNING
    finally:
        for handler in list(root.handlers):
            handler.close()
            root.removeHandler(handler)
        for handler in saved[0]:
            root.addHandler(handler)
        root.setLevel(saved[1])


def test_log_output_redacts_token_and_chat_id(tmp_path):
    from src.utils.logger import setup_logging

    token = "123456789:" + "A" * 35
    root = logging.getLogger()
    try:
        setup_logging("INFO", tmp_path / "logs")
        try:
            raise ConnectionError(f"url: /bot{token}/sendMessage?chat_id=5550001&text=hi")
        except ConnectionError:
            logging.getLogger("tg_bot.test").exception("send failed for bot%s", token)
        for handler in root.handlers:
            handler.flush()
        text = (tmp_path / "logs" / "tg-bot.log").read_text(encoding="utf-8")
        assert token not in text and "5550001" not in text
        assert "<redacted-token>" in text and "chat_id=<redacted>" in text
    finally:
        for handler in list(root.handlers):
            handler.close()
            root.removeHandler(handler)


_TOKEN = "8123456789:AAH" + "x" * 32


@pytest.mark.parametrize(
    "line",
    [
        f"Max retries exceeded with url: /bot{_TOKEN}/sendMessage?chat_id=5550001234&text=hi",
        f"https://api.telegram.org/bot{_TOKEN}/getUpdates?offset=1",
        f"https://api.telegram.org/file/bot{_TOKEN}/photos/file_1.jpg",
        f"/bot{_TOKEN.replace(':', '%3A')}/getMe",
        f"/bot{_TOKEN.replace(':', '%3a')}/getMe",
        'payload {"chat_id": 5550001234, "text": "hi"}',
        "chat_id=-1001234567890",
    ],
)
def test_redact_common_telegram_formats(line):
    from src.utils.logger import redact

    result = redact(line)
    assert "x" * 32 not in result
    assert "5550001234" not in result and "1001234567890" not in result
