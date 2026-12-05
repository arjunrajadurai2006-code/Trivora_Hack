"""Contextual conversation engine with bounded history and fresh RAG retrieval."""

from __future__ import annotations

import json
import uuid
from typing import Any
from uuid import UUID

from ai_models.ai_model_router import AIModelRouter
from configuration.security import AuthenticatedUser
from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query, execute_statement
from request_schemas.chat_schema import ChatRequest, ChatResponse
from services.rag_answer_service import RAGAnswerService


class ConversationService:
    """Manages multi-turn organizational conversations with strict tenant/user isolation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.rag_service = RAGAnswerService(self.settings)
        self.router = AIModelRouter(self.settings)

    async def handle_chat(self, *, user: AuthenticatedUser, request: ChatRequest) -> ChatResponse:
        conversation_id = request.conversation_id
        summary: str | None = None
        recent_turns: list[dict[str, str]] = []

        if conversation_id:
            conv_rows = await execute_query(
                """
                SELECT id, summary
                FROM conversations
                WHERE id = %s AND organization_id = %s AND user_id = %s
                LIMIT 1
                """,
                (str(conversation_id), str(user.organization_id), str(user.user_id)),
                organization_id=str(user.organization_id),
            )
            if not conv_rows:
                conversation_id = None
            else:
                summary = conv_rows[0].get("summary")
                msg_rows = await execute_query(
                    """
                    SELECT role, content
                    FROM messages
                    WHERE conversation_id = %s AND organization_id = %s
                    ORDER BY created_at DESC
                    LIMIT 6
                    """,
                    (str(conversation_id), str(user.organization_id)),
                    organization_id=str(user.organization_id),
                )
                recent_turns = list(reversed([{"role": r["role"], "content": r["content"]} for r in msg_rows]))

        if conversation_id is None:
            conversation_id = uuid.uuid4()
            await execute_statement(
                """
                INSERT INTO conversations (id, organization_id, project_id, user_id, title)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (
                    str(conversation_id),
                    str(user.organization_id),
                    str(request.project_id) if request.project_id else None,
                    str(user.user_id),
                    request.query[:120],
                ),
                organization_id=str(user.organization_id),
            )

        # Persist user message
        await execute_statement(
            """
            INSERT INTO messages (id, organization_id, conversation_id, user_id, role, content)
            VALUES (%s, %s, %s, %s, 'user', %s)
            """,
            (str(uuid.uuid4()), str(user.organization_id), str(conversation_id), str(user.user_id), request.query),
            organization_id=str(user.organization_id),
        )

        rag_result = await self.rag_service.answer_question(
            organization_id=user.organization_id,
            query=request.query,
            project_id=request.project_id,
            top_k=request.top_k,
            conversation_summary=summary,
            recent_turns=recent_turns,
        )

        citations_json = [c.model_dump(mode="json") for c in rag_result["citations"]]
        await execute_statement(
            """
            INSERT INTO messages (
                id, organization_id, conversation_id, role, content,
                citations, model_used, latency_ms, token_usage
            )
            VALUES (%s, %s, %s, 'assistant', %s, %s::jsonb, %s, %s, %s::jsonb)
            """,
            (
                str(uuid.uuid4()),
                str(user.organization_id),
                str(conversation_id),
                rag_result["answer"],
                json.dumps(citations_json),
                f"{rag_result['provider_used']}:{rag_result['model_used']}",
                rag_result["latency_ms"],
                json.dumps(rag_result["token_usage"]),
            ),
            organization_id=str(user.organization_id),
        )

        updated_summary = self._compact_summary(summary, request.query, rag_result["answer"])
        await execute_statement(
            """
            UPDATE conversations
            SET summary = %s, last_response_id = %s, updated_at = NOW()
            WHERE id = %s AND organization_id = %s
            """,
            (updated_summary, rag_result.get("response_id"), str(conversation_id), str(user.organization_id)),
            organization_id=str(user.organization_id),
        )

        return ChatResponse(
            conversation_id=conversation_id,
            answer=rag_result["answer"],
            citations=rag_result["citations"],
            evidence_sufficient=rag_result["evidence_sufficient"],
            model_used=rag_result["model_used"],
            provider_used=rag_result["provider_used"],
            latency_ms=rag_result["latency_ms"],
            retrieval_latency_ms=rag_result["retrieval_latency_ms"],
            llm_latency_ms=rag_result["llm_latency_ms"],
            token_usage=rag_result["token_usage"],
        )

    @staticmethod
    def _compact_summary(existing_summary: str | None, query: str, answer: str) -> str:
        """Maintain a bounded conversation summary without bloating LLM context."""
        snippet = f"Q: {query[:140]} | A: {answer[:180]}"
        combined = f"{existing_summary}\n{snippet}".strip() if existing_summary else snippet
        return combined[-1200:]
