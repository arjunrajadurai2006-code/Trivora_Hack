"""Knowledge graph entities, relationships, and knowledge events."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class EntityModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    entity_type: str
    name: str
    canonical_name: str
    description: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.8
    source_document_id: UUID | None = None
    created_at: datetime | None = None


class KnowledgeRelationModel(BaseModel):
    id: UUID
    organization_id: UUID
    source_entity_id: UUID
    target_entity_id: UUID
    relation_type: str
    weight: float = 1.0
    evidence: str | None = None
    source_document_id: UUID | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class KnowledgeEventModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    document_id: UUID
    event_type: str = "project_update"
    title: str
    description: str
    event_date: datetime | None = None
    participants: list[str] = Field(default_factory=list)
    technologies: list[str] = Field(default_factory=list)
    problem_summary: str | None = None
    solution_summary: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
