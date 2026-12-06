"""Frontend-compatible `/api/*` portal routes backed by FastAPI, Supabase, and Adaption."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, Field

from background_jobs.document_processing_job import process_document_job
from configuration.security import (
    SESSION_COOKIE_NAME,
    AuthenticatedUser,
    create_session_token,
    get_current_user,
    normalize_app_role,
    require_roles,
)
from configuration.settings import Settings, get_settings
from database.database_helpers import record_audit_log, vector_to_pg_literal, verify_project_belongs_to_org
from database.postgres_connection import execute_query, execute_statement
from database.supabase_connection import get_supabase_client
from services.document_upload_service import DocumentUploadService
from services.embedding_service import EmbeddingService
from services.forgotten_knowledge_service import ForgottenKnowledgeService
from services.knowledge_graph_service import KnowledgeGraphService
from services.portal_service import (
    DEMO_ORG_ID,
    DEMO_USERS,
    PortalService,
    _scope_project_filter,
    format_auth_user_payload,
)
from storage.document_storage import DocumentStorageService

_SUBMISSION_CATEGORY_MAP = {
    "meeting_transcript": "Meeting Transcript",
    "decision": "Decision Record",
    "problem": "Technical Discussion",
    "solution": "Technical Discussion",
    "knowledge_record": "Research Notes",
    "project_update": "Project Report",
    "report": "Project Report",
    "document": "Project Report",
}


def _category_for_source_type(source_type: str | None) -> str:
    return _SUBMISSION_CATEGORY_MAP.get((source_type or "").strip().lower(), "Project Report")


async def _queue_existing_document_reprocess(
    *,
    organization_id: UUID,
    document_id: UUID,
    background_tasks: BackgroundTasks,
    settings: Settings,
    raw_bytes: bytes | None = None,
) -> UUID:
    """Reset document status to pending, record a fresh processing job, and schedule ingestion."""
    org_id = str(organization_id)
    await execute_statement(
        "UPDATE documents SET status = 'pending', error_message = NULL, updated_at = NOW() WHERE id = %s AND organization_id = %s",
        (str(document_id), org_id),
        organization_id=org_id,
    )
    job_id = uuid.uuid4()
    await execute_statement(
        """
        INSERT INTO processing_jobs (id, organization_id, document_id, job_type, status)
        VALUES (%s, %s, %s, 'document_ingestion', 'pending')
        """,
        (str(job_id), org_id, str(document_id)),
        organization_id=org_id,
    )
    background_tasks.add_task(
        process_document_job,
        organization_id=organization_id,
        document_id=document_id,
        job_id=job_id,
        raw_bytes=raw_bytes,
        settings=settings,
    )
    return job_id


async def _ingest_content_into_knowledge_memory(
    *,
    user: AuthenticatedUser,
    settings: Settings,
    background_tasks: BackgroundTasks,
    project_id: UUID,
    filename: str,
    content_type: str | None,
    payload: bytes,
    title: str,
    category: str,
    summary: str = "",
    submission_type: str = "document",
    submission_status: str = "SUBMITTED",
    submission_body: str | None = None,
    metadata_extra: dict[str, Any] | None = None,
    create_submission: bool = True,
) -> dict[str, Any]:
    """Centralized portal ingestion flow: validate, dedupe, store in Supabase, create/link submission, and queue AI indexing."""
    org_id = str(user.organization_id)
    clean_title = title.strip() or Path(filename.replace("\\", "/")).stem or "Untitled Document"
    clean_summary = summary.strip()
    meta = {
        "title": clean_title,
        "category": category,
        "summary": clean_summary,
        **(metadata_extra or {}),
    }

    upload_res = await DocumentUploadService(settings).upload_file_bytes(
        user=user,
        project_id=project_id,
        filename=filename,
        content_type=content_type,
        payload=payload,
        metadata=meta,
    )

    if upload_res.duplicate_of is not None:
        requeued = False
        job_id = upload_res.job_id
        effective_status = upload_res.status
        if upload_res.status == "failed":
            job_id = await _queue_existing_document_reprocess(
                organization_id=user.organization_id,
                document_id=upload_res.document_id,
                background_tasks=background_tasks,
                settings=settings,
                raw_bytes=payload,
            )
            requeued = True
            effective_status = "pending"
        return {
            "upload": upload_res,
            "document_id": upload_res.document_id,
            "job_id": job_id,
            "status": effective_status,
            "duplicate": True,
            "duplicate_of": upload_res.duplicate_of,
            "requeued": requeued,
            "submission_id": None,
            "message": (
                f"Re-queued previously failed duplicate '{upload_res.filename}' for Knowledge Memory indexing."
                if requeued
                else f"Skipped duplicate: '{upload_res.filename}' is already indexed in Knowledge Memory."
            ),
        }

    await execute_statement(
        """
        UPDATE documents
        SET title = %s,
            category = %s,
            summary = %s,
            metadata = COALESCE(metadata, '{}'::jsonb) || %s::jsonb,
            updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        """,
        (clean_title, category, clean_summary, json.dumps(meta), str(upload_res.document_id), org_id),
        organization_id=org_id,
    )

    if upload_res.job_id is not None:
        background_tasks.add_task(
            process_document_job,
            organization_id=user.organization_id,
            document_id=upload_res.document_id,
            job_id=upload_res.job_id,
            raw_bytes=payload,
            settings=settings,
        )

    submission_id: UUID | None = None
    if create_submission:
        submission_id = uuid.uuid4()
        safe_sub_status = submission_status if submission_status in ("DRAFT", "SUBMITTED") else "SUBMITTED"
        body_text = (submission_body if submission_body is not None else clean_summary) or f"Uploaded document {upload_res.filename}"
        await execute_statement(
            """
            INSERT INTO submissions (
                id, organization_id, project_id, author_id, document_id, type,
                title, content, file_name, status
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                str(submission_id),
                org_id,
                str(project_id),
                str(user.user_id),
                str(upload_res.document_id),
                submission_type,
                clean_title,
                body_text,
                upload_res.filename,
                safe_sub_status,
            ),
            organization_id=org_id,
        )

    return {
        "upload": upload_res,
        "document_id": upload_res.document_id,
        "job_id": upload_res.job_id,
        "status": upload_res.status,
        "duplicate": False,
        "duplicate_of": None,
        "requeued": False,
        "submission_id": submission_id,
        "message": f"Uploaded '{upload_res.filename}' and queued Knowledge Memory ingestion.",
    }

router = APIRouter(tags=["Frontend Portal API"])


# ------------------------------------------------------------------
# Request payloads matching existing frontend forms
# ------------------------------------------------------------------
class DemoLoginBody(BaseModel):
    role: str = Field(..., pattern="^(ADMIN|MANAGER|EMPLOYEE)$")


class ProjectBody(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = ""
    status: str | None = None


class ProjectMemberBody(BaseModel):
    userId: UUID
    teamRole: str = Field(default="member", pattern="^(lead|member)$")


class RemoveMemberBody(BaseModel):
    userId: UUID


class DocumentPatchBody(BaseModel):
    title: str | None = None
    category: str | None = None
    summary: str | None = None


class ChunkCreateBody(BaseModel):
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=1)
    recordType: str = "insight"


class TextIngestBody(BaseModel):
    projectId: UUID
    sourceType: str = "meeting_transcript"
    title: str = Field(..., min_length=1)
    content: str = Field(..., min_length=10)


