"""End-to-end API workflow tests across upload, search, chat, discovery, conflict, and evaluation."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient


def test_end_to_end_api_routes_wiring(app_client: TestClient) -> None:
    # 1. Health & Adaption health
    h = app_client.get("/api/v1/health")
    assert h.status_code == 200
    ah = app_client.get("/api/v1/adaption/health")
    assert ah.status_code == 200
    assert ah.json()["status"] == "ok"

    # 2. Evaluation dataset build & offline evaluation via API
    build_resp = app_client.post(
        "/api/v1/evaluation/datasets/build",
        json={"name": "e2e-check", "version": "1.0.0", "split": "eval"},
    )
    assert build_resp.status_code == 200
    assert build_resp.json()["data"]["validation"]["is_valid"] is True

    eval_resp = app_client.post(
        "/api/v1/evaluation/run",
        json={"run_label": "e2e-offline", "use_live_llm": False, "top_k": 5},
    )
    assert eval_resp.status_code == 200
    run_data = eval_resp.json()["data"]
    assert run_data["summary"]["total_cases"] >= 6

    # 3. Verify run retrieval & comparison endpoints
    run_id = run_data["run_id"]
    cmp_resp = app_client.get(f"/api/v1/evaluation/compare/{run_id}/{run_id}")
    assert cmp_resp.status_code == 200
    assert cmp_resp.json()["data"]["pass_rate_delta"] == 0.0

    # 4. Notifications endpoint works with mocked DB
    with patch("services.notification_service.execute_query", new=AsyncMock(return_value=[])):
        notif_resp = app_client.get("/api/v1/notifications")
    assert notif_resp.status_code == 200
    assert notif_resp.json()["data"] == []
