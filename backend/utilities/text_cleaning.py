"""Text normalization and heading-aware cleaning utilities."""

from __future__ import annotations

import re
import unicodedata


def clean_extracted_text(raw_text: str) -> str:
    """Normalize whitespace, unicode artifacts, and broken hyphenation without losing structure."""
    if not raw_text:
        return ""
    text = unicodedata.normalize("NFKC", raw_text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def normalize_identifier(value: str) -> str:
    """Normalize an entity name into a canonical lowercase key."""
    cleaned = re.sub(r"[^a-zA-Z0-9\s\-_.]", "", value or "")
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def estimate_token_count(text: str) -> int:
    """Lightweight deterministic token estimator (~4 chars/token)."""
    if not text:
        return 0
    return max(1, len(text) // 4)
