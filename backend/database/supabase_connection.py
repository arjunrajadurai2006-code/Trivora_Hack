"""Supabase Python SDK connection manager for Auth, Storage, and PostgREST."""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from supabase import Client, create_client

from configuration.settings import Settings, get_settings

logger = logging.getLogger(__name__)


@lru_cache(maxsize=2)
def _build_supabase_client(url: str, key: str) -> Client:
    return create_client(url, key)


def get_supabase_client(settings: Settings | None = None) -> Client | None:
    """Return server-side Supabase client using secret/service key if configured."""
    cfg = settings or get_settings()
    if not cfg.supabase_url or not cfg.supabase_secret_key:
        return None
    try:
        return _build_supabase_client(cfg.supabase_url, cfg.supabase_secret_key)
    except Exception as exc:
        logger.error("Failed to initialize Supabase client: %s", type(exc).__name__)
        return None


def get_supabase_public_client(settings: Settings | None = None) -> Client | None:
    """Return publishable-key Supabase client for user-facing auth verification."""
    cfg = settings or get_settings()
    if not cfg.supabase_url or not cfg.supabase_publishable_key:
        return None
    try:
        return _build_supabase_client(cfg.supabase_url, cfg.supabase_publishable_key)
    except Exception as exc:
        logger.error("Failed to initialize Supabase public client: %s", type(exc).__name__)
        return None


def check_supabase_health(settings: Settings | None = None) -> dict[str, Any]:
    """Verify Supabase SDK configuration and storage/auth reachability."""
    cfg = settings or get_settings()
    client = get_supabase_client(cfg)
    if client is None:
        return {
            "connected": False,
            "configured": False,
            "reason": "SUPABASE_URL or SUPABASE_SECRET_KEY is not configured.",
        }
    try:
        buckets = client.storage.list_buckets()
        bucket_names = [getattr(b, "name", b.get("name") if isinstance(b, dict) else str(b)) for b in (buckets or [])]
        return {
            "connected": True,
            "configured": True,
            "bucket_configured": cfg.supabase_storage_bucket in bucket_names,
            "bucket_name": cfg.supabase_storage_bucket,
        }
    except Exception as exc:
        return {
            "connected": False,
            "configured": True,
            "reason": f"Supabase connectivity check failed: {type(exc).__name__}",
        }
