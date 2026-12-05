"""Unit tests: configuration, models, demo provider, sessions, preferences, catalog, privacy."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from src.config import ConfigError, Settings
from src.config.catalog import CATEGORIES, get_feature, has_access, load_channel_links
from src.models import (
    AuthState,
    Subscription,
    SubscriptionStatus,
    Tier,
    VerificationOutcome,
    VerificationResult,
)
from src.services import AccessDenied, DemoSubscriptionProvider, PreferenceStore, SessionStore
from src.utils.privacy import anon, is_valid_email, is_valid_user_id, mask_email, mask_user_id

VALID_TOKEN = "123456:" + "A" * 35
NOW = datetime(2030, 1, 1, tzinfo=UTC)


# --- Settings -----------------------------------------------------------------
def test_defaults_are_demo_mode():
    s = Settings.from_env(env={})
    assert s.demo_mode and s.session_timeout == 3600 and s.default_language == "en"


def test_full_http_configuration():
    s = Settings.from_env(
        env={
            "BOT_TOKEN": VALID_TOKEN,
            "SUBSCRIPTION_BACKEND": "HTTP",
            "API_BASE_URL": "https://api.example.com/",
            "API_TOKEN": "x",
            "API_TIMEOUT": "2.5",
            "API_MAX_RETRIES": "0",
            "LOG_LEVEL": "debug",
            "CHANNELS_FILE": "examples/channels.example.json",
        }
    )
    assert not s.demo_mode
    assert s.api_base_url == "https://api.example.com"
    assert s.api_timeout == 2.5 and s.api_max_retries == 0 and s.log_level == "DEBUG"
    assert s.channels_file.is_absolute()
    assert s.require_token() == VALID_TOKEN


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"SUBSCRIPTION_BACKEND": "ftp"}, "SUBSCRIPTION_BACKEND"),
        ({"SUBSCRIPTION_BACKEND": "http"}, "API_BASE_URL is required"),
        ({"SUBSCRIPTION_BACKEND": "http", "API_BASE_URL": "https://a.example"}, "API_TOKEN"),
        (
            {"SUBSCRIPTION_BACKEND": "http", "API_BASE_URL": "http://a.example", "API_TOKEN": "t"},
            "https",
        ),
        ({"SESSION_TIMEOUT": "abc"}, "integer"),
        ({"SESSION_TIMEOUT": "5"}, ">= 60"),
        ({"API_TIMEOUT": "fast"}, "number"),
        ({"API_TIMEOUT": "0.1"}, ">= 0.5"),
        ({"LOG_LEVEL": "LOUD"}, "LOG_LEVEL"),
        ({"SUPPORT_URL": "javascript:alert(1)"}, "SUPPORT_URL"),
    ],
)
def test_invalid_configuration(env, message):
    with pytest.raises(ConfigError, match=message):
        Settings.from_env(env=env)


def test_local_http_allowed_for_development():
    s = Settings.from_env(
        env={
            "SUBSCRIPTION_BACKEND": "http",
            "API_BASE_URL": "http://localhost:8000",
            "API_TOKEN": "t",
        }
    )
    assert s.api_base_url == "http://localhost:8000"


@pytest.mark.parametrize("token", ["", "not-a-token", "123:short"])
def test_bad_tokens_rejected_without_leaking(token):
    with pytest.raises(ConfigError) as err:
        Settings(bot_token=token).require_token()
    if token:
        assert token not in str(err.value)


def test_secrets_hidden_from_repr():
    text = repr(Settings(bot_token=VALID_TOKEN, api_token="api-secret"))
    assert VALID_TOKEN not in text and "api-secret" not in text


def test_dotenv_file_is_loaded(monkeypatch, tmp_path):
    import src.config.settings as module

    (tmp_path / ".env").write_text("DEFAULT_LANGUAGE=fr\n", encoding="utf-8")
    monkeypatch.setattr(module, "BASE_DIR", tmp_path)
    monkeypatch.delenv("DEFAULT_LANGUAGE", raising=False)
    assert Settings.from_env().default_language == "fr"
    monkeypatch.delenv("DEFAULT_LANGUAGE", raising=False)


# --- Models -------------------------------------------------------------------
def test_tier_parsing_and_order():
    assert Tier.parse(" PRO ") is Tier.PRO
    assert Tier.BASIC < Tier.PRO < Tier.PREMIUM
    with pytest.raises(ValueError):
        Tier.parse("gold")
    with pytest.raises(ValueError):
        Tier.parse(None)  # type: ignore[arg-type]


def test_subscription_activity():
    later = NOW + timedelta(days=1)
    assert Subscription(Tier.PRO, SubscriptionStatus.ACTIVE, later).is_active(NOW)
    assert not Subscription(Tier.PRO, SubscriptionStatus.ACTIVE, later).is_active(later)
    assert Subscription(Tier.PRO, SubscriptionStatus.ACTIVE).is_active()
    assert not Subscription(Tier.PRO, SubscriptionStatus.INACTIVE).is_active(NOW)
    with pytest.raises(ValueError):
        Subscription(Tier.PRO, SubscriptionStatus.ACTIVE, datetime(2030, 1, 1))


def test_verification_result_mapping():
    active = Subscription(Tier.BASIC, SubscriptionStatus.ACTIVE)
    assert VerificationResult.from_subscription(active).ok
    assert VerificationResult.from_subscription(None).outcome is VerificationOutcome.NO_SUBSCRIPTION
    expired = Subscription(Tier.BASIC, SubscriptionStatus.EXPIRED)
    assert VerificationResult.from_subscription(expired).outcome is VerificationOutcome.EXPIRED


# --- Demo provider ------------------------------------------------------------
@pytest.mark.parametrize(
    ("user_id", "email", "outcome", "tier"),
    [
        ("100001", "basic.demo@example.com", VerificationOutcome.VERIFIED, Tier.BASIC),
        ("100002", "PRO.demo@Example.com ", VerificationOutcome.VERIFIED, Tier.PRO),
        ("100003", "premium.demo@example.com", VerificationOutcome.VERIFIED, Tier.PREMIUM),
        ("100004", "expired.demo@example.com", VerificationOutcome.EXPIRED, Tier.PRO),
        ("100005", "inactive.demo@example.com", VerificationOutcome.INACTIVE, Tier.BASIC),
        ("100006", "nosub.demo@example.com", VerificationOutcome.NO_SUBSCRIPTION, None),
        ("100099", "outage.demo@example.com", VerificationOutcome.SERVICE_UNAVAILABLE, None),
        ("100002", "basic.demo@example.com", VerificationOutcome.INVALID_CREDENTIALS, None),
        ("424242", "pro.demo@example.com", VerificationOutcome.INVALID_CREDENTIALS, None),
    ],
)
def test_demo_accounts(user_id, email, outcome, tier):
    result = DemoSubscriptionProvider(clock=lambda: NOW).verify(user_id, email)
    assert result.outcome is outcome
    assert (result.subscription.tier if result.subscription else None) is tier


# --- Session store ------------------------------------------------------------
class FakeClock:
    def __init__(self):
        self.now = NOW.timestamp()

    def __call__(self):
        return self.now


def _authenticate(store, tid, expires_at=None):
    session = store.get(tid)
    session.state = AuthState.AUTHENTICATED
    session.subscription = Subscription(Tier.PRO, SubscriptionStatus.ACTIVE, expires_at)
    store.touch(tid)


def test_session_access_rules():
    clock = FakeClock()
    store = SessionStore(timeout_seconds=100, clock=clock)
    assert store.check_access(1) is AccessDenied.NOT_SIGNED_IN
    _authenticate(store, 1)
    assert store.check_access(1) is None
    clock.now += 101
    assert store.check_access(1) is AccessDenied.SESSION_EXPIRED
    assert store.get(1).state is AuthState.IDLE

    _authenticate(store, 2, expires_at=datetime.fromtimestamp(clock.now + 10, UTC))
    clock.now += 11
    assert store.check_access(2) is AccessDenied.SUBSCRIPTION_EXPIRED
    assert store.get(2).subscription is None


def test_lockout():
    clock = FakeClock()
    store = SessionStore(max_failed_attempts=3, lockout_seconds=60, clock=clock)
    assert not store.register_failure(7)
    assert not store.register_failure(7)
    assert store.register_failure(7)
    assert store.lockout_remaining(7) == 60
    clock.now += 61
    assert store.lockout_remaining(7) == 0


# --- Preferences --------------------------------------------------------------
def test_preferences_persist(tmp_path: Path):
    path = tmp_path / "data" / "prefs.json"
    store = PreferenceStore(path)
    store.set_language(5, "ar")
    assert store.toggle_notifications(5) is False
    reloaded = PreferenceStore(path)
    assert reloaded.get(5).language == "ar"
    assert reloaded.get(5).notifications is False
    assert reloaded.get(6).language is None


def test_preferences_returned_as_copies():
    store = PreferenceStore(None)
    store.get(1).language = "de"
    assert store.get(1).language is None


@pytest.mark.parametrize("content", ["not json", "[1,2]", '{"x": {}}'])
def test_corrupt_preferences_file_starts_empty(tmp_path: Path, content):
    path = tmp_path / "prefs.json"
    path.write_text(content, encoding="utf-8")
    assert PreferenceStore(path).get(1).language is None


def test_preferences_save_errors_are_contained(tmp_path: Path):
    blocker = tmp_path / "file"
    blocker.write_text("x", encoding="utf-8")
    store = PreferenceStore(blocker / "sub" / "prefs.json")  # parent is a file -> OSError
    store.set_language(1, "fr")
    assert store.get(1).language == "fr"


# --- Catalog ------------------------------------------------------------------
def test_tier_hierarchy():
    oil = get_feature("forex", "oil")
    assert not has_access(Tier.PRO, oil) and has_access(Tier.PREMIUM, oil)
    assert not has_access(None, get_feature("news", "latest"))
    assert get_feature("forex", "nope") is None and get_feature("nope", "x") is None


def test_every_category_has_a_basic_feature():
    for features in CATEGORIES.values():
        assert any(f.min_tier is Tier.BASIC for f in features)


def test_callback_data_fits_telegram_limit():
    for features in CATEGORIES.values():
        for f in features:
            assert len(f"feat:{f.id}".encode()) <= 64


def test_channel_links(tmp_path: Path):
    path = tmp_path / "channels.json"
    path.write_text(
        json.dumps(
            {
                "crypto:spot": "https://t.me/+abc",
                "crypto:nope": "https://t.me/x",
                "forex:gold": "http://insecure",
            }
        ),
        encoding="utf-8",
    )
    assert load_channel_links(path) == {"crypto:spot": "https://t.me/+abc"}
    assert load_channel_links(None) == {}
    assert load_channel_links(tmp_path / "missing.json") == {}
    path.write_text("[]", encoding="utf-8")
    assert load_channel_links(path) == {}
    path.write_text("{oops", encoding="utf-8")
    assert load_channel_links(path) == {}


def test_example_channels_file_is_valid():
    path = Path(__file__).parents[1] / "examples" / "channels.example.json"
    assert set(load_channel_links(path)) == {"crypto:spot", "forex:gold"}


# --- Privacy helpers ----------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("1", True),
        ("12345678901234567890", True),
        ("", False),
        ("12a", False),
        ("1" * 21, False),
        ("-1", False),
    ],
)
def test_user_id_validation(value, ok):
    assert is_valid_user_id(value) is ok


@pytest.mark.parametrize(
    ("value", "ok"),
    [
        ("a@example.com", True),
        ("first.last+tag@sub.example.org", True),
        ("no-at.example.com", False),
        ("a@b", False),
        ("a b@example.com", False),
        ("<b>@example.com", False),
        ("a@" + "x" * 250 + ".com", False),
    ],
)
def test_email_validation(value, ok):
    assert is_valid_email(value) is ok


def test_masking():
    assert mask_email("alice@example.com") == "a***@example.com"
    assert mask_email("broken") == "***"
    assert mask_user_id("1000042") == "10***42"
    assert mask_user_id("123") == "***"
    assert anon(42) == anon("42") and "42" not in anon(42)
