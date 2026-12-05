"""Tests for Supabase & PostgreSQL connectivity and storage health checks."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from configuration.settings import Settings
from database.postgres_connection import check_postgres_health
from database.supabase_connection import check_supabase_health


def test_supabase_health_reports_unconfigured_cleanly() -> None:
    cfg = Settings(environment="test", supabase_url=None, supabase_secret_key=None)
    res = check_supabase_health(cfg)
    assert res["connected"] is False
    assert res["configured"] is False


def test_supabase_health_with_mocked_storage_bucket() -> None:
    cfg = Settings(
        environment="test",
        supabase_url="https://example.supabase.co",
        supabase_secret_key="secret",
        supabase_storage_bucket="organizational-documents",
    )
    mock_client = MagicMock()
    mock_client.storage.list_buckets.return_value = [{"name": "organizational-documents"}]
    with patch("database.supabase_connection.get_supabase_client", return_value=mock_client):
        res = check_supabase_health(cfg)
    assert res["connected"] is True
    assert res["bucket_configured"] is True


async def test_postgres_health_unconfigured() -> None:
    cfg = Settings(environment="test", supabase_db_url=None)
    res = await check_postgres_health(cfg)
    assert res["connected"] is False
    assert res["pgvector_enabled"] is False
