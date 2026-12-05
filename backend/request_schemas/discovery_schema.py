"""Request and response schemas for Forgotten Knowledge Discovery."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


class DiscoveryAnalyzeRequest(BaseModel):
    project_id: UUID
    document_id: UUID | None = None
    issue_text: str = Field(..., min_length=15, max_length=8000)
    technologies: list[str] = Field(default_factory=list)
    similarity_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int = Field(default=5, ge=1, le=20)


class DiscoveryItemResponse(BaseModel):
    discovery_id: UUID | None = None
    discovery_type: Literal[
        "similar_problem",
        "related_discussion",
        "potentially_reusable_solution",
        "confirmed_recurring_problem",
    ]
    current_issue: str
    historical_issue: str
    historical_project_id: UUID
    historical_project_name: str | None = None
    original_solution: str | None = None
    source_document: str | None = None
    similarity_score: float
    relevance_score: float
    reason_for_connection: str
    historical_date: datetime | None = None
    is_potentially_outdated: bool = False
    confidence_level: Literal["high", "medium", "low"]
    recommended_next_action: str
    source_references: list[dict[str, Any]] = Field(default_factory=list)
    model_used: str | None = None


class DiscoveryFeedbackRequest(BaseModel):
    feedback_status: Literal["helpful", "not_relevant", "outdated", "applied"]
    feedback_notes: str | None = Field(default=None, max_length=2000)
