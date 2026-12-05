"""End-to-end conversation tests through the real pyTelegramBotAPI dispatcher (offline)."""

from __future__ import annotations

import json
import logging

import pytest

from src.config import Settings
from src.models import VerificationOutcome, VerificationResult
from tests.conftest import USER


def test_start_shows_welcome_with_demo_banner(h):
    h.send("/start")
    assert "Members Area" in h.tg.last_text()
    assert "Demo mode" in h.tg.last_text()
    assert h.tg.last_callbacks() == ["auth:start", "lang:pick"]


def test_demo_banner_hidden_outside_demo_mode(make_harness):
    settings = Settings(
        subscription_backend="http", api_base_url="https://api.example.com", api_token="t"
    )
    h = make_harness(settings, provider=_StubProvider(VerificationOutcome.VERIFIED))
    h.send("/start")
    assert "Demo mode" not in h.tg.last_text()


def test_new_user_is_asked_for_language_first(h):
    h.press("auth:start")
    assert "Choose your language" in h.tg.last_text()
    assert "lang:set:ar" in h.tg.last_callbacks()


def test_language_selection_translates_the_picker_and_flow(h):
    h.press("auth:start")
    h.press("lang:set:ar")
    assert "اختر لغتك" in h.tg.last_text()
    assert "✅" in h.tg.last_buttons()[1]["text"]  # Arabic is 2nd and marked
    h.press("lang:ok")
    assert "أدخل معرف المستخدم" in h.tg.last_text()


def test_unknown_language_code_is_rejected(h):
    h.press("lang:set:xx")
    assert h.tg.answers()[-1]["text"] == "This button is no longer available."
    assert h.app.prefs.get(USER).language is None


def test_successful_sign_in_reaches_dashboard(h):
    h.sign_in()
    text = h.tg.all_text()
    assert "Verified!" in text
    assert "Plan: <b>Pro</b>" in text
    assert "Main dashboard" in h.tg.last_text()
    assert h.tg.last_callbacks() == [
        "cat:crypto",
        "cat:forex",
        "cat:stocks",
        "cat:investment",
        "cat:news",
        "set:main",
        "help:main",
    ]


def test_invalid_user_id_keeps_waiting_for_id(h):
    h.app.prefs.set_language(USER, "en")
    h.press("auth:start")
    h.send("abc123")
    assert "Invalid User ID" in h.tg.last_text()
    h.send("100002")
    assert "Step 2/2" in h.tg.last_text()


def test_invalid_email_format(h):
    h.app.prefs.set_language(USER, "en")
    h.press("auth:start")
    h.send("100002")
    h.send("not-an-email")
    assert "Invalid email format" in h.tg.last_text()


def test_wrong_credentials_give_generic_error(h):
    h.sign_in(email="someone.else@example.com")
    assert "couldn't verify this User ID and email combination" in h.tg.last_text()
    assert "auth:retry" in h.tg.last_callbacks()
    assert not h.app.sessions.is_authenticated(USER)


def test_unknown_user_gets_the_same_message_as_wrong_email(h):
    h.sign_in(user_id="999999", email="pro.demo@example.com")
    assert "couldn't verify this User ID and email combination" in h.tg.last_text()


def test_lockout_after_repeated_failures(h):
    for _ in range(5):
        h.sign_in(email="wrong@example.com")
    assert "Too many failed attempts" in h.tg.last_text()
    h.press("auth:retry")
    assert "Too many failed attempts" in h.tg.last_text()
    h.clock.advance(15 * 60 + 1)
    h.press("auth:retry")
    assert "Step 1/2" in h.tg.last_text()


@pytest.mark.parametrize(
    ("user_id", "email", "expected"),
    [
        ("100004", "expired.demo@example.com", "subscription has expired"),
        ("100005", "inactive.demo@example.com", "subscription is not active"),
        ("100006", "nosub.demo@example.com", "No subscription was found"),
        ("100099", "outage.demo@example.com", "temporarily unavailable"),
    ],
)
def test_subscription_problems_deny_access(h, user_id, email, expected):
    h.sign_in(user_id=user_id, email=email)
    assert expected in h.tg.last_text()
    assert not h.app.sessions.is_authenticated(USER)


@pytest.mark.parametrize(
    "data", ["nav:main", "cat:crypto", "feat:crypto:spot", "set:main", "set:profile"]
)
def test_protected_callbacks_require_sign_in(h, data):
    h.press(data)
    assert "Please sign in first" in h.tg.last_text()
    assert h.tg.last_callbacks() == ["auth:start"]
    assert "Main dashboard" not in h.tg.all_text()


