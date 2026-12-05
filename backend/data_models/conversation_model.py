"""Conversation and message domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ConversationModel(BaseModel):
    id: UUID
    organization_id: UUID
    project_id: UUID | None = None
    user_id: UUID
    title: str | None = None
    summary: str | None = None
    last_response_id: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class MessageModel(BaseModel):
    id: UUID
    organization_id: UUID
    conversation_id: UUID
    user_id: UUID | None = None
    role: str
    content: str
    citations: list[dict[str, Any]] = Field(default_factory=list)
    model_used: str | None = None
    latency_ms: float | None = None
    token_usage: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
