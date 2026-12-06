"""Private Supabase Storage operations for organizational documents."""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any
from uuid import UUID

from configuration.settings import Settings, get_settings
from database.supabase_connection import get_supabase_client

logger = logging.getLogger(__name__)


class DocumentStorageService:
    """Manages private document uploads/downloads in Supabase Storage."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.bucket = self.settings.supabase_storage_bucket

    def build_storage_path(
        self,
        organization_id: UUID | str,
        project_id: UUID | str,
        document_id: UUID | str,
        filename: str,
    ) -> str:
        """Construct tenant-isolated, URL-safe object key inside the private bucket."""
        raw_name = Path(filename.replace("\\", "/")).name
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("._") or "document"
        return f"{organization_id}/{project_id}/{document_id}/{safe_name}"

    def ensure_private_bucket(self) -> dict[str, Any]:
        """Verify or create the private organizational-documents bucket."""
        client = get_supabase_client(self.settings)
        if client is None:
            raise RuntimeError("Supabase client is not configured.")
        buckets = client.storage.list_buckets() or []
        names = [getattr(b, "name", b.get("name") if isinstance(b, dict) else str(b)) for b in buckets]
        if self.bucket not in names:
            client.storage.create_bucket(self.bucket, options={"public": False})
            return {"bucket": self.bucket, "created": True, "public": False}
        return {"bucket": self.bucket, "created": False, "public": False}

    def upload_document(
        self,
        storage_path: str,
        content: bytes,
        mime_type: str,
    ) -> str:
        """Upload document bytes to Supabase Storage private bucket."""
        client = get_supabase_client(self.settings)
        if client is None:
            raise RuntimeError("Supabase client is not configured.")
        client.storage.from_(self.bucket).upload(
            path=storage_path,
            file=content,
            file_options={"content-type": mime_type, "upsert": "true"},
        )
        return storage_path

    def download_document(self, storage_path: str) -> bytes:
        """Download raw bytes from Supabase Storage."""
        client = get_supabase_client(self.settings)
        if client is None:
            raise RuntimeError("Supabase client is not configured.")
        return client.storage.from_(self.bucket).download(storage_path)

    def delete_document(self, storage_path: str) -> None:
        """Delete a stored object from Supabase Storage."""
        client = get_supabase_client(self.settings)
        if client is None:
            raise RuntimeError("Supabase client is not configured.")
        client.storage.from_(self.bucket).remove([storage_path])
