"""Request and response schemas for the Evaluation Engine."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class EvaluationDatasetBuildRequest(BaseModel):
    name: str = Field(default="project-echo-eval", min_length=1, max_length=120)
    version: str = Field(default="1.0.0")
    split: Literal["train", "eval", "test"] = "eval"
    include_sample_data: bool = True


class EvaluationRunRequest(BaseModel):
    dataset_id: UUID | None = None
    dataset_path: str | None = None
    run_label: str = Field(default="baseline-adaption", min_length=1, max_length=120)
    use_live_llm: bool = True
    model_name: str | None = None
    top_k: int = Field(default=5, ge=1, le=20)
