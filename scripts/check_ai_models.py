"""Inspect configured AI models (Adaption primary, BGE-small local, optional Ollama)."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from ai_models.ai_model_router import AIModelRouter


async def main() -> None:
    router = AIModelRouter()
    report = await router.check_all_models_health()
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
