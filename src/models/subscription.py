"""Subscription domain model and verification results."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from enum import IntEnum, StrEnum


class Tier(IntEnum):
    """Subscription tiers, ordered from lowest to highest access level."""

    BASIC = 1
    PRO = 2
    PREMIUM = 3

    @classmethod
    def parse(cls, value: str) -> Tier:
        """Parse a tier name such as ``"pro"`` (case-insensitive)."""
        try:
            return cls[value.strip().upper()]
        except (KeyError, AttributeError) as exc:
            raise ValueError(f"Unknown tier: {value!r}") from exc

    @property
    def key(self) -> str:
        return self.name.lower()


class SubscriptionStatus(StrEnum):
    ACTIVE = "active"
    EXPIRED = "expired"
    INACTIVE = "inactive"


@dataclass(frozen=True)
class Subscription:
    """A user's subscription as reported by a subscription provider."""

    tier: Tier
    status: SubscriptionStatus
    expires_at: datetime | None = None

    def __post_init__(self) -> None:
        if self.expires_at is not None and self.expires_at.tzinfo is None:
            raise ValueError("expires_at must be timezone-aware")

    def is_active(self, now: datetime | None = None) -> bool:
        """True when the status is active and the expiry date (if any) is in the future."""
        if self.status is not SubscriptionStatus.ACTIVE:
            return False
        if self.expires_at is None:
            return True
        return (now or datetime.now(UTC)) < self.expires_at


class VerificationOutcome(StrEnum):
    VERIFIED = "verified"
    INVALID_CREDENTIALS = "invalid_credentials"
    NO_SUBSCRIPTION = "no_subscription"
    EXPIRED = "expired"
    INACTIVE = "inactive"
    SERVICE_UNAVAILABLE = "service_unavailable"


@dataclass(frozen=True)
class VerificationResult:
    outcome: VerificationOutcome
    subscription: Subscription | None = None

    @property
    def ok(self) -> bool:
        return self.outcome is VerificationOutcome.VERIFIED

    @classmethod
    def from_subscription(
        cls, subscription: Subscription | None, now: datetime | None = None
    ) -> VerificationResult:
        """Map a subscription (credentials already matched) to a verification result."""
        if subscription is None:
            return cls(VerificationOutcome.NO_SUBSCRIPTION)
        if subscription.status is SubscriptionStatus.INACTIVE:
            return cls(VerificationOutcome.INACTIVE, subscription)
        if not subscription.is_active(now):
            return cls(VerificationOutcome.EXPIRED, subscription)
        return cls(VerificationOutcome.VERIFIED, subscription)
