"""Tests for Forgotten Knowledge Discovery multi-signal scoring and cross-project retrieval."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from ai_models.adaption_model import InferenceResult
from services.forgotten_knowledge_service import ForgottenKnowledgeService


def test_discovery_relevance_and_classification_rules() -> None:
    # Vector similarity alone (0.70) without tech overlap or solution must be below high-confidence recurring problem
    low_overlap = ForgottenKnowledgeService.calculate_relevance_score(
        vector_similarity=0.70, entity_overlap=0.0, has_solution=False
    )
    high_overlap = ForgottenKnowledgeService.calculate_relevance_score(
        vector_similarity=0.82, entity_overlap=0.50, has_solution=True
    )
    assert high_overlap > low_overlap
    assert ForgottenKnowledgeService.classify_discovery_type(
        similarity=0.82, tech_overlap=0.40, has_solution=True
    ) == "confirmed_recurring_problem"


async def test_forgotten_knowledge_discovers_phoenix_solution_for_orion(org_a_id: uuid.UUID) -> None:
    orion_id = uuid.uuid4()
    phoenix_id = uuid.uuid4()
    hist_doc_id = uuid.uuid4()
    hist_event_id = uuid.uuid4()
    discovery_row_id = uuid.uuid4()

    candidate_event = {
        "event_id": hist_event_id,
        "project_id": phoenix_id,
        "project_name": "Project Phoenix",
        "document_id": hist_doc_id,
        "filename": "historical_solution.txt",
        "event_type": "solution",
        "title": "SOL-412 PgBouncer Fix",
        "description": "Resolved psycopg3 DuplicatePreparedStatement and pool exhaustion on port 6543.",
        "problem_summary": "psycopg.errors.DuplicatePreparedStatement and connection timeout expired on port 6543",
        "solution_summary": "Set prepare_threshold=None in psycopg3 and cap pool_size=5.",
        "technologies": ["postgresql", "pgbouncer", "psycopg3", "fastapi"],
        "event_date": datetime(2025, 11, 21, tzinfo=timezone.utc),
        "similarity_score": 0.87,
    }

    async def fake_query(sql: str, *args, **kwargs):
        if "match_knowledge_events" in sql:
            return [candidate_event]
        if "hybrid_search_chunks" in sql:
            return []
        if "INSERT INTO discoveries" in sql:
            return [{"id": discovery_row_id}]
        return []

    explanation_json = {
        "is_genuinely_relevant": True,
        "discovery_type": "potentially_reusable_solution",
        "reason_for_connection": "Project Orion exhibits the same psycopg3 DuplicatePreparedStatement error on PgBouncer port 6543 that Project Phoenix solved in SOL-412.",
        "recommended_next_action": "Apply prepare_threshold=None and cap pool_size=5 per historical_solution.txt.",
        "confidence_level": "high",
    }
    mock_inf = InferenceResult(text="{}", model="deepseek-v4-flash", provider="adaption", latency_ms=90.0)

    svc = ForgottenKnowledgeService()
    with (
        patch("services.forgotten_knowledge_service.execute_query", side_effect=fake_query),
        patch.object(svc.router, "generate_structured_json", new=AsyncMock(return_value=(explanation_json, mock_inf))),
        patch.object(svc.notifications, "create_notification_with_cooldown", new=AsyncMock(return_value=uuid.uuid4())),
    ):
        discoveries = await svc.analyze_and_discover(
            organization_id=org_a_id,
            project_id=orion_id,
            issue_text="Project Orion FastAPI + psycopg3 hits DuplicatePreparedStatement on Supabase pooler port 6543.",
            technologies=["fastapi", "psycopg3", "pgbouncer"],
        )

    assert len(discoveries) == 1
    d = discoveries[0]
    assert d.historical_project_name == "Project Phoenix"
    assert d.source_document == "historical_solution.txt"
    assert "prepare_threshold=None" in (d.original_solution or "")
    assert d.confidence_level == "high"
