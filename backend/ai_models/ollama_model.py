"""Optional local Ollama (Qwen2.5 7B) adapter for local development or explicit fallback."""

from __future__ import annotations

import json
import time
from typing import Any

import httpx

from ai_models.adaption_model import InferenceResult
from configuration.settings import Settings, get_settings


class OllamaClient:
    """Async REST client for local Ollama inference (disabled in production by default)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def generate_response(
        self,
        *,
        prompt: str,
        instructions: str | None = None,
        temperature: float = 0.2,
        json_mode: bool = False,
    ) -> InferenceResult:
        if not self.settings.ollama_enabled:
            raise RuntimeError("Ollama local inference is disabled (OLLAMA_ENABLED=false).")

        payload: dict[str, Any] = {
            "model": self.settings.ollama_model,
            "prompt": prompt,
            "stream": False,
            "options": {"temperature": temperature},
        }
        if instructions:
            payload["system"] = instructions
        if json_mode:
            payload["format"] = "json"

        start = time.perf_counter()
        async with httpx.AsyncClient(timeout=float(self.settings.request_timeout_seconds)) as client:
            resp = await client.post(f"{self.settings.ollama_base_url.rstrip('/')}/api/generate", json=payload)
            resp.raise_for_status()
            data = resp.json()

        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return InferenceResult(
            text=(data.get("response") or "").strip(),
            model=self.settings.ollama_model,
            provider="ollama",
            latency_ms=latency_ms,
            usage={
                "input_tokens": data.get("prompt_eval_count", 0),
                "output_tokens": data.get("eval_count", 0),
                "total_tokens": data.get("prompt_eval_count", 0) + data.get("eval_count", 0),
            },
            raw_status="completed" if data.get("done") else "partial",
        )

    async def generate_json(self, *, prompt: str, instructions: str, temperature: float = 0.1) -> tuple[dict[str, Any], InferenceResult]:
        result = await self.generate_response(
            prompt=prompt,
            instructions=instructions,
            temperature=temperature,
            json_mode=True,
        )
        try:
            parsed = json.loads(result.text)
        except json.JSONDecodeError:
            parsed = {"raw_text": result.text}
        return parsed if isinstance(parsed, dict) else {"items": parsed}, result

    async def check_health(self) -> dict[str, Any]:
        if not self.settings.ollama_enabled:
            return {"enabled": False, "connected": False, "model": self.settings.ollama_model}
        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(f"{self.settings.ollama_base_url.rstrip('/')}/api/tags")
                resp.raise_for_status()
                models = [m.get("name") for m in resp.json().get("models", [])]
                return {
                    "enabled": True,
                    "connected": True,
                    "model": self.settings.ollama_model,
                    "model_pulled": any(self.settings.ollama_model in (m or "") for m in models),
                }
        except Exception as exc:
            return {
                "enabled": True,
                "connected": False,
                "model": self.settings.ollama_model,
                "reason": type(exc).__name__,
            }
