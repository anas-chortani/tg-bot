"""Subscription provider interface and the demonstration (mock) implementation."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Protocol

from src.models import (
    Subscription,
    SubscriptionStatus,
    Tier,
    VerificationOutcome,
    VerificationResult,
)


class SubscriptionProvider(Protocol):
    """Verifies a (user ID, email) pair and reports the user's subscription."""

    def verify(self, user_id: str, email: str) -> VerificationResult: ...


@dataclass(frozen=True)
class DemoAccount:
    user_id: str
    email: str
    tier: Tier | None
    status: SubscriptionStatus = SubscriptionStatus.ACTIVE
    expires_in_days: int | None = 30
    simulate_outage: bool = False


# Fictional accounts. example.com is reserved for documentation (RFC 2606).
DEMO_ACCOUNTS: tuple[DemoAccount, ...] = (
    DemoAccount("100001", "basic.demo@example.com", Tier.BASIC),
    DemoAccount("100002", "pro.demo@example.com", Tier.PRO),
    DemoAccount("100003", "premium.demo@example.com", Tier.PREMIUM, expires_in_days=None),
    DemoAccount("100004", "expired.demo@example.com", Tier.PRO, expires_in_days=-3),
    DemoAccount(
        "100005", "inactive.demo@example.com", Tier.BASIC, status=SubscriptionStatus.INACTIVE
    ),
    DemoAccount("100006", "nosub.demo@example.com", None),
    DemoAccount("100099", "outage.demo@example.com", None, simulate_outage=True),
)


class DemoSubscriptionProvider:
    """In-memory provider with fictional accounts. DEMONSTRATION ONLY — not a real backend."""

    def __init__(
        self,
        accounts: tuple[DemoAccount, ...] = DEMO_ACCOUNTS,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._accounts = {a.user_id: a for a in accounts}
        self._clock = clock

    def verify(self, user_id: str, email: str) -> VerificationResult:
        account = self._accounts.get(user_id)
        if account is None or account.email != email.strip().lower():
            return VerificationResult(VerificationOutcome.INVALID_CREDENTIALS)
        if account.simulate_outage:
            return VerificationResult(VerificationOutcome.SERVICE_UNAVAILABLE)
        if account.tier is None:
            return VerificationResult(VerificationOutcome.NO_SUBSCRIPTION)

        now = self._clock()
        expires_at = (
            None
            if account.expires_in_days is None
            else (now + timedelta(days=account.expires_in_days)).replace(microsecond=0)
        )
        status = account.status
        if status is SubscriptionStatus.ACTIVE and expires_at is not None and expires_at <= now:
            status = SubscriptionStatus.EXPIRED
        subscription = Subscription(account.tier, status, expires_at)
        return VerificationResult.from_subscription(subscription, now)
