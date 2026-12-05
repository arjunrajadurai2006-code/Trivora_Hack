"""Standardized API response and pagination helpers."""

from __future__ import annotations

from typing import Any


def success_response(data: Any, message: str | None = None, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return consistent JSON envelope for API responses."""
    payload: dict[str, Any] = {"status": "ok", "data": data}
    if message:
        payload["message"] = message
    if meta is not None:
        payload["meta"] = meta
    return payload


def paginated_response(items: list[Any], total: int, limit: int, offset: int) -> dict[str, Any]:
    """Return consistent paginated JSON payload."""
    return {
        "status": "ok",
        "data": items,
        "meta": {
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(items)) < total,
        },
    }
