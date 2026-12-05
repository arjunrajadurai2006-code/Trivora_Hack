"""Cryptographic file and content hashing helpers for deduplication."""

from __future__ import annotations

import hashlib


def compute_sha256_bytes(data: bytes) -> str:
    """Compute SHA-256 hex digest for uploaded file bytes."""
    return hashlib.sha256(data).hexdigest()


def compute_sha256_text(text: str) -> str:
    """Compute SHA-256 hex digest for normalized text strings."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
