"""Tests for decision extraction and knowledge graph relationship indexing."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

from ai_models.adaption_model import InferenceResult
from services.knowledge_graph_service import KnowledgeGraphService
from services.organizational_memory_service import OrganizationalMemoryService


async def test_organizational_memory_decision_extraction(org_a_id: uuid.UUID) -> None:
    proj_id = uuid.uuid4()
    doc_id = uuid.uuid4()

    extracted_payload = {
        "decisions": [
            {
                "title": "Migrate to RS256 JWTs",
                "summary": "Replaced shared API keys with 15-minute RS256 JWTs.",
                "reasoning": "Static keys lacked auditability.",
                "alternatives_considered": ["mTLS", "OAuth2 introspection"],
                "decision_maker": "Priya Nair",
                "decision_date": "2025-11-14",
                "source_quote": "Migrate all internal service-to-service APIs...",
            }
        ],
        "events": [
            {
                "event_type": "incident",
                "title": "INC-412 Pool Exhaustion",
                "description": "FastAPI pool exhaustion on PgBouncer port 6543.",
                "event_date": "2025-11-18",
                "participants": ["Elena Rostova"],
                "technologies": ["PostgreSQL", "PgBouncer", "psycopg3"],
                "problem_summary": "DuplicatePreparedStatement on port 6543",
                "solution_summary": "Set prepare_threshold=None",
            }
        ],
        "entities": {
            "people": ["Priya Nair", "Elena Rostova"],
            "teams": ["Platform"],
            "technologies": ["PostgreSQL", "FastAPI"],
            "dependencies": [],
        },
    }
    mock_inf = InferenceResult(
        text="{}",
        model="deepseek-v4-flash",
        provider="adaption",
        latency_ms=85.0,
    )

    mem = OrganizationalMemoryService()
    with (
        patch.object(mem.router, "generate_structured_json", new=AsyncMock(return_value=(extracted_payload, mock_inf))),
        patch("services.organizational_memory_service.execute_query", new=AsyncMock(return_value=[])),
        patch("services.organizational_memory_service.execute_statement", new=AsyncMock(return_value=1)),
    ):
        res = await mem.extract_and_store_memory(
            organization_id=org_a_id,
            project_id=proj_id,
            document_id=doc_id,
            filename="meeting_notes.txt",
            document_text="Sample meeting notes.",
        )

    assert len(res["decisions"]) == 1
    assert res["decisions"][0]["title"] == "Migrate to RS256 JWTs"
    assert len(res["events"]) == 1
    assert res["model_used"] == "adaption:deepseek-v4-flash"


async def test_knowledge_graph_indexes_entities_and_relations(org_a_id: uuid.UUID) -> None:
    kg = KnowledgeGraphService()
    memory_payload = {
        "decisions": [{"title": "Use RS256 JWT", "summary": "Short-lived tokens"}],
        "events": [{"title": "INC-412", "problem_summary": "Pool exhausted", "solution_summary": "Cap pool_size=5"}],
        "entities": {"people": ["Priya Nair"], "technologies": ["PostgreSQL", "FastAPI"]},
    }
    with patch("services.knowledge_graph_service.execute_query", new=AsyncMock(return_value=[{"id": str(uuid.uuid4())}])):
        counts = await kg.index_extracted_knowledge(
            organization_id=org_a_id,
            project_id=uuid.uuid4(),
            project_name="Project Phoenix",
            document_id=uuid.uuid4(),
            filename="meeting_notes.txt",
            memory_payload=memory_payload,
        )

    assert counts["entities_upserted"] >= 6
    assert counts["relations_upserted"] >= 6
