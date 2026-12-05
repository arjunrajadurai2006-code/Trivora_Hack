"""Timezone-aware date and age helpers."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Return current UTC datetime."""
    return datetime.now(timezone.utc)


def parse_iso_datetime(value: str | datetime | None) -> datetime | None:
    """Parse ISO-8601 strings safely into UTC-aware datetime objects."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def days_since(dt: datetime | None, reference: datetime | None = None) -> int | None:
    """Return elapsed days since a historical date."""
    if dt is None:
        return None
    ref = reference or utc_now()
    dt_utc = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    ref_utc = ref if ref.tzinfo else ref.replace(tzinfo=timezone.utc)
    return max(0, (ref_utc - dt_utc).days)
