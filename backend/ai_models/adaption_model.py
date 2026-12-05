"""Primary hosted AI inference adapter powered by the official Adaption Labs SDK."""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx
from adaption import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    Adaption,
    AsyncAdaption,
    AuthenticationError,
    RateLimitError,
)

from configuration.settings import Settings, get_settings

logger = logging.getLogger(__name__)

VERIFIED_HOSTED_MODELS = [
    "deepseek-v4-flash",
    "qwen3.8-27b",
    "qwen3.5-397b",
    "gemma-4-31b-it",
    "gemma-4-26b-a4b-it",
    "glm-5.3-flash",
    "glm-5.2",
    "nemotron-SEA-LION-v4.8-120b-a12b",
    "qwen-SEA-LION-v5-397b-a17b-plus",
]


@dataclass
class InferenceResult:
    """Standardized output returned by AI model providers."""

    text: str
    model: str
    provider: str
    latency_ms: float
    response_id: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    raw_status: str | None = None


class AdaptionProviderError(RuntimeError):
    """Typed error raised when Adaption hosted inference fails."""

    def __init__(self, message: str, *, status_code: int = 502, retryable: bool = False) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


class AdaptionInferenceClient:
    """Async/Sync wrapper around official `adaption` SDK (`responses.create` & `chat.completions.create`)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def _ensure_configured(self) -> str:
        if not self.settings.adaption_api_key:
            raise AdaptionProviderError(
                "ADAPTION_API_KEY is not configured.",
                status_code=503,
                retryable=False,
            )
        return self.settings.adaption_api_key

    def build_async_client(self) -> AsyncAdaption:
        api_key = self._ensure_configured()
        return AsyncAdaption(
            api_key=api_key,
            base_url=self.settings.adaption_base_url,
            timeout=httpx.Timeout(float(self.settings.request_timeout_seconds)),
            max_retries=2,
        )

    def build_sync_client(self) -> Adaption:
        api_key = self._ensure_configured()
        return Adaption(
            api_key=api_key,
            base_url=self.settings.adaption_base_url,
            timeout=httpx.Timeout(float(self.settings.request_timeout_seconds)),
            max_retries=2,
        )

    async def generate_response(
        self,
        *,
        prompt: str,
        instructions: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
        max_output_tokens: int = 1200,
        previous_response_id: str | None = None,
        store: bool = False,
        organization_id: str | None = None,
    ) -> InferenceResult:
        """Call Adaption's Responses API (`POST /api/v1/responses`)."""
        target_model = model or self.settings.adaption_model
        client = self.build_async_client()
        start = time.perf_counter()
        try:
            kwargs: dict[str, Any] = {
                "model": target_model,
                "input": prompt,
                "temperature": temperature,
                "max_output_tokens": max_output_tokens,
                "store": store,
            }
            if instructions:
                kwargs["instructions"] = instructions
            if previous_response_id:
                kwargs["previous_response_id"] = previous_response_id
            if organization_id:
                kwargs["x_organization_id"] = organization_id

            resp = await client.responses.create(**kwargs)
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)

            usage_dict: dict[str, Any] = {}
            if getattr(resp, "usage", None) is not None:
                usage_dict = {
                    "input_tokens": getattr(resp.usage, "input_tokens", 0),
                    "output_tokens": getattr(resp.usage, "output_tokens", 0),
                    "total_tokens": getattr(resp.usage, "total_tokens", 0),
                    "cost_usd": getattr(resp.usage, "cost", None),
                }

            return InferenceResult(
                text=(getattr(resp, "output_text", "") or "").strip(),
                model=getattr(resp, "model", target_model),
                provider="adaption",
                latency_ms=latency_ms,
                response_id=getattr(resp, "id", None),
                usage=usage_dict,
                raw_status=getattr(resp, "status", None),
            )
        except AuthenticationError as exc:
            raise AdaptionProviderError("Adaption API authentication failed.", status_code=401, retryable=False) from exc
        except RateLimitError as exc:
            raise AdaptionProviderError("Adaption API rate limit exceeded.", status_code=429, retryable=True) from exc
        except APITimeoutError as exc:
            raise AdaptionProviderError("Adaption API request timed out.", status_code=504, retryable=True) from exc
        except APIConnectionError as exc:
            raise AdaptionProviderError("Unable to reach Adaption API endpoint.", status_code=503, retryable=True) from exc
        except APIStatusError as exc:
            raise AdaptionProviderError(
                f"Adaption API error (status {getattr(exc, 'status_code', 502)}).",
                status_code=getattr(exc, "status_code", 502),
                retryable=getattr(exc, "status_code", 500) >= 500,
            ) from exc
        finally:
            await client.close()

    async def generate_json(
        self,
        *,
        prompt: str,
        instructions: str,
        model: str | None = None,
        temperature: float = 0.1,
        max_tokens: int = 1600,
    ) -> tuple[dict[str, Any], InferenceResult]:
        """Generate structured JSON via Adaption `chat.completions.create` (`json_object`)."""
        target_model = model or self.settings.adaption_model
        client = self.build_async_client()
        start = time.perf_counter()
        try:
            completion = await client.chat.completions.create(
                model=target_model,
                messages=[
                    {"role": "system", "content": instructions},
                    {"role": "user", "content": prompt},
                ],
                response_format={"type": "json_object"},
                temperature=temperature,
                max_completion_tokens=max_tokens,
            )
            latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
            content = ""
            if getattr(completion, "choices", None):
                content = (completion.choices[0].message.content or "").strip()

            usage_dict: dict[str, Any] = {}
            if getattr(completion, "usage", None) is not None:
                usage_dict = {
                    "input_tokens": getattr(completion.usage, "prompt_tokens", 0),
                    "output_tokens": getattr(completion.usage, "completion_tokens", 0),
                    "total_tokens": getattr(completion.usage, "total_tokens", 0),
                }

            parsed = _parse_json_safely(content)
            result = InferenceResult(
                text=content,
                model=getattr(completion, "model", target_model),
                provider="adaption",
                latency_ms=latency_ms,
                response_id=getattr(completion, "id", None),
                usage=usage_dict,
                raw_status="completed",
            )
            return parsed, result
        except AuthenticationError as exc:
            raise AdaptionProviderError("Adaption API authentication failed.", status_code=401, retryable=False) from exc
        except RateLimitError as exc:
            raise AdaptionProviderError("Adaption API rate limit exceeded.", status_code=429, retryable=True) from exc
        except APITimeoutError as exc:
            raise AdaptionProviderError("Adaption API request timed out.", status_code=504, retryable=True) from exc
        except APIConnectionError as exc:
            raise AdaptionProviderError("Unable to reach Adaption API endpoint.", status_code=503, retryable=True) from exc
        except APIStatusError as exc:
            raise AdaptionProviderError(
                f"Adaption API error (status {getattr(exc, 'status_code', 502)}).",
                status_code=getattr(exc, "status_code", 502),
                retryable=getattr(exc, "status_code", 500) >= 500,
            ) from exc
        finally:
            await client.close()

    async def stream_response(
        self,
        *,
        prompt: str,
        instructions: str | None = None,
        model: str | None = None,
        temperature: float = 0.2,
    ) -> AsyncIterator[str]:
        """Stream incremental output tokens from Adaption `responses.create(stream=True)`."""
        target_model = model or self.settings.adaption_model
        client = self.build_async_client()
        try:
            kwargs: dict[str, Any] = {
                "model": target_model,
                "input": prompt,
                "temperature": temperature,
                "stream": True,
            }
            if instructions:
                kwargs["instructions"] = instructions
            stream = await client.responses.create(**kwargs)
            async for event in stream:
                delta = getattr(event, "delta", None)
                if isinstance(delta, str) and delta:
                    yield delta
        finally:
            await client.close()

    async def list_hosted_models(self) -> list[str]:
        """Query live hosted models from `client.models.list(type='hosted')`."""
        client = self.build_async_client()
        try:
            response = await client.models.list(type="hosted")
            data = getattr(response, "data", None) or []
            return [str(getattr(m, "id", m)) for m in data]
        finally:
            await client.close()

    async def check_health(self) -> dict[str, Any]:
        """Verify Adaption API authentication and hosted model reachability."""
        if not self.settings.adaption_api_key:
            return {
                "connected": False,
                "configured": False,
                "primary_model": self.settings.adaption_model,
                "base_url": self.settings.adaption_base_url,
                "reason": "ADAPTION_API_KEY is not configured.",
            }
        try:
            models = await self.list_hosted_models()
            return {
                "connected": True,
                "configured": True,
                "primary_model": self.settings.adaption_model,
                "base_url": self.settings.adaption_base_url,
                "hosted_models_count": len(models),
                "configured_model_available": self.settings.adaption_model in models if models else None,
            }
        except AdaptionProviderError as exc:
            return {
                "connected": False,
                "configured": True,
                "primary_model": self.settings.adaption_model,
                "base_url": self.settings.adaption_base_url,
                "reason": str(exc),
            }
        except Exception as exc:
            return {
                "connected": False,
                "configured": True,
                "primary_model": self.settings.adaption_model,
                "base_url": self.settings.adaption_base_url,
                "reason": f"Unexpected error: {type(exc).__name__}",
            }


def _parse_json_safely(raw_text: str) -> dict[str, Any]:
    """Extract and parse JSON from model output safely."""
    if not raw_text:
        return {}
    try:
        loaded = json.loads(raw_text)
        return loaded if isinstance(loaded, dict) else {"items": loaded}
    except json.JSONDecodeError:
        match = re.search(r"\{[\s\S]*\}", raw_text)
        if match:
            try:
                loaded = json.loads(match.group(0))
                return loaded if isinstance(loaded, dict) else {"items": loaded}
            except json.JSONDecodeError:
                pass
    return {"raw_text": raw_text}
