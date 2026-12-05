"""Project domain data model."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class ProjectModel(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    slug: str
    description: str | None = None
    status: str = "active"
    created_by: UUID | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
