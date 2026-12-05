"""Verify optional local Ollama + Qwen2.5 7B service connectivity."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from ai_models.ollama_model import OllamaClient


async def main() -> None:
    client = OllamaClient()
    health = await client.check_health()
    print(json.dumps(health, indent=2))
    if health.get("enabled") and health.get("connected"):
        res = await client.generate_json(
            prompt='Return {"status": "ok"} as JSON.',
            instructions="Return strictly JSON.",
        )
        print("Sample JSON response:", res[0])


if __name__ == "__main__":
    asyncio.run(main())
