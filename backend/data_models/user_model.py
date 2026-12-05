"""User domain data model."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class UserModel(BaseModel):
    id: UUID
    organization_id: UUID
    email: str
    full_name: str | None = None
    role: str = "member"
    is_active: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None
