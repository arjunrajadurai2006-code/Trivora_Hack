"""Hybrid search and knowledge source inspection endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from configuration.security import AuthenticatedUser, get_current_user
from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query
from request_schemas.search_schema import HybridSearchRequest, HybridSearchResponse
from services.hybrid_search_service import HybridSearchService
from utilities.response_helpers import success_response

router = APIRouter(tags=["Search & Knowledge"])


@router.post("/search", response_model=HybridSearchResponse)
async def hybrid_search(
    body: HybridSearchRequest,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> HybridSearchResponse:
    service = HybridSearchService(settings)
    return await service.search(
        organization_id=user.organization_id,
        query=body.query,
        project_id=body.project_id,
        date_from=body.date_from,
        date_to=body.date_to,
        top_k=body.top_k,
        vector_weight=body.vector_weight,
        keyword_weight=body.keyword_weight,
        rerank=body.rerank,
    )


@router.get("/knowledge/sources/{document_id}")
async def get_knowledge_sources(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, object]:
    doc_rows = await execute_query(
        "SELECT id, filename, project_id, status, page_count, created_at FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if not doc_rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source document not found.")

    chunks = await execute_query(
        """
        SELECT id AS chunk_id, chunk_index, page_number, section_title, content, token_count
        FROM document_chunks
        WHERE document_id = %s AND organization_id = %s
        ORDER BY chunk_index ASC
        """,
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    return success_response({"document": doc_rows[0], "chunks": chunks})


@router.get("/knowledge/{knowledge_id}")
async def get_knowledge_unit(
    knowledge_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, object]:
    chunk_rows = await execute_query(
        """
        SELECT dc.id, dc.document_id, dc.project_id, dc.chunk_index, dc.page_number,
               dc.section_title, dc.content, dc.token_count, d.filename, d.created_at AS upload_date
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE dc.id = %s AND dc.organization_id = %s
        LIMIT 1
        """,
        (str(knowledge_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if chunk_rows:
        return success_response({"kind": "document_chunk", "record": chunk_rows[0]})

    event_rows = await execute_query(
        "SELECT * FROM knowledge_events WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(knowledge_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if event_rows:
        return success_response({"kind": "knowledge_event", "record": event_rows[0]})

    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Knowledge unit not found.")