class AssistantQueryBody(BaseModel):
    question: str = Field(..., min_length=1, max_length=4000)
    conversationId: UUID | None = None
    projectId: UUID | None = None


class DiscoveryPatchBody(BaseModel):
    status: str = Field(..., pattern="^(reviewed|dismissed)$")


class DiscoveryScanBody(BaseModel):
    projectId: UUID
    title: str = Field(..., min_length=2)
    description: str = Field(..., min_length=10)


class DecisionCreateBody(BaseModel):
    projectId: UUID
    title: str = Field(..., min_length=2)
    rationale: str = Field(..., min_length=5)


class ProblemCreateBody(BaseModel):
    projectId: UUID
    title: str = Field(..., min_length=2)
    description: str = Field(..., min_length=5)
    severity: str = "medium"


class SolutionCreateBody(BaseModel):
    projectId: UUID
    problemId: UUID | None = None
    title: str = Field(..., min_length=2)
    description: str = Field(..., min_length=5)


class SolutionPatchBody(BaseModel):
    id: UUID
    verified: bool = True


class SubmissionBody(BaseModel):
    projectId: UUID
    type: str = "report"
    title: str = Field(..., min_length=2)
    content: str = Field(..., min_length=5)
    status: str = Field(default="SUBMITTED", pattern="^(DRAFT|SUBMITTED)$")


class SubmissionPatchBody(BaseModel):
    title: str | None = None
    content: str | None = None
    status: str | None = Field(default=None, pattern="^(DRAFT|SUBMITTED)$")
    resubmitComment: str | None = None


class SubmissionReviewBody(BaseModel):
    decision: str = Field(..., pattern="^(START_REVIEW|APPROVED|REJECTED)$")
    reviewNotes: str = ""


class ReportCreateBody(BaseModel):
    projectId: UUID
    reportType: str = "meeting_transcript"
    title: str = Field(..., min_length=2)
    body: str = Field(..., min_length=10)
    participants: list[str] = Field(default_factory=list)
    submissionStatus: str = Field(default="SUBMITTED", pattern="^(DRAFT|SUBMITTED)$")


class NotificationPatchBody(BaseModel):
    markAll: bool = True


class PreferencesPatchBody(BaseModel):
    forgottenAlertsEnabled: bool = True
    weeklyDigestEnabled: bool = False


class AdminSettingsPatchBody(BaseModel):
    orgName: str = Field(..., min_length=2, max_length=160)


class AdminUserCreateBody(BaseModel):
    email: str
    password: str = Field(..., min_length=8)
    fullName: str = Field(..., min_length=1)
    department: str = "Engineering"
    role: str = Field(default="EMPLOYEE", pattern="^(ADMIN|MANAGER|EMPLOYEE)$")


class AdminUserPatchBody(BaseModel):
    fullName: str | None = None
    department: str | None = None
    isActive: bool | None = None


class AdminUserRoleBody(BaseModel):
    role: str = Field(..., pattern="^(ADMIN|MANAGER|EMPLOYEE)$")


