"""Document upload, deduplication, versioning, and storage orchestration."""

from __future__ import annotations

import json
import uuid
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from configuration.security import AuthenticatedUser
from configuration.settings import Settings, get_settings
from database.database_helpers import record_audit_log, verify_project_belongs_to_org
from database.postgres_connection import execute_query, execute_statement
from request_schemas.document_schema import DocumentUploadResponse
from storage.document_storage import DocumentStorageService
from storage.file_validation import validate_upload_file
from utilities.file_hashing import compute_sha256_bytes


class DocumentUploadService:
    """Handles secure document uploads, SHA-256 deduplication, and job creation."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.storage = DocumentStorageService(self.settings)

    async def upload_file_bytes(
        self,
        *,
        user: AuthenticatedUser,
        project_id: UUID,
        filename: str,
        content_type: str | None,
        payload: bytes,
        metadata: dict[str, Any] | None = None,
    ) -> DocumentUploadResponse:
        if not await verify_project_belongs_to_org(project_id, user.organization_id):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Project not found in your organization.",
            )

        validated = validate_upload_file(
            filename=filename,
            content_type=content_type,
            payload=payload,
            max_size_mb=self.settings.max_upload_size_mb,
        )
        file_hash = compute_sha256_bytes(payload)

        # Duplicate check by hash within same org + project
        existing = await execute_query(
            """
            SELECT id, filename, storage_path, status, version
            FROM documents
            WHERE organization_id = %s AND project_id = %s AND file_hash = %s
            ORDER BY version DESC
            LIMIT 1
            """,
            (str(user.organization_id), str(project_id), file_hash),
            organization_id=str(user.organization_id),
        )
        if existing:
            dup = existing[0]
            return DocumentUploadResponse(
                document_id=UUID(str(dup["id"])),
                job_id=None,
                filename=dup["filename"],
                status=dup["status"],
                version=int(dup["version"]),
                duplicate_of=UUID(str(dup["id"])),
                storage_path=dup["storage_path"],
            )

        # Check prior version with same filename
        prior = await execute_query(
            """
            SELECT id, version
            FROM documents
            WHERE organization_id = %s AND project_id = %s AND filename = %s
            ORDER BY version DESC
            LIMIT 1
            """,
            (str(user.organization_id), str(project_id), validated.filename),
            organization_id=str(user.organization_id),
        )
        next_version = int(prior[0]["version"]) + 1 if prior else 1
        previous_version_id = str(prior[0]["id"]) if prior else None

        document_id = uuid.uuid4()
        storage_path = self.storage.build_storage_path(
            user.organization_id, project_id, document_id, validated.filename
        )
        self.storage.upload_document(storage_path, payload, validated.mime_type)

        await execute_statement(
            """
            INSERT INTO documents (
                id, organization_id, project_id, uploaded_by, filename, storage_path,
                mime_type, file_size_bytes, file_hash, version, previous_version_id, status, metadata
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', %s::jsonb)
            """,
            (
                str(document_id),
                str(user.organization_id),
                str(project_id),
                str(user.user_id),
                validated.filename,
                storage_path,
                validated.mime_type,
                validated.size_bytes,
                file_hash,
                next_version,
                previous_version_id,
                json.dumps(metadata or {}),
            ),
            organization_id=str(user.organization_id),
        )

        job_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO processing_jobs (id, organization_id, document_id, job_type, status)
            VALUES (%s, %s, %s, 'document_ingestion', 'pending')
            """,
            (str(job_id), str(user.organization_id), str(document_id)),
            organization_id=str(user.organization_id),
        )

        await record_audit_log(
            organization_id=user.organization_id,
            user_id=user.user_id,
            action="document.uploaded",
            resource_type="document",
            resource_id=str(document_id),
            details={"filename": validated.filename, "project_id": str(project_id), "version": next_version},
        )

        return DocumentUploadResponse(
            document_id=document_id,
            job_id=job_id,
            filename=validated.filename,
            status="pending",
            version=next_version,
            storage_path=storage_path,
        )
