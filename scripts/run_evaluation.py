"""Run PROJECT ECHO Evaluation Engine and output JSON + Markdown reports."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from configuration.settings import get_settings
from services.evaluation_service import EvaluationService


async def main() -> None:
    parser = argparse.ArgumentParser(description="Run PROJECT ECHO evaluation suite.")
    parser.add_argument("--label", default="baseline", help="Run label (e.g., baseline, adapted)")
    parser.add_argument("--offline", action="store_true", help="Run retrieval-only evaluation without calling Adaption LLM")
    args = parser.parse_args()

    settings = get_settings()
    service = EvaluationService(settings)
    report = await service.run_evaluation(
        run_label=args.label,
        use_live_llm=not args.offline,
    )
    print(json.dumps(report["summary"], indent=2))
    print("JSON report:", report["report_json_path"])
    print("Markdown report:", report["report_markdown_path"])


if __name__ == "__main__":
    asyncio.run(main())