def test_menu_and_status_commands_require_sign_in(h):
    h.send("/menu")
    assert "Please sign in first" in h.tg.last_text()
    h.send("/status")
    assert "Please sign in first" in h.tg.last_text()


def test_basic_tier_sees_locked_channels(h):
    h.sign_in("100001", "basic.demo@example.com")
    h.press("cat:crypto")
    labels = [b["text"] for b in h.tg.last_buttons()]
    assert labels[0].startswith("🔒")  # Spot needs Pro
    assert not labels[3].startswith("🔒")  # Crypto news is Basic
    h.press("feat:crypto:spot")
    assert "is not included in your <b>Basic</b> plan" in h.tg.last_text()
    assert "Required plan: <b>Pro</b>" in h.tg.last_text()
    assert h.tg.answers()[-1]["text"] == "Upgrade required"


def test_premium_tier_unlocks_everything(h):
    h.sign_in("100003", "premium.demo@example.com")
    h.press("cat:stocks")
    assert not any(b["text"].startswith("🔒") for b in h.tg.last_buttons())
    h.press("feat:stocks:halal")
    assert "Included in your plan" in h.tg.last_text()
    assert "Demo:" in h.tg.last_text()


def test_feature_shows_configured_channel_link(h):
    h.app.channel_links["crypto:spot"] = "https://t.me/+example"
    h.sign_in()
    h.press("feat:crypto:spot")
    urls = [b.get("url") for b in h.tg.last_buttons()]
    assert "https://t.me/+example" in urls
    assert "Demo:" not in h.tg.last_text()


@pytest.mark.parametrize(
    "data",
    [
        "",
        "bogus",
        "nav:elsewhere",
        "cat:unknown",
        "feat:crypto",
        "feat:x:y",
        "set:nope",
        "auth:nope",
        "help:nope",
        "lang:nope",
    ],
)
def test_invalid_callbacks_are_answered_safely(h, data):
    h.sign_in()
    h.tg.reset()
    h.press(data)
    answers = h.tg.answers()
    assert len(answers) == 1
    assert answers[0]["text"] == "This button is no longer available."


def test_every_callback_is_answered_exactly_once(h):
    h.sign_in()
    for data in [
        "cat:forex",
        "feat:forex:gold",
        "nav:main",
        "set:main",
        "set:notif",
        "help:main",
        "help:faq",
    ]:
        h.tg.reset()
        h.press(data)
        assert len(h.tg.answers()) == 1, data


def test_back_navigation(h):
    h.sign_in()
    h.press("cat:forex")
    assert h.tg.last_callbacks()[-1] == "nav:main"
    h.press("feat:forex:gold")
    assert h.tg.last_callbacks() == ["cat:forex", "nav:main"]
    h.press("cat:forex")
    assert "Forex" in h.tg.last_text()


def test_session_expires_after_inactivity(h):
    h.sign_in()
    h.clock.advance(3601)
    h.press("nav:main")
    assert "session has expired" in h.tg.last_text()
    assert not h.app.sessions.is_authenticated(USER)


def test_activity_keeps_session_alive(h):
    h.sign_in()
    for _ in range(3):
        h.clock.advance(3000)
        h.press("nav:main")
    assert "Main dashboard" in h.tg.last_text()


def test_subscription_expiring_mid_session_revokes_access(make_harness):
    h = make_harness(Settings(session_timeout=10**9))
    h.sign_in("100001", "basic.demo@example.com")  # expires in 30 days
    h.clock.advance(29 * 86400)
    h.press("nav:main")
    assert "Main dashboard" in h.tg.last_text()
    h.clock.advance(2 * 86400)
    h.press("nav:main")
    assert "subscription has expired" in h.tg.last_text()
    assert "btn_subscribe" not in h.tg.last_text()
    assert any(b.get("url") for b in h.tg.last_buttons())


def test_returning_user_skips_sign_in(h):
    h.sign_in()
    h.tg.reset()
    h.send("/start")
    assert "Welcome back" in h.tg.all_text()
    assert "Main dashboard" in h.tg.last_text()


def test_returning_user_with_saved_language_skips_picker(h):
    h.app.prefs.set_language(USER, "de")
    h.press("auth:start")
    assert "Schritt 1/2" in h.tg.last_text()


def test_settings_language_change_applies_everywhere(h):
    h.sign_in()
    h.press("set:main")
    h.press("lang:pick")
    h.press("lang:set:es")
    h.press("lang:ok")
    assert "Ajustes" in h.tg.last_text()
    h.press("nav:main")
    assert "Panel principal" in h.tg.last_text()


