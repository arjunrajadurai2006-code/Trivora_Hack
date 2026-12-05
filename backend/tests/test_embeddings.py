"""Tests for BAAI/bge-small-en-v1.5 local embedding model loading and vector generation."""

from __future__ import annotations

import numpy as np

from services.embedding_service import EmbeddingService


def test_bge_small_embedding_generation_and_similarity() -> None:
    service = EmbeddingService()
    texts = [
        "psycopg3 DuplicatePreparedStatement error on Supabase PgBouncer port 6543",
        "Set prepare_threshold=None to fix prepared statement collisions on transaction pooler",
        "Quarterly office snacks and cafeteria catering schedule",
    ]
    vectors, latency_ms = service.embed_texts(texts)

    assert len(vectors) == 3
    assert len(vectors[0]) == 384
    assert latency_ms >= 0.0

    sim_related = float(np.dot(vectors[0], vectors[1]))
    sim_unrelated = float(np.dot(vectors[0], vectors[2]))
    assert sim_related > sim_unrelated
