"""Structured logging configuration with automatic secret redaction."""

from __future__ import annotations

import logging
import re
import sys

_SECRET_PATTERNS = [
    re.compile(r"(pt_live_[A-Za-z0-9_\-]+)"),
    re.compile(r"(sb_secret_[A-Za-z0-9_\-]+)"),
    re.compile(r"(AIza[0-9A-Za-z\-_]{20,})"),
    re.compile(r"(Bearer\s+[A-Za-z0-9\.\-_]+)", re.IGNORECASE),
    re.compile(r"(postgres(?:ql)?://[^:\s]+:)([^@\s]+)(@)", re.IGNORECASE),
]


class SecretRedactionFilter(logging.Filter):
    """Redact API keys, bearer tokens, and DB passwords from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = redact_secrets(msg)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


def redact_secrets(text: str) -> str:
    """Replace sensitive credential patterns in text with [REDACTED]."""
    result = text
    for idx, pattern in enumerate(_SECRET_PATTERNS):
        if idx == 4:
            result = pattern.sub(r"\1[REDACTED]\3", result)
        else:
            result = pattern.sub("[REDACTED]", result)
    return result


def configure_logging(level: str = "INFO") -> None:
    """Configure application logging with secret redaction."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(numeric_level)

    if not root.handlers:
        handler = logging.StreamHandler(sys.stdout)
        formatter = logging.Formatter(
            fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%dT%H:%M:%S",
        )
        handler.setFormatter(formatter)
        handler.addFilter(SecretRedactionFilter())
        root.addHandler(handler)
    else:
        for handler in root.handlers:
            handler.addFilter(SecretRedactionFilter())
