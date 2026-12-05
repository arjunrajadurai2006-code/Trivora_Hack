"""Forgotten Knowledge Discovery API endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from ai_models.adaption_model import AdaptionProviderError
from configuration.security import AuthenticatedUser, get_current_user, require_roles
from configuration.settings import Settings, get_settings
from database.database_helpers import verify_project_belongs_to_org
from request_schemas.discovery_schema import DiscoveryAnalyzeRequest, DiscoveryFeedbackRequest
from services.forgotten_knowledge_service import ForgottenKnowledgeService
from utilities.response_helpers import paginated_response, success_response

router = APIRouter(prefix="/discoveries", tags=["Forgotten Knowledge Discovery"])


@router.post("/analyze")
async def analyze_for_forgotten_knowledge(
    body: DiscoveryAnalyzeRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    if not await verify_project_belongs_to_org(body.project_id, user.organization_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found.")

    service = ForgottenKnowledgeService(settings)
    try:
        discoveries = await service.analyze_and_discover(
            organization_id=user.organization_id,
            project_id=body.project_id,
            document_id=body.document_id,
            issue_text=body.issue_text,
            technologies=body.technologies,
            similarity_threshold=body.similarity_threshold,
            top_k=body.top_k,
            notify_user_id=user.user_id,
        )
        return success_response([d.model_dump(mode="json") for d in discoveries])
    except AdaptionProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("")
async def list_discoveries(
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = ForgottenKnowledgeService(settings)
    items = await service.list_discoveries(
        organization_id=user.organization_id,
        project_id=project_id,
        limit=limit,
        offset=offset,
    )
    return paginated_response(items, total=len(items), limit=limit, offset=offset)


@router.get("/{discovery_id}")
async def get_discovery(
    discovery_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = ForgottenKnowledgeService(settings)
    item = await service.get_discovery(organization_id=user.organization_id, discovery_id=discovery_id)
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Discovery not found.")
    return success_response(item)


@router.post("/{discovery_id}/feedback")
async def submit_discovery_feedback(
    discovery_id: UUID,
    body: DiscoveryFeedbackRequest,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = ForgottenKnowledgeService(settings)
    updated = await service.submit_feedback(
        organization_id=user.organization_id,
        discovery_id=discovery_id,
        feedback_status=body.feedback_status,
        feedback_notes=body.feedback_notes,
    )
    if not updated:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Discovery not found.")
    return success_response({"discovery_id": str(discovery_id), "feedback_status": body.feedback_status})
