"""Adaption Labs Platform Service: Hosted Models, Adaptive Data, and AutoScientist."""

from __future__ import annotations

import json
import logging
import uuid
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx
from adaption import Adaption, AdaptionError, APIStatusError, AuthenticationError, RateLimitError

from ai_models.adaption_model import AdaptionInferenceClient, AdaptionProviderError
from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query, execute_statement
from storage.model_storage import ModelCheckpointStorage

logger = logging.getLogger(__name__)


class AdaptionPlatformService:
    """Integrates official Adaption SDK (`adaption==0.20.0`) with credit approval guards."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.inference_client = AdaptionInferenceClient(self.settings)
        self.checkpoint_storage = ModelCheckpointStorage(self.settings)

    def _get_client(self) -> Adaption:
        if not self.settings.adaption_api_key:
            raise AdaptionProviderError("ADAPTION_API_KEY is not configured.", status_code=503)
        return Adaption(
            api_key=self.settings.adaption_api_key,
            base_url=self.settings.adaption_base_url,
            timeout=httpx.Timeout(float(self.settings.request_timeout_seconds)),
            max_retries=2,
        )

    def health_check(self) -> dict[str, Any]:
        """Verify Adaption SDK, API key, hosted models, datasets, and AutoScientist availability."""
        if not self.settings.adaption_api_key:
            return {
                "connected": False,
                "configured": False,
                "sdk_version": "0.20.0",
                "base_url": self.settings.adaption_base_url,
                "reason": "ADAPTION_API_KEY is not configured.",
            }

        client = self._get_client()
        try:
            hosted = client.models.list(type="hosted")
            hosted_ids = [str(getattr(m, "id", m)) for m in (getattr(hosted, "data", None) or [])]
            datasets_page = client.datasets.list(limit=5)
            train_models = client.autoscientist.list_models()
            return {
                "connected": True,
                "configured": True,
                "base_url": self.settings.adaption_base_url,
                "configured_inference_model": self.settings.adaption_model,
                "hosted_models_count": len(hosted_ids),
                "hosted_models_sample": hosted_ids[:10],
                "datasets_accessible": datasets_page is not None,
                "autoscientist_accessible": train_models is not None,
            }
        except AuthenticationError as exc:
            return {"connected": False, "configured": True, "reason": f"Authentication failed: {exc}"}
        except RateLimitError as exc:
            return {"connected": False, "configured": True, "reason": f"Rate limited: {exc}"}
        except APIStatusError as exc:
            return {"connected": False, "configured": True, "reason": f"API status {exc.status_code}: {exc}"}
        except AdaptionError as exc:
            return {"connected": False, "configured": True, "reason": str(exc)}
        finally:
            client.close()

    def list_datasets(self, *, limit: int = 20) -> list[dict[str, Any]]:
        """List Adaption datasets for the authenticated account."""
        client = self._get_client()
        try:
            page = client.datasets.list(limit=limit)
            items = getattr(page, "data", None) or list(page)
            return [item.model_dump() if hasattr(item, "model_dump") else dict(item) for item in items]
        finally:
            client.close()

    async def upload_dataset(
        self,
        *,
        organization_id: UUID | str,
        file_path: str,
        name: str | None = None,
    ) -> dict[str, Any]:
        """Upload a validated JSONL/CSV/Parquet dataset to Adaption Adaptive Data."""
        path_obj = Path(file_path)
        if not path_obj.exists():
            raise FileNotFoundError(f"Dataset file not found: {file_path}")

        client = self._get_client()
        try:
            uploaded = client.datasets.upload_file(path_obj, name=name or path_obj.stem)
            payload = uploaded.model_dump() if hasattr(uploaded, "model_dump") else {"dataset_id": getattr(uploaded, "dataset_id", None)}
            dataset_id = str(payload.get("dataset_id") or getattr(uploaded, "id", ""))
        finally:
            client.close()

        if self.settings.supabase_db_url and dataset_id:
            await execute_statement(
                """
                INSERT INTO adaption_datasets (
                    id, organization_id, adaption_dataset_id, name, file_format, status, metadata
                )
                VALUES (%s, %s, %s, %s, %s, 'uploaded', %s::jsonb)
                ON CONFLICT (adaption_dataset_id) DO UPDATE SET updated_at = NOW()
                """,
                (
                    str(uuid.uuid4()),
                    str(organization_id),
                    dataset_id,
                    name or path_obj.stem,
                    path_obj.suffix.lstrip(".") or "jsonl",
                    json.dumps(payload, default=str),
                ),
                organization_id=str(organization_id),
            )
        return payload

    def estimate_adaptation(
        self,
        *,
        dataset_id: str,
        column_mapping: dict[str, str],
        recipes: list[str] | None = None,
        training_type: str = "instruction_dataset",
    ) -> dict[str, Any]:
        """Estimate credit cost and duration via `datasets.adapt(..., estimate=True)`."""
        client = self._get_client()
        try:
            recipe_spec = self._build_recipe_spec(recipes or ["deduplication"])
            resp = client.datasets.adapt(
                dataset_id,
                column_mapping=column_mapping,  # type: ignore[arg-type]
                recipe_specification=recipe_spec,  # type: ignore[arg-type]
                training_type=training_type,  # type: ignore[arg-type]
                estimate=True,
            )
            return {
                "dataset_id": resp.dataset_id,
                "run_id": resp.run_id,
                "estimate": resp.estimate,
                "estimated_credits_consumed": resp.estimated_credits_consumed,
                "estimated_minutes": resp.estimated_minutes,
                "credit_multiplier": resp.credit_multiplier,
            }
        finally:
            client.close()

    async def run_adaptation(
        self,
        *,
        organization_id: UUID | str,
        user_id: UUID | str,
        dataset_id: str,
        column_mapping: dict[str, str],
        recipes: list[str] | None = None,
        training_type: str = "instruction_dataset",
        credit_approved: bool = False,
    ) -> dict[str, Any]:
        """Launch Adaptive Data run ONLY after explicit credit approval when required."""
        if self.settings.adaption_require_credit_approval and not credit_approved:
            estimate = self.estimate_adaptation(
                dataset_id=dataset_id,
                column_mapping=column_mapping,
                recipes=recipes,
                training_type=training_type,
            )
            raise AdaptionProviderError(
                (
                    "Credit approval required before running Adaptive Data. "
                    f"Estimated credits: {estimate.get('estimated_credits_consumed')}. "
                    "Re-submit with credit_approved=true after reviewing the estimate."
                ),
                status_code=402,
            )

        client = self._get_client()
        try:
            recipe_spec = self._build_recipe_spec(recipes or ["deduplication"])
            resp = client.datasets.adapt(
                dataset_id,
                column_mapping=column_mapping,  # type: ignore[arg-type]
                recipe_specification=recipe_spec,  # type: ignore[arg-type]
                training_type=training_type,  # type: ignore[arg-type]
                estimate=False,
            )
            result = {
                "dataset_id": resp.dataset_id,
                "run_id": resp.run_id,
                "estimated_credits_consumed": resp.estimated_credits_consumed,
                "estimated_minutes": resp.estimated_minutes,
                "status": "running",
            }
        finally:
            client.close()

        if self.settings.supabase_db_url:
            await execute_statement(
                """
                UPDATE adaption_datasets
                SET adaption_run_id = %s, status = 'running', credit_approved = TRUE,
                    approved_by = %s, column_mapping = %s::jsonb, updated_at = NOW()
                WHERE adaption_dataset_id = %s AND organization_id = %s
                """,
                (
                    result["run_id"],
                    str(user_id),
                    json.dumps(column_mapping),
                    dataset_id,
                    str(organization_id),
                ),
                organization_id=str(organization_id),
            )
        return result

    def get_dataset_status(self, dataset_id: str) -> dict[str, Any]:
        """Retrieve current Adaptive Data ingestion/adaptation status."""
        client = self._get_client()
        try:
            status_obj = client.datasets.get_status(dataset_id)
            return status_obj.model_dump()
        finally:
            client.close()

    async def download_adapted_dataset(
        self,
        *,
        organization_id: UUID | str,
        dataset_id: str,
        file_format: str = "jsonl",
        output_path: str | None = None,
    ) -> dict[str, Any]:
        """Stream-download adapted dataset output cleanly to local evaluation_results."""
        out_dir = self.settings.resolved_evaluation_output_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        ext = "tar.gz" if file_format == "parquet" else file_format
        target = Path(output_path) if output_path else (out_dir / f"adapted_{dataset_id}.{ext}")

        client = self._get_client()
        try:
            with client.datasets.with_streaming_response.download(
                dataset_id, file_format=file_format  # type: ignore[arg-type]
            ) as stream:
                stream.stream_to_file(target)
        finally:
            client.close()

        if self.settings.supabase_db_url:
            await execute_statement(
                """
                UPDATE adaption_datasets
                SET adapted_file_path = %s, status = 'succeeded', updated_at = NOW()
                WHERE adaption_dataset_id = %s AND organization_id = %s
                """,
                (str(target), dataset_id, str(organization_id)),
                organization_id=str(organization_id),
            )
        return {"dataset_id": dataset_id, "file_format": file_format, "saved_to": str(target)}

    def list_training_models(self) -> dict[str, Any]:
        """Discover AutoScientist-supported training models via the official SDK."""
        client = self._get_client()
        try:
            resp = client.autoscientist.list_models()
            return resp.model_dump() if hasattr(resp, "model_dump") else {"models": resp}
        finally:
            client.close()

    def recommend_hyperparams(self, *, dataset_id: str, model: str | None = None) -> dict[str, Any]:
        """Request AutoScientist hyperparameter recommendations before launching training."""
        client = self._get_client()
        try:
            kwargs: dict[str, Any] = {"dataset_id": dataset_id}
            if model:
                kwargs["model"] = model
            resp = client.autoscientist.recommend_hyperparams(**kwargs)
            return resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
        finally:
            client.close()

    async def create_training_run(
        self,
        *,
        organization_id: UUID | str,
        dataset_id: str,
        model: str | None = None,
        training_method: str = "instruction",
        data_format: str = "instruction",
        column_mapping: dict[str, str] | None = None,
        max_iterations: int = 2,
        target_win_rate: float | None = None,
        credit_approved: bool = False,
    ) -> dict[str, Any]:
        """Start an AutoScientist training run ONLY when explicitly authorized."""
        if not self.settings.adaption_auto_training_enabled and not credit_approved:
            raise AdaptionProviderError(
                "AutoScientist training requires explicit approval (credit_approved=true or ADAPTION_AUTO_TRAINING_ENABLED=true).",
                status_code=402,
            )

        client = self._get_client()
        try:
            kwargs: dict[str, Any] = {
                "dataset_id": dataset_id,
                "training_method": training_method,
                "data_format": data_format,
                "max_iterations": max_iterations,
            }
            if model:
                kwargs["model"] = model
            if column_mapping:
                kwargs["column_mapping"] = column_mapping
            if target_win_rate is not None:
                kwargs["target_win_rate"] = target_win_rate

            run = client.autoscientist.create(**kwargs)
            payload = run.model_dump()
        finally:
            client.close()

        if self.settings.supabase_db_url:
            await execute_statement(
                """
                INSERT INTO adaption_training_runs (
                    id, organization_id, adaption_run_id, adaption_dataset_id, model,
                    training_method, status, max_iterations, target_win_rate, credit_approved
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (adaption_run_id) DO UPDATE SET status = EXCLUDED.status, updated_at = NOW()
                """,
                (
                    str(uuid.uuid4()),
                    str(organization_id),
                    payload["id"],
                    dataset_id,
                    payload.get("model"),
                    training_method,
                    payload.get("status", "pending"),
                    max_iterations,
                    target_win_rate,
                    credit_approved,
                ),
                organization_id=str(organization_id),
            )
        return payload

    def get_training_run(self, run_id: str) -> dict[str, Any]:
        """Fetch live AutoScientist training status and metrics."""
        client = self._get_client()
        try:
            run = client.autoscientist.get(run_id)
            return run.model_dump()
        finally:
            client.close()

    async def download_training_checkpoint(
        self,
        *,
        organization_id: UUID | str,
        run_id: str,
    ) -> dict[str, Any]:
        """Download and extract AutoScientist checkpoint if `status == 'succeeded'` and `download_available`."""
        client = self._get_client()
        try:
            run = client.autoscientist.get(run_id)
            if run.status != "succeeded" or not run.download_available:
                raise AdaptionProviderError(
                    f"Checkpoint not ready for run {run_id}: status={run.status}, download_available={run.download_available}",
                    status_code=409,
                )
            archive_path = self.checkpoint_storage.get_archive_path(run_id)
            with client.autoscientist.with_streaming_response.download(run.id) as stream:
                stream.stream_to_file(archive_path)
        finally:
            client.close()

        extracted_dir = self.checkpoint_storage.extract_checkpoint(archive_path, run_id)
        if self.settings.supabase_db_url:
            await execute_statement(
                """
                UPDATE adaption_training_runs
                SET checkpoint_path = %s, download_available = TRUE, status = 'succeeded', updated_at = NOW()
                WHERE adaption_run_id = %s AND organization_id = %s
                """,
                (str(extracted_dir), run_id, str(organization_id)),
                organization_id=str(organization_id),
            )
        return {
            "run_id": run_id,
            "archive_path": str(archive_path),
            "extracted_dir": str(extracted_dir),
        }

    @staticmethod
    def _build_recipe_spec(recipes: list[str]) -> dict[str, Any]:
        recipe_set = {r.strip().lower() for r in recipes}
        return {
            "deduplicate": "deduplication" in recipe_set or "deduplicate" in recipe_set,
            "rephrase": "rephrasing" in recipe_set or "rephrase" in recipe_set,
            "reasoning_traces": "reasoning" in recipe_set or "reasoning_traces" in recipe_set,
        }
