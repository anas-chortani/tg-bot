"""REST subscription provider implementing the contract in docs/API_CONTRACT.md.

Reliability features: per-request timeout, bounded retries with exponential backoff
for transient failures (timeouts, connection errors, 429, 5xx), strict response
validation, and no leakage of credentials or personal data into logs.

This adapter is verified against mocked HTTP responses only. Connecting it to a
real backend requires that backend to implement the documented contract (or a
small adapter that translates to it).
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import requests

from src.models import (
    Subscription,
    SubscriptionStatus,
    Tier,
    VerificationOutcome,
    VerificationResult,
)

log = logging.getLogger(__name__)

VERIFY_PATH = "/v1/subscriptions/verify"
_RETRYABLE_STATUS = {429, 500, 502, 503, 504}


class InvalidResponse(ValueError):
    """The API answered, but not in the documented format."""


def parse_subscription(payload: Any) -> Subscription | None:
    """Validate the ``subscription`` object of a verify response."""
    if payload is None:
        return None
    if not isinstance(payload, dict):
        raise InvalidResponse("subscription must be an object or null")
    try:
        status = SubscriptionStatus(payload["status"])
        tier = Tier.parse(payload["tier"])
    except (KeyError, ValueError, TypeError) as exc:
        raise InvalidResponse(f"invalid subscription fields: {exc}") from exc

    expires_raw = payload.get("expires_at")
    expires_at = None
    if expires_raw is not None:
        if not isinstance(expires_raw, str):
            raise InvalidResponse("expires_at must be an ISO-8601 string or null")
        try:
            expires_at = datetime.fromisoformat(expires_raw.replace("Z", "+00:00"))
        except ValueError as exc:
            raise InvalidResponse("expires_at is not ISO-8601") from exc
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=UTC)
    return Subscription(tier, status, expires_at)


class HttpSubscriptionProvider:
    def __init__(
        self,
        base_url: str,
        api_token: str,
        timeout: float = 5.0,
        max_retries: int = 2,
        backoff: float = 0.5,
        session: requests.Session | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._url = base_url.rstrip("/") + VERIFY_PATH
        self._timeout = timeout
        self._max_retries = max_retries
        self._backoff = backoff
        self._sleep = sleep
        self._clock = clock
        self._session = session or requests.Session()
        self._session.headers.update(
            {
                "Authorization": f"Bearer {api_token}",
                "Accept": "application/json",
                "User-Agent": "tg-bot/1.0",
            }
        )

    def verify(self, user_id: str, email: str) -> VerificationResult:
        try:
            response = self._post({"user_id": user_id, "email": email.strip().lower()})
        except requests.RequestException as exc:
            log.error("Subscription API unreachable: %s", exc.__class__.__name__)
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)

        status = response.status_code
        if status in (401, 403):
            log.error("Subscription API rejected the bot's credentials (HTTP %s)", status)
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)
        if status == 422:
            return VerificationResult(VerificationOutcome.INVALID_CREDENTIALS)
        if status == 404:
            log.error("Subscription API endpoint not found (HTTP 404) - check API_BASE_URL")
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)
        if status != 200:
            log.error("Subscription API returned unexpected HTTP %s", status)
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)

        try:
            body = response.json()
            if not isinstance(body, dict) or not isinstance(body.get("verified"), bool):
                raise InvalidResponse("'verified' boolean is required")
            if not body["verified"]:
                return VerificationResult(VerificationOutcome.INVALID_CREDENTIALS)
            subscription = parse_subscription(body.get("subscription"))
        except (ValueError, InvalidResponse) as exc:
            log.error("Subscription API returned an invalid response: %s", exc)
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)

        return VerificationResult.from_subscription(subscription, self._clock())

    def _post(self, payload: dict[str, str]) -> requests.Response:
        """POST with bounded retries. Verification is read-only, so retrying is safe."""
        attempt = 0
        while True:
            try:
                response = self._session.post(self._url, json=payload, timeout=self._timeout)
                if response.status_code not in _RETRYABLE_STATUS:
                    return response
                reason = f"HTTP {response.status_code}"
            except (requests.Timeout, requests.ConnectionError) as exc:
                if attempt >= self._max_retries:
                    raise
                reason = exc.__class__.__name__
            else:
                if attempt >= self._max_retries:
                    return response
            attempt += 1
            delay = self._backoff * (2 ** (attempt - 1))
            log.warning(
                "Subscription API transient failure (%s), retry %d/%d in %.1fs",
                reason,
                attempt,
                self._max_retries,
                delay,
            )
            self._sleep(delay)
