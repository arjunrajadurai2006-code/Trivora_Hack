"""Tests for Hybrid Search (vector + keyword + reranking) and organization filtering."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from services.hybrid_search_service import HybridSearchService


async def test_hybrid_search_and_reranking(org_a_id: uuid.UUID) -> None:
    doc_id = uuid.uuid4()
    proj_id = uuid.uuid4()
    fake_rows = [
        {
            "chunk_id": uuid.uuid4(),
            "document_id": doc_id,
            "project_id": proj_id,
            "filename": "unrelated.txt",
            "page_number": 1,
            "section_title": "General",
            "content": "Office logistics and calendar scheduling notes.",
            "upload_date": datetime.now(timezone.utc),
            "vector_score": 0.62,
            "keyword_score": 0.10,
            "combined_score": 0.44,
        },
        {
            "chunk_id": uuid.uuid4(),
            "document_id": doc_id,
            "project_id": proj_id,
            "filename": "historical_solution.txt",
            "page_number": 1,
            "section_title": "PgBouncer Fix",
            "content": "Set prepare_threshold=None in psycopg3 on port 6543 to stop DuplicatePreparedStatement.",
            "upload_date": datetime.now(timezone.utc),
            "vector_score": 0.78,
            "keyword_score": 0.90,
            "combined_score": 0.82,
        },
    ]

    with patch("services.hybrid_search_service.execute_query", new=AsyncMock(return_value=fake_rows)):
        res = await HybridSearchService().search(
            organization_id=org_a_id,
            query="How to fix DuplicatePreparedStatement on port 6543?",
            top_k=5,
        )

    assert res.total_hits == 2
    assert res.hits[0].filename == "historical_solution.txt"
    assert res.embedding_latency_ms >= 0.0
    assert res.retrieval_latency_ms >= 0.0
