"""Typed, validated configuration loaded from environment variables / .env."""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parents[2]

_TOKEN_RE = re.compile(r"^\d{5,}:[A-Za-z0-9_-]{30,}$")
_BACKENDS = ("demo", "http")
_LOCAL_HOSTS = ("localhost", "127.0.0.1")


class ConfigError(ValueError):
    """Raised when configuration is missing or invalid. Never contains secret values."""


def _get(env: Mapping[str, str], name: str, default: str = "") -> str:
    value = env.get(name)
    return default if value is None or value.strip() == "" else value.strip()


def _int(env: Mapping[str, str], name: str, default: int, minimum: int = 0) -> int:
    raw = _get(env, name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


def _float(env: Mapping[str, str], name: str, default: float, minimum: float) -> float:
    raw = _get(env, name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number") from exc
    if value < minimum:
        raise ConfigError(f"{name} must be >= {minimum}")
    return value


def _https_url(name: str, value: str, allow_local_http: bool = False) -> str:
    parsed = urlparse(value)
    local = parsed.hostname in _LOCAL_HOSTS
    secure = parsed.scheme == "https" or (allow_local_http and local and parsed.scheme == "http")
    if secure and parsed.netloc:
        return value.rstrip("/")
    raise ConfigError(f"{name} must be an https:// URL")


@dataclass(frozen=True)
class Settings:
    bot_token: str = field(default="", repr=False)
    subscription_backend: str = "demo"
    api_base_url: str = ""
    api_token: str = field(default="", repr=False)
    api_timeout: float = 5.0
    api_max_retries: int = 2
    session_timeout: int = 3600
    max_failed_attempts: int = 5
    lockout_minutes: int = 15
    default_language: str = "en"
    log_level: str = "INFO"
    log_dir: Path = BASE_DIR / "logs"
    data_dir: Path = BASE_DIR / "data"
    channels_file: Path | None = None
    subscribe_url: str = "https://example.com/subscribe"
    support_url: str = "https://example.com/support"
    worker_threads: int = 4

    @property
    def demo_mode(self) -> bool:
        return self.subscription_backend == "demo"

    def require_token(self) -> str:
        """Return the bot token or raise a ConfigError that does not leak the value."""
        if not self.bot_token:
            raise ConfigError("BOT_TOKEN is not set. Copy .env.example to .env and add your token.")
        if not _TOKEN_RE.match(self.bot_token):
            raise ConfigError("BOT_TOKEN does not look like a Telegram bot token.")
        return self.bot_token

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, dotenv: bool = True) -> Settings:
        if env is None:
            if dotenv:
                load_dotenv(BASE_DIR / ".env")
            env = os.environ

        backend = _get(env, "SUBSCRIPTION_BACKEND", "demo").lower()
        if backend not in _BACKENDS:
            raise ConfigError(f"SUBSCRIPTION_BACKEND must be one of: {', '.join(_BACKENDS)}")

        api_base_url = _get(env, "API_BASE_URL")
        api_token = _get(env, "API_TOKEN")
        if backend == "http":
            if not api_base_url:
                raise ConfigError("API_BASE_URL is required when SUBSCRIPTION_BACKEND=http")
            api_base_url = _https_url("API_BASE_URL", api_base_url, allow_local_http=True)
            if not api_token:
                raise ConfigError("API_TOKEN is required when SUBSCRIPTION_BACKEND=http")

        log_level = _get(env, "LOG_LEVEL", "INFO").upper()
        if log_level not in logging.getLevelNamesMapping():
            raise ConfigError("LOG_LEVEL must be a standard logging level name")

        channels = _get(env, "CHANNELS_FILE")
        channels_file = None
        if channels:
            channels_file = Path(channels)
            if not channels_file.is_absolute():
                channels_file = BASE_DIR / channels_file

        return cls(
            bot_token=_get(env, "BOT_TOKEN"),
            subscription_backend=backend,
            api_base_url=api_base_url,
            api_token=api_token,
            api_timeout=_float(env, "API_TIMEOUT", 5.0, minimum=0.5),
            api_max_retries=_int(env, "API_MAX_RETRIES", 2, minimum=0),
            session_timeout=_int(env, "SESSION_TIMEOUT", 3600, minimum=60),
            max_failed_attempts=_int(env, "MAX_FAILED_ATTEMPTS", 5, minimum=1),
            lockout_minutes=_int(env, "LOCKOUT_MINUTES", 15, minimum=1),
            default_language=_get(env, "DEFAULT_LANGUAGE", "en").lower(),
            log_level=log_level,
            channels_file=channels_file,
            subscribe_url=_https_url(
                "SUBSCRIBE_URL", _get(env, "SUBSCRIBE_URL", cls.subscribe_url)
            ),
            support_url=_https_url("SUPPORT_URL", _get(env, "SUPPORT_URL", cls.support_url)),
            worker_threads=_int(env, "WORKER_THREADS", 4, minimum=1),
        )
