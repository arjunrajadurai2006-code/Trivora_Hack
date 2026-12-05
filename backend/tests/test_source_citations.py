"""Tests for strict source citation mapping and prevention of fabricated references."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from request_schemas.search_schema import SearchHit
from services.rag_answer_service import RAGAnswerService


def test_citation_validator_ignores_out_of_range_tags() -> None:
    hit_1 = SearchHit(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        filename="meeting_notes.txt",
        page_number=1,
        section_title="Auth",
        content="Migrated to RS256 JWTs.",
        upload_date=datetime.now(timezone.utc),
        combined_score=0.88,
    )
    citations = RAGAnswerService.validate_and_map_citations(
        "Project Phoenix migrated to RS256 JWTs [1]. Fake tag [99] must be ignored.",
        [hit_1],
    )
    assert len(citations) == 1
    assert citations[0].filename == "meeting_notes.txt"
    assert citations[0].chunk_id == hit_1.chunk_id
