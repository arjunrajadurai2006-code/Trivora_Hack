"""Application settings and startup validation for PROJECT ECHO."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    """Environment-driven settings with Adaption Labs as primary AI provider."""

    model_config = SettingsConfigDict(
        env_file=(str(BACKEND_DIR / ".env"), str(PROJECT_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "PROJECT ECHO - Organizational Memory Intelligence System"
    app_version: str = "1.0.0"
    api_v1_prefix: str = "/api/v1"
    environment: Literal["development", "test", "staging", "production"] = "development"
    log_level: str = "INFO"
    request_timeout_seconds: int = Field(default=45, ge=5, le=300)
    rate_limit_per_minute: int = Field(default=60, ge=1)

    # Primary AI Platform: Adaption Labs
    ai_primary_provider: Literal["adaption", "ollama", "gemini"] = "adaption"
    ai_allow_fallback: bool = False
    adaption_api_key: str | None = None
    adaption_model: str = "deepseek-v4-flash"
    adaption_base_url: str = "https://api.prod.adaptionlabs.ai"
    adaption_auto_training_enabled: bool = False
    adaption_require_credit_approval: bool = True

    # Optional Secondary / Local Models
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen2.5:7b"
    ollama_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model: str | None = None

    # Supabase Cloud & PostgreSQL
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_secret_key: str | None = None
    supabase_db_url: str | None = None
    supabase_storage_bucket: str = "organizational-documents"
    database_pool_size: int = Field(default=10, ge=1, le=100)

    # Independent Local Embedding Pipeline (BGE-small)
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dimension: int = 384
    model_cache_dir: str = str(PROJECT_ROOT / "model_cache")

    # Document Ingestion & Chunking
    max_upload_size_mb: int = 25
    chunk_size_chars: int = 900
    chunk_overlap_chars: int = 150

    # Discovery & Notifications
    discovery_similarity_threshold: float = 0.65
    discovery_relevance_threshold: float = 0.60
    notification_cooldown_hours: int = 24

    # Evaluation Engine
    evaluation_enabled: bool = True
    evaluation_dataset_path: str = str(PROJECT_ROOT / "evaluation_results" / "echo_eval_dataset.jsonl")
    evaluation_output_path: str = str(PROJECT_ROOT / "evaluation_results")

    # Optional Queue / Cache & Frontend Integration
    redis_url: str | None = None
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    session_secret: str | None = None

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def resolved_session_secret(self) -> str:
        if self.session_secret and len(self.session_secret) >= 32:
            return self.session_secret
        import hashlib
        seed = self.supabase_secret_key or self.adaption_api_key or "project-echo-dev-ephemeral-seed"
        return hashlib.sha256(f"echo-session:{seed}".encode("utf-8")).hexdigest()

    @property
    def resolved_model_cache_dir(self) -> Path:
        raw_str = (self.model_cache_dir or "").strip()
        raw = Path(raw_str) if raw_str else (BACKEND_DIR / "model_cache")
        resolved = raw if raw.is_absolute() else (BACKEND_DIR / raw).resolve()

        # Inside Docker (/app), PROJECT_ROOT is '/' so defaults or '../model_cache'
        # resolve to '/model_cache' (unwritable for non-root user). Redirect to /app/model_cache.
        if resolved == Path("/model_cache") and (
            BACKEND_DIR == Path("/app") or (BACKEND_DIR / "model_cache").exists()
        ):
            return (BACKEND_DIR / "model_cache").resolve()
        return resolved

    @property
    def resolved_evaluation_output_dir(self) -> Path:
        raw = Path(self.evaluation_output_path)
        return raw if raw.is_absolute() else (BACKEND_DIR / raw).resolve()

    def missing_mandatory_settings(self) -> list[str]:
        """Return missing mandatory cloud credentials for production readiness."""
        missing: list[str] = []
        if not self.adaption_api_key:
            missing.append("ADAPTION_API_KEY")
        if not self.supabase_url:
            missing.append("SUPABASE_URL")
        if not self.supabase_publishable_key:
            missing.append("SUPABASE_PUBLISHABLE_KEY")
        if not self.supabase_secret_key:
            missing.append("SUPABASE_SECRET_KEY")
        if not self.supabase_db_url:
            missing.append("SUPABASE_DB_URL")
        return missing

    def validate_runtime_configuration(self) -> dict[str, object]:
        """Validate startup configuration without failing test runs."""
        missing = self.missing_mandatory_settings()
        if self.environment == "production" and missing:
            raise RuntimeError(
                f"Missing mandatory production environment variables: {', '.join(missing)}"
            )

        cache_dir = self.resolved_model_cache_dir
        cache_writable = False
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            probe = cache_dir / ".write_probe"
            probe.touch()
            probe.unlink(missing_ok=True)
            cache_writable = True
        except OSError as exc:
            if self.environment == "production":
                raise RuntimeError(
                    f"Model cache directory '{cache_dir}' is not writable: {type(exc).__name__}: {exc}"
                ) from exc

        return {
            "environment": self.environment,
            "primary_ai_provider": self.ai_primary_provider,
            "adaption_model": self.adaption_model,
            "adaption_configured": bool(self.adaption_api_key),
            "supabase_configured": bool(self.supabase_url and self.supabase_secret_key),
            "postgres_configured": bool(self.supabase_db_url),
            "model_cache_dir": str(cache_dir),
            "model_cache_writable": cache_writable,
            "missing_mandatory": missing,
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
