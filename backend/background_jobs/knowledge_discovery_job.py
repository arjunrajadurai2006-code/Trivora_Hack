"""Background Forgotten Knowledge Discovery trigger job."""

from __future__ import annotations

from uuid import UUID

from configuration.settings import Settings, get_settings
from services.forgotten_knowledge_service import ForgottenKnowledgeService


async def run_discovery_job(
    *,
    organization_id: UUID,
    project_id: UUID,
    document_id: UUID | None,
    issue_text: str,
    notify_user_id: UUID | None = None,
    settings: Settings | None = None,
) -> list[dict[str, object]]:
    service = ForgottenKnowledgeService(settings or get_settings())
    discoveries = await service.analyze_and_discover(
        organization_id=organization_id,
        project_id=project_id,
        document_id=document_id,
        issue_text=issue_text,
        notify_user_id=notify_user_id,
    )
    return [d.model_dump(mode="json") for d in discoveries]
