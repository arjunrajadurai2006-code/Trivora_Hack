"""Request and response schemas for contextual RAG chat."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class SourceCitation(BaseModel):
    document_id: UUID
    filename: str
    page_number: int | None = None
    section_title: str | None = None
    chunk_id: UUID
    source_text: str
    project_id: UUID
    upload_date: str | None = None
    relevance_score: float = 0.0


class ChatRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=4000)
    conversation_id: UUID | None = None
    project_id: UUID | None = None
    top_k: int = Field(default=6, ge=1, le=20)


class ChatResponse(BaseModel):
    conversation_id: UUID
    answer: str
    citations: list[SourceCitation] = Field(default_factory=list)
    evidence_sufficient: bool = True
    model_used: str
    provider_used: str
    latency_ms: float
    retrieval_latency_ms: float
    llm_latency_ms: float
    token_usage: dict[str, Any] = Field(default_factory=dict)
