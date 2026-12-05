"""Request and response schemas for Adaption Labs Adaptive Data and AutoScientist."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class AdaptionDatasetUploadRequest(BaseModel):
    file_path: str = Field(..., min_length=1)
    name: str | None = None
    file_format: Literal["jsonl", "csv", "parquet", "json"] = "jsonl"


class AdaptionAdaptRequest(BaseModel):
    dataset_id: str = Field(..., min_length=1)
    column_mapping: dict[str, str] = Field(
        default_factory=lambda: {"prompt": "instruction", "completion": "expected_output"}
    )
    recipes: list[str] = Field(default_factory=lambda: ["deduplication", "rephrasing"])
    training_type: Literal["instruction_dataset", "preference_pairs"] = "instruction_dataset"
    credit_approved: bool = False


class AdaptionDownloadRequest(BaseModel):
    file_format: Literal["csv", "json", "jsonl", "parquet"] = "jsonl"
    output_path: str | None = None


class AdaptionTrainingRecommendRequest(BaseModel):
    dataset_id: str = Field(..., min_length=1)
    model: str | None = None


class AdaptionTrainingCreateRequest(BaseModel):
    dataset_id: str = Field(..., min_length=1)
    model: str | None = None
    training_method: Literal["instruction", "alignment"] = "instruction"
    data_format: Literal["chat", "instruction"] = "instruction"
    column_mapping: dict[str, str] | None = None
    max_iterations: int = Field(default=2, ge=1, le=20)
    target_win_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    credit_approved: bool = False
    extra_hyperparams: dict[str, Any] = Field(default_factory=dict)
