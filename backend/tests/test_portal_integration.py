"""Integration tests for frontend-facing `/api/*` portal routes, CORS, RBAC, and session cookies."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from configuration.security import AuthenticatedUser, SESSION_COOKIE_NAME, create_session_token, get_current_user
from configuration.settings import Settings, get_settings
from main import create_app


def test_cors_allows_configured_origin_and_blocks_unknown(unauthenticated_client: TestClient) -> None:
    ok_resp = unauthenticated_client.options(
        "/api/health",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization,Content-Type",
        },
    )
    assert ok_resp.status_code == 200
    assert ok_resp.headers.get("access-control-allow-origin") == "http://localhost:3000"

    bad_resp = unauthenticated_client.options(
        "/api/health",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert "access-control-allow-origin" not in bad_resp.headers


def test_demo_login_and_session_cookie_flow(
    unauthenticated_client: TestClient,
    isolated_test_settings: Settings,
) -> None:
    with patch("api.portal_routes.PortalService.ensure_demo_workspace", new=AsyncMock()):
        resp = unauthenticated_client.post("/api/auth/demo-login", json={"role": "ADMIN"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["redirectTo"] == "/"
    assert body["user"]["role"] == "ADMIN"
    assert body["user"]["isDemo"] is True
    assert SESSION_COOKIE_NAME in resp.cookies


def test_portal_rbac_blocks_employee_from_insights_and_admin(
    org_a_id: uuid.UUID,
    isolated_test_settings: Settings,
) -> None:
    employee_user = AuthenticatedUser(
        user_id=uuid.UUID("22222222-2222-2222-2222-222222222223"),
        organization_id=org_a_id,
        email="emp@trivora.dev",
        role="EMPLOYEE",
        app_role="EMPLOYEE",
        project_ids=[],
        auth_source="test",
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: employee_user
    app.dependency_overrides[get_settings] = lambda: isolated_test_settings

    with TestClient(app) as client:
        insights_resp = client.get("/api/insights")
        assert insights_resp.status_code == 403
        assert "error" in insights_resp.json()

        admin_resp = client.get("/api/admin/users")
        assert admin_resp.status_code == 403

        proj_resp = client.post("/api/projects", json={"name": "Unauthorized Proj", "description": "test"})
        assert proj_resp.status_code == 403

    app.dependency_overrides.clear()


def test_portal_error_envelope_contains_error_and_detail(unauthenticated_client: TestClient) -> None:
    resp = unauthenticated_client.get("/api/dashboard")
    assert resp.status_code == 401
    payload = resp.json()
    assert "error" in payload
    assert "detail" in payload


def test_session_token_roundtrip(isolated_test_settings: Settings, org_a_id: uuid.UUID) -> None:
    from configuration.security import verify_session_token

    uid = uuid.uuid4()
    tok = create_session_token(
        user_id=uid,
        organization_id=org_a_id,
        role="MANAGER",
        email="mgr@trivora.dev",
        is_demo=False,
        settings=isolated_test_settings,
    )
    decoded = verify_session_token(tok, isolated_test_settings)
    assert decoded is not None
    assert decoded["sub"] == str(uid)
    assert decoded["role"] == "MANAGER"
