"""Generate leak-free training and evaluation JSONL datasets for Adaption & Evaluation Engine."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from configuration.settings import get_settings
from services.evaluation_dataset_service import EvaluationDatasetService


def main() -> None:
    settings = get_settings()
    svc = EvaluationDatasetService(settings)
    out_dir = settings.resolved_evaluation_output_dir

    train_cases = svc.build_project_echo_cases(split="train")
    eval_cases = svc.build_project_echo_cases(split="eval")

    train_res = svc.export_jsonl(train_cases, out_dir / "echo_train_dataset.jsonl")
    eval_res = svc.export_jsonl(eval_cases, out_dir / "echo_eval_dataset.jsonl")

    print("Training Dataset:", json.dumps(train_res, indent=2))
    print("Evaluation Dataset:", json.dumps(eval_res, indent=2))


if __name__ == "__main__":
    main()
