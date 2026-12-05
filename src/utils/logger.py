"""Logging configuration: console + daily rotating file."""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"

# Telegram request URLs embed the bot token ("/bot<id>:<secret>/sendMessage") and the chat ID.
# Network errors from requests/urllib3 echo those URLs, including inside tracebacks.
_TOKEN_RE = re.compile(r"\d{5,}(?::|%3A)[A-Za-z0-9_-]{30,}", re.IGNORECASE)
_CHAT_ID_RE = re.compile(r"(\"?chat_id\"?\s*[=:]\s*)-?\d+")


def redact(text: str) -> str:
    """Remove bot tokens and chat IDs from a log line."""
    return _CHAT_ID_RE.sub(r"\1<redacted>", _TOKEN_RE.sub("<redacted-token>", text))


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts secrets from the message and any traceback."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging(level: str = "INFO", log_dir: Path | None = None) -> None:
    root = logging.getLogger()
    root.setLevel(level)
    for handler in list(root.handlers):
        root.removeHandler(handler)

    formatter = RedactingFormatter(FORMAT, datefmt="%Y-%m-%d %H:%M:%S")
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(formatter)
    root.addHandler(console)

    if log_dir is not None:
        log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = TimedRotatingFileHandler(
            log_dir / "tg-bot.log", when="midnight", backupCount=14, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)

    # pyTelegramBotAPI and urllib3 are chatty at INFO/DEBUG and may echo request details.
    logging.getLogger("TeleBot").setLevel(max(logging.WARNING, root.level))
    logging.getLogger("urllib3").setLevel(logging.WARNING)
