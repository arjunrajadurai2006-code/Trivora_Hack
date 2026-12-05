"""Notification listing and read-state endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from services.notification_service import NotificationService
from utilities.response_helpers import success_response

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("")
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=30, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = NotificationService(settings)
    items = await service.list_notifications(
        organization_id=user.organization_id,
        user_id=user.user_id,
        unread_only=unread_only,
        limit=limit,
    )
    return success_response(items)


@router.post("/{notification_id}/read")
async def mark_notification_read(
    notification_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = NotificationService(settings)
    ok = await service.mark_read(organization_id=user.organization_id, notification_id=notification_id)
    if not ok:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found.")
    return success_response({"notification_id": str(notification_id), "is_read": True})
