"""Tests for Conflict Detection Engine without auto-deciding winners."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from ai_models.adaption_model import InferenceResult
from request_schemas.search_schema import HybridSearchResponse, SearchHit
from services.conflict_detection_service import ConflictDetectionService


async def test_conflict_detection_identifies_policy_contradiction(org_a_id: uuid.UUID) -> None:
    proj_id = uuid.uuid4()
    old_doc = uuid.uuid4()
    new_doc = uuid.uuid4()

    old_hit = SearchHit(
        chunk_id=uuid.uuid4(),
        document_id=old_doc,
        project_id=proj_id,
        filename="meeting_notes.txt",
        page_number=1,
        section_title="Caching Policy",
        content="Disable Redis response caching on /billing/invoices and enforce a 15-second gateway timeout.",
        upload_date=datetime(2025, 11, 14, tzinfo=timezone.utc),
        combined_score=0.84,
    )
    search_resp = HybridSearchResponse(
        query="gateway timeout", total_hits=1, embedding_latency_ms=5.0, retrieval_latency_ms=4.0, hits=[old_hit]
    )
    conflict_json = {
        "has_conflict": True,
        "conflict_category": "changed_requirement",
        "confidence": 0.91,
        "explanation": "Q3 notes prohibit Redis caching and cap timeout at 15s, whereas Q4 report enables 300s Redis TTL and 120s timeout.",
    }
    mock_inf = InferenceResult(text="{}", model="deepseek-v4-flash", provider="adaption", latency_ms=110.0)

    svc = ConflictDetectionService()
    with (
        patch.object(svc.search_service, "search", new=AsyncMock(return_value=search_resp)),
        patch.object(svc.router, "generate_structured_json", new=AsyncMock(return_value=(conflict_json, mock_inf))),
        patch("services.conflict_detection_service.execute_statement", new=AsyncMock(return_value=1)),
        patch.object(svc.notifications, "create_notification_with_cooldown", new=AsyncMock(return_value=uuid.uuid4())),
    ):
        conflicts = await svc.analyze_conflicts(
            organization_id=org_a_id,
            project_id=proj_id,
            document_id=new_doc,
            statement_text="Timeout increased to 120 seconds and Redis caching re-enabled with 300s TTL.",
        )

    assert len(conflicts) == 1
    assert conflicts[0]["conflict_category"] == "changed_requirement"
    assert conflicts[0]["resolution_status"] == "unresolved"
    assert conflicts[0]["model_used"] == "adaption:deepseek-v4-flash"
