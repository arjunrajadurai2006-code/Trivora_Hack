"""Request and response schemas for document upload and management."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentTextUploadRequest(BaseModel):
    project_id: UUID
    title: str = Field(..., min_length=1, max_length=255)
    content: str = Field(..., min_length=10)
    document_type: str = Field(default="meeting_transcript", pattern="^(meeting_transcript|plain_text|report)$")
    metadata: dict[str, Any] = Field(default_factory=dict)


class DocumentUploadResponse(BaseModel):
    document_id: UUID
    job_id: UUID | None = None
    filename: str
    status: str
    version: int = 1
    duplicate_of: UUID | None = None
    storage_path: str


class DocumentStatusResponse(BaseModel):
    document_id: UUID
    status: str
    job_status: str | None = None
    attempts: int = 0
    error_message: str | None = None
    chunk_count: int = 0
    updated_at: datetime | None = None
