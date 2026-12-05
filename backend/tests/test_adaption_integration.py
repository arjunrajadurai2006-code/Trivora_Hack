"""Tests for Adaption Labs hosted inference, error/rate-limit/timeout handling, Adaptive Data, and AutoScientist."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from adaption import APITimeoutError, AuthenticationError, RateLimitError

from ai_models.adaption_model import AdaptionInferenceClient, AdaptionProviderError
from configuration.settings import Settings
from services.adaption_service import AdaptionPlatformService


async def test_adaption_responses_create_and_usage_parsing() -> None:
    cfg = Settings(environment="test", adaption_api_key="pt_test_key", adaption_model="deepseek-v4-flash")
    client_wrapper = AdaptionInferenceClient(cfg)

    fake_response = SimpleNamespace(
        id="resp_001",
        status="completed",
        model="deepseek-v4-flash",
        output_text="Use prepare_threshold=None on port 6543.",
        usage=SimpleNamespace(input_tokens=50, output_tokens=12, total_tokens=62, cost=0.0001),
    )
    mock_async_client = MagicMock()
    mock_async_client.responses.create = AsyncMock(return_value=fake_response)
    mock_async_client.close = AsyncMock()

    with patch.object(client_wrapper, "build_async_client", return_value=mock_async_client):
        res = await client_wrapper.generate_response(prompt="How to fix PgBouncer?", instructions="Be concise.")

    assert res.provider == "adaption"
    assert res.model == "deepseek-v4-flash"
    assert res.response_id == "resp_001"
    assert res.usage["total_tokens"] == 62


async def test_adaption_error_handling_auth_rate_limit_and_timeout() -> None:
    cfg = Settings(environment="test", adaption_api_key="pt_test_key")
    client_wrapper = AdaptionInferenceClient(cfg)

    req = httpx.Request("POST", "https://api.prod.adaptionlabs.ai/api/v1/responses")
    resp_401 = httpx.Response(401, request=req)
    resp_429 = httpx.Response(429, request=req)

    mock_client = MagicMock()
    mock_client.close = AsyncMock()

    mock_client.responses.create = AsyncMock(side_effect=AuthenticationError("bad key", response=resp_401, body=None))
    with patch.object(client_wrapper, "build_async_client", return_value=mock_client):
        with pytest.raises(AdaptionProviderError) as exc_auth:
            await client_wrapper.generate_response(prompt="hi")
        assert exc_auth.value.status_code == 401

    mock_client.responses.create = AsyncMock(side_effect=RateLimitError("slow down", response=resp_429, body=None))
    with patch.object(client_wrapper, "build_async_client", return_value=mock_client):
        with pytest.raises(AdaptionProviderError) as exc_rate:
            await client_wrapper.generate_response(prompt="hi")
        assert exc_rate.value.status_code == 429
        assert exc_rate.value.retryable is True

    mock_client.responses.create = AsyncMock(side_effect=APITimeoutError(request=req))
    with patch.object(client_wrapper, "build_async_client", return_value=mock_client):
        with pytest.raises(AdaptionProviderError) as exc_timeout:
            await client_wrapper.generate_response(prompt="hi")
        assert exc_timeout.value.status_code == 504


async def test_adaptive_data_requires_credit_approval(org_a_id: uuid.UUID) -> None:
    cfg = Settings(
        environment="test",
        adaption_api_key="pt_test_key",
        adaption_require_credit_approval=True,
        supabase_db_url=None,
    )
    service = AdaptionPlatformService(cfg)

    fake_est = SimpleNamespace(
        dataset_id="ds_123",
        run_id=None,
        estimate=True,
        estimated_credits_consumed=1.25,
        estimated_minutes=2.0,
        credit_multiplier=1.0,
    )
    mock_sync = MagicMock()
    mock_sync.datasets.adapt.return_value = fake_est
    mock_sync.close = MagicMock()

    with patch.object(service, "_get_client", return_value=mock_sync):
        with pytest.raises(AdaptionProviderError) as exc:
            await service.run_adaptation(
                organization_id=org_a_id,
                user_id=uuid.uuid4(),
                dataset_id="ds_123",
                column_mapping={"prompt": "instruction", "completion": "expected_output"},
                credit_approved=False,
            )
    assert exc.value.status_code == 402
    assert "1.25" in str(exc.value)


def test_autoscientist_checkpoint_download_guard(org_a_id: uuid.UUID) -> None:
    cfg = Settings(environment="test", adaption_api_key="pt_test_key", supabase_db_url=None)
    service = AdaptionPlatformService(cfg)
    mock_sync = MagicMock()
    mock_sync.autoscientist.get.return_value = SimpleNamespace(
        id="run_abc", status="running", download_available=False
    )
    mock_sync.close = MagicMock()

    import asyncio

    with patch.object(service, "_get_client", return_value=mock_sync):
        with pytest.raises(AdaptionProviderError) as exc:
            asyncio.run(service.download_training_checkpoint(organization_id=org_a_id, run_id="run_abc"))
    assert exc.value.status_code == 409
