"""Knowledge graph entity and relationship traversal endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from services.knowledge_graph_service import KnowledgeGraphService
from utilities.response_helpers import paginated_response, success_response

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


@router.get("/entities")
async def list_entities(
    entity_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = KnowledgeGraphService(settings)
    items = await service.list_entities(
        organization_id=user.organization_id,
        entity_type=entity_type,
        limit=limit,
        offset=offset,
    )
    return paginated_response(items, total=len(items), limit=limit, offset=offset)


@router.get("/relationships")
async def list_relationships(
    relation_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = KnowledgeGraphService(settings)
    items = await service.list_relationships(
        organization_id=user.organization_id,
        relation_type=relation_type,
        limit=limit,
        offset=offset,
    )
    return paginated_response(items, total=len(items), limit=limit, offset=offset)


@router.get("/entity/{entity_id}")
async def get_entity_neighborhood(
    entity_id: UUID,
    max_depth: int = Query(default=2, ge=1, le=4),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    service = KnowledgeGraphService(settings)
    result = await service.get_entity_neighborhood(
        organization_id=user.organization_id,
        entity_id=entity_id,
        max_depth=max_depth,
    )
    if not result:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Entity not found.")
    return success_response(result)