def test_notifications_toggle_is_persisted(h):
    h.sign_in()
    h.press("set:main")
    assert "set:notif" in h.tg.last_callbacks()
    assert "Notifications: ON" in json.dumps(h.tg.last_buttons(), ensure_ascii=False)
    h.press("set:notif")
    assert h.app.prefs.get(USER).notifications is False
    assert "Notifications: OFF" in json.dumps(h.tg.last_buttons(), ensure_ascii=False)


def test_profile_and_status_mask_personal_data(h):
    h.sign_in()
    h.press("set:profile")
    text = h.tg.last_text()
    assert "10***02" in text
    assert "p***@example.com" in text
    assert "pro.demo@example.com" not in text
    h.send("/status")
    assert "p***@example.com" in h.tg.last_text()


def test_logout_revokes_access(h):
    h.sign_in()
    h.press("set:logout")
    assert "logged out" in h.tg.last_text()
    h.press("nav:main")
    assert "Please sign in first" in h.tg.last_text()


def test_logout_command(h):
    h.sign_in()
    h.send("/logout")
    assert not h.app.sessions.is_authenticated(USER)


def test_cancel_during_sign_in(h):
    h.app.prefs.set_language(USER, "en")
    h.press("auth:start")
    h.send("/cancel")
    assert "Cancelled" in h.tg.last_text()
    h.send("100002")
    assert "Send /start to sign in" in h.tg.last_text()


def test_cancel_button_and_cancel_when_signed_in(h):
    h.app.prefs.set_language(USER, "en")
    h.press("auth:start")
    h.press("auth:cancel")
    assert "Cancelled" in h.tg.last_text()
    h.sign_in()
    h.send("/cancel")
    assert "/menu" in h.tg.last_text()


def test_restarting_mid_flow_resets_state(h):
    h.app.prefs.set_language(USER, "en")
    h.press("auth:start")
    h.send("100002")
    h.send("/start")
    h.send("pro.demo@example.com")
    assert "Send /start to sign in" in h.tg.last_text()


def test_free_text_hints(h):
    h.send("hello")
    assert "Send /start" in h.tg.last_text()
    h.sign_in()
    h.send("hello")
    assert "/menu" in h.tg.last_text()


def test_non_text_messages_get_a_hint(h):
    h.send_photo()
    assert "Send /start" in h.tg.last_text()


def test_group_chats_are_ignored(h):
    h.send("/start", chat_type="group")
    assert h.tg.screens() == []


def test_help_is_public_and_context_aware(h):
    h.send("/help")
    assert "/status" in h.tg.last_text()
    assert h.tg.last_callbacks() == ["help:faq", "auth:start"]
    h.press("help:faq")
    assert "FAQ" in h.tg.last_text()
    h.sign_in()
    h.press("help:main")
    assert h.tg.last_callbacks() == ["help:faq", "nav:main"]


def test_language_command(h):
    h.send("/language")
    assert "Choose your language" in h.tg.last_text()


def test_users_are_isolated(h):
    h.sign_in()
    h.press("nav:main", uid=999)
    assert "Please sign in first" in h.tg.last_text()


def test_failed_edit_falls_back_to_new_message(h):
    h.sign_in()
    h.tg.fail_edits = True
    h.tg.reset()
    h.press("nav:main")
    assert [n for n, _ in h.tg.calls if n == "sendMessage"]
    assert "Main dashboard" in h.tg.last_text()


def test_handler_errors_are_reported_to_user(h, monkeypatch, caplog):
    h.sign_in()
    from src.handlers import menu

    def boom(*a, **k):
        raise RuntimeError("boom")

    monkeypatch.setitem(__import__("src.handlers.router", fromlist=["ROUTES"]).ROUTES, "cat", boom)
    h.press("cat:crypto")
    assert h.tg.answers()[-1]["text"].startswith("⚠️")
    assert h.tg.answers()[-1]["show_alert"] is True
    monkeypatch.setattr(menu, "show_help", boom)
    with caplog.at_level(logging.ERROR):
        h.send("/help")
    assert "Something went wrong" in h.tg.last_text()


def test_logs_contain_no_emails_or_raw_telegram_ids(h, caplog):
    with caplog.at_level(logging.DEBUG):
        h.sign_in()
        h.press("feat:forex:oil")
        h.sign_in(email="wrong@example.com", uid=5555)
    logs = caplog.text
    assert "@example.com" not in logs
    assert str(USER) not in logs
    assert "100002" not in logs


class _StubProvider:
    def __init__(self, outcome: VerificationOutcome) -> None:
        self.outcome = outcome

    def verify(self, user_id: str, email: str) -> VerificationResult:
        return VerificationResult(self.outcome)
