"""Hybrid search engine combining pgvector similarity, PostgreSQL FTS, and reranking."""

from __future__ import annotations

import re
import time
from datetime import datetime
from uuid import UUID

from configuration.settings import Settings, get_settings
from database.database_helpers import vector_to_pg_literal
from database.postgres_connection import execute_query
from request_schemas.search_schema import HybridSearchResponse, SearchHit
from services.embedding_service import EmbeddingService


class HybridSearchService:
    """Organization-isolated hybrid retrieval (pgvector + PostgreSQL full-text search)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.embedding_service = EmbeddingService(self.settings)

    async def search(
        self,
        *,
        organization_id: UUID | str,
        query: str,
        project_id: UUID | None = None,
        allowed_project_ids: list[str] | None = None,
        date_from: datetime | None = None,
        date_to: datetime | None = None,
        top_k: int = 8,
        vector_weight: float = 0.65,
        keyword_weight: float = 0.35,
        rerank: bool = True,
    ) -> HybridSearchResponse:
        query_vec, embed_ms = self.embedding_service.embed_query(query)
        pg_vec = vector_to_pg_literal(query_vec)

        candidate_limit = max(top_k * 3, top_k) if (rerank or allowed_project_ids is not None) else top_k
        retrieval_start = time.perf_counter()
        rows = await execute_query(
            """
            SELECT
                chunk_id, document_id, project_id, filename, page_number,
                section_title, content, upload_date,
                vector_score, keyword_score, combined_score
            FROM public.hybrid_search_chunks(
                %s::uuid, %s, %s::vector, %s, %s::uuid, %s::timestamptz, %s::timestamptz, %s, %s
            )
            """,
            (
                str(organization_id),
                query,
                pg_vec,
                candidate_limit,
                str(project_id) if project_id else None,
                date_from.isoformat() if date_from else None,
                date_to.isoformat() if date_to else None,
                vector_weight,
                keyword_weight,
            ),
            organization_id=str(organization_id),
        )
        retrieval_ms = round((time.perf_counter() - retrieval_start) * 1000.0, 2)

        allowed_set = {str(p) for p in allowed_project_ids} if allowed_project_ids is not None else None
        hits = [
            SearchHit(
                chunk_id=UUID(str(r["chunk_id"])),
                document_id=UUID(str(r["document_id"])),
                project_id=UUID(str(r["project_id"])),
                filename=str(r["filename"]),
                page_number=r.get("page_number"),
                section_title=r.get("section_title"),
                content=str(r["content"]),
                upload_date=r.get("upload_date"),
                vector_score=float(r.get("vector_score") or 0.0),
                keyword_score=float(r.get("keyword_score") or 0.0),
                combined_score=float(r.get("combined_score") or 0.0),
            )
            for r in rows
            if allowed_set is None or str(r["project_id"]) in allowed_set
        ]

        if rerank and hits:
            hits = self.rerank_hits(query, hits)[:top_k]
        elif allowed_set is not None:
            hits = hits[:top_k]

        return HybridSearchResponse(
            query=query,
            total_hits=len(hits),
            embedding_latency_ms=embed_ms,
            retrieval_latency_ms=retrieval_ms,
            hits=hits,
        )

    @staticmethod
    def rerank_hits(query: str, hits: list[SearchHit]) -> list[SearchHit]:
        """Apply deterministic term-coverage + section-heading boost + multi-document diversity."""
        query_terms = {t for t in re.findall(r"[a-zA-Z0-9_]{3,}", query.lower())}
        if not query_terms:
            return hits

        scored: list[SearchHit] = []
        for hit in hits:
            text_lower = f"{hit.section_title or ''} {hit.content}".lower()
            overlap = sum(1 for term in query_terms if term in text_lower) / len(query_terms)
            boosted = round(0.80 * hit.combined_score + 0.20 * overlap, 6)
            scored.append(hit.model_copy(update={"combined_score": boosted}))

        scored.sort(key=lambda h: h.combined_score, reverse=True)
        # Promote diverse documents first while keeping high relevance order
        first_per_doc: list[SearchHit] = []
        remaining: list[SearchHit] = []
        seen_docs: set[UUID] = set()
        for h in scored:
            if h.document_id not in seen_docs:
                seen_docs.add(h.document_id)
                first_per_doc.append(h)
            else:
                remaining.append(h)
        return first_per_doc + remaining
