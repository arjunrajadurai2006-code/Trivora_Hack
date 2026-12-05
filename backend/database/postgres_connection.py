"""PostgreSQL connection pooling (psycopg3) with PgBouncer & RLS tenant support."""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Sequence

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from configuration.settings import Settings, get_settings

logger = logging.getLogger(__name__)

_pool: AsyncConnectionPool | None = None


async def init_postgres_pool(settings: Settings | None = None) -> AsyncConnectionPool | None:
    """Initialize async psycopg3 connection pool safely (PgBouncer compatible)."""
    global _pool
    cfg = settings or get_settings()
    if not cfg.supabase_db_url:
        logger.warning("SUPABASE_DB_URL is not set; PostgreSQL pool not initialized.")
        return None

    if _pool is None:
        _pool = AsyncConnectionPool(
            conninfo=cfg.supabase_db_url,
            min_size=1,
            max_size=cfg.database_pool_size,
            kwargs={
                "row_factory": dict_row,
                "prepare_threshold": None,  # Required for Supabase PgBouncer transaction pooler (port 6543)
                "connect_timeout": 10,
            },
            open=False,
        )
        await _pool.open()
    return _pool


async def close_postgres_pool() -> None:
    """Close the global PostgreSQL connection pool gracefully."""
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


@asynccontextmanager
async def get_db_connection(
    organization_id: str | None = None,
    settings: Settings | None = None,
) -> AsyncIterator[Any]:
    """Yield an async connection, optionally binding RLS organization context."""
    pool = _pool or await init_postgres_pool(settings)
    if pool is None:
        raise RuntimeError("PostgreSQL database connection is not configured (SUPABASE_DB_URL missing).")
    async with pool.connection(timeout=10.0) as conn:
        if organization_id:
            async with conn.transaction():
                await conn.execute(
                    "SELECT set_config('app.current_organization_id', %s, true)",
                    (str(organization_id),),
                )
                yield conn
        else:
            yield conn


async def execute_query(
    sql: str,
    params: Sequence[Any] | None = None,
    *,
    organization_id: str | None = None,
    settings: Settings | None = None,
) -> list[dict[str, Any]]:
    """Execute a SELECT / RETURNING query and return dictionary rows."""
    cfg = settings or get_settings()
    if not cfg.supabase_db_url:
        raise RuntimeError("SUPABASE_DB_URL is not configured.")
    async with get_db_connection(organization_id=organization_id, settings=cfg) as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql, params or ())
            if cur.description is None:
                return []
            rows = await cur.fetchall()
            return [dict(r) for r in rows]


async def execute_statement(
    sql: str,
    params: Sequence[Any] | None = None,
    *,
    organization_id: str | None = None,
    settings: Settings | None = None,
) -> int:
    """Execute an INSERT/UPDATE/DELETE statement and return affected row count."""
    cfg = settings or get_settings()
    if not cfg.supabase_db_url:
        raise RuntimeError("SUPABASE_DB_URL is not configured.")
    async with get_db_connection(organization_id=organization_id, settings=cfg) as conn:
        async with conn.cursor() as cur:
            await cur.execute(sql, params or ())
            return cur.rowcount


async def check_postgres_health(settings: Settings | None = None) -> dict[str, Any]:
    """Verify PostgreSQL connectivity and pgvector extension presence."""
    cfg = settings or get_settings()
    if not cfg.supabase_db_url:
        return {
            "connected": False,
            "configured": False,
            "pgvector_enabled": False,
            "reason": "SUPABASE_DB_URL is not configured.",
        }
    try:
        rows = await execute_query(
            "SELECT 1 AS ok, EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'vector') AS has_vector",
            settings=cfg,
        )
        row = rows[0] if rows else {}
        return {
            "connected": True,
            "configured": True,
            "pgvector_enabled": bool(row.get("has_vector", False)),
        }
    except Exception as exc:
        return {
            "connected": False,
            "configured": True,
            "pgvector_enabled": False,
            "reason": f"Database check failed: {type(exc).__name__}: {exc}",
        }
