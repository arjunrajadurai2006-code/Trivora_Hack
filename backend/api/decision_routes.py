"""Organizational decision retrieval endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from services.organizational_memory_service import OrganizationalMemoryService
from utilities.response_helpers import paginated_response, success_response

router = APIRouter(prefix="/decisions", tags=["Decisions"])


@router.get("")
async def list_decisions(
    project_id: UUID | None = Query(default=None),
    decision_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = OrganizationalMemoryService(settings)
    items = await service.list_decisions(
        organization_id=user.organization_id,
        project_id=project_id,
        status=decision_status,
        limit=limit,
        offset=offset,
    )
    return paginated_response(items, total=len(items), limit=limit, offset=offset)


@router.get("/{decision_id}")
async def get_decision(
    decision_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = OrganizationalMemoryService(settings)
    detail = await service.get_decision_detail(organization_id=user.organization_id, decision_id=decision_id)
    if not detail:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Decision not found.")
    return success_response(detail)
