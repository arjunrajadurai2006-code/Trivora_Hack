"""Adaption Labs endpoints for health, datasets, Adaptive Data, and AutoScientist."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ai_models.adaption_model import AdaptionProviderError
from configuration.security import AuthenticatedUser, get_current_user, require_roles
from configuration.settings import Settings, get_settings
from request_schemas.adaption_schema import (
    AdaptionAdaptRequest,
    AdaptionDatasetUploadRequest,
    AdaptionDownloadRequest,
    AdaptionTrainingCreateRequest,
    AdaptionTrainingRecommendRequest,
)
from services.adaption_service import AdaptionPlatformService
from utilities.response_helpers import success_response

router = APIRouter(prefix="/adaption", tags=["Adaption Labs"])


@router.get("/health")
async def adaption_health(settings: Settings = Depends(get_settings)) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    return success_response(service.health_check())


@router.get("/datasets")
async def list_adaption_datasets(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        return success_response(service.list_datasets())
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/datasets/upload")
async def upload_adaption_dataset(
    body: AdaptionDatasetUploadRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = await service.upload_dataset(
            organization_id=user.organization_id,
            file_path=body.file_path,
            name=body.name,
        )
        return success_response(res)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/datasets/adapt/estimate")
async def estimate_adaption_job(
    body: AdaptionAdaptRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = service.estimate_adaptation(
            dataset_id=body.dataset_id,
            column_mapping=body.column_mapping,
            recipes=body.recipes,
            training_type=body.training_type,
        )
        return success_response(res)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/datasets/adapt")
async def run_adaption_job(
    body: AdaptionAdaptRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = await service.run_adaptation(
            organization_id=user.organization_id,
            user_id=user.user_id,
            dataset_id=body.dataset_id,
            column_mapping=body.column_mapping,
            recipes=body.recipes,
            training_type=body.training_type,
            credit_approved=body.credit_approved,
        )
        return success_response(res)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/datasets/{dataset_id}/status")
async def get_adaption_dataset_status(
    dataset_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        return success_response(service.get_dataset_status(dataset_id))
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/download")
async def download_adaption_dataset(
    dataset_id: str,
    body: AdaptionDownloadRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = await service.download_adapted_dataset(
            organization_id=user.organization_id,
            dataset_id=dataset_id,
            file_format=body.file_format,
            output_path=body.output_path,
        )
        return success_response(res)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/training/recommend")
async def recommend_autoscientist_hyperparams(
    body: AdaptionTrainingRecommendRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        return success_response(service.recommend_hyperparams(dataset_id=body.dataset_id, model=body.model))
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/training")
async def create_autoscientist_run(
    body: AdaptionTrainingCreateRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = await service.create_training_run(
            organization_id=user.organization_id,
            dataset_id=body.dataset_id,
            model=body.model,
            training_method=body.training_method,
            data_format=body.data_format,
            column_mapping=body.column_mapping,
            max_iterations=body.max_iterations,
            target_win_rate=body.target_win_rate,
            credit_approved=body.credit_approved,
        )
        return success_response(res)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/training/{run_id}")
async def get_autoscientist_run(
    run_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        return success_response(service.get_training_run(run_id))
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/training/{run_id}/download")
async def download_autoscientist_checkpoint(
    run_id: str,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = AdaptionPlatformService(settings)
    try:
        res = await service.download_training_checkpoint(organization_id=user.organization_id, run_id=run_id)
        return success_response(res)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
