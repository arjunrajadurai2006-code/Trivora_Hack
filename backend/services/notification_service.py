"""Notification service with deduplication cooldowns."""

from __future__ import annotations

import json
import uuid
from typing import Any
from uuid import UUID

from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query, execute_statement


class NotificationService:
    """Manages user notifications with cooldown-based deduplication."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def create_notification_with_cooldown(
        self,
        *,
        organization_id: UUID | str,
        notification_type: str,
        title: str,
        message: str,
        cooldown_key: str,
        user_id: UUID | str | None = None,
        discovery_id: UUID | str | None = None,
        conflict_id: UUID | str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> UUID | None:
        """Create a notification unless an identical cooldown_key fired within cooldown window."""
        cooldown_hours = self.settings.notification_cooldown_hours
        recent = await execute_query(
            """
            SELECT id FROM notifications
            WHERE organization_id = %s
              AND cooldown_key = %s
              AND created_at >= NOW() - (%s || ' hours')::interval
            LIMIT 1
            """,
            (str(organization_id), cooldown_key, str(cooldown_hours)),
            organization_id=str(organization_id),
        )
        if recent:
            return None

        notification_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO notifications (
                id, organization_id, user_id, discovery_id, conflict_id,
                notification_type, title, message, payload, cooldown_key
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            """,
            (
                str(notification_id),
                str(organization_id),
                str(user_id) if user_id else None,
                str(discovery_id) if discovery_id else None,
                str(conflict_id) if conflict_id else None,
                notification_type,
                title[:200],
                message,
                json.dumps(payload or {}),
                cooldown_key,
            ),
            organization_id=str(organization_id),
        )
        return notification_id

    async def list_notifications(
        self,
        *,
        organization_id: UUID | str,
        user_id: UUID | str,
        unread_only: bool = False,
        limit: int = 30,
    ) -> list[dict[str, Any]]:
        return await execute_query(
            """
            SELECT * FROM notifications
            WHERE organization_id = %s
              AND (user_id IS NULL OR user_id = %s)
              AND (%s = FALSE OR is_read = FALSE)
            ORDER BY created_at DESC
            LIMIT %s
            """,
            (str(organization_id), str(user_id), unread_only, limit),
            organization_id=str(organization_id),
        )

    async def mark_read(self, *, organization_id: UUID | str, notification_id: UUID) -> bool:
        count = await execute_statement(
            """
            UPDATE notifications
            SET is_read = TRUE, read_at = NOW()
            WHERE id = %s AND organization_id = %s
            """,
            (str(notification_id), str(organization_id)),
            organization_id=str(organization_id),
        )
        return count > 0
