"""Shared PostgreSQL query and audit-logging helpers."""

from __future__ import annotations

import json
import logging
from typing import Any
from uuid import UUID

from database.postgres_connection import execute_query, execute_statement

logger = logging.getLogger(__name__)


def vector_to_pg_literal(embedding: list[float]) -> str:
    """Convert a Python float vector into a pgvector literal string."""
    return "[" + ",".join(f"{float(v):.8f}" for v in embedding) + "]"


async def verify_project_belongs_to_org(project_id: UUID | str, organization_id: UUID | str) -> bool:
    """Confirm that a project exists and belongs to the authenticated organization."""
    rows = await execute_query(
        "SELECT id FROM projects WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(project_id), str(organization_id)),
        organization_id=str(organization_id),
    )
    return bool(rows)


async def record_audit_log(
    *,
    organization_id: UUID | str,
    user_id: UUID | str | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Persist an organizational audit event without failing caller flows on log error."""
    try:
        await execute_statement(
            """
            INSERT INTO audit_logs (organization_id, user_id, action, resource_type, resource_id, details, ip_address)
            VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s)
            """,
            (
                str(organization_id),
                str(user_id) if user_id else None,
                action,
                resource_type,
                resource_id,
                json.dumps(details or {}),
                ip_address,
            ),
            organization_id=str(organization_id),
        )
    except Exception as exc:
        logger.warning("Audit log write skipped (%s): %s", action, type(exc).__name__)
