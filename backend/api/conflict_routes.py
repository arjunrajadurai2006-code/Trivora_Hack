"""Conflict detection API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ai_models.adaption_model import AdaptionProviderError
from configuration.security import AuthenticatedUser, get_current_user, require_roles
from configuration.settings import Settings, get_settings
from request_schemas.decision_schema import ConflictAnalyzeRequest
from services.conflict_detection_service import ConflictDetectionService
from utilities.response_helpers import paginated_response, success_response

router = APIRouter(prefix="/conflicts", tags=["Conflicts"])


@router.post("/analyze")
async def analyze_conflicts(
    body: ConflictAnalyzeRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if not body.document_id and not body.statement_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Either document_id or statement_text is required.",
        )
    service = ConflictDetectionService(settings)
    try:
        conflicts = await service.analyze_conflicts(
            organization_id=user.organization_id,
            project_id=body.project_id,
            document_id=body.document_id,
            statement_text=body.statement_text,
        )
        return success_response(conflicts)
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("")
async def list_conflicts(
    resolution_status: str | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = ConflictDetectionService(settings)
    items = await service.list_conflicts(
        organization_id=user.organization_id,
        resolution_status=resolution_status,
        limit=limit,
        offset=offset,
    )
    return paginated_response(items, total=len(items), limit=limit, offset=offset)


@router.get("/{conflict_id}")
async def get_conflict(
    conflict_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = ConflictDetectionService(settings)
    item = await service.get_conflict(organization_id=user.organization_id, conflict_id=conflict_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conflict not found.")
    return success_response(item)
