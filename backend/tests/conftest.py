"""Shared pytest fixtures and environment isolation for PROJECT ECHO backend tests."""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("ENVIRONMENT", "test")
os.environ.setdefault("ADAPTION_MODEL", "deepseek-v4-flash")
os.environ.setdefault("ADAPTION_BASE_URL", "https://api.prod.adaptionlabs.ai")

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import get_settings
from main import create_app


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
def app_client(test_user: AuthenticatedUser) -> TestClient:
    get_settings.cache_clear()
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: test_user
    with TestClient(app) as client:
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
def unauthenticated_client() -> TestClient:
    get_settings.cache_clear()
    app = create_app()
    with TestClient(app) as client:
        yield client
