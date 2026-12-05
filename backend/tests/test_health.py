"""Tests for backend startup and health endpoints."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_root_endpoint(app_client: TestClient) -> None:
    resp = app_client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert "PROJECT ECHO" in body["service"]
    assert body["health"] == "/api/v1/health"


def test_health_endpoints(app_client: TestClient) -> None:
    resp = app_client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["primary_ai_provider"] == "adaption"
    assert data["primary_ai_model"] == "deepseek-v4-flash"

    models_resp = app_client.get("/api/v1/health/models")
    assert models_resp.status_code == 200
    mdata = models_resp.json()
    assert mdata["primary_provider"] == "adaption"
    assert mdata["embeddings"]["dimension"] == 384

    queue_resp = app_client.get("/api/v1/health/queue")
    assert queue_resp.status_code == 200
    assert "worker_mode" in queue_resp.json()
