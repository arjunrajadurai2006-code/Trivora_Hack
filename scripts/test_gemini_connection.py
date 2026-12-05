"""Optional secondary Gemini connectivity test (not required for Adaption-first mode)."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from ai_models.gemini_model import OptionalGeminiClient


async def main() -> None:
    client = OptionalGeminiClient()
    if not client.is_available():
        print("Optional Gemini provider is not configured (GEMINI_API_KEY / GEMINI_MODEL unset). Skipping.")
        return
    res = await client.generate_response(prompt="Say OK.", instructions="Respond with OK.")
    print(f"Gemini ({res.model}) responded in {res.latency_ms}ms: {res.text}")


if __name__ == "__main__":
    asyncio.run(main())
