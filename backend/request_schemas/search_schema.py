"""Request and response schemas for hybrid search."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class HybridSearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=2000)
    project_id: UUID | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    top_k: int = Field(default=8, ge=1, le=30)
    vector_weight: float = Field(default=0.65, ge=0.0, le=1.0)
    keyword_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    rerank: bool = True


class SearchHit(BaseModel):
    chunk_id: UUID
    document_id: UUID
    project_id: UUID
    filename: str
    page_number: int | None = None
    section_title: str | None = None
    content: str
    upload_date: datetime | None = None
    vector_score: float = 0.0
    keyword_score: float = 0.0
    combined_score: float = 0.0


class HybridSearchResponse(BaseModel):
    query: str
    total_hits: int
    embedding_latency_ms: float
    retrieval_latency_ms: float
    hits: list[SearchHit] = Field(default_factory=list)
