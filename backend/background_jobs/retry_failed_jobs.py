"""Worker entrypoint and retry mechanism for failed background ingestion jobs."""

from __future__ import annotations

import asyncio
import logging
from uuid import UUID

from background_jobs.document_processing_job import process_document_job
from configuration.logging_config import configure_logging
from configuration.settings import get_settings
from database.postgres_connection import close_postgres_pool, execute_query, init_postgres_pool

logger = logging.getLogger(__name__)


async def retry_failed_jobs_once() -> int:
    """Find failed or pending processing jobs under max_attempts and re-execute them."""
    settings = get_settings()
    if not settings.supabase_db_url:
        return 0

    rows = await execute_query(
        """
        SELECT id, organization_id, document_id, attempts
        FROM processing_jobs
        WHERE status IN ('pending', 'failed') AND attempts < max_attempts
        ORDER BY created_at ASC
        LIMIT 10
        """
    )
    retried = 0
    for row in rows:
        backoff = min(10, 2 ** int(row.get("attempts") or 0))
        if int(row.get("attempts") or 0) > 0:
            await asyncio.sleep(backoff)
        await process_document_job(
            organization_id=UUID(str(row["organization_id"])),
            document_id=UUID(str(row["document_id"])),
            job_id=UUID(str(row["id"])),
            settings=settings,
        )
        retried += 1
    return retried


async def run_worker_loop(poll_interval_seconds: int = 10) -> None:
    """Standalone background worker loop for Render worker deployment."""
    settings = get_settings()
    configure_logging(settings.log_level)
    await init_postgres_pool(settings)
    logger.info("PROJECT ECHO background worker started (poll_interval=%ss).", poll_interval_seconds)
    try:
        while True:
            try:
                count = await retry_failed_jobs_once()
                if count:
                    logger.info("Processed %d queued/retried ingestion jobs.", count)
            except Exception as exc:
                logger.error("Worker iteration error: %s", exc)
            await asyncio.sleep(poll_interval_seconds)
    finally:
        await close_postgres_pool()


if __name__ == "__main__":
    asyncio.run(run_worker_loop())
