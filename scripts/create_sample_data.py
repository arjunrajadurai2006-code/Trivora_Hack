"""Seed reproducible sample organization, projects, and sample_data documents into Supabase."""

from __future__ import annotations

import asyncio
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from background_jobs.document_processing_job import process_document_job
from configuration.security import AuthenticatedUser
from configuration.settings import get_settings
from database.postgres_connection import close_postgres_pool, execute_query, execute_statement, init_postgres_pool
from services.document_upload_service import DocumentUploadService
from storage.document_storage import DocumentStorageService


async def main() -> None:
    settings = get_settings()
    if not settings.supabase_db_url:
        print("ERROR: SUPABASE_DB_URL is required to seed Supabase.", file=sys.stderr)
        sys.exit(1)

    await init_postgres_pool(settings)
    try:
        storage = DocumentStorageService(settings)
        storage.ensure_private_bucket()

        org_id = uuid.UUID("11111111-1111-1111-1111-111111111111")
        user_id = uuid.UUID("22222222-2222-2222-2222-222222222222")
        phoenix_id = uuid.UUID("33333333-3333-3333-3333-333333333331")
        orion_id = uuid.UUID("33333333-3333-3333-3333-333333333332")

        await execute_statement(
            "INSERT INTO organizations (id, name, slug) VALUES (%s, 'Trivora Engineering', 'trivora-eng') ON CONFLICT (slug) DO NOTHING",
            (str(org_id),),
        )
        await execute_statement(
            """
            INSERT INTO users (id, organization_id, email, full_name, role)
            VALUES (%s, %s, 'architect@trivora.dev', 'Priya Nair', 'owner')
            ON CONFLICT (organization_id, email) DO NOTHING
            """,
            (str(user_id), str(org_id)),
            organization_id=str(org_id),
        )
        for pid, name, slug in [
            (phoenix_id, "Project Phoenix", "project-phoenix"),
            (orion_id, "Project Orion", "project-orion"),
        ]:
            await execute_statement(
                """
                INSERT INTO projects (id, organization_id, name, slug, created_by)
                VALUES (%s, %s, %s, %s, %s)
                ON CONFLICT (organization_id, slug) DO NOTHING
                """,
                (str(pid), str(org_id), name, slug, str(user_id)),
                organization_id=str(org_id),
            )

        user = AuthenticatedUser(user_id=user_id, organization_id=org_id, email="architect@trivora.dev", role="owner")
        upload_svc = DocumentUploadService(settings)
        sample_dir = Path(__file__).resolve().parent.parent / "sample_data"

        mapping = [
            ("meeting_notes.txt", phoenix_id),
            ("project_report.txt", phoenix_id),
            ("historical_database_issue.txt", phoenix_id),
            ("historical_solution.txt", phoenix_id),
            ("current_database_issue.txt", orion_id),
        ]
        for fname, pid in mapping:
            path = sample_dir / fname
            raw = path.read_bytes()
            res = await upload_svc.upload_file_bytes(
                user=user, project_id=pid, filename=fname, content_type="text/plain", payload=raw
            )
            if res.duplicate_of is None:
                out = await process_document_job(
                    organization_id=org_id,
                    document_id=res.document_id,
                    job_id=res.job_id,
                    raw_bytes=raw,
                    settings=settings,
                )
                print(f"Processed {fname}: {out}")
            else:
                print(f"Skipped duplicate {fname}: {res.document_id}")
    finally:
        await close_postgres_pool()


if __name__ == "__main__":
    asyncio.run(main())
