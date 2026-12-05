"""Forgotten Knowledge Discovery and notification data models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DiscoveryModel(BaseModel):
    id: UUID
    organization_id: UUID
    source_project_id: UUID
    source_document_id: UUID | None = None
    historical_project_id: UUID
    historical_document_id: UUID | None = None
    historical_event_id: UUID | None = None
    discovery_type: str
    current_issue: str
    historical_issue: str
    original_solution: str | None = None
    similarity_score: float
    relevance_score: float
    confidence_level: str
    is_potentially_outdated: bool = False
    reason_for_connection: str
    recommended_next_action: str
    historical_date: datetime | None = None
    source_references: list[dict[str, Any]] = Field(default_factory=list)
    model_used: str | None = None
    feedback_status: str = "pending"
    created_at: datetime | None = None
