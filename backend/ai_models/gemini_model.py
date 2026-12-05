"""Optional secondary Gemini adapter (not required; Adaption is primary)."""

from __future__ import annotations

import json
import time
from typing import Any

from ai_models.adaption_model import InferenceResult
from configuration.settings import Settings, get_settings


class OptionalGeminiClient:
    """Optional secondary adapter using lazy import so google-genai is never mandatory."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    def is_available(self) -> bool:
        return bool(self.settings.gemini_api_key and self.settings.gemini_model)

    async def generate_response(
        self,
        *,
        prompt: str,
        instructions: str | None = None,
        temperature: float = 0.2,
    ) -> InferenceResult:
        if not self.is_available():
            raise RuntimeError("Optional Gemini provider is not configured.")
        try:
            from google import genai  # type: ignore
            from google.genai import types  # type: ignore
        except ImportError as exc:
            raise RuntimeError("Optional package 'google-genai' is not installed.") from exc

        start = time.perf_counter()
        client = genai.Client(api_key=self.settings.gemini_api_key)
        config = types.GenerateContentConfig(
            temperature=temperature,
            system_instruction=instructions or None,
        )
        response = client.models.generate_content(
            model=self.settings.gemini_model,
            contents=prompt,
            config=config,
        )
        latency_ms = round((time.perf_counter() - start) * 1000.0, 2)
        return InferenceResult(
            text=(getattr(response, "text", "") or "").strip(),
            model=self.settings.gemini_model or "gemini",
            provider="gemini",
            latency_ms=latency_ms,
            raw_status="completed",
        )

    async def generate_json(self, *, prompt: str, instructions: str, temperature: float = 0.1) -> tuple[dict[str, Any], InferenceResult]:
        res = await self.generate_response(prompt=prompt, instructions=instructions, temperature=temperature)
        try:
            parsed = json.loads(res.text)
        except json.JSONDecodeError:
            parsed = {"raw_text": res.text}
        return parsed if isinstance(parsed, dict) else {"items": parsed}, res
