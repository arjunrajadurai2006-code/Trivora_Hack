"""Shared pytest fixtures and environment isolation for PROJECT ECHO backend tests."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ["ENVIRONMENT"] = "test"

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from main import create_app


@pytest.fixture(autouse=True)
def isolated_test_settings():
    """Ensure unit tests never leak live credentials from backend/.env."""
    test_cfg = Settings(
        _env_file=None,
        environment="test",
        adaption_api_key=None,
        adaption_model="deepseek-v4-flash",
        adaption_base_url="https://api.prod.adaptionlabs.ai",
        supabase_url=None,
        supabase_publishable_key=None,
        supabase_secret_key=None,
        supabase_db_url=None,
    )
    get_settings.cache_clear()
    with (
        patch("configuration.settings.get_settings", return_value=test_cfg),
        patch("main.get_settings", return_value=test_cfg),
    ):
        yield test_cfg
    get_settings.cache_clear()


@pytest.fixture
def org_a_id() -> uuid.UUID:
    return uuid.UUID("11111111-1111-1111-1111-111111111111")


@pytest.fixture
def org_b_id() -> uuid.UUID:
    return uuid.UUID("99999999-9999-9999-9999-999999999999")


@pytest.fixture
def test_user(org_a_id: uuid.UUID) -> AuthenticatedUser:
    return AuthenticatedUser(
        user_id=uuid.UUID("22222222-2222-2222-2222-222222222222"),
        organization_id=org_a_id,
        email="architect@trivora.dev",
        role="owner",
        auth_source="test",
    )


@pytest.fixture
def app_client(test_user: AuthenticatedUser, isolated_test_settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: test_user
    app.dependency_overrides[get_settings] = lambda: isolated_test_settings
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def unauthenticated_client(isolated_test_settings: Settings) -> TestClient:
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: isolated_test_settings
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()
