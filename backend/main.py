"""PROJECT ECHO FastAPI application entrypoint (Backend-Only, Adaption-First)."""

from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware

from ai_models.adaption_model import AdaptionProviderError

from api import (
    adaption_routes,
    chat_routes,
    conflict_routes,
    decision_routes,
    discovery_routes,
    document_routes,
    evaluation_routes,
    graph_routes,
    health_routes,
    memory_routes,
    notification_routes,
    portal_routes,
    search_routes,
)
from configuration.logging_config import configure_logging
from configuration.security import limiter
from configuration.settings import get_settings
from database.postgres_connection import close_postgres_pool, init_postgres_pool

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    summary = settings.validate_runtime_configuration()
    logger.info("PROJECT ECHO starting up: %s", summary)
    await init_postgres_pool(settings)
    try:
        yield
    finally:
        await close_postgres_pool()
        logger.info("PROJECT ECHO shutdown complete.")


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Organizational Memory Intelligence System with Adaption-First AI Inference & Forgotten Knowledge Discovery.",
        lifespan=lifespan,
    )
    app.state.limiter = limiter
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "x-organization-id"],
    )
    app.add_middleware(SlowAPIMiddleware)

    @app.exception_handler(HTTPException)
    async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
        msg = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail, "error": msg},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        parts: list[str] = []
        for err in errors[:3]:
            loc = ".".join(str(x) for x in err.get("loc", []) if x != "body")
            msg = str(err.get("msg") or "Invalid input")
            parts.append(f"{loc}: {msg}" if loc else msg)
        summary_msg = "; ".join(parts) or "Validation error."
        return JSONResponse(
            status_code=422,
            content={"detail": errors, "error": summary_msg},
        )

    @app.exception_handler(RateLimitExceeded)
    async def rate_limit_handler(_: Request, __: RateLimitExceeded) -> JSONResponse:
        return JSONResponse(status_code=429, content={"detail": "Rate limit exceeded. Please retry later.", "error": "Rate limit exceeded. Please retry later."})

    @app.exception_handler(AdaptionProviderError)
    async def adaption_provider_handler(_: Request, exc: AdaptionProviderError) -> JSONResponse:
        msg = str(exc) or "AI provider temporarily unavailable."
        return JSONResponse(status_code=exc.status_code, content={"detail": msg, "error": msg})

    @app.exception_handler(Exception)
    async def safe_unhandled_exception(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"detail": "Internal server error.", "error": "Internal server error."})

    app.include_router(portal_routes.router, prefix="/api")

    prefix = settings.api_v1_prefix
    for route_module in (
        health_routes,
        document_routes,
        chat_routes,
        search_routes,
        decision_routes,
        memory_routes,
        graph_routes,
        discovery_routes,
        conflict_routes,
        notification_routes,
        adaption_routes,
        evaluation_routes,
    ):
        app.include_router(route_module.router, prefix=prefix)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "docs": "/docs",
            "health": f"{prefix}/health",
        }

    return app


app = create_app()