# ------------------------------------------------------------------
# Health & Auth
# ------------------------------------------------------------------
@router.get("/health")
async def portal_health(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    return {
        "status": "ok",
        "service": settings.app_name,
        "primary_ai_provider": settings.ai_primary_provider,
        "primary_ai_model": settings.adaption_model,
    }


@router.post("/auth/demo-login")
async def demo_login(
    body: DemoLoginBody,
    response: Response,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    portal = PortalService(settings)
    await portal.ensure_demo_workspace()

    demo_user = DEMO_USERS[body.role]
    token = create_session_token(
        user_id=demo_user["id"],
        organization_id=DEMO_ORG_ID,
        role=demo_user["role"],
        email=demo_user["email"],
        is_demo=True,
        settings=settings,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=settings.environment == "production",
        max_age=12 * 3600,
        path="/",
    )
    return {
        "redirectTo": "/",
        "user": {
            "id": str(demo_user["id"]),
            "email": demo_user["email"],
            "fullName": demo_user["full_name"],
            "department": demo_user["department"],
            "isActive": True,
            "organizationId": str(DEMO_ORG_ID),
            "organizationName": "TRIVORA Demo Organization",
            "isDemo": True,
            "role": demo_user["role"],
            "projectIds": [],
        },
    }


@router.get("/auth/session")
async def auth_session(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    return {"user": format_auth_user_payload(user)}


@router.post("/auth/logout")
async def auth_logout(response: Response) -> dict[str, Any]:
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


# ------------------------------------------------------------------
# Dashboard & Insights
# ------------------------------------------------------------------
@router.get("/dashboard")
async def portal_dashboard(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await PortalService(settings).get_dashboard(user)


@router.get("/insights")
async def portal_insights(
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await PortalService(settings).get_insights(user)


# ------------------------------------------------------------------
# Projects & Teams
# ------------------------------------------------------------------
@router.get("/projects")
async def portal_list_projects(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return {"projects": await PortalService(settings).list_projects(user)}


@router.post("/projects")
async def portal_create_project(
    body: ProjectBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    proj = await PortalService(settings).create_project(user, body.name, body.description)
    return {"project": proj}


@router.patch("/projects/{project_id}")
async def portal_update_project(
    project_id: UUID,
    body: ProjectBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if user.app_role != "ADMIN" and str(project_id) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not authorized for this project.")
    rows = await execute_query(
        """
        UPDATE projects
        SET name = %s, description = %s, status = COALESCE(%s, status), updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        RETURNING *
        """,
        (body.name.strip(), body.description.strip(), body.status, str(project_id), org_id),
        organization_id=org_id,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"project": rows[0]}


@router.delete("/projects/{project_id}")
async def portal_delete_project(
    project_id: UUID,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        "DELETE FROM projects WHERE id = %s AND organization_id = %s",
        (str(project_id), org_id),
        organization_id=org_id,
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"deleted": True}


@router.post("/projects/{project_id}/members")
async def portal_assign_member(
    project_id: UUID,
    body: ProjectMemberBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if not await verify_project_belongs_to_org(project_id, user.organization_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    if user.app_role != "ADMIN" and str(project_id) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not authorized to manage this project.")
    target_user = await execute_query(
        "SELECT id FROM users WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(body.userId), org_id),
        organization_id=org_id,
    )
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found in organization.")
    await execute_statement(
        """
        INSERT INTO project_members (organization_id, project_id, user_id, team_role)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (project_id, user_id) DO UPDATE SET team_role = EXCLUDED.team_role
        """,
        (org_id, str(project_id), str(body.userId), body.teamRole),
        organization_id=org_id,
    )
    return {"ok": True}


@router.delete("/projects/{project_id}/members")
async def portal_remove_member(
    project_id: UUID,
    body: RemoveMemberBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if user.app_role != "ADMIN" and str(project_id) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not authorized for this project.")
    await execute_statement(
        "DELETE FROM project_members WHERE project_id = %s AND user_id = %s AND organization_id = %s",
        (str(project_id), str(body.userId), org_id),
        organization_id=org_id,
    )
    return {"ok": True}


@router.get("/team/directory")
async def portal_team_directory(
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        """
        SELECT id, email, COALESCE(full_name, email) AS full_name,
               COALESCE(department, 'Engineering') AS department, role
        FROM users
        WHERE organization_id = %s AND is_active = TRUE
        ORDER BY full_name ASC
        """,
        (org_id,),
        organization_id=org_id,
    )
    return {
        "members": [
            {
                "id": str(r["id"]),
                "email": r["email"],
                "fullName": r["full_name"],
                "department": r["department"],
                "role": normalize_app_role(r["role"]),
            }
            for r in rows
        ]
    }


# ------------------------------------------------------------------
# Knowledge Library & Documents
# ------------------------------------------------------------------
@router.get("/documents")
async def portal_list_documents(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return {"documents": await PortalService(settings).list_documents(user)}


@router.post("/documents/upload")
async def portal_upload_document(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    projectId: UUID = Form(...),
    title: str = Form(""),
    category: str = Form("Project Report"),
    summary: str = Form(""),
    submissionStatus: str = Form("SUBMITTED"),
    submissionType: str = Form("document"),
    relativePath: str = Form(""),
    sourcePage: str = Form("library"),
    participants: str = Form(""),
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if user.app_role != "ADMIN" and str(projectId) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")

    payload = await file.read()
    raw_name = (file.filename or "").strip()
    if not raw_name:
        slug_base = re.sub(r"[^A-Za-z0-9._-]+", "_", title.strip()) or "untitled"
        raw_name = f"{slug_base}.txt"

    participants_list = [p.strip() for p in participants.split(",") if p.strip()]
    extra_meta: dict[str, Any] = {"source_page": sourcePage or "library"}
    if relativePath.strip():
        extra_meta["relative_path"] = relativePath.strip()
    if participants_list:
        extra_meta["participants"] = participants_list

    clean_sub_type = submissionType.strip() or "document"
    if clean_sub_type not in {"document", "report", "project_update", "meeting_transcript", "decision", "problem", "solution", "knowledge_record"}:
        clean_sub_type = "document"

    ingested = await _ingest_content_into_knowledge_memory(
        user=user,
        settings=settings,
        background_tasks=background_tasks,
        project_id=projectId,
        filename=raw_name,
        content_type=file.content_type,
        payload=payload,
        title=title.strip() or Path(raw_name.replace("\\", "/")).stem,
        category=category.strip() or _category_for_source_type(clean_sub_type),
        summary=summary,
        submission_type=clean_sub_type,
        submission_status=submissionStatus,
        metadata_extra=extra_meta,
        create_submission=True,
    )
    upload_res = ingested["upload"]
    return {
        "document": {
            **upload_res.model_dump(mode="json"),
            "id": str(ingested["document_id"]),
            "job_id": str(ingested["job_id"]) if ingested["job_id"] else None,
            "status": ingested["status"],
            "duplicate": ingested["duplicate"],
            "duplicate_of": str(ingested["duplicate_of"]) if ingested["duplicate_of"] else None,
            "requeued": ingested["requeued"],
            "submission_id": str(ingested["submission_id"]) if ingested["submission_id"] else None,
            "message": ingested["message"],
        }
    }


@router.get("/documents/{document_id}")
async def portal_get_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await PortalService(settings).get_document_detail(user, document_id)


@router.patch("/documents/{document_id}")
async def portal_update_document(
    document_id: UUID,
    body: DocumentPatchBody,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        """
        UPDATE documents
        SET title = COALESCE(%s, title),
            category = COALESCE(%s, category),
            summary = COALESCE(%s, summary),
            updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        RETURNING *
        """,
        (body.title, body.category, body.summary, str(document_id), org_id),
        organization_id=org_id,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {"document": rows[0]}


@router.delete("/documents/{document_id}")
async def portal_delete_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        "SELECT uploaded_by, storage_path FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), org_id),
        organization_id=org_id,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Document not found.")
    if user.app_role == "EMPLOYEE" and str(rows[0].get("uploaded_by")) != str(user.user_id):
        raise HTTPException(status_code=403, detail="Only owners, managers, or admins can delete this document.")
    try:
        DocumentStorageService(settings).delete_document(rows[0]["storage_path"])
    except Exception:
        pass
    await execute_statement(
        "DELETE FROM documents WHERE id = %s AND organization_id = %s",
        (str(document_id), org_id),
        organization_id=org_id,
    )
    return {"deleted": True}


@router.get("/documents/{document_id}/download")
async def portal_download_document(
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    url = await PortalService(settings).create_signed_download_url(user, document_id)
    return {"url": url}


@router.post("/documents/{document_id}/chunks")
async def portal_add_chunk(
    document_id: UUID,
    body: ChunkCreateBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    doc_rows = await execute_query(
        "SELECT project_id FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), org_id),
        organization_id=org_id,
    )
    if not doc_rows:
        raise HTTPException(status_code=404, detail="Document not found.")

    idx_rows = await execute_query(
        "SELECT COALESCE(MAX(chunk_index), -1) + 1 AS next_idx FROM document_chunks WHERE document_id = %s",
        (str(document_id),),
        organization_id=org_id,
    )
    next_idx = int(idx_rows[0]["next_idx"])
    vecs, _ = EmbeddingService(settings).embed_texts([f"{body.title}\n{body.content}"])
    chunk_id = uuid.uuid4()
    rows = await execute_query(
        """
        INSERT INTO document_chunks (
            id, organization_id, project_id, document_id, chunk_index,
            page_number, section_title, content, token_count, metadata, embedding
        )
        VALUES (%s, %s, %s, %s, %s, 1, %s, %s, %s, %s::jsonb, %s::vector)
        RETURNING id, chunk_index, section_title AS title, content, page_number, section_title AS section_ref, created_at
        """,
        (
            str(chunk_id),
            org_id,
            str(doc_rows[0]["project_id"]),
            str(document_id),
            next_idx,
            body.title.strip(),
            body.content.strip(),
            max(1, len(body.content) // 4),
            json.dumps({"record_type": body.recordType}),
            vector_to_pg_literal(vecs[0]),
        ),
        organization_id=org_id,
    )
    c = rows[0]
    return {
        "chunk": {
            "id": str(c["id"]),
            "chunk_index": int(c["chunk_index"]),
            "title": c["title"],
            "content": c["content"],
            "page_number": c.get("page_number"),
            "section_ref": c.get("section_ref"),
            "record_type": body.recordType,
            "created_at": c["created_at"].isoformat() if c.get("created_at") else "",
        }
    }


@router.post("/documents/{document_id}/ingest")
async def portal_reprocess_document(
    document_id: UUID,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    doc_rows = await execute_query(
        "SELECT id, project_id FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(document_id), org_id),
        organization_id=org_id,
    )
    if not doc_rows:
        raise HTTPException(status_code=404, detail="Document not found.")
    if user.app_role != "ADMIN" and str(doc_rows[0]["project_id"]) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")

    job_id = await _queue_existing_document_reprocess(
        organization_id=user.organization_id,
        document_id=document_id,
        background_tasks=background_tasks,
        settings=settings,
    )
    return {"ingestion": {"status": "queued", "document_id": str(document_id), "job_id": str(job_id)}}


@router.post("/knowledge/ingest-text")
async def portal_ingest_text(
    body: TextIngestBody,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if user.app_role != "ADMIN" and str(body.projectId) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")

    raw_bytes = body.content.encode("utf-8")
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", body.title.strip())[:80] or "transcript"
    fname = f"{safe_base}.txt"
    sub_type = body.sourceType if body.sourceType in {"meeting_transcript", "report"} else "knowledge_record"
    ingested = await _ingest_content_into_knowledge_memory(
        user=user,
        settings=settings,
        background_tasks=background_tasks,
        project_id=body.projectId,
        filename=fname,
        content_type="text/plain",
        payload=raw_bytes,
        title=body.title.strip(),
        category=_category_for_source_type(body.sourceType),
        summary=body.content.strip()[:280],
        submission_type=sub_type,
        submission_status="SUBMITTED",
        submission_body=body.content.strip(),
        metadata_extra={"source_page": "library_text"},
        create_submission=True,
    )
    return {
        "ingestion": {
            "status": "queued" if (not ingested["duplicate"] or ingested["requeued"]) else "already_indexed",
            "document_id": str(ingested["document_id"]),
            "job_id": str(ingested["job_id"]) if ingested["job_id"] else None,
            "duplicate": ingested["duplicate"],
            "message": ingested["message"],
        }
    }


# ------------------------------------------------------------------
# AI Knowledge Assistant
# ------------------------------------------------------------------
@router.get("/assistant/conversations")
async def portal_list_conversations(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return {"conversations": await PortalService(settings).list_conversations(user)}


@router.get("/assistant/conversations/{conversation_id}")
async def portal_get_conversation(
    conversation_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return {"messages": await PortalService(settings).get_conversation_messages(user, conversation_id)}


@router.delete("/assistant/conversations/{conversation_id}")
async def portal_delete_conversation(
    conversation_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    cnt = await execute_statement(
        "DELETE FROM conversations WHERE id = %s AND organization_id = %s AND user_id = %s",
        (str(conversation_id), str(user.organization_id), str(user.user_id)),
        organization_id=str(user.organization_id),
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": True}


@router.post("/assistant/query")
async def portal_assistant_query(
    body: AssistantQueryBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await PortalService(settings).assistant_query(
        user=user,
        question=body.question,
        conversation_id=body.conversationId,
        project_id=body.projectId,
    )


# ------------------------------------------------------------------
# Forgotten Knowledge Discovery
# ------------------------------------------------------------------
@router.get("/discoveries")
async def portal_list_discoveries(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return {"alerts": await PortalService(settings).list_discoveries_for_ui(user)}


@router.patch("/discoveries/{discovery_id}")
async def portal_update_discovery(
    discovery_id: UUID,
    body: DiscoveryPatchBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    fb_status = "helpful" if body.status == "reviewed" else "not_relevant"
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        "UPDATE discoveries SET feedback_status = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
        (fb_status, str(discovery_id), org_id),
        organization_id=org_id,
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="Discovery alert not found.")
    alerts = await PortalService(settings).list_discoveries_for_ui(user)
    updated = next((a for a in alerts if a["id"] == str(discovery_id)), None)
    return {"alert": updated}


@router.post("/discoveries/scan")
async def portal_scan_discoveries(
    body: DiscoveryScanBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if not await verify_project_belongs_to_org(body.projectId, user.organization_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    if user.app_role != "ADMIN" and str(body.projectId) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")
    svc = ForgottenKnowledgeService(settings)
    issue_text = f"{body.title}\n\n{body.description}"
    found = await svc.analyze_and_discover(
        organization_id=user.organization_id,
        project_id=body.projectId,
        issue_text=issue_text,
        top_k=3,
        notify_user_id=user.user_id,
    )
    return {
        "summary": {
            "candidatesEvaluated": max(len(found), 1),
            "alertsCreated": len(found),
            "skippedReason": None if found else "No historical cross-project matches crossed the relevance threshold.",
        }
    }


# ------------------------------------------------------------------
# Knowledge Graph & Structured Entities
# ------------------------------------------------------------------
@router.get("/graph")
async def portal_get_graph(
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await PortalService(settings).get_graph_for_ui(user)


@router.get("/knowledge")
async def portal_get_knowledge(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    org_id = str(user.organization_id)
    problems = await execute_query(
        "SELECT id, title, project_id, severity, created_at FROM knowledge_events WHERE organization_id = %s AND (problem_summary IS NOT NULL OR event_type = 'incident') ORDER BY created_at DESC",
        (org_id,),
        organization_id=org_id,
    )
    decisions = await execute_query(
        "SELECT id, title, project_id, summary, status, created_at FROM decisions WHERE organization_id = %s ORDER BY created_at DESC",
        (org_id,),
        organization_id=org_id,
    )
    solutions = await execute_query(
        "SELECT id, title, project_id, solution_summary, verified, created_at FROM knowledge_events WHERE organization_id = %s AND (solution_summary IS NOT NULL OR event_type = 'solution') ORDER BY created_at DESC",
        (org_id,),
        organization_id=org_id,
    )
    return {"problems": problems, "decisions": decisions, "solutions": solutions}


@router.post("/knowledge/decisions")
async def portal_create_decision(
    body: DecisionCreateBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if not await verify_project_belongs_to_org(body.projectId, user.organization_id):
        raise HTTPException(status_code=404, detail="Project not found.")

    doc_rows = await execute_query(
        "SELECT id FROM documents WHERE organization_id = %s AND project_id = %s ORDER BY created_at DESC LIMIT 1",
        (org_id, str(body.projectId)),
        organization_id=org_id,
    )
    if not doc_rows:
        doc_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO documents (id, organization_id, project_id, uploaded_by, filename, title, storage_path, mime_type, file_size_bytes, file_hash, status)
            VALUES (%s, %s, %s, %s, 'manual-decision.txt', %s, %s, 'text/plain', 0, %s, 'completed')
            """,
            (str(doc_id), org_id, str(body.projectId), str(user.user_id), body.title, f"manual/{doc_id}", str(doc_id)),
            organization_id=org_id,
        )
    else:
        doc_id = UUID(str(doc_rows[0]["id"]))

    dec_id = uuid.uuid4()
    await execute_statement(
        """
        INSERT INTO decisions (id, organization_id, project_id, document_id, title, summary, reasoning, decision_maker, status)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'active')
        """,
        (str(dec_id), org_id, str(body.projectId), str(doc_id), body.title.strip(), body.rationale.strip(), body.rationale.strip(), user.full_name or user.email),
        organization_id=org_id,
    )
    kg = KnowledgeGraphService(settings)
    proj_eid = await kg.upsert_entity(organization_id=org_id, project_id=body.projectId, entity_type="project", name=f"Project {str(body.projectId)[:6]}")
    dec_eid = await kg.upsert_entity(organization_id=org_id, project_id=body.projectId, entity_type="decision", name=body.title.strip(), description=body.rationale.strip())
    await kg.upsert_relation(organization_id=org_id, source_entity_id=proj_eid, target_entity_id=dec_eid, relation_type="PROJECT_HAS_DECISION")
    return {"id": str(dec_id), "ok": True}


@router.post("/knowledge/problems")
async def portal_create_problem(
    body: ProblemCreateBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if not await verify_project_belongs_to_org(body.projectId, user.organization_id):
        raise HTTPException(status_code=404, detail="Project not found.")

    doc_rows = await execute_query(
        "SELECT id FROM documents WHERE organization_id = %s AND project_id = %s ORDER BY created_at DESC LIMIT 1",
        (org_id, str(body.projectId)),
        organization_id=org_id,
    )
    if not doc_rows:
        doc_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO documents (id, organization_id, project_id, uploaded_by, filename, title, storage_path, mime_type, file_size_bytes, file_hash, status)
            VALUES (%s, %s, %s, %s, 'manual-problem.txt', %s, %s, 'text/plain', 0, %s, 'completed')
            """,
            (str(doc_id), org_id, str(body.projectId), str(user.user_id), body.title, f"manual/{doc_id}", str(doc_id)),
            organization_id=org_id,
        )
    else:
        doc_id = UUID(str(doc_rows[0]["id"]))

    vecs, _ = EmbeddingService(settings).embed_texts([f"{body.title}\n{body.description}"])
    evt_id = uuid.uuid4()
    await execute_statement(
        """
        INSERT INTO knowledge_events (
            id, organization_id, project_id, document_id, event_type, title,
            description, problem_summary, severity, embedding
        )
        VALUES (%s, %s, %s, %s, 'incident', %s, %s, %s, %s, %s::vector)
        """,
        (str(evt_id), org_id, str(body.projectId), str(doc_id), body.title.strip(), body.description.strip(), body.description.strip(), body.severity, vector_to_pg_literal(vecs[0])),
        organization_id=org_id,
    )
    kg = KnowledgeGraphService(settings)
    await kg.upsert_entity(organization_id=org_id, project_id=body.projectId, entity_type="problem", name=body.title.strip(), description=body.description.strip())
    return {"id": str(evt_id), "ok": True}


@router.post("/knowledge/solutions")
async def portal_create_solution(
    body: SolutionCreateBody,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if not await verify_project_belongs_to_org(body.projectId, user.organization_id):
        raise HTTPException(status_code=404, detail="Project not found.")

    doc_rows = await execute_query(
        "SELECT id FROM documents WHERE organization_id = %s AND project_id = %s ORDER BY created_at DESC LIMIT 1",
        (org_id, str(body.projectId)),
        organization_id=org_id,
    )
    if not doc_rows:
        doc_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO documents (id, organization_id, project_id, uploaded_by, filename, title, storage_path, mime_type, file_size_bytes, file_hash, status)
            VALUES (%s, %s, %s, %s, 'manual-solution.txt', %s, %s, 'text/plain', 0, %s, 'completed')
            """,
            (str(doc_id), org_id, str(body.projectId), str(user.user_id), body.title, f"manual/{doc_id}", str(doc_id)),
            organization_id=org_id,
        )
    else:
        doc_id = UUID(str(doc_rows[0]["id"]))

    vecs, _ = EmbeddingService(settings).embed_texts([f"{body.title}\n{body.description}"])
    evt_id = uuid.uuid4()
    await execute_statement(
        """
        INSERT INTO knowledge_events (
            id, organization_id, project_id, document_id, event_type, title,
            description, solution_summary, embedding
        )
        VALUES (%s, %s, %s, %s, 'solution', %s, %s, %s, %s::vector)
        """,
        (str(evt_id), org_id, str(body.projectId), str(doc_id), body.title.strip(), body.description.strip(), body.description.strip(), vector_to_pg_literal(vecs[0])),
        organization_id=org_id,
    )
    kg = KnowledgeGraphService(settings)
    sol_eid = await kg.upsert_entity(organization_id=org_id, project_id=body.projectId, entity_type="solution", name=body.title.strip(), description=body.description.strip())
    if body.problemId:
        prob_rows = await execute_query("SELECT title FROM knowledge_events WHERE id = %s AND organization_id = %s LIMIT 1", (str(body.problemId), org_id), organization_id=org_id)
        if prob_rows:
            prob_eid = await kg.upsert_entity(organization_id=org_id, project_id=body.projectId, entity_type="problem", name=prob_rows[0]["title"])
            await kg.upsert_relation(organization_id=org_id, source_entity_id=prob_eid, target_entity_id=sol_eid, relation_type="PROBLEM_HAS_SOLUTION")
    return {"id": str(evt_id), "ok": True}


@router.patch("/knowledge/solutions")
async def portal_verify_solution(
    body: SolutionPatchBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        "UPDATE knowledge_events SET verified = %s, verified_by = %s, verified_at = NOW() WHERE id = %s AND organization_id = %s",
        (body.verified, str(user.user_id), str(body.id), org_id),
        organization_id=org_id,
    )
    if cnt == 0:
        ent_rows = await execute_query(
            "SELECT id, project_id, name FROM entities WHERE id = %s AND organization_id = %s LIMIT 1",
            (str(body.id), org_id),
            organization_id=org_id,
        )
        if ent_rows:
            ent = ent_rows[0]
            cnt = await execute_statement(
                """
                UPDATE knowledge_events
                SET verified = %s, verified_by = %s, verified_at = NOW()
                WHERE organization_id = %s AND LOWER(title) = LOWER(%s)
                  AND (%s::uuid IS NULL OR project_id = %s::uuid)
                """,
                (
                    body.verified,
                    str(user.user_id),
                    org_id,
                    ent["name"],
                    str(ent["project_id"]) if ent.get("project_id") else None,
                    str(ent["project_id"]) if ent.get("project_id") else None,
                ),
                organization_id=org_id,
            )
            await execute_statement(
                "UPDATE entities SET attributes = COALESCE(attributes, '{}'::jsonb) || jsonb_build_object('verified', %s::boolean) WHERE id = %s AND organization_id = %s",
                (body.verified, str(ent["id"]), org_id),
                organization_id=org_id,
            )
            if cnt == 0:
                cnt = 1
    if cnt == 0:
        raise HTTPException(status_code=404, detail="Solution not found.")
    return {"ok": True}


# ------------------------------------------------------------------
# Universal Submissions & Reviews
# ------------------------------------------------------------------
@router.get("/submissions")
async def portal_list_submissions(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    org_id = str(user.organization_id)
    proj_sql, proj_params = _scope_project_filter(user)
    subs = await execute_query(
        f"""
        SELECT s.*, p.name AS project_name, u.full_name AS author_name, u.email AS author_email
        FROM submissions s
        LEFT JOIN projects p ON p.id = s.project_id
        LEFT JOIN users u ON u.id = s.author_id
        WHERE s.organization_id = %s AND ({proj_sql.replace('project_id', 's.project_id')})
        ORDER BY s.updated_at DESC
        """,
        (org_id, *proj_params),
        organization_id=org_id,
    )
    reviews = await execute_query(
        """
        SELECT sr.*, u.full_name AS reviewer_name, u.email AS reviewer_email
        FROM submission_reviews sr
        LEFT JOIN users u ON u.id = sr.reviewer_id
        WHERE sr.organization_id = %s
        ORDER BY sr.created_at ASC
        """,
        (org_id,),
        organization_id=org_id,
    )
    by_sub: dict[str, list[dict[str, Any]]] = {}
    for r in reviews:
        sid = str(r["submission_id"])
        by_sub.setdefault(sid, []).append(
            {
                "id": str(r["id"]),
                "submission_version": int(r["submission_version"]),
                "reviewer_role": r["reviewer_role"],
                "from_status": r["from_status"],
                "to_status": r["to_status"],
                "decision": r["decision"],
                "comments": r["comments"],
                "created_at": r["created_at"].isoformat() if r["created_at"] else "",
                "reviewer": {
                    "id": str(r["reviewer_id"]) if r.get("reviewer_id") else "",
                    "full_name": r.get("reviewer_name") or "Reviewer",
                    "email": r.get("reviewer_email") or "",
                },
            }
        )

    return {
        "submissions": [
            {
                "id": str(s["id"]),
                "project_id": str(s["project_id"]),
                "author_id": str(s["author_id"]),
                "type": s["type"],
                "title": s["title"],
                "content": s["content"],
                "file_name": s.get("file_name"),
                "status": s["status"],
                "version": int(s["version"]),
                "review_notes": s.get("review_notes"),
                "created_at": s["created_at"].isoformat() if s["created_at"] else "",
                "updated_at": s["updated_at"].isoformat() if s["updated_at"] else "",
                "projects": {"id": str(s["project_id"]), "name": s.get("project_name") or "Project"},
                "author": {
                    "id": str(s["author_id"]),
                    "full_name": s.get("author_name") or "Member",
                    "email": s.get("author_email") or "",
                },
                "reviews": by_sub.get(str(s["id"]), []),
            }
            for s in subs
        ]
    }


@router.post("/submissions")
async def portal_create_submission(
    body: SubmissionBody,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    if user.app_role != "ADMIN" and str(body.projectId) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")

    raw_bytes = f"{body.title.strip()}\n\n{body.content.strip()}".encode("utf-8")
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", body.title.strip())[:70] or "submission"
    ingested = await _ingest_content_into_knowledge_memory(
        user=user,
        settings=settings,
        background_tasks=background_tasks,
        project_id=body.projectId,
        filename=f"{safe_base}.txt",
        content_type="text/plain",
        payload=raw_bytes,
        title=body.title.strip(),
        category=_category_for_source_type(body.type),
        summary=body.content.strip()[:280],
        submission_type=body.type,
        submission_status=body.status,
        submission_body=body.content.strip(),
        metadata_extra={"source_page": "submissions"},
        create_submission=False,
    )

    sid = uuid.uuid4()
    rows = await execute_query(
        """
        INSERT INTO submissions (
            id, organization_id, project_id, author_id, document_id,
            type, title, content, file_name, status
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (
            str(sid),
            org_id,
            str(body.projectId),
            str(user.user_id),
            str(ingested["document_id"]),
            body.type,
            body.title.strip(),
            body.content.strip(),
            ingested["upload"].filename,
            body.status,
        ),
        organization_id=org_id,
    )
    return {"submission": rows[0], "documentId": str(ingested["document_id"])}


@router.patch("/submissions/{submission_id}")
async def portal_update_submission(
    submission_id: UUID,
    body: SubmissionPatchBody,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    existing = await execute_query(
        "SELECT * FROM submissions WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(submission_id), org_id),
        organization_id=org_id,
    )
    if not existing:
        raise HTTPException(status_code=404, detail="Submission not found.")
    sub = existing[0]
    if str(sub["author_id"]) != str(user.user_id) and user.app_role != "ADMIN":
        raise HTTPException(status_code=403, detail="Only the author or an Admin can edit this submission.")
    next_ver = int(sub["version"]) + (1 if body.status == "SUBMITTED" and sub["status"] == "REJECTED" else 0)
    next_title = (body.title.strip() if body.title is not None else sub["title"]) or sub["title"]
    next_content = (body.content.strip() if body.content is not None else sub["content"]) or sub["content"]
    doc_id_str = str(sub["document_id"]) if sub.get("document_id") else None

    if doc_id_str and (body.content is not None or body.title is not None):
        raw_bytes = f"{next_title}\n\n{next_content}".encode("utf-8")
        ref_rows = await execute_query(
            "SELECT COUNT(*) AS cnt FROM submissions WHERE document_id = %s AND organization_id = %s",
            (doc_id_str, org_id),
            organization_id=org_id,
        )
        shared_doc = int(ref_rows[0]["cnt"]) > 1 if ref_rows else False
        if shared_doc and body.content is not None:
            safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", next_title)[:70] or "submission"
            ingested = await _ingest_content_into_knowledge_memory(
                user=user,
                settings=settings,
                background_tasks=background_tasks,
                project_id=UUID(str(sub["project_id"])),
                filename=f"{safe_base}.txt",
                content_type="text/plain",
                payload=raw_bytes,
                title=next_title,
                category=_category_for_source_type(sub.get("type")),
                summary=next_content[:280],
                submission_type=str(sub.get("type") or "report"),
                submission_status=body.status or str(sub["status"]),
                submission_body=next_content,
                metadata_extra={"source_page": "submissions"},
                create_submission=False,
            )
            doc_id_str = str(ingested["document_id"])
        else:
            doc_rows = await execute_query(
                "SELECT storage_path, status FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
                (doc_id_str, org_id),
                organization_id=org_id,
            )
            if doc_rows:
                doc_rec = doc_rows[0]
                if not str(doc_rec["storage_path"]).startswith("manual/"):
                    DocumentStorageService(settings).upload_document(
                        doc_rec["storage_path"], raw_bytes, "text/plain"
                    )
                await execute_statement(
                    "DELETE FROM document_chunks WHERE document_id = %s AND organization_id = %s AND COALESCE(metadata->>'record_type', 'chunk') = 'chunk'",
                    (doc_id_str, org_id),
                    organization_id=org_id,
                )
                await execute_statement(
                    "UPDATE documents SET title = %s, summary = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
                    (next_title, next_content[:280], doc_id_str, org_id),
                    organization_id=org_id,
                )
                await _queue_existing_document_reprocess(
                    organization_id=user.organization_id,
                    document_id=UUID(doc_id_str),
                    background_tasks=background_tasks,
                    settings=settings,
                    raw_bytes=raw_bytes,
                )
    elif not doc_id_str:
        raw_bytes = f"{next_title}\n\n{next_content}".encode("utf-8")
        safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", next_title)[:70] or "submission"
        ingested = await _ingest_content_into_knowledge_memory(
            user=user,
            settings=settings,
            background_tasks=background_tasks,
            project_id=UUID(str(sub["project_id"])),
            filename=f"{safe_base}.txt",
            content_type="text/plain",
            payload=raw_bytes,
            title=next_title,
            category=_category_for_source_type(sub.get("type")),
            summary=next_content[:280],
            submission_type=str(sub.get("type") or "report"),
            submission_status=body.status or str(sub["status"]),
            submission_body=next_content,
            metadata_extra={"source_page": "submissions"},
            create_submission=False,
        )
        doc_id_str = str(ingested["document_id"])
    elif doc_id_str and body.status == "SUBMITTED":
        doc_rows = await execute_query(
            "SELECT status FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
            (doc_id_str, org_id),
            organization_id=org_id,
        )
        if doc_rows and doc_rows[0]["status"] in ("pending", "failed"):
            await _queue_existing_document_reprocess(
                organization_id=user.organization_id,
                document_id=UUID(doc_id_str),
                background_tasks=background_tasks,
                settings=settings,
            )

    rows = await execute_query(
        """
        UPDATE submissions
        SET title = COALESCE(%s, title),
            content = COALESCE(%s, content),
            status = COALESCE(%s, status),
            version = %s,
            document_id = COALESCE(%s::uuid, document_id),
            review_notes = COALESCE(%s, review_notes),
            updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        RETURNING *
        """,
        (body.title, body.content, body.status, next_ver, doc_id_str, body.resubmitComment, str(submission_id), org_id),
        organization_id=org_id,
    )
    return {"submission": rows[0]}


@router.delete("/submissions/{submission_id}")
async def portal_delete_submission(
    submission_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        "DELETE FROM submissions WHERE id = %s AND organization_id = %s AND (author_id = %s OR %s = 'ADMIN')",
        (str(submission_id), org_id, str(user.user_id), user.app_role),
        organization_id=org_id,
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="Submission not found or not permitted.")
    return {"deleted": True}


@router.post("/submissions/{submission_id}/review")
async def portal_review_submission(
    submission_id: UUID,
    body: SubmissionReviewBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN", "MANAGER"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        "SELECT * FROM submissions WHERE id = %s AND organization_id = %s LIMIT 1",
        (str(submission_id), org_id),
        organization_id=org_id,
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Submission not found.")
    sub = rows[0]
    if user.app_role == "MANAGER":
        if str(sub["author_id"]) == str(user.user_id):
            raise HTTPException(status_code=403, detail="Managers cannot review their own submissions.")
        if str(sub["project_id"]) not in user.project_ids:
            raise HTTPException(status_code=403, detail="Managers can only review submissions in assigned projects.")

    next_status = "UNDER_REVIEW" if body.decision == "START_REVIEW" else body.decision
    await execute_statement(
        """
        UPDATE submissions
        SET status = %s, review_notes = %s, updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        """,
        (next_status, body.reviewNotes, str(submission_id), org_id),
        organization_id=org_id,
    )
    await execute_statement(
        """
        INSERT INTO submission_reviews (
            organization_id, submission_id, submission_version, reviewer_id,
            reviewer_role, from_status, to_status, decision, comments
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            org_id, str(submission_id), int(sub["version"]), str(user.user_id),
            user.app_role, sub["status"], next_status, body.decision, body.reviewNotes,
        ),
        organization_id=org_id,
    )
    return {"ok": True, "status": next_status}


# ------------------------------------------------------------------
# Timeline & Reports
# ------------------------------------------------------------------
@router.get("/timeline")
async def portal_timeline(
    projectId: str = Query("ALL"),
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    proj_filter: str | None = None
    if projectId != "ALL":
        try:
            proj_filter = str(UUID(projectId))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid projectId UUID.") from exc
        if user.app_role != "ADMIN" and proj_filter not in user.project_ids:
            raise HTTPException(status_code=403, detail="No access to requested project.")

    proj_sql, proj_params = _scope_project_filter(user)
    rows = await execute_query(
        f"""
        SELECT d.id, COALESCE(d.decision_date, d.created_at) AS event_date, d.title, d.summary AS description,
               d.project_id, p.name AS project_name, 'decision' AS kind,
               CASE WHEN d.decision_maker IS NOT NULL THEN jsonb_build_array(d.decision_maker) ELSE '[]'::jsonb END AS participants
        FROM decisions d
        LEFT JOIN projects p ON p.id = d.project_id
        WHERE d.organization_id = %s AND (%s::uuid IS NULL OR d.project_id = %s::uuid)
          AND ({proj_sql.replace('project_id', 'd.project_id')})
        UNION ALL
        SELECT ke.id, COALESCE(ke.event_date, ke.created_at) AS event_date, ke.title, ke.description,
               ke.project_id, p.name AS project_name,
               CASE WHEN ke.event_type = 'incident' THEN 'incident'
                    WHEN ke.event_type = 'solution' THEN 'solution'
                    ELSE 'event' END AS kind,
               ke.participants
        FROM knowledge_events ke
        LEFT JOIN projects p ON p.id = ke.project_id
        WHERE ke.organization_id = %s AND (%s::uuid IS NULL OR ke.project_id = %s::uuid)
          AND ({proj_sql.replace('project_id', 'ke.project_id')})
        UNION ALL
        SELECT s.id, s.created_at AS event_date, s.title, s.content AS description,
               s.project_id, p.name AS project_name,
               CASE WHEN s.type = 'meeting_transcript' THEN 'discussion'
                    WHEN s.type = 'project_update' THEN 'update'
                    ELSE 'milestone' END AS kind,
               COALESCE(d.metadata->'participants', '[]'::jsonb) AS participants
        FROM submissions s
        LEFT JOIN projects p ON p.id = s.project_id
        LEFT JOIN documents d ON d.id = s.document_id
        WHERE s.organization_id = %s AND (%s::uuid IS NULL OR s.project_id = %s::uuid)
          AND ({proj_sql.replace('project_id', 's.project_id')})
        ORDER BY event_date DESC
        LIMIT 80
        """,
        (
            org_id, proj_filter, proj_filter, *proj_params,
            org_id, proj_filter, proj_filter, *proj_params,
            org_id, proj_filter, proj_filter, *proj_params,
        ),
        organization_id=org_id,
    )
    return {
        "events": [
            {
                "id": str(r["id"]),
                "date": r["event_date"].isoformat() if r.get("event_date") else "",
                "title": r["title"],
                "description": r["description"],
                "projectId": str(r["project_id"]),
                "project": r.get("project_name") or "Project",
                "kind": r["kind"],
                "participants": r.get("participants") or [],
            }
            for r in rows
        ]
    }


@router.post("/reports")
async def portal_create_report(
    body: ReportCreateBody,
    background_tasks: BackgroundTasks,
    user: AuthenticatedUser = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if user.app_role != "ADMIN" and str(body.projectId) not in user.project_ids:
        raise HTTPException(status_code=403, detail="Not assigned to target project.")

    participants_line = f"Participants: {', '.join(body.participants)}\n\n" if body.participants else "\n"
    raw_bytes = f"{body.title.strip()}\n{participants_line}{body.body.strip()}".encode("utf-8")
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", body.title.strip())[:60] or "timeline_entry"
    ingested = await _ingest_content_into_knowledge_memory(
        user=user,
        settings=settings,
        background_tasks=background_tasks,
        project_id=body.projectId,
        filename=f"{safe_base}.txt",
        content_type="text/plain",
        payload=raw_bytes,
        title=body.title.strip(),
        category=_category_for_source_type(body.reportType),
        summary=body.body.strip()[:280],
        submission_type=body.reportType,
        submission_status=body.submissionStatus,
        submission_body=body.body.strip(),
        metadata_extra={
            "source_page": "timeline",
            "participants": body.participants,
        },
        create_submission=True,
    )
    return {
        "id": str(ingested["submission_id"] or ingested["document_id"]),
        "documentId": str(ingested["document_id"]),
        "duplicate": ingested["duplicate"],
        "message": ingested["message"],
        "ok": True,
    }


# ------------------------------------------------------------------
# Notifications, User Preferences & Admin Console
# ------------------------------------------------------------------
@router.get("/notifications")
async def portal_list_notifications(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        """
        SELECT id, title, message, is_read, created_at
        FROM notifications
        WHERE organization_id = %s AND (user_id IS NULL OR user_id = %s)
        ORDER BY created_at DESC
        LIMIT 30
        """,
        (org_id, str(user.user_id)),
        organization_id=org_id,
    )
    unread = sum(1 for r in rows if not r.get("is_read"))
    return {
        "notifications": [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "message": r["message"],
                "is_read": bool(r["is_read"]),
                "created_at": r["created_at"].isoformat() if r.get("created_at") else "",
            }
            for r in rows
        ],
        "unreadCount": unread,
    }


@router.patch("/notifications")
async def portal_mark_notifications_read(
    body: NotificationPatchBody,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    if body.markAll:
        await execute_statement(
            "UPDATE notifications SET is_read = TRUE, read_at = NOW() WHERE organization_id = %s AND (user_id IS NULL OR user_id = %s)",
            (str(user.organization_id), str(user.user_id)),
            organization_id=str(user.organization_id),
        )
    return {"ok": True}


@router.get("/me/preferences")
async def portal_get_preferences(user: AuthenticatedUser = Depends(get_current_user)) -> dict[str, Any]:
    org_id = str(user.organization_id)
    pref_rows = await execute_query(
        "SELECT * FROM user_preferences WHERE user_id = %s AND organization_id = %s LIMIT 1",
        (str(user.user_id), org_id),
        organization_id=org_id,
    )
    org_rows = await execute_query(
        "SELECT name, settings FROM organizations WHERE id = %s LIMIT 1",
        (org_id,),
    )
    prefs = pref_rows[0] if pref_rows else {"forgotten_alerts_enabled": True, "weekly_digest_enabled": False}
    org_name = org_rows[0]["name"] if org_rows else user.organization_name
    return {
        "preferences": {
            "forgotten_alerts_enabled": bool(prefs.get("forgotten_alerts_enabled", True)),
            "weekly_digest_enabled": bool(prefs.get("weekly_digest_enabled", False)),
        },
        "organizationSettings": {"org_name": org_name},
    }


@router.patch("/me/preferences")
async def portal_update_preferences(
    body: PreferencesPatchBody,
    user: AuthenticatedUser = Depends(get_current_user),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    await execute_statement(
        """
        INSERT INTO user_preferences (user_id, organization_id, forgotten_alerts_enabled, weekly_digest_enabled, updated_at)
        VALUES (%s, %s, %s, %s, NOW())
        ON CONFLICT (user_id) DO UPDATE SET
            forgotten_alerts_enabled = EXCLUDED.forgotten_alerts_enabled,
            weekly_digest_enabled = EXCLUDED.weekly_digest_enabled,
            updated_at = NOW()
        """,
        (str(user.user_id), org_id, body.forgottenAlertsEnabled, body.weeklyDigestEnabled),
        organization_id=org_id,
    )
    return {"ok": True}


@router.patch("/admin/settings")
async def portal_update_org_settings(
    body: AdminSettingsPatchBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
) -> dict[str, Any]:
    if user.is_demo:
        raise HTTPException(status_code=403, detail="Organization settings are locked in Demo Mode.")
    org_id = str(user.organization_id)
    await execute_statement(
        """
        UPDATE organizations
        SET name = %s, settings = jsonb_set(COALESCE(settings, '{}'::jsonb), '{org_name}', to_jsonb(%s::text)), updated_at = NOW()
        WHERE id = %s
        """,
        (body.orgName.strip(), body.orgName.strip(), org_id),
    )
    await record_audit_log(
        organization_id=user.organization_id,
        user_id=user.user_id,
        action="organization.settings_updated",
        resource_type="organization",
        resource_id=org_id,
        details={"org_name": body.orgName.strip()},
    )
    return {"ok": True}


@router.get("/admin/users")
async def portal_admin_list_users(user: AuthenticatedUser = Depends(require_roles(["ADMIN"]))) -> dict[str, Any]:
    org_id = str(user.organization_id)
    users = await execute_query(
        "SELECT id, email, COALESCE(full_name, email) AS full_name, COALESCE(department, 'Engineering') AS department, role, is_active, created_at FROM users WHERE organization_id = %s ORDER BY created_at DESC",
        (org_id,),
        organization_id=org_id,
    )
    memberships = await execute_query(
        """
        SELECT pm.user_id, pm.project_id, pm.team_role, p.name AS project_name
        FROM project_members pm
        JOIN projects p ON p.id = pm.project_id
        WHERE pm.organization_id = %s
        """,
        (org_id,),
        organization_id=org_id,
    )
    by_user: dict[str, list[dict[str, str]]] = {}
    for m in memberships:
        by_user.setdefault(str(m["user_id"]), []).append(
            {"projectId": str(m["project_id"]), "projectName": m["project_name"], "teamRole": m["team_role"]}
        )
    return {
        "users": [
            {
                "id": str(u["id"]),
                "email": u["email"],
                "fullName": u["full_name"],
                "department": u["department"],
                "role": normalize_app_role(u["role"]),
                "isActive": bool(u["is_active"]),
                "createdAt": u["created_at"].isoformat() if u.get("created_at") else "",
                "projects": by_user.get(str(u["id"]), []),
            }
            for u in users
        ]
    }


@router.post("/admin/users")
async def portal_admin_create_user(
    body: AdminUserCreateBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if user.is_demo:
        raise HTTPException(status_code=403, detail="User provisioning is disabled in Demo Mode.")
    supabase = get_supabase_client(settings)
    if supabase is None:
        raise HTTPException(status_code=503, detail="Supabase Auth admin client is not configured.")

    try:
        created = supabase.auth.admin.create_user(
            {
                "email": body.email.strip(),
                "password": body.password,
                "email_confirm": True,
                "user_metadata": {"full_name": body.fullName.strip()},
            }
        )
        new_uid = str(created.user.id)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Supabase Auth user creation failed: {exc}") from exc

    org_id = str(user.organization_id)
    await execute_statement(
        """
        INSERT INTO users (id, organization_id, email, full_name, department, role, is_active)
        VALUES (%s, %s, %s, %s, %s, %s, TRUE)
        """,
        (new_uid, org_id, body.email.strip(), body.fullName.strip(), body.department.strip(), body.role),
        organization_id=org_id,
    )
    await record_audit_log(
        organization_id=user.organization_id,
        user_id=user.user_id,
        action="admin.user_created",
        resource_type="user",
        resource_id=new_uid,
        details={"email": body.email.strip(), "role": body.role},
    )
    return {"id": new_uid, "ok": True}


@router.patch("/admin/users/{target_user_id}")
async def portal_admin_update_user(
    target_user_id: UUID,
    body: AdminUserPatchBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        """
        UPDATE users
        SET full_name = COALESCE(%s, full_name),
            department = COALESCE(%s, department),
            is_active = COALESCE(%s, is_active),
            updated_at = NOW()
        WHERE id = %s AND organization_id = %s
        """,
        (body.fullName, body.department, body.isActive, str(target_user_id), org_id),
        organization_id=org_id,
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="User not found.")
    return {"ok": True}


@router.patch("/admin/users/{target_user_id}/role")
async def portal_admin_update_role(
    target_user_id: UUID,
    body: AdminUserRoleBody,
    user: AuthenticatedUser = Depends(require_roles(["ADMIN"])),
) -> dict[str, Any]:
    org_id = str(user.organization_id)
    cnt = await execute_statement(
        "UPDATE users SET role = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
        (body.role, str(target_user_id), org_id),
        organization_id=org_id,
    )
    if cnt == 0:
        raise HTTPException(status_code=404, detail="User not found.")
    await record_audit_log(
        organization_id=user.organization_id,
        user_id=user.user_id,
        action="admin.user_role_updated",
        resource_type="user",
        resource_id=str(target_user_id),
        details={"role": body.role},
    )
    return {"ok": True}


@router.get("/admin/audit-logs")
async def portal_admin_audit_logs(user: AuthenticatedUser = Depends(require_roles(["ADMIN"]))) -> dict[str, Any]:
    org_id = str(user.organization_id)
    rows = await execute_query(
        """
        SELECT al.id, al.action, al.resource_type, al.resource_id, al.details, al.created_at,
               u.email AS actor_email, u.role AS actor_role
        FROM audit_logs al
        LEFT JOIN users u ON u.id = al.user_id
        WHERE al.organization_id = %s
        ORDER BY al.created_at DESC
        LIMIT 100
        """,
        (org_id,),
        organization_id=org_id,
    )
    return {
        "logs": [
            {
                "id": str(r["id"]),
                "actor_email": r.get("actor_email"),
                "actor_role": normalize_app_role(r.get("actor_role")) if r.get("actor_role") else None,
                "action": r["action"],
                "resource_type": r["resource_type"],
                "resource_id": r.get("resource_id"),
                "metadata": r.get("details") or {},
                "created_at": r["created_at"].isoformat() if r.get("created_at") else "",
            }
            for r in rows
        ]
    }
