"""Helpers that keep personal data out of logs and messages."""

from __future__ import annotations

import hashlib
import re

_USER_ID_RE = re.compile(r"^\d{1,20}$")
_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")


def is_valid_user_id(value: str) -> bool:
    return bool(_USER_ID_RE.match(value))


def is_valid_email(value: str) -> bool:
    return len(value) <= 254 and bool(_EMAIL_RE.match(value))


def anon(telegram_id: int | str) -> str:
    """Stable, non-reversible reference to a Telegram user for log correlation."""
    return "tg-" + hashlib.sha256(str(telegram_id).encode()).hexdigest()[:10]


def mask_email(email: str) -> str:
    """``alice@example.com`` -> ``a***@example.com``."""
    local, _, domain = email.partition("@")
    if not domain:
        return "***"
    return f"{local[:1]}***@{domain}"


def mask_user_id(user_id: str) -> str:
    """``1000042`` -> ``10***42``."""
    if len(user_id) <= 4:
        return "*" * len(user_id)
    return f"{user_id[:2]}***{user_id[-2:]}"
