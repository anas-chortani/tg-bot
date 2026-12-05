"""HTTP subscription adapter, tested against mocked HTTP responses (no real backend)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime

import pytest
import requests
import responses

from src.models import SubscriptionStatus, Tier, VerificationOutcome
from src.services.http_provider import VERIFY_PATH, HttpSubscriptionProvider, parse_subscription

BASE = "https://api.example.com"
URL = BASE + VERIFY_PATH
NOW = datetime(2030, 1, 1, tzinfo=UTC)


def make(sleeps=None, **kwargs):
    sleeps = [] if sleeps is None else sleeps
    return HttpSubscriptionProvider(
        BASE + "/", "secret-token", sleep=sleeps.append, clock=lambda: NOW, **kwargs
    )


def ok_body(status="active", tier="pro", expires_at="2030-06-01T00:00:00Z"):
    return {
        "verified": True,
        "subscription": {"status": status, "tier": tier, "expires_at": expires_at},
    }


@responses.activate
def test_verified_active_subscription_and_request_shape():
    responses.post(URL, json=ok_body())
    result = make().verify("100", "  Alice@Example.com ")
    assert result.outcome is VerificationOutcome.VERIFIED
    assert result.subscription.tier is Tier.PRO
    assert result.subscription.expires_at == datetime(2030, 6, 1, tzinfo=UTC)

    request = responses.calls[0].request
    assert request.headers["Authorization"] == "Bearer secret-token"
    assert json.loads(request.body) == {"user_id": "100", "email": "alice@example.com"}


@responses.activate
def test_never_expiring_subscription():
    responses.post(URL, json=ok_body(tier="premium", expires_at=None))
    result = make().verify("1", "a@example.com")
    assert result.ok and result.subscription.expires_at is None


@responses.activate
@pytest.mark.parametrize(
    ("body", "status", "expected"),
    [
        ({"verified": False}, 200, VerificationOutcome.INVALID_CREDENTIALS),
        ({"verified": True, "subscription": None}, 200, VerificationOutcome.NO_SUBSCRIPTION),
        (ok_body(status="expired"), 200, VerificationOutcome.EXPIRED),
        (ok_body(expires_at="2029-12-31T23:59:59+00:00"), 200, VerificationOutcome.EXPIRED),
        (ok_body(status="inactive"), 200, VerificationOutcome.INACTIVE),
        ({"error": "bad input"}, 422, VerificationOutcome.INVALID_CREDENTIALS),
        ({}, 401, VerificationOutcome.SERVICE_UNAVAILABLE),
        ({}, 403, VerificationOutcome.SERVICE_UNAVAILABLE),
        ({}, 404, VerificationOutcome.SERVICE_UNAVAILABLE),
        ({}, 418, VerificationOutcome.SERVICE_UNAVAILABLE),
    ],
)
def test_status_and_body_mapping(body, status, expected):
    responses.post(URL, json=body, status=status)
    assert make().verify("1", "a@example.com").outcome is expected


@responses.activate
@pytest.mark.parametrize(
    "body",
    [
        [],
        {"verified": "yes"},
        {"verified": True, "subscription": "pro"},
        {"verified": True, "subscription": {"status": "active"}},
        ok_body(tier="gold"),
        ok_body(status="paused"),
        ok_body(expires_at=12345),
        ok_body(expires_at="next tuesday"),
    ],
)
def test_invalid_payloads_fail_safe(body, caplog):
    responses.post(URL, json=body)
    with caplog.at_level(logging.ERROR):
        result = make().verify("1", "a@example.com")
    assert result.outcome is VerificationOutcome.SERVICE_UNAVAILABLE
    assert "invalid response" in caplog.text


@responses.activate
def test_non_json_body_fails_safe():
    responses.post(URL, body="<html>oops</html>", status=200)
    assert make().verify("1", "a@example.com").outcome is VerificationOutcome.SERVICE_UNAVAILABLE


@responses.activate
def test_transient_5xx_is_retried_with_backoff():
    responses.post(URL, status=503)
    responses.post(URL, status=502)
    responses.post(URL, json=ok_body())
    sleeps: list[float] = []
    result = make(sleeps, max_retries=2, backoff=0.5).verify("1", "a@example.com")
    assert result.ok
    assert sleeps == [0.5, 1.0]
    assert len(responses.calls) == 3


@responses.activate
def test_retries_are_bounded():
    responses.post(URL, status=500)
    sleeps: list[float] = []
    result = make(sleeps, max_retries=2).verify("1", "a@example.com")
    assert result.outcome is VerificationOutcome.SERVICE_UNAVAILABLE
    assert len(responses.calls) == 3


@responses.activate
def test_rate_limit_is_retried():
    responses.post(URL, status=429)
    responses.post(URL, json=ok_body())
    assert make().verify("1", "a@example.com").ok


@responses.activate
def test_timeout_then_success():
    responses.post(URL, body=requests.Timeout())
    responses.post(URL, json=ok_body())
    assert make().verify("1", "a@example.com").ok


@responses.activate
def test_persistent_connection_errors_fail_safe(caplog):
    responses.post(URL, body=requests.ConnectionError("refused"))
    with caplog.at_level(logging.WARNING):
        result = make(max_retries=1).verify("1", "a@example.com")
    assert result.outcome is VerificationOutcome.SERVICE_UNAVAILABLE
    assert len(responses.calls) == 2


@responses.activate
def test_client_errors_are_not_retried():
    responses.post(URL, status=401)
    make().verify("1", "a@example.com")
    assert len(responses.calls) == 1


@responses.activate
def test_secrets_and_personal_data_never_logged(caplog):
    responses.post(URL, status=500)
    responses.post(URL, body=requests.ConnectionError("https://api.example.com secret-token"))
    with caplog.at_level(logging.DEBUG):
        make(max_retries=1).verify("1", "alice@example.com")
    assert "secret-token" not in caplog.text
    assert "alice" not in caplog.text


def test_timeout_is_passed_to_requests():
    seen = {}

    class Session(requests.Session):
        def post(self, url, **kwargs):
            seen.update(kwargs)
            raise requests.Timeout()

    provider = HttpSubscriptionProvider(BASE, "t", timeout=2.5, max_retries=0, session=Session())
    assert provider.verify("1", "a@example.com").outcome is VerificationOutcome.SERVICE_UNAVAILABLE
    assert seen["timeout"] == 2.5


def test_parse_subscription_accepts_naive_timestamps_as_utc():
    sub = parse_subscription(
        {"status": "active", "tier": "Basic", "expires_at": "2030-01-01T00:00:00"}
    )
    assert sub.status is SubscriptionStatus.ACTIVE
    assert sub.expires_at.tzinfo is UTC
