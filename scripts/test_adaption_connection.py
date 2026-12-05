"""Live verification script for Adaption Labs SDK (auth, hosted models, datasets, AutoScientist)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from configuration.settings import get_settings
from services.adaption_service import AdaptionPlatformService


def main() -> None:
    settings = get_settings()
    if not settings.adaption_api_key:
        print("ADAPTION_API_KEY is not set. Please set it in backend/.env before running live verification.")
        sys.exit(1)

    service = AdaptionPlatformService(settings)
    health = service.health_check()
    print("Adaption Health:", json.dumps(health, indent=2))
    if not health.get("connected"):
        sys.exit(2)

    resp = service.inference_client.build_sync_client().responses.create(
        model=settings.adaption_model,
        instructions="Reply concisely in one sentence.",
        input="Confirm PROJECT ECHO hosted inference connectivity.",
        max_output_tokens=80,
    )
    print("Sample Inference Output:", resp.output_text)
    print("Model Used:", resp.model)


if __name__ == "__main__":
    main()
