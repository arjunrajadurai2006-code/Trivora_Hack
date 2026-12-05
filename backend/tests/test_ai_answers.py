"""Tests for Adaption-powered RAG answers, insufficient evidence abstention, and conversation context."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

from ai_models.adaption_model import InferenceResult
from configuration.security import AuthenticatedUser
from request_schemas.chat_schema import ChatRequest
from request_schemas.search_schema import HybridSearchResponse, SearchHit
from services.conversation_service import ConversationService
from services.rag_answer_service import INSUFFICIENT_EVIDENCE_MESSAGE, RAGAnswerService


async def test_rag_answers_with_adaption_primary_provider(org_a_id: uuid.UUID) -> None:
    hit = SearchHit(
        chunk_id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        project_id=uuid.uuid4(),
        filename="historical_solution.txt",
        page_number=1,
        section_title="Verified Solution Steps",
        content="Explicitly set prepare_threshold=None in psycopg3 when connecting to port 6543.",
        upload_date=datetime.now(timezone.utc),
        vector_score=0.88,
        keyword_score=0.92,
        combined_score=0.89,
    )
    mock_search = HybridSearchResponse(
        query="fix DuplicatePreparedStatement",
        total_hits=1,
        embedding_latency_ms=10.0,
        retrieval_latency_ms=5.0,
        hits=[hit],
    )
    mock_inf = InferenceResult(
        text="Set `prepare_threshold=None` in psycopg3 when connecting to PgBouncer port 6543 [1].",
        model="deepseek-v4-flash",
        provider="adaption",
        latency_ms=120.0,
        response_id="resp_123",
        usage={"input_tokens": 120, "output_tokens": 20, "total_tokens": 140},
    )

    rag = RAGAnswerService()
    with (
        patch.object(rag.search_service, "search", new=AsyncMock(return_value=mock_search)),
        patch.object(rag.router, "generate_text", new=AsyncMock(return_value=mock_inf)),
    ):
        result = await rag.answer_question(
            organization_id=org_a_id,
            query="How do we fix DuplicatePreparedStatement?",
        )

    assert result["provider_used"] == "adaption"
    assert result["model_used"] == "deepseek-v4-flash"
    assert result["evidence_sufficient"] is True
    assert len(result["citations"]) == 1
    assert result["citations"][0].filename == "historical_solution.txt"


async def test_rag_abstains_when_no_supporting_evidence(org_a_id: uuid.UUID) -> None:
    empty_search = HybridSearchResponse(
        query="unknown topic",
        total_hits=0,
        embedding_latency_ms=8.0,
        retrieval_latency_ms=3.0,
        hits=[],
    )
    rag = RAGAnswerService()
    with patch.object(rag.search_service, "search", new=AsyncMock(return_value=empty_search)):
        result = await rag.answer_question(organization_id=org_a_id, query="Who approved Project Vega?")

    assert result["evidence_sufficient"] is False
    assert result["answer"] == INSUFFICIENT_EVIDENCE_MESSAGE
    assert result["citations"] == []


async def test_conversation_bounded_context(test_user: AuthenticatedUser) -> None:
    conv_svc = ConversationService()
    mock_rag_res = {
        "answer": "They switched to 15-minute RS256 JWTs [1].",
        "citations": [],
        "evidence_sufficient": True,
        "model_used": "deepseek-v4-flash",
        "provider_used": "adaption",
        "latency_ms": 95.0,
        "retrieval_latency_ms": 12.0,
        "llm_latency_ms": 80.0,
        "token_usage": {"total_tokens": 90},
        "response_id": "resp_456",
    }
    with (
        patch("services.conversation_service.execute_query", new=AsyncMock(return_value=[])),
        patch("services.conversation_service.execute_statement", new=AsyncMock(return_value=1)),
        patch.object(conv_svc.rag_service, "answer_question", new=AsyncMock(return_value=mock_rag_res)),
    ):
        resp = await conv_svc.handle_chat(
            user=test_user,
            request=ChatRequest(query="Why did Project Phoenix replace static API keys?"),
        )
    assert resp.provider_used == "adaption"
    assert resp.model_used == "deepseek-v4-flash"


async def test_rag_handles_greetings_without_abstention(org_a_id: uuid.UUID) -> None:
    rag = RAGAnswerService()
    mock_inf = InferenceResult(
        text="Hello! I'm Echo Intelligence. Ask me about your projects, architecture decisions, or incidents.",
        model="deepseek-v4-flash",
        provider="adaption",
        latency_ms=45.0,
        response_id="resp_greet",
        usage={"total_tokens": 25},
    )
    with patch.object(rag.router, "generate_text", new=AsyncMock(return_value=mock_inf)):
        result = await rag.answer_question(organization_id=org_a_id, query="hey")

    assert result["is_greeting"] is True
    assert result["evidence_sufficient"] is True
    assert result["citations"] == []
    assert "Echo" in result["answer"] or "Hello" in result["answer"]
    assert rag._classify_conversational_opening("Hey, what caused INC-412?") is None
