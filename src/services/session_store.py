"""Thread-safe in-memory session store with inactivity timeout and brute-force lockout."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from enum import StrEnum

from src.models import AuthState, Session


class AccessDenied(StrEnum):
    NOT_SIGNED_IN = "not_signed_in"
    SESSION_EXPIRED = "session_expired"
    SUBSCRIPTION_EXPIRED = "subscription_expired"


class SessionStore:
    def __init__(
        self,
        timeout_seconds: int = 3600,
        max_failed_attempts: int = 5,
        lockout_seconds: int = 900,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._sessions: dict[int, Session] = {}
        self._lock = threading.RLock()
        self._timeout = timeout_seconds
        self._max_failed = max_failed_attempts
        self._lockout = lockout_seconds
        self._clock = clock

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def get(self, telegram_id: int) -> Session:
        with self._lock:
            session = self._sessions.get(telegram_id)
            if session is None:
                session = Session(telegram_id=telegram_id, last_activity=self._clock())
                self._sessions[telegram_id] = session
            return session

    def check_access(self, telegram_id: int) -> AccessDenied | None:
        """Return None if the user may see protected content, otherwise the reason.

        A successful check refreshes the inactivity timer.
        """
        with self._lock:
            session = self.get(telegram_id)
            now = self._clock()
            if session.state is not AuthState.AUTHENTICATED:
                return AccessDenied.NOT_SIGNED_IN
            if now - session.last_activity > self._timeout:
                session.clear_credentials()
                return AccessDenied.SESSION_EXPIRED
            subscription = session.subscription
            if subscription is None or not subscription.is_active(datetime.fromtimestamp(now, UTC)):
                session.clear_credentials()
                return AccessDenied.SUBSCRIPTION_EXPIRED
            session.last_activity = now
            return None

    def is_authenticated(self, telegram_id: int) -> bool:
        return self.check_access(telegram_id) is None

    def touch(self, telegram_id: int) -> None:
        with self._lock:
            self.get(telegram_id).last_activity = self._clock()

    def lockout_remaining(self, telegram_id: int) -> int:
        """Seconds until the user may try again (0 if not locked)."""
        with self._lock:
            remaining = self.get(telegram_id).locked_until - self._clock()
            return max(0, int(remaining + 0.999))

    def register_failure(self, telegram_id: int) -> bool:
        """Count a failed credential check. Returns True if the user is now locked out."""
        with self._lock:
            session = self.get(telegram_id)
            session.failed_attempts += 1
            if session.failed_attempts >= self._max_failed:
                session.failed_attempts = 0
                session.locked_until = self._clock() + self._lockout
                return True
            return False

    def reset(self, telegram_id: int) -> None:
        with self._lock:
            self.get(telegram_id).clear_credentials()
