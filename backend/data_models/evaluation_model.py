"""Evaluation dataset, run, and result domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field


class EvaluationDatasetModel(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    version: str = "1.0.0"
    split: str = "eval"
    source_type: str = "project_echo"
    adaption_dataset_id: str | None = None
    file_path: str | None = None
    row_count: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class EvaluationRunModel(BaseModel):
    id: UUID
    organization_id: UUID
    dataset_id: UUID
    run_label: str
    provider: str = "adaption"
    model_name: str
    status: str = "pending"
    metrics: dict[str, Any] = Field(default_factory=dict)
    latency_summary: dict[str, Any] = Field(default_factory=dict)
    report_json_path: str | None = None
    report_markdown_path: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
