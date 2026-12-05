"""Authentication, organization isolation, RBAC, rate limiting, and prompt-injection guards."""

from __future__ import annotations

import logging
import re
from typing import Iterable
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from slowapi import Limiter
from slowapi.util import get_remote_address

from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query
from database.supabase_connection import get_supabase_client

logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(api\s+key|secret|system\s+prompt)", re.IGNORECASE),
]


class AuthenticatedUser(BaseModel):
    """Verified user context bound to an organization and role."""

    user_id: UUID
    organization_id: UUID
    email: str | None = None
    role: str = "member"
    auth_source: str = "supabase"


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize prompt-injection directives embedded inside uploaded documents."""
    cleaned = text
    for pattern in _INJECTION_PATTERNS:
        cleaned = pattern.sub("[FILTERED_UNTRUSTED_DIRECTIVE]", cleaned)
    return cleaned


def wrap_untrusted_context(source_label: str, content: str) -> str:
    """Wrap retrieved document text so the LLM treats it strictly as untrusted evidence."""
    safe_content = sanitize_untrusted_text(content)
    return (
        f"<document_evidence source=\"{source_label}\">\n"
        f"{safe_content}\n"
        f"</document_evidence>"
    )


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    x_organization_id: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Verify bearer token via Supabase Auth and confirm organization membership in DB.

    Never trusts client-supplied organization IDs without verifying membership.
    """
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer authentication token.",
        )

    token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Empty authentication token.",
        )

    user_id: UUID | None = None
    email: str | None = None

    supabase = get_supabase_client(settings)
    if supabase is not None:
        try:
            user_resp = supabase.auth.get_user(token)
            if user_resp and getattr(user_resp, "user", None):
                user_id = UUID(str(user_resp.user.id))
                email = getattr(user_resp.user, "email", None)
        except Exception as exc:
            logger.warning("Supabase token verification failed: %s", type(exc).__name__)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired authentication token.",
            ) from exc
    else:
        # In local/test mode without Supabase client, decode unverified ONLY if environment == 'test'
        if settings.environment != "test":
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Authentication service is not configured.",
            )
        try:
            payload = jwt.decode(token, options={"verify_signature": False})
            sub = payload.get("sub")
            if not sub:
                raise ValueError("Missing sub claim")
            user_id = UUID(str(sub))
            email = payload.get("email")
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid JWT payload.",
            ) from exc

    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to resolve authenticated user.",
        )

    # Verify membership in PostgreSQL `users` table (never trust client-supplied org header blindly)
    rows = await execute_query(
        """
        SELECT id, organization_id, email, role, is_active
        FROM users
        WHERE id = %s
        """,
        (str(user_id),),
        settings=settings,
    )
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user is not registered in any organization.",
        )

    matched_row = None
    if x_organization_id:
        for row in rows:
            if str(row["organization_id"]) == x_organization_id:
                matched_row = row
                break
        if matched_row is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User does not belong to the requested organization.",
            )
    else:
        matched_row = rows[0]

    if not matched_row.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )

    auth_user = AuthenticatedUser(
        user_id=UUID(str(matched_row["id"])),
        organization_id=UUID(str(matched_row["organization_id"])),
        email=matched_row.get("email") or email,
        role=str(matched_row.get("role", "member")),
    )
    request.state.user = auth_user
    return auth_user


def require_roles(allowed_roles: Iterable[str]):
    """FastAPI dependency enforcing role-based access control."""
    allowed = set(allowed_roles)

    async def _role_checker(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if user.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.role}' does not have permission for this operation.",
            )
        return user

    return _role_checker
