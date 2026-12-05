"""Evaluation engine API endpoints."""

from __future__ import annotations

import json
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from configuration.security import AuthenticatedUser, get_current_user, require_roles
from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query
from request_schemas.evaluation_schema import EvaluationDatasetBuildRequest, EvaluationRunRequest
from services.evaluation_dataset_service import EvaluationDatasetService
from services.evaluation_service import EvaluationService
from utilities.response_helpers import success_response

router = APIRouter(prefix="/evaluation", tags=["Evaluation Engine"])


@router.post("/datasets/build")
async def build_evaluation_dataset(
    body: EvaluationDatasetBuildRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    ds_service = EvaluationDatasetService(settings)
    cases = ds_service.build_project_echo_cases(split=body.split)
    out_path = settings.resolved_evaluation_output_dir / f"{body.name}_{body.split}.jsonl"
    exported = ds_service.export_jsonl(cases, out_path)
    dataset_id = await ds_service.save_dataset_metadata(
        organization_id=user.organization_id,
        name=body.name,
        version=body.version,
        split=body.split,
        file_path=str(out_path),
        cases=cases,
    )
    return success_response({"dataset_id": str(dataset_id), **exported})


@router.get("/datasets")
async def list_evaluation_datasets(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if not settings.supabase_db_url:
        return success_response([])
    rows = await execute_query(
        "SELECT * FROM evaluation_datasets WHERE organization_id = %s ORDER BY created_at DESC",
        (str(user.organization_id),),
        organization_id=str(user.organization_id),
    )
    return success_response(rows)


@router.post("/run")
async def run_evaluation(
    body: EvaluationRunRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = EvaluationService(settings)
    report = await service.run_evaluation(
        organization_id=user.organization_id,
        run_label=body.run_label,
        dataset_path=body.dataset_path,
        use_live_llm=body.use_live_llm,
        model_name=body.model_name,
        top_k=body.top_k,
    )
    return success_response(report)


@router.get("/runs")
async def list_evaluation_runs(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if settings.supabase_db_url:
        rows = await execute_query(
            "SELECT * FROM evaluation_runs WHERE organization_id = %s ORDER BY created_at DESC",
            (str(user.organization_id),),
            organization_id=str(user.organization_id),
        )
        return success_response(rows)

    out_dir = settings.resolved_evaluation_output_dir
    reports = []
    if out_dir.exists():
        for f in sorted(out_dir.glob("eval_*.json")):
            data = json.loads(f.read_text(encoding="utf-8"))
            reports.append(
                {
                    "run_id": data.get("run_id"),
                    "run_label": data.get("run_label"),
                    "summary": data.get("summary"),
                    "report_json_path": str(f),
                }
            )
    return success_response(reports)


@router.get("/runs/{run_id}")
async def get_evaluation_run(
    run_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    report = _find_report_by_run_id(settings.resolved_evaluation_output_dir, run_id)
    if report:
        return success_response(report)
    if settings.supabase_db_url:
        rows = await execute_query(
            "SELECT * FROM evaluation_runs WHERE id = %s AND organization_id = %s LIMIT 1",
            (run_id, str(user.organization_id)),
            organization_id=str(user.organization_id),
        )
        if rows:
            return success_response(rows[0])
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation run not found.")


@router.get("/runs/{run_id}/report")
async def get_evaluation_run_report(
    run_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    report = _find_report_by_run_id(settings.resolved_evaluation_output_dir, run_id)
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evaluation report not found.")
    return success_response(report)


@router.get("/compare/{baseline_id}/{experiment_id}")
async def compare_evaluation_runs(
    baseline_id: str,
    experiment_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    out_dir = settings.resolved_evaluation_output_dir
    baseline = _find_report_by_run_id(out_dir, baseline_id)
    experiment = _find_report_by_run_id(out_dir, experiment_id)
    if not baseline or not experiment:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="One or both evaluation reports not found.")
    return success_response(EvaluationService.compare_reports(baseline, experiment))


def _find_report_by_run_id(out_dir: Path, run_id: str) -> dict[str, object] | None:
    if not out_dir.exists():
        return None
    for f in out_dir.glob("eval_*.json"):
        data = json.loads(f.read_text(encoding="utf-8"))
        if str(data.get("run_id")) == run_id or str(data.get("run_id", "")).startswith(run_id):
            return data
    return None
