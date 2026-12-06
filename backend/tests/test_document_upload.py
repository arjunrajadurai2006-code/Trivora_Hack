"""Tests for document upload validation, SHA-256 deduplication, and invalid files."""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from storage.file_validation import validate_upload_file
from utilities.file_hashing import compute_sha256_bytes


def test_invalid_file_extensions_and_magic_bytes() -> None:
    with pytest.raises(HTTPException) as exc_ext:
        validate_upload_file("malware.exe", "application/octet-stream", b"MZ123")
    assert exc_ext.value.status_code == 400

    with pytest.raises(HTTPException) as exc_empty:
        validate_upload_file("empty.txt", "text/plain", b"")
    assert exc_empty.value.status_code == 400

    with pytest.raises(HTTPException) as exc_pdf:
        validate_upload_file("fake.pdf", "application/pdf", b"NOT_A_PDF")
    assert exc_pdf.value.status_code == 400


def test_valid_txt_upload_validation_and_hash() -> None:
    content = b"PostgreSQL connection pool tuning notes."
    validated = validate_upload_file("notes.txt", "text/plain", content)
    assert validated.filename == "notes.txt"
    assert validated.size_bytes == len(content)
    assert len(compute_sha256_bytes(content)) == 64

    csv_valid = validate_upload_file("folder\\sub\\metrics.csv", "application/vnd.ms-excel", b"k,v\na,1\n")
    assert csv_valid.filename == "metrics.csv"

    md_valid = validate_upload_file("arch/notes.md", "text/x-markdown", b"# Architecture\nDetails")
    assert md_valid.filename == "notes.md"

    with pytest.raises(HTTPException) as exc_bin:
        validate_upload_file("binary.txt", "text/plain", b"abc\x00def")
    assert exc_bin.value.status_code == 400


def test_portal_upload_duplicate_skips_overwrite_and_submission_insert(
    app_client: TestClient,
    test_user,
    org_a_id: uuid.UUID,
) -> None:
    from request_schemas.document_schema import DocumentUploadResponse

    project_id = uuid.uuid4()
    test_user.project_ids = [str(project_id)]
    existing_doc_id = uuid.uuid4()
    dup_resp = DocumentUploadResponse(
        document_id=existing_doc_id,
        job_id=None,
        filename="notes.txt",
        status="completed",
        version=1,
        duplicate_of=existing_doc_id,
        storage_path=f"{org_a_id}/{project_id}/{existing_doc_id}/notes.txt",
    )
    mock_exec = AsyncMock(return_value=1)
    with (
        patch("api.portal_routes.DocumentUploadService.upload_file_bytes", new=AsyncMock(return_value=dup_resp)),
        patch("api.portal_routes.execute_statement", new=mock_exec),
        patch("api.portal_routes.process_document_job", new=AsyncMock()),
    ):
        resp = app_client.post(
            "/api/documents/upload",
            data={"projectId": str(project_id), "title": "Attempt Overwrite", "submissionStatus": "SUBMITTED"},
            files={"file": ("notes.txt", b"Duplicate payload body", "text/plain")},
        )
    assert resp.status_code == 200
    body = resp.json()["document"]
    assert body["duplicate"] is True
    assert body["duplicate_of"] == str(existing_doc_id)
    assert mock_exec.await_count == 0


def test_portal_reprocess_document_requires_project_access_and_queues_job(
    org_a_id: uuid.UUID,
    isolated_test_settings,
) -> None:
    from configuration.security import AuthenticatedUser, get_current_user
    from configuration.settings import get_settings
    from main import create_app

    other_project_id = uuid.uuid4()
    doc_id = uuid.uuid4()
    employee = AuthenticatedUser(
        user_id=uuid.UUID("22222222-2222-2222-2222-222222222229"),
        organization_id=org_a_id,
        email="emp2@trivora.dev",
        role="EMPLOYEE",
        app_role="EMPLOYEE",
        project_ids=[str(uuid.uuid4())],
        auth_source="test",
    )
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: employee
    app.dependency_overrides[get_settings] = lambda: isolated_test_settings

    with TestClient(app) as client:
        with patch("api.portal_routes.execute_query", new=AsyncMock(return_value=[{"id": str(doc_id), "project_id": str(other_project_id)}])):
            forbidden = client.post(f"/api/documents/{doc_id}/ingest")
        assert forbidden.status_code == 403

        own_proj_id = employee.project_ids[0]
        with (
            patch("api.portal_routes.execute_query", new=AsyncMock(return_value=[{"id": str(doc_id), "project_id": own_proj_id}])),
            patch("api.portal_routes.execute_statement", new=AsyncMock(return_value=1)),
            patch("api.portal_routes.process_document_job", new=AsyncMock()),
        ):
            ok_resp = client.post(f"/api/documents/{doc_id}/ingest")
        assert ok_resp.status_code == 200
        assert ok_resp.json()["ingestion"]["status"] == "queued"
        assert ok_resp.json()["ingestion"]["job_id"]
    app.dependency_overrides.clear()


def test_document_upload_endpoint_with_mocked_db_and_storage(app_client: TestClient) -> None:
    project_id = str(uuid.uuid4())
    with (
        patch("services.document_upload_service.verify_project_belongs_to_org", new=AsyncMock(return_value=True)),
        patch("services.document_upload_service.execute_query", new=AsyncMock(return_value=[])),
        patch("services.document_upload_service.execute_statement", new=AsyncMock(return_value=1)),
        patch("services.document_upload_service.record_audit_log", new=AsyncMock()),
        patch("storage.document_storage.DocumentStorageService.upload_document", return_value="org/proj/doc/test.txt"),
        patch("api.document_routes.process_document_job", new=AsyncMock()),
    ):
        resp = app_client.post(
            "/api/v1/documents/upload",
            data={"project_id": project_id},
            files={"file": ("test.txt", b"Sample organizational meeting transcript.", "text/plain")},
        )
    assert resp.status_code == 202
    body = resp.json()
    assert body["filename"] == "test.txt"
    assert body["status"] == "pending"
    assert body["version"] == 1
