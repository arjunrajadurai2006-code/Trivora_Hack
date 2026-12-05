"""Request and response schemas for decisions and conflicts."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class ConflictAnalyzeRequest(BaseModel):
    project_id: UUID | None = None
    document_id: UUID | None = None
    statement_text: str | None = Field(default=None, max_length=5000)


class ConflictResolutionRequest(BaseModel):
    resolution_status: Literal[
        "under_review",
        "resolved_keep_original",
        "resolved_keep_new",
        "dismissed",
    ]
    resolution_notes: str | None = Field(default=None, max_length=2000)
