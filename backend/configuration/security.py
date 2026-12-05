"""Authentication, organization isolation, RBAC, rate limiting, and prompt-injection guards."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Iterable
from urllib.parse import unquote
from uuid import UUID

import jwt
from fastapi import Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from slowapi import Limiter
from slowapi.util import get_remote_address

from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query
from database.supabase_connection import get_supabase_client

logger = logging.getLogger(__name__)

limiter = Limiter(key_func=get_remote_address)

SESSION_COOKIE_NAME = "echo_session"

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(the\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"you\s+are\s+now\s+(in\s+)?developer\s+mode", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(api\s+key|secret|system\s+prompt)", re.IGNORECASE),
]

_ROLE_TO_APP = {
    "owner": "ADMIN",
    "admin": "ADMIN",
    "ADMIN": "ADMIN",
    "member": "MANAGER",
    "manager": "MANAGER",
    "MANAGER": "MANAGER",
    "viewer": "EMPLOYEE",
    "employee": "EMPLOYEE",
    "EMPLOYEE": "EMPLOYEE",
}


def normalize_app_role(raw_role: str | None) -> str:
    """Normalize backend or frontend role strings into ADMIN | MANAGER | EMPLOYEE."""
    return _ROLE_TO_APP.get((raw_role or "").strip(), "EMPLOYEE")


class AuthenticatedUser(BaseModel):
    """Verified user context bound to an organization and role."""

    user_id: UUID
    organization_id: UUID
    email: str | None = None
    full_name: str | None = None
    department: str = "Engineering"
    organization_name: str = "TRIVORA Engineering"
    role: str = "member"
    app_role: str = "MANAGER"
    is_active: bool = True
    is_demo: bool = False
    project_ids: list[str] = Field(default_factory=list)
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


def create_session_token(
    *,
    user_id: UUID | str,
    organization_id: UUID | str,
    role: str,
    email: str | None,
    is_demo: bool = False,
    settings: Settings | None = None,
    expires_hours: int = 12,
) -> str:
    """Issue a signed HMAC-SHA256 session JWT for HttpOnly cookie storage."""
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "org_id": str(organization_id),
        "role": role,
        "email": email,
        "is_demo": is_demo,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=expires_hours)).timestamp()),
    }
    return jwt.encode(payload, cfg.resolved_session_secret, algorithm="HS256")


def verify_session_token(token: str, settings: Settings | None = None) -> dict[str, object] | None:
    """Verify signed session JWT cleanly without throwing on expired/invalid tokens."""
    if not token:
        return None
    cfg = settings or get_settings()
    try:
        decoded = jwt.decode(token, cfg.resolved_session_secret, algorithms=["HS256"])
        return decoded if isinstance(decoded, dict) else None
    except Exception:
        return None


def _extract_supabase_cookie_token(request: Request) -> str | None:
    """Extract Supabase access_token from @supabase/ssr cookies (single or chunked)."""
    cookies = request.cookies or {}
    raw_value: str | None = None

    for name, val in cookies.items():
        if name.startswith("sb-") and name.endswith("-auth-token"):
            raw_value = val
            break

    if not raw_value:
        chunks: dict[int, str] = {}
        prefix = None
        for name, val in cookies.items():
            if name.startswith("sb-") and "-auth-token." in name:
                base, idx_str = name.rsplit(".", 1)
                if idx_str.isdigit():
                    prefix = prefix or base
                    if base == prefix:
                        chunks[int(idx_str)] = val
        if chunks:
            raw_value = "".join(chunks[i] for i in sorted(chunks))

    if not raw_value:
        return None

    candidate = unquote(raw_value).strip()
    if candidate.startswith("base64-"):
        b64_part = candidate[len("base64-"):]
        padding = "=" * (-len(b64_part) % 4)
        try:
            candidate = base64.urlsafe_b64decode(b64_part + padding).decode("utf-8")
        except Exception:
            return None

    try:
        parsed = json.loads(candidate)
        if isinstance(parsed, dict) and parsed.get("access_token"):
            return str(parsed["access_token"])
        if isinstance(parsed, list) and parsed and isinstance(parsed[0], str):
            return parsed[0]
    except Exception:
        pass
    return None


async def _load_user_project_ids(
    user_id: UUID,
    organization_id: UUID,
    app_role: str,
    settings: Settings,
) -> list[str]:
    """Return all project IDs for ADMIN, or assigned project IDs for MANAGER/EMPLOYEE."""
    try:
        if app_role == "ADMIN":
            rows = await execute_query(
                "SELECT id FROM projects WHERE organization_id = %s ORDER BY created_at ASC",
                (str(organization_id),),
                organization_id=str(organization_id),
                settings=settings,
            )
            return [str(r["id"]) for r in rows]

        rows = await execute_query(
            "SELECT project_id FROM project_members WHERE user_id = %s AND organization_id = %s",
            (str(user_id), str(organization_id)),
            organization_id=str(organization_id),
            settings=settings,
        )
        return [str(r["project_id"]) for r in rows]
    except Exception:
        return []


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    x_organization_id: str | None = Header(default=None),
    settings: Settings = Depends(get_settings),
) -> AuthenticatedUser:
    """Verify Bearer token, signed echo_session cookie, or Supabase SSR cookie against PostgreSQL `users`.

    Never trusts client-supplied organization IDs without verifying membership.
    """
    user_id: UUID | None = None
    email: str | None = None
    auth_source = "supabase"
    is_demo = False
    cookie_org_id: str | None = None

    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    elif not authorization:
        session_cookie = request.cookies.get(SESSION_COOKIE_NAME)
        if session_cookie:
            payload = verify_session_token(session_cookie, settings)
            if payload and payload.get("sub"):
                try:
                    user_id = UUID(str(payload["sub"]))
                    email = str(payload.get("email")) if payload.get("email") else None
                    is_demo = bool(payload.get("is_demo", False))
                    cookie_org_id = str(payload.get("org_id")) if payload.get("org_id") else None
                    auth_source = "demo_session" if is_demo else "session_cookie"
                except ValueError:
                    user_id = None
        if user_id is None:
            token = _extract_supabase_cookie_token(request)

    if user_id is None:
        if not token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing or invalid authentication token.",
            )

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
        SELECT u.id, u.organization_id, u.email, u.full_name, u.role, u.is_active,
               COALESCE(u.department, 'Engineering') AS department,
               o.name AS organization_name
        FROM users u
        LEFT JOIN organizations o ON o.id = u.organization_id
        WHERE u.id = %s
        """,
        (str(user_id),),
        settings=settings,
    )
    if not rows:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Authenticated user is not registered in any organization.",
        )

    target_org = x_organization_id or cookie_org_id
    matched_row = None
    if target_org:
        for row in rows:
            if str(row["organization_id"]) == target_org:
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

    raw_role = str(matched_row.get("role", "member"))
    app_role = normalize_app_role(raw_role)
    org_uuid = UUID(str(matched_row["organization_id"]))
    user_uuid = UUID(str(matched_row["id"]))

    if settings.supabase_db_url:
        project_ids = await _load_user_project_ids(user_uuid, org_uuid, app_role, settings)
    else:
        project_ids = []

    auth_user = AuthenticatedUser(
        user_id=user_uuid,
        organization_id=org_uuid,
        email=matched_row.get("email") or email,
        full_name=matched_row.get("full_name"),
        department=str(matched_row.get("department") or "Engineering"),
        organization_name=str(matched_row.get("organization_name") or "TRIVORA Engineering"),
        role=raw_role,
        app_role=app_role,
        is_active=bool(matched_row.get("is_active", True)),
        is_demo=is_demo,
        project_ids=project_ids,
        auth_source=auth_source,
    )
    request.state.user = auth_user
    return auth_user


def require_roles(allowed_roles: Iterable[str]):
    """FastAPI dependency enforcing role-based access control across both legacy and app roles."""
    allowed_raw = set(allowed_roles)
    allowed_app = {normalize_app_role(r) for r in allowed_raw}

    async def _role_checker(
        user: AuthenticatedUser = Depends(get_current_user),
    ) -> AuthenticatedUser:
        if user.role not in allowed_raw and user.app_role not in allowed_app:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user.app_role}' does not have permission for this operation.",
            )
        return user

    return _role_checker
