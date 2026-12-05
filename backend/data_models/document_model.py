"""Document, chunk, and processing job domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    uploaded_by: UUID | None = None
    filename: str
    storage_path: str
    mime_type: str
    file_size_bytes: int
    file_hash: str
    version: int = 1
    previous_version_id: UUID | None = None
    status: str = "pending"
    page_count: int | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class DocumentChunkModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID
    document_id: UUID
    chunk_index: int
    page_number: int | None = None
    section_title: str | None = None
    content: str
    token_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ProcessingJobModel(BaseModel):
    id: UUID
    organization_id: UUID
    document_id: UUID
    job_type: str = "document_ingestion"
    status: str = "pending"
    attempts: int = 0
    max_attempts: int = 3
    error_message: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
