"""Independent local BAAI/bge-small-en-v1.5 embedding model loader and encoder."""

from __future__ import annotations

import logging
import threading
import time
from pathlib import Path

from sentence_transformers import SentenceTransformer

from configuration.settings import Settings, get_settings

logger = logging.getLogger(__name__)

_MODEL_LOCK = threading.Lock()
_CACHED_MODELS: dict[str, SentenceTransformer] = {}


class LocalEmbeddingModel:
    """Thread-safe singleton wrapper around BAAI/bge-small-en-v1.5 (384 dims)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.model_name = self.settings.embedding_model
        self.cache_dir = self.settings.resolved_model_cache_dir

    def _resolve_model_source(self) -> str:
        snapshot_dir = self.cache_dir / self.model_name.replace("/", "__")
        if snapshot_dir.exists() and any(snapshot_dir.iterdir()):
            return str(snapshot_dir)
        return self.model_name

    def get_model(self) -> SentenceTransformer:
        """Load the embedding model once and reuse it across requests."""
        key = f"{self.model_name}@{self.cache_dir}"
        if key in _CACHED_MODELS:
            return _CACHED_MODELS[key]

        with _MODEL_LOCK:
            if key not in _CACHED_MODELS:
                self.cache_dir.mkdir(parents=True, exist_ok=True)
                source = self._resolve_model_source()
                start = time.perf_counter()
                logger.info("Loading embedding model from '%s'", Path(source).name)
                model = SentenceTransformer(source, cache_folder=str(self.cache_dir), device="cpu")
                elapsed = time.perf_counter() - start
                logger.info("Embedding model loaded in %.2fs", elapsed)
                _CACHED_MODELS[key] = model
        return _CACHED_MODELS[key]

    def encode_texts(self, texts: list[str], *, batch_size: int = 32) -> tuple[list[list[float]], float]:
        """Generate normalized 384-dimensional embeddings for document chunks."""
        if not texts:
            return [], 0.0
        model = self.get_model()
        start = time.perf_counter()
        vectors = model.encode(
            texts,
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return [vec.tolist() for vec in vectors], latency_ms

    def encode_query(self, query: str) -> tuple[list[float], float]:
        """Generate a normalized 384-dimensional query embedding."""
        vectors, latency_ms = self.encode_texts([query], batch_size=1)
        return vectors[0], latency_ms

    def health_check(self) -> dict[str, object]:
        """Check whether the local snapshot exists and loads cleanly."""
        snapshot_dir = self.cache_dir / self.model_name.replace("/", "__")
        snapshot_ready = snapshot_dir.exists() and any(snapshot_dir.iterdir())
        return {
            "model_name": self.model_name,
            "dimension": self.settings.embedding_dimension,
            "local_snapshot_ready": snapshot_ready,
            "loaded_in_memory": f"{self.model_name}@{self.cache_dir}" in _CACHED_MODELS,
        }
