"""Document upload, status, listing, deletion, and reprocessing endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile, status

from background_jobs.document_processing_job import process_document_job
from configuration.security import AuthenticatedUser, get_current_user, require_roles
from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query, execute_statement
from request_schemas.document_schema import DocumentStatusResponse, DocumentTextUploadRequest, DocumentUploadResponse
from services.document_upload_service import DocumentUploadService
from storage.document_storage import DocumentStorageService
from utilities.response_helpers import paginated_response, success_response

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_document(
    background_tasks: BackgroundTasks,
    project_id: UUID = Form(...),
    file: UploadFile = File(...),
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    payload = await file.read()
    upload_service = DocumentUploadService(settings)
    result = await upload_service.upload_file_bytes(
        user=user,
        project_id=project_id,
        filename=file.filename or "untitled.txt",
        content_type=file.content_type,
        payload=payload,
    )
    if result.duplicate_of is None and result.job_id is not None:
        background_tasks.add_task(
            process_document_job,
            organization_id=user.organization_id,
            document_id=result.document_id,
            job_id=result.job_id,
            raw_bytes=payload,
            settings=settings,
        )
    return result


@router.post("/upload-text", response_model=DocumentUploadResponse, status_code=status.HTTP_202_ACCEPTED)
async def upload_text_document(
    body: DocumentTextUploadRequest,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> DocumentUploadResponse:
    payload = body.content.encode("utf-8")
    safe_title = body.title.strip().replace(" ", "_")
    filename = safe_title if safe_title.endswith(".txt") else f"{safe_title}.txt"
    upload_service = DocumentUploadService(settings)
    result = await upload_service.upload_file_bytes(
        user=user,
        project_id=body.project_id,
        filename=filename,
        content_type="text/plain",
        payload=payload,
        metadata={**body.metadata, "document_type": body.document_type},
    )
    if result.duplicate_of is None and result.job_id is not None:
        background_tasks.add_task(
            process_document_job,
            organization_id=user.organization_id,
            document_id=result.document_id,
            job_id=result.job_id,
            raw_bytes=payload,
            settings=settings,
        )
    return result


@router.get("")
async def list_documents(
    project_id: UUID | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, object]:
    rows = await execute_query(
        """
        SELECT id, project_id, filename, mime_type, file_size_bytes, version, status, page_count, created_at, updated_at
        FROM documents
        WHERE organization_id = %s
          AND (%s::uuid IS NULL OR project_id = %s::uuid)
        ORDER BY created_at DESC
        LIMIT %s OFFSET %s
        """,
        (str(user.organization_id), str(project_id) if project_id else None, str(project_id) if project_id else None, limit, offset),
        organization_id=str(user.organization_id),
    )
    count_rows = await execute_query(
        "SELECT COUNT(*) AS total FROM documents WHERE organization_id = %s",
        (str(user.organization_id),),
        organization_id=str(user.organization_id),
    )
    total = int(count_rows[0]["total"]) if count_rows else len(rows)
    return paginated_response(rows, total=total, limit=limit, offset=offset)


@router.get("/{document_id}")
async def get_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, object]:
    rows = await execute_query(
        "SELECT * FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return success_response(rows[0])


@router.delete("/{document_id}")
async def delete_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    rows = await execute_query(
        "SELECT storage_path FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    storage = DocumentStorageService(settings)
    try:
        storage.delete_document(rows[0]["storage_path"])
    except Exception:
        pass
    await execute_statement(
        "DELETE FROM documents WHERE id = %s AND organization_id = %s",
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    return success_response({"deleted": True, "document_id": str(document_id)})


@router.post("/{document_id}/reprocess", status_code=status.HTTP_202_ACCEPTED)
async def reprocess_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(require_roles(["owner", "admin", "member"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, object]:
    rows = await execute_query(
        "SELECT id FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    background_tasks.add_task(
        process_document_job,
        organization_id=user.organization_id,
        document_id=document_id,
        settings=settings,
    )
    return success_response({"document_id": str(document_id), "status": "reprocessing_scheduled"})


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentStatusResponse:
    rows = await execute_query(
        """
        SELECT d.id AS document_id, d.status, d.error_message, d.updated_at,
               pj.status AS job_status, COALESCE(pj.attempts, 0) AS attempts,
               (SELECT COUNT(*) FROM document_chunks dc WHERE dc.document_id = d.id) AS chunk_count
        FROM documents d
        LEFT JOIN processing_jobs pj ON pj.document_id = d.id
        WHERE d.id = %s AND d.organization_id = %s
        ORDER BY pj.created_at DESC
        LIMIT 1
        """,
        (str(document_id), str(user.organization_id)),
        organization_id=str(user.organization_id),
    )
    if not rows:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return DocumentStatusResponse(**rows[0])
