"""Tests for Evaluation Dataset Generation, Metrics, and JSON/Markdown Report Engine."""

from __future__ import annotations

from pathlib import Path

from configuration.settings import Settings
from services.evaluation_dataset_service import EvaluationDatasetService
from services.evaluation_metrics_service import EvaluationMetricsService
from services.evaluation_service import EvaluationService


def test_evaluation_dataset_generation_and_leakage_separation(tmp_path: Path) -> None:
    svc = EvaluationDatasetService()
    train_cases = svc.build_project_echo_cases(split="train")
    eval_cases = svc.build_project_echo_cases(split="eval")

    train_inputs = {c["input"] for c in train_cases}
    eval_inputs = {c["input"] for c in eval_cases}
    assert train_inputs.isdisjoint(eval_inputs)

    out_file = tmp_path / "eval.jsonl"
    export_res = svc.export_jsonl(eval_cases, out_file)
    assert export_res["validation"]["is_valid"] is True
    assert out_file.exists()


def test_deterministic_metrics_calculations() -> None:
    metrics = EvaluationMetricsService()
    assert metrics.precision_at_k(["a.txt", "b.txt"], "a.txt", k=2) == 0.5
    assert metrics.recall_at_k(["a.txt", "b.txt"], "a.txt", k=2) == 1.0
    assert metrics.reciprocal_rank(["b.txt", "a.txt"], "a.txt") == 0.5
    assert metrics.token_f1("prepare_threshold=None on port 6543", "Set prepare_threshold=None on port 6543") > 0.7


async def test_evaluation_service_runs_on_sample_data_and_writes_reports(tmp_path: Path) -> None:
    cfg = Settings(
        environment="test",
        evaluation_output_path=str(tmp_path),
        supabase_db_url=None,
        adaption_api_key=None,
    )
    svc = EvaluationService(cfg)
    report = await svc.run_evaluation(run_label="offline-baseline", use_live_llm=False, top_k=5)

    assert report["summary"]["total_cases"] >= 6
    assert report["summary"]["retrieval"]["recall_at_k"] >= 0.8
    assert Path(report["report_json_path"]).exists()
    assert Path(report["report_markdown_path"]).exists()

    cmp_res = EvaluationService.compare_reports(report, report)
    assert cmp_res["pass_rate_delta"] == 0.0
