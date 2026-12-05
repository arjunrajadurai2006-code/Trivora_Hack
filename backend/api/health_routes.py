"""Health check endpoints for API, database, storage, AI models, queue, and Adaption."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ai_models.ai_model_router import AIModelRouter
from configuration.settings import Settings, get_settings
from database.postgres_connection import check_postgres_health, execute_query
from database.supabase_connection import check_supabase_health
from services.adaption_service import AdaptionPlatformService

router = APIRouter(prefix="/health", tags=["Health"])


@router.get("")
async def health_root(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "version": settings.app_version,
        "environment": settings.environment,
        "primary_ai_provider": settings.ai_primary_provider,
        "primary_ai_model": settings.adaption_model,
    }


@router.get("/database")
async def health_database(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return await check_postgres_health(settings)


@router.get("/storage")
async def health_storage(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    return check_supabase_health(settings)


@router.get("/models")
async def health_models(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    model_router = AIModelRouter(settings)
    return await model_router.check_all_models_health()


@router.get("/queue")
async def health_queue(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    if not settings.supabase_db_url:
        return {"status": "degraded", "worker_mode": "in_process_async", "pending_jobs": 0, "failed_jobs": 0}
    try:
        rows = await execute_query(
            """
            SELECT
                COUNT(*) FILTER (WHERE status = 'pending') AS pending_jobs,
                COUNT(*) FILTER (WHERE status = 'processing') AS processing_jobs,
                COUNT(*) FILTER (WHERE status = 'failed') AS failed_jobs
            FROM processing_jobs
            """,
            settings=settings,
        )
        counts = rows[0] if rows else {}
        return {
            "status": "ok",
            "worker_mode": "redis_celery" if settings.redis_url else "lightweight_python_worker",
            "pending_jobs": int(counts.get("pending_jobs") or 0),
            "processing_jobs": int(counts.get("processing_jobs") or 0),
            "failed_jobs": int(counts.get("failed_jobs") or 0),
        }
    except Exception as exc:
        return {"status": "error", "reason": type(exc).__name__}


@router.get("/adaption")
async def health_adaption(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    return service.health_check()
