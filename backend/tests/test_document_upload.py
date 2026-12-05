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
