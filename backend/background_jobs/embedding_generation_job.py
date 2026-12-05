"""Background embedding generation job for unindexed document chunks."""

from __future__ import annotations

from uuid import UUID

from configuration.settings import Settings, get_settings
from services.embedding_service import EmbeddingService


async def run_embedding_job(
    *,
    organization_id: UUID,
    document_id: UUID,
    settings: Settings | None = None,
) -> dict[str, object]:
    service = EmbeddingService(settings or get_settings())
    return await service.generate_and_store_chunk_embeddings(
        organization_id=organization_id,
        document_id=document_id,
    )
