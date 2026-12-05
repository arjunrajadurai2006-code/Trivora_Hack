"""Organizational memory and timeline endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from database.database_helpers import verify_project_belongs_to_org
from services.organizational_memory_service import OrganizationalMemoryService
from utilities.response_helpers import success_response

router = APIRouter(tags=["Organizational Memory"])


@router.get("/projects/{project_id}/memory")
async def get_project_memory(
    project_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if not await verify_project_belongs_to_org(project_id, user.organization_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")
    service = OrganizationalMemoryService(settings)
    memory = await service.get_project_memory(organization_id=user.organization_id, project_id=project_id)
    return success_response(memory)


@router.get("/timeline")
async def get_organizational_timeline(
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = OrganizationalMemoryService(settings)
    items = await service.get_timeline(organization_id=user.organization_id, limit=limit)
    return success_response(items)
