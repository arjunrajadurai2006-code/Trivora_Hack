"""Download and verify the local BAAI/bge-small-en-v1.5 embedding model."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from sentence_transformers import SentenceTransformer

DEFAULT_MODEL_NAME = os.getenv("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE_DIR = Path(os.getenv("MODEL_CACHE_DIR", str(PROJECT_ROOT / "model_cache")))


def download_and_verify(model_name: str = DEFAULT_MODEL_NAME, cache_dir: Path = DEFAULT_CACHE_DIR) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_model_dir = cache_dir / model_name.replace("/", "__")

    print(f"Target model: {model_name}")
    print(f"Cache directory: {cache_dir.resolve()}")
    print(f"Local snapshot directory: {local_model_dir.resolve()}")

    start = time.perf_counter()
    if local_model_dir.exists() and any(local_model_dir.iterdir()):
        print("Local snapshot already exists. Loading from disk...")
        model = SentenceTransformer(str(local_model_dir), device="cpu")
    else:
        print("Downloading model from Hugging Face Hub...")
        model = SentenceTransformer(model_name, cache_folder=str(cache_dir), device="cpu")
        model.save(str(local_model_dir))
        print(f"Saved local model snapshot to {local_model_dir}")

    load_elapsed = time.perf_counter() - start
    print(f"Model loaded in {load_elapsed:.2f}s")

    test_texts = [
        "PostgreSQL connection pool exhaustion in FastAPI with PgBouncer transaction pooling.",
        "Set prepare_threshold=None in psycopg3 when using PgBouncer port 6543.",
    ]
    embed_start = time.perf_counter()
    embeddings = model.encode(test_texts, normalize_embeddings=True)
    embed_elapsed = time.perf_counter() - embed_start

    dim = len(embeddings[0])
    print(f"Generated {len(embeddings)} embeddings in {embed_elapsed * 1000:.2f} ms")
    print(f"Embedding vector dimension: {dim}")
    if dim != 384:
        raise RuntimeError(f"Expected 384 dimensions for {model_name}, got {dim}")

    cosine_sim = float(embeddings[0] @ embeddings[1])
    print(f"Sample cosine similarity: {cosine_sim:.4f}")
    print("SUCCESS: Embedding model downloaded, saved locally, and verified.")


if __name__ == "__main__":
    try:
        download_and_verify()
    except Exception as exc:
        print(f"ERROR: Failed to download or verify embedding model: {exc}", file=sys.stderr)
        sys.exit(1)
