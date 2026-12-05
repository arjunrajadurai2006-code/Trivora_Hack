"""Model experiment and Adaption tracking domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class ModelExperimentModel(BaseModel):
    id: UUID
    organization_id: UUID
    adaption_dataset_id: str | None = None
    training_run_id: str | None = None
    base_model: str
    training_method: str = "instruction"
    training_status: str = "pending"
    checkpoint_location: str | None = None
    dataset_version: str | None = None
    metrics: dict[str, Any] = Field(default_factory=dict)
    error_details: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
