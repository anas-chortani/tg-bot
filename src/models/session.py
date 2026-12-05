"""Per-user conversation/session state."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from src.models.subscription import Subscription


class AuthState(StrEnum):
    IDLE = "idle"
    AWAITING_USER_ID = "awaiting_user_id"
    AWAITING_EMAIL = "awaiting_email"
    AUTHENTICATED = "authenticated"


@dataclass
class Session:
    telegram_id: int
    state: AuthState = AuthState.IDLE
    pending_user_id: str | None = None
    user_id: str | None = None
    email: str | None = None
    subscription: Subscription | None = None
    last_activity: float = 0.0
    failed_attempts: int = 0
    locked_until: float = 0.0

    def clear_credentials(self) -> None:
        """Forget everything except brute-force counters."""
        self.state = AuthState.IDLE
        self.pending_user_id = None
        self.user_id = None
        self.email = None
        self.subscription = None
