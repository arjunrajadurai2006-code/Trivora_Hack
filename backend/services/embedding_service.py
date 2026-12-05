"""Batched embedding generation and pgvector persistence service."""

from __future__ import annotations

import logging
from uuid import UUID

from ai_models.embedding_model import LocalEmbeddingModel
from configuration.settings import Settings, get_settings
from database.database_helpers import vector_to_pg_literal
from database.postgres_connection import execute_query, execute_statement

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Generates BGE-small embeddings and stores them in PostgreSQL pgvector."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.model = LocalEmbeddingModel(self.settings)

    def embed_texts(self, texts: list[str], *, batch_size: int = 32) -> tuple[list[list[float]], float]:
        return self.model.encode_texts(texts, batch_size=batch_size)

    def embed_query(self, query: str) -> tuple[list[float], float]:
        return self.model.encode_query(query)

    async def generate_and_store_chunk_embeddings(
        self,
        *,
        organization_id: UUID | str,
        document_id: UUID | str,
        batch_size: int = 32,
    ) -> dict[str, object]:
        """Embed only chunks missing vectors for the given document."""
        rows = await execute_query(
            """
            SELECT id, content
            FROM document_chunks
            WHERE organization_id = %s AND document_id = %s AND embedding IS NULL
            ORDER BY chunk_index ASC
            """,
            (str(organization_id), str(document_id)),
            organization_id=str(organization_id),
        )
        if not rows:
            return {"embedded_count": 0, "latency_ms": 0.0}

        texts = [r["content"] for r in rows]
        vectors, latency_ms = self.embed_texts(texts, batch_size=batch_size)

        updated = 0
        for row, vec in zip(rows, vectors):
            pg_vec = vector_to_pg_literal(vec)
            await execute_statement(
                """
                UPDATE document_chunks
                SET embedding = %s::vector
                WHERE id = %s AND organization_id = %s
                """,
                (pg_vec, str(row["id"]), str(organization_id)),
                organization_id=str(organization_id),
            )
            updated += 1

        logger.info(
            "Stored %d chunk embeddings for document %s in %.2f ms",
            updated,
            document_id,
            latency_ms,
        )
        return {"embedded_count": updated, "latency_ms": latency_ms}
