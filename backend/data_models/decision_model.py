"""Organizational decision and conflict data models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DecisionModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    document_id: UUID
    chunk_id: UUID | None = None
    title: str
    summary: str
    reasoning: str | None = None
    alternatives_considered: list[str] = Field(default_factory=list)
    decision_maker: str | None = None
    decision_date: datetime | None = None
    status: str = "active"
    superseded_by: UUID | None = None
    version: int = 1
    confidence: float = 0.8
    source_quote: str | None = None
    model_used: str | None = None
    created_at: datetime | None = None


class ConflictModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    original_statement: str
    conflicting_statement: str
    original_document_id: UUID | None = None
    conflicting_document_id: UUID | None = None
    original_date: datetime | None = None
    conflicting_date: datetime | None = None
    conflict_category: str
    confidence: float = 0.0
    explanation: str
    resolution_status: str = "unresolved"
    model_used: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
