"""Backend service layer bridging frontend portal pages with PostgreSQL, Supabase Storage, and Adaption AI."""

from __future__ import annotations

import json
import logging
import re
import uuid
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status

from configuration.security import AuthenticatedUser, normalize_app_role
from configuration.settings import Settings, get_settings
from database.database_helpers import record_audit_log, vector_to_pg_literal
from database.postgres_connection import execute_query, execute_statement
from database.supabase_connection import get_supabase_client
from request_schemas.search_schema import SearchHit
from services.document_extraction_service import DocumentExtractionService
from services.embedding_service import EmbeddingService
from services.forgotten_knowledge_service import ForgottenKnowledgeService
from services.rag_answer_service import INSUFFICIENT_EVIDENCE_MESSAGE, RAGAnswerService
from services.text_chunking_service import TextChunkingService
from storage.document_storage import DocumentStorageService

logger = logging.getLogger(__name__)

DEMO_ORG_ID = UUID("00000000-0000-0000-0000-00000000de01")
DEMO_USERS: dict[str, dict[str, Any]] = {
    "ADMIN": {
        "id": UUID("00000000-0000-0000-0000-00000000da01"),
        "email": "admin.demo@trivora.dev",
        "full_name": "Priya Nair (Demo Admin)",
        "department": "Platform Architecture",
        "role": "ADMIN",
    },
    "MANAGER": {
        "id": UUID("00000000-0000-0000-0000-00000000da02"),
        "email": "manager.demo@trivora.dev",
        "full_name": "Elena Rostova (Demo Manager)",
        "department": "Database Reliability",
        "role": "MANAGER",
    },
    "EMPLOYEE": {
        "id": UUID("00000000-0000-0000-0000-00000000da03"),
        "email": "employee.demo@trivora.dev",
        "full_name": "Arjun Mehta (Demo Engineer)",
        "department": "Telemetry Ingestion",
        "role": "EMPLOYEE",
    },
}
DEMO_PHOENIX_ID = UUID("00000000-0000-0000-0000-000000000d01")
DEMO_ORION_ID = UUID("00000000-0000-0000-0000-000000000d02")


def format_auth_user_payload(user: AuthenticatedUser) -> dict[str, Any]:
    """Serialize AuthenticatedUser to exact frontend AuthContextUser shape."""
    return {
        "id": str(user.user_id),
        "email": user.email or "",
        "fullName": user.full_name or (user.email or "User").split("@")[0],
        "department": user.department,
        "isActive": user.is_active,
        "organizationId": str(user.organization_id),
        "organizationName": user.organization_name,
        "isDemo": user.is_demo,
        "role": user.app_role,
        "projectIds": user.project_ids,
    }


def _scope_project_filter(user: AuthenticatedUser) -> tuple[str, tuple[Any, ...]]:
    """Return SQL predicate & params restricting MANAGER/EMPLOYEE to assigned projects."""
    if user.app_role == "ADMIN":
        return "TRUE", ()
    if not user.project_ids:
        return "FALSE", ()
    return "project_id = ANY(%s::uuid[])", (user.project_ids,)


class PortalService:
    """Orchestrates portal endpoints cleanly over the real PostgreSQL + Adaption + Supabase stack."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def ensure_demo_workspace(self) -> None:
        """Idempotently ensure the isolated Demo Organization and starter memory exist."""
        org_id = str(DEMO_ORG_ID)
        await execute_statement(
            """
            INSERT INTO organizations (id, name, slug, settings)
            VALUES (%s, 'TRIVORA Demo Organization', 'trivora-demo-isolated', '{"org_name": "TRIVORA Demo Organization"}'::jsonb)
            ON CONFLICT (id) DO NOTHING
            """,
            (org_id,),
        )
        for u in DEMO_USERS.values():
            await execute_statement(
                """
                INSERT INTO users (id, organization_id, email, full_name, department, role, is_active)
                VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                ON CONFLICT (id) DO NOTHING
                """,
                (str(u["id"]), org_id, u["email"], u["full_name"], u["department"], u["role"]),
                organization_id=org_id,
            )

        for pid, name, slug, desc in [
            (DEMO_PHOENIX_ID, "Demo Project Phoenix", "demo-phoenix", "Core Billing & Payments platform archive."),
            (DEMO_ORION_ID, "Demo Project Orion", "demo-orion", "Real-Time Telemetry & Sensor Ingestion service."),
        ]:
            await execute_statement(
                """
                INSERT INTO projects (id, organization_id, name, slug, description, status, created_by)
                VALUES (%s, %s, %s, %s, %s, 'active', %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (str(pid), org_id, name, slug, desc, str(DEMO_USERS["ADMIN"]["id"])),
                organization_id=org_id,
            )

        for uid, pid, trole in [
            (DEMO_USERS["MANAGER"]["id"], DEMO_PHOENIX_ID, "lead"),
            (DEMO_USERS["MANAGER"]["id"], DEMO_ORION_ID, "member"),
            (DEMO_USERS["EMPLOYEE"]["id"], DEMO_ORION_ID, "member"),
        ]:
            await execute_statement(
                """
                INSERT INTO project_members (organization_id, project_id, user_id, team_role)
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (project_id, user_id) DO NOTHING
                """,
                (org_id, str(pid), str(uid), trole),
                organization_id=org_id,
            )

        existing_docs = await execute_query(
            "SELECT COUNT(*) AS c FROM documents WHERE organization_id = %s",
            (org_id,),
            organization_id=org_id,
        )
        if int(existing_docs[0]["c"]) == 0:
            await self._seed_demo_knowledge(org_id)

    async def _seed_demo_knowledge(self, org_id: str) -> None:
        """Seed real embedded chunks, decisions, events, discoveries, and graph nodes for Demo Org."""
        doc1_id = uuid.uuid4()
        doc2_id = uuid.uuid4()
        embed_svc = EmbeddingService(self.settings)

        demo_docs = [
            (
                doc1_id,
                DEMO_PHOENIX_ID,
                DEMO_USERS["MANAGER"]["id"],
                "SOL-412: Fixing Postgres Pool Saturation & PgBouncer Collisions",
                "historical_solution.txt",
                "Decision Record",
                "Verified PgBouncer port 6543 configuration: set prepare_threshold=None in psycopg3 and cap pool_size=5.",
                "When connecting Python psycopg3 or SQLAlchemy to Supabase PgBouncer port 6543 (transaction mode), explicitly set prepare_threshold=None to eliminate DuplicatePreparedStatement errors. Cap pool_size=5, max_overflow=5, and set statement_timeout=15000. Peak load re-tested at 2,400 req/s with p99 latency dropping from 4,200ms to 11ms.",
            ),
            (
                doc2_id,
                DEMO_ORION_ID,
                DEMO_USERS["EMPLOYEE"]["id"],
                "ORION-88: Telemetry API Pool Timeouts & Prepared Statement Errors",
                "current_database_issue.txt",
                "Technical Discussion",
                "Telemetry ingestion workers throwing DuplicatePreparedStatement and connection timeout expired under 900 req/s bursts.",
                "FastAPI + psycopg3 telemetry ingestion service on Supabase PostgreSQL started failing above 900 req/s with connection timeout expired and DuplicatePreparedStatement on port 6543.",
            ),
        ]

        for did, pid, uid, title, fname, cat, summary, content in demo_docs:
            storage_path = f"{org_id}/{pid}/{did}/{fname}"
            try:
                DocumentStorageService(self.settings).upload_document(
                    storage_path, content.encode("utf-8"), "text/plain"
                )
            except Exception:
                pass
            await execute_statement(
                """
                INSERT INTO documents (
                    id, organization_id, project_id, uploaded_by, filename, title,
                    category, summary, storage_path, mime_type, file_size_bytes, file_hash, status, page_count
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'text/plain', %s, %s, 'completed', 1)
                """,
                (
                    str(did), org_id, str(pid), str(uid), fname, title,
                    cat, summary, storage_path, len(content), str(did),
                ),
                organization_id=org_id,
            )
            vecs, _ = embed_svc.embed_texts([content])
            await execute_statement(
                """
                INSERT INTO document_chunks (
                    id, organization_id, project_id, document_id, chunk_index,
                    page_number, section_title, content, token_count, embedding
                )
                VALUES (%s, %s, %s, %s, 0, 1, %s, %s, %s, %s::vector)
                """,
                (
                    str(uuid.uuid4()), org_id, str(pid), str(did),
                    title, content, len(content) // 4, vector_to_pg_literal(vecs[0]),
                ),
                organization_id=org_id,
            )

        await execute_statement(
            """
            INSERT INTO decisions (
                id, organization_id, project_id, document_id, title, summary,
                reasoning, decision_maker, status, source_quote
            )
            VALUES (
                %s, %s, %s, %s,
                'Disable psycopg3 server-side prepared statements on PgBouncer port 6543',
                'Set prepare_threshold=None and cap pool_size=5 across stateless FastAPI workers.',
                'Transaction pooling multiplexes backend connections across clients, causing prepared statement collisions.',
                'Elena Rostova', 'active',
                'explicitly set prepare_threshold=None in psycopg connection kwargs'
            )
            """,
            (str(uuid.uuid4()), org_id, str(DEMO_PHOENIX_ID), str(doc1_id)),
            organization_id=org_id,
        )

        event_text = "Resolved psycopg3 DuplicatePreparedStatement and pool exhaustion on PgBouncer port 6543 by setting prepare_threshold=None and pool_size=5."
        e_vecs, _ = embed_svc.embed_texts([event_text])
        evt_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO knowledge_events (
                id, organization_id, project_id, document_id, event_type, title,
                description, technologies, problem_summary, solution_summary, verified, embedding
            )
            VALUES (%s, %s, %s, %s, 'solution', 'SOL-412 PgBouncer Prepared Statement Fix',
                    %s, '["postgresql","pgbouncer","psycopg3","fastapi"]'::jsonb,
                    'DuplicatePreparedStatement and connection pool saturation on port 6543',
                    'Set prepare_threshold=None in psycopg3, cap pool_size=5, and set statement_timeout=15000.',
                    TRUE, %s::vector)
            """,
            (str(evt_id), org_id, str(DEMO_PHOENIX_ID), str(doc1_id), event_text, vector_to_pg_literal(e_vecs[0])),
            organization_id=org_id,
        )

        disc_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO discoveries (
                id, organization_id, source_project_id, source_document_id,
                historical_project_id, historical_document_id, historical_event_id,
                discovery_type, current_issue, historical_issue, original_solution,
                similarity_score, relevance_score, confidence_level,
                reason_for_connection, recommended_next_action, historical_date,
                source_references, dedup_hash, feedback_status
            )
            VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                'potentially_reusable_solution',
                'Telemetry API hits connection timeout expired and DuplicatePreparedStatement on port 6543.',
                'INC-412: FastAPI + psycopg3 pool exhaustion & DuplicatePreparedStatement on PgBouncer port 6543.',
                'Set prepare_threshold=None in psycopg3, cap pool_size=5, and configure statement_timeout=15000.',
                0.88, 0.86, 'high',
                'Both services use FastAPI + psycopg3 against Supabase PgBouncer transaction pooler (port 6543).',
                'Apply SOL-412 pooler settings from historical_solution.txt before adding extra proxy infrastructure.',
                '2025-11-21T00:00:00Z',
                '[{"filename": "historical_solution.txt"}]'::jsonb,
                'demo-orion-phoenix-sol412',
                'pending'
            )
            ON CONFLICT (organization_id, dedup_hash) DO NOTHING
            """,
            (
                str(disc_id), org_id, str(DEMO_ORION_ID), str(doc2_id),
                str(DEMO_PHOENIX_ID), str(doc1_id), str(evt_id),
            ),
            organization_id=org_id,
        )

        await execute_statement(
            """
            INSERT INTO notifications (
                id, organization_id, discovery_id, notification_type, title, message, cooldown_key
            )
            VALUES (
                %s, %s, %s, 'forgotten_knowledge',
                %s,
                'Demo Project Phoenix previously solved DuplicatePreparedStatement errors on Supabase port 6543.',
                'demo-notif-sol412'
            )
            """,
            (
                str(uuid.uuid4()),
                org_id,
                str(disc_id),
                "Forgotten Knowledge Match: SOL-412 (88%)",
            ),
            organization_id=org_id,
        )

    # ------------------------------------------------------------------
    # Dashboard & Insights
    # ------------------------------------------------------------------
    async def get_dashboard(self, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)

        doc_stats = await execute_query(
            f"""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE created_at >= NOW() - INTERVAL '7 days') AS this_week
            FROM documents
            WHERE organization_id = %s AND ({proj_sql})
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        chunk_stats = await execute_query(
            f"SELECT COUNT(*) AS total FROM document_chunks WHERE organization_id = %s AND ({proj_sql})",
            (org_id, *proj_params),
            organization_id=org_id,
        )
        proj_count = len(user.project_ids) if user.app_role != "ADMIN" else int(
            (await execute_query("SELECT COUNT(*) AS c FROM projects WHERE organization_id = %s AND status = 'active'", (org_id,), organization_id=org_id))[0]["c"]
        )
        dec_stats = await execute_query(
            f"SELECT COUNT(*) AS total FROM decisions WHERE organization_id = %s AND ({proj_sql})",
            (org_id, *proj_params),
            organization_id=org_id,
        )
        disc_stats = await execute_query(
            f"""
            SELECT COUNT(*) AS total
            FROM discoveries
            WHERE organization_id = %s AND feedback_status = 'pending' AND ({proj_sql.replace('project_id', 'source_project_id')})
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )

        recent_docs = await execute_query(
            f"""
            SELECT d.id, COALESCE(d.title, d.filename) AS title, d.category, d.created_at,
                   p.name AS project_name, u.full_name AS author_name
            FROM documents d
            LEFT JOIN projects p ON p.id = d.project_id
            LEFT JOIN users u ON u.id = d.uploaded_by
            WHERE d.organization_id = %s AND ({proj_sql.replace('project_id', 'd.project_id')})
            ORDER BY d.created_at DESC
            LIMIT 6
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )

        rec_rows = await execute_query(
            f"""
            SELECT d.id, d.current_issue, COALESCE(doc.filename, 'Historical Archive') AS historical_source,
                   d.recommended_next_action AS recommendation,
                   ROUND((d.similarity_score * 100)::numeric)::int AS similarity,
                   p.name AS project_name
            FROM discoveries d
            LEFT JOIN documents doc ON doc.id = d.historical_document_id
            LEFT JOIN projects p ON p.id = d.historical_project_id
            WHERE d.organization_id = %s AND ({proj_sql.replace('project_id', 'd.source_project_id')})
            ORDER BY d.relevance_score DESC, d.created_at DESC
            LIMIT 3
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )

        act_rows = await execute_query(
            f"""
            SELECT id, 'indexing' AS kind, COALESCE(title, filename) AS title,
                   'Indexed in Supabase Storage (' || status || ')' AS detail, created_at AS at
            FROM documents
            WHERE organization_id = %s AND ({proj_sql})
            ORDER BY created_at DESC
            LIMIT 5
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )

        growth_rows = await execute_query(
            f"""
            SELECT to_char(date_trunc('month', d.created_at), 'Mon') AS month,
                   COUNT(DISTINCT d.id) AS documents,
                   COUNT(dc.id) AS records
            FROM documents d
            LEFT JOIN document_chunks dc ON dc.document_id = d.id
            WHERE d.organization_id = %s
              AND d.created_at >= NOW() - INTERVAL '6 months'
              AND ({proj_sql.replace('project_id', 'd.project_id')})
            GROUP BY date_trunc('month', d.created_at)
            ORDER BY date_trunc('month', d.created_at) ASC
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )

        return {
            "stats": {
                "totalDocuments": int(doc_stats[0]["total"]),
                "documentsThisWeek": int(doc_stats[0]["this_week"]),
                "knowledgeRecords": int(chunk_stats[0]["total"]),
                "activeProjects": proj_count,
                "decisionsStored": int(dec_stats[0]["total"]),
                "forgottenDiscoveries": int(disc_stats[0]["total"]),
            },
            "growthSeries": [
                {"month": r["month"], "documents": int(r["documents"]), "records": int(r["records"])}
                for r in growth_rows
            ],
            "recentDocuments": [
                {
                    "id": str(r["id"]),
                    "title": r["title"],
                    "category": r["category"] or "Project Report",
                    "created_at": r["created_at"].isoformat() if r["created_at"] else "",
                    "projects": {"name": r["project_name"] or "Project"},
                    "author": {"full_name": r["author_name"] or "Member"},
                }
                for r in recent_docs
            ],
            "recentActivity": [
                {
                    "id": str(r["id"]),
                    "kind": r["kind"],
                    "title": r["title"],
                    "detail": r["detail"],
                    "at": r["at"].isoformat() if r["at"] else "",
                }
                for r in act_rows
            ],
            "recommendations": [
                {
                    "id": str(r["id"]),
                    "current_issue": r["current_issue"],
                    "historical_source": r["historical_source"],
                    "recommendation": r["recommendation"],
                    "similarity": int(r["similarity"] or 0),
                    "projects": {"name": r["project_name"] or "Archive"},
                }
                for r in rec_rows
            ],
        }

    async def get_insights(self, user: AuthenticatedUser) -> dict[str, Any]:
        if user.app_role not in {"ADMIN", "MANAGER"}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Restricted to Managers and Admins.")
        dash = await self.get_dashboard(user)
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)

        doc_health = await execute_query(
            f"""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'completed') AS completed
            FROM documents WHERE organization_id = %s AND ({proj_sql})
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        total_d = int(doc_health[0]["total"])
        comp_d = int(doc_health[0]["completed"])
        health_pct = round((comp_d / total_d) * 100) if total_d else 100

        cat_rows = await execute_query(
            f"""
            SELECT COALESCE(category, 'Project Report') AS category, COUNT(*) AS count
            FROM documents WHERE organization_id = %s AND ({proj_sql})
            GROUP BY COALESCE(category, 'Project Report')
            ORDER BY count DESC
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        proj_act = await execute_query(
            f"""
            SELECT p.name AS project, COUNT(d.id) AS contributions
            FROM projects p
            LEFT JOIN documents d ON d.project_id = p.id
            WHERE p.organization_id = %s AND ({proj_sql.replace('project_id', 'p.id')})
            GROUP BY p.name
            ORDER BY contributions DESC
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        sub_stats = await execute_query(
            f"""
            SELECT COUNT(*) AS total,
                   COUNT(*) FILTER (WHERE status = 'APPROVED') AS approved,
                   COUNT(*) FILTER (WHERE status IN ('SUBMITTED', 'UNDER_REVIEW')) AS pending
            FROM submissions WHERE organization_id = %s AND ({proj_sql})
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        return {
            "stats": {
                "totalDocuments": dash["stats"]["totalDocuments"],
                "knowledgeRecords": dash["stats"]["knowledgeRecords"],
                "indexingHealth": health_pct,
                "decisionsStored": dash["stats"]["decisionsStored"],
                "totalSubmissions": int(sub_stats[0]["total"]),
                "approvedSubmissions": int(sub_stats[0]["approved"]),
                "pendingSubmissions": int(sub_stats[0]["pending"]),
            },
            "growthSeries": dash["growthSeries"],
            "categoryBreakdown": [{"category": r["category"], "count": int(r["count"])} for r in cat_rows],
            "projectActivity": [{"project": r["project"], "contributions": int(r["contributions"])} for r in proj_act],
        }

    # ------------------------------------------------------------------
    # Projects & Team Directory
    # ------------------------------------------------------------------
    async def list_projects(self, user: AuthenticatedUser) -> list[dict[str, Any]]:
        org_id = str(user.organization_id)
        if user.app_role == "ADMIN":
            projects = await execute_query(
                "SELECT * FROM projects WHERE organization_id = %s ORDER BY created_at DESC",
                (org_id,),
                organization_id=org_id,
            )
        elif not user.project_ids:
            projects = []
        else:
            projects = await execute_query(
                "SELECT * FROM projects WHERE organization_id = %s AND id = ANY(%s::uuid[]) ORDER BY created_at DESC",
                (org_id, user.project_ids),
                organization_id=org_id,
            )

        members = await execute_query(
            """
            SELECT pm.id, pm.project_id, pm.user_id, pm.team_role,
                   u.email, u.full_name, COALESCE(u.department, 'Engineering') AS department, u.is_active
            FROM project_members pm
            JOIN users u ON u.id = pm.user_id
            WHERE pm.organization_id = %s
            """,
            (org_id,),
            organization_id=org_id,
        )
        by_project: dict[str, list[dict[str, Any]]] = {}
        for m in members:
            pid = str(m["project_id"])
            by_project.setdefault(pid, []).append(
                {
                    "id": str(m["id"]),
                    "user_id": str(m["user_id"]),
                    "team_role": m["team_role"],
                    "profiles": {
                        "id": str(m["user_id"]),
                        "email": m["email"],
                        "full_name": m["full_name"] or m["email"],
                        "department": m["department"],
                        "is_active": bool(m["is_active"]),
                    },
                }
            )

        return [
            {
                "id": str(p["id"]),
                "name": p["name"],
                "slug": p["slug"],
                "description": p.get("description") or "",
                "status": p["status"] if p["status"] in ("active", "archived") else "active",
                "created_at": p["created_at"].isoformat() if p.get("created_at") else "",
                "project_members": by_project.get(str(p["id"]), []),
            }
            for p in projects
        ]

    async def create_project(self, user: AuthenticatedUser, name: str, description: str) -> dict[str, Any]:
        if user.app_role != "ADMIN":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only Admins can create projects.")
        org_id = str(user.organization_id)
        pid = uuid.uuid4()
        slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-") or str(pid)[:8]
        rows = await execute_query(
            """
            INSERT INTO projects (id, organization_id, name, slug, description, status, created_by)
            VALUES (%s, %s, %s, %s, %s, 'active', %s)
            RETURNING *
            """,
            (str(pid), org_id, name.strip(), f"{slug}-{str(pid)[:4]}", description.strip(), str(user.user_id)),
            organization_id=org_id,
        )
        await record_audit_log(
            organization_id=user.organization_id,
            user_id=user.user_id,
            action="project.created",
            resource_type="project",
            resource_id=str(pid),
            details={"name": name},
        )
        return rows[0]

    # ------------------------------------------------------------------
    # Documents & Knowledge Library
    # ------------------------------------------------------------------
    async def list_documents(self, user: AuthenticatedUser) -> list[dict[str, Any]]:
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)
        rows = await execute_query(
            f"""
            SELECT d.*, p.name AS project_name, u.full_name AS author_name, u.email AS author_email,
                   (SELECT COUNT(*) FROM document_chunks dc WHERE dc.document_id = d.id) AS chunk_count,
                   sub.id AS sub_id, sub.status AS sub_status, sub.version AS sub_version, sub.review_notes AS sub_review_notes
            FROM documents d
            LEFT JOIN projects p ON p.id = d.project_id
            LEFT JOIN users u ON u.id = d.uploaded_by
            LEFT JOIN LATERAL (
                SELECT s.id, s.status, s.version, s.review_notes
                FROM submissions s
                WHERE s.document_id = d.id AND s.organization_id = d.organization_id
                ORDER BY s.updated_at DESC
                LIMIT 1
            ) sub ON TRUE
            WHERE d.organization_id = %s AND ({proj_sql.replace('project_id', 'd.project_id')})
            ORDER BY d.created_at DESC
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        status_map = {
            "completed": "indexed",
            "processing": "processing",
            "pending": "queued",
            "failed": "failed",
        }
        return [
            {
                "id": str(r["id"]),
                "project_id": str(r["project_id"]),
                "author_id": str(r["uploaded_by"] or user.user_id),
                "submission_id": str(r["submission_id"]) if r.get("submission_id") else None,
                "title": r.get("title") or r["filename"],
                "category": r.get("category") or "Project Report",
                "summary": r.get("summary") or "",
                "original_filename": r["filename"],
                "mime_type": r["mime_type"],
                "size_bytes": int(r["file_size_bytes"] or 0),
                "processing_status": status_map.get(r["status"], "queued"),
                "processing_error": r.get("error_message"),
                "extracted_entities": (
                    r["metadata"].get("entities")
                    if isinstance(r.get("metadata"), dict) and isinstance(r["metadata"].get("entities"), dict)
                    else (r.get("metadata") if isinstance(r.get("metadata"), dict) else None)
                ),
                "knowledge_record_count": int(r.get("chunk_count") or 0),
                "created_at": r["created_at"].isoformat() if r.get("created_at") else "",
                "projects": {"id": str(r["project_id"]), "name": r.get("project_name") or "Project"},
                "author": {
                    "id": str(r["uploaded_by"] or user.user_id),
                    "full_name": r.get("author_name") or "Member",
                    "email": r.get("author_email") or "",
                },
                "submission": {
                    "id": str(r["sub_id"]),
                    "status": r["sub_status"],
                    "version": int(r["sub_version"] or 1),
                    "review_notes": r.get("sub_review_notes"),
                }
                if r.get("sub_id")
                else None,
            }
            for r in rows
        ]

    async def get_document_detail(self, user: AuthenticatedUser, doc_id: UUID) -> dict[str, Any]:
        org_id = str(user.organization_id)
        doc_rows = await execute_query(
            "SELECT * FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
            (str(doc_id), org_id),
            organization_id=org_id,
        )
        if not doc_rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        chunks = await execute_query(
            """
            SELECT id, chunk_index, COALESCE(section_title, 'Section ' || (chunk_index + 1)) AS title,
                   content, page_number, section_title AS section_ref,
                   COALESCE(metadata->>'record_type', 'chunk') AS record_type, created_at
            FROM document_chunks
            WHERE document_id = %s AND organization_id = %s
            ORDER BY chunk_index ASC
            """,
            (str(doc_id), org_id),
            organization_id=org_id,
        )
        return {
            "document": doc_rows[0],
            "chunks": [
                {
                    "id": str(c["id"]),
                    "chunk_index": int(c["chunk_index"]),
                    "title": c["title"],
                    "content": c["content"],
                    "page_number": c.get("page_number"),
                    "section_ref": c.get("section_ref"),
                    "record_type": c["record_type"],
                    "created_at": c["created_at"].isoformat() if c.get("created_at") else "",
                }
                for c in chunks
            ],
        }

    async def create_signed_download_url(self, user: AuthenticatedUser, doc_id: UUID) -> str:
        org_id = str(user.organization_id)
        rows = await execute_query(
            "SELECT storage_path, filename FROM documents WHERE id = %s AND organization_id = %s LIMIT 1",
            (str(doc_id), org_id),
            organization_id=org_id,
        )
        if not rows:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        storage_path = rows[0]["storage_path"]
        client = get_supabase_client(self.settings)
        if client is None:
            raise HTTPException(status_code=503, detail="Supabase Storage is not configured.")
        res = client.storage.from_(self.settings.supabase_storage_bucket).create_signed_url(storage_path, 300)
        url = res.get("signedURL") or res.get("signedUrl") if isinstance(res, dict) else getattr(res, "signed_url", None)
        if not url:
            raise HTTPException(status_code=404, detail="Unable to generate signed download URL.")
        return str(url)

    # ------------------------------------------------------------------
    # Assistant Conversations & Hybrid RAG
    # ------------------------------------------------------------------
    async def list_conversations(self, user: AuthenticatedUser) -> list[dict[str, Any]]:
        rows = await execute_query(
            """
            SELECT id, COALESCE(title, 'Conversation') AS title, updated_at
            FROM conversations
            WHERE organization_id = %s AND user_id = %s
            ORDER BY updated_at DESC
            LIMIT 30
            """,
            (str(user.organization_id), str(user.user_id)),
            organization_id=str(user.organization_id),
        )
        return [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "updated_at": r["updated_at"].isoformat() if r.get("updated_at") else "",
            }
            for r in rows
        ]

    async def get_conversation_messages(self, user: AuthenticatedUser, conv_id: UUID) -> list[dict[str, Any]]:
        org_id = str(user.organization_id)
        conv_check = await execute_query(
            "SELECT id FROM conversations WHERE id = %s AND organization_id = %s AND user_id = %s LIMIT 1",
            (str(conv_id), org_id, str(user.user_id)),
            organization_id=org_id,
        )
        if not conv_check:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        rows = await execute_query(
            """
            SELECT id, role, content, citations, model_used, latency_ms, token_usage, created_at
            FROM messages
            WHERE conversation_id = %s AND organization_id = %s
            ORDER BY created_at ASC
            """,
            (str(conv_id), org_id),
            organization_id=org_id,
        )
        result: list[dict[str, Any]] = []
        for r in rows:
            usage = r.get("token_usage") if isinstance(r.get("token_usage"), dict) else {}
            meta = usage.get("_portal_meta") if isinstance(usage.get("_portal_meta"), dict) else {}
            cits = r.get("citations") or []
            default_followups = (
                [
                    "Which project decisions relate to this topic?",
                    "Are there any conflicting specifications across documents?",
                ]
                if r["role"] == "assistant" and cits
                else []
            )
            result.append(
                {
                    "id": str(r["id"]),
                    "role": r["role"],
                    "content": r["content"],
                    "citations": cits,
                    "documented_facts": meta.get("documented_facts") if isinstance(meta.get("documented_facts"), list) else [],
                    "ai_interpretation": (
                        meta["ai_interpretation"]
                        if "ai_interpretation" in meta
                        else (
                            f"Generated via {r['model_used']} ({r['latency_ms']} ms)"
                            if r.get("model_used")
                            else None
                        )
                    ),
                    "missing_evidence": meta.get("missing_evidence"),
                    "follow_ups": meta.get("follow_ups") if isinstance(meta.get("follow_ups"), list) else default_followups,
                    "created_at": r["created_at"].isoformat() if r.get("created_at") else "",
                }
            )
        return result

    async def assistant_query(
        self,
        *,
        user: AuthenticatedUser,
        question: str,
        conversation_id: UUID | None = None,
        project_id: UUID | None = None,
    ) -> dict[str, Any]:
        org_id = str(user.organization_id)
        if project_id and user.app_role != "ADMIN" and str(project_id) not in user.project_ids:
            raise HTTPException(status_code=403, detail="No access to requested project.")

        conv_id = conversation_id
        summary: str | None = None
        recent_turns: list[dict[str, str]] = []

        if conv_id:
            c_rows = await execute_query(
                "SELECT id, summary FROM conversations WHERE id = %s AND organization_id = %s AND user_id = %s LIMIT 1",
                (str(conv_id), org_id, str(user.user_id)),
                organization_id=org_id,
            )
            if not c_rows:
                conv_id = None
            else:
                summary = c_rows[0].get("summary")
                m_rows = await execute_query(
                    "SELECT role, content FROM messages WHERE conversation_id = %s AND organization_id = %s ORDER BY created_at DESC LIMIT 6",
                    (str(conv_id), org_id),
                    organization_id=org_id,
                )
                recent_turns = list(reversed([{"role": m["role"], "content": m["content"]} for m in m_rows]))

        if conv_id is None:
            conv_id = uuid.uuid4()
            await execute_statement(
                "INSERT INTO conversations (id, organization_id, project_id, user_id, title) VALUES (%s, %s, %s, %s, %s)",
                (str(conv_id), org_id, str(project_id) if project_id else None, str(user.user_id), question[:100]),
                organization_id=org_id,
            )

        await execute_statement(
            "INSERT INTO messages (id, organization_id, conversation_id, user_id, role, content) VALUES (%s, %s, %s, %s, 'user', %s)",
            (str(uuid.uuid4()), org_id, str(conv_id), str(user.user_id), question),
            organization_id=org_id,
        )

        rag = RAGAnswerService(self.settings)
        allowed_projects = None if user.app_role == "ADMIN" else list(user.project_ids)
        supplemental_hits, inventory_context = await self._build_authorized_knowledge_context(
            user=user,
            query=question,
            project_id=project_id,
        )
        rag_res = await rag.answer_question(
            organization_id=user.organization_id,
            query=question,
            project_id=project_id,
            allowed_project_ids=allowed_projects,
            top_k=12,
            conversation_summary=summary,
            recent_turns=recent_turns,
            min_relevance_score=0.12,
            supplemental_hits=supplemental_hits,
            inventory_context=inventory_context,
        )

        # Resolve project names for UI CitationItem cards
        proj_rows = await execute_query(
            "SELECT id, name FROM projects WHERE organization_id = %s",
            (org_id,),
            organization_id=org_id,
        )
        proj_names = {str(p["id"]): p["name"] for p in proj_rows}

        ui_citations = [
            {
                "chunkId": str(c.chunk_id),
                "documentId": str(c.document_id),
                "projectName": proj_names.get(str(c.project_id), "Organization"),
                "documentTitle": c.filename,
                "originalFilename": c.filename,
                "pageNumber": c.page_number,
                "sectionRef": c.section_title,
                "excerpt": c.source_text,
                "score": c.relevance_score,
            }
            for c in rag_res["citations"]
        ]

        is_greeting = bool(rag_res.get("is_greeting"))
        documented_facts: list[str] = []
        for idx, c in enumerate(rag_res["citations"][:3], start=1):
            snippet = " ".join(c.source_text.split())[:180]
            if snippet:
                documented_facts.append(f"[{idx}] {c.filename}: {snippet}...")

        ai_interpretation = (
            f"Synthesized across {len({c.document_id for c in rag_res['citations']})} source document(s) via "
            f"{rag_res['provider_used']}:{rag_res['model_used']} ({rag_res['latency_ms']} ms)."
            if (rag_res["evidence_sufficient"] and not is_greeting and ui_citations)
            else None
        )

        missing_evidence = (
            None
            if (rag_res["evidence_sufficient"] or is_greeting)
            else "No authorized documents in this scope contained sufficient supporting evidence."
        )

        follow_ups: list[str] = []
        if is_greeting:
            follow_ups = [
                "What key architectural decisions have been recorded recently?",
                "What root causes and solutions were documented across projects?",
                "Which technical risks or open problems still need resolution?",
            ]
        elif rag_res["evidence_sufficient"] and ui_citations:
            lead_doc = ui_citations[0]["documentTitle"]
            lead_proj = ui_citations[0]["projectName"]
            follow_ups = [
                f"What related decisions or risks are recorded under {lead_proj}?",
                f"Are there any other documents complementing {lead_doc}?",
            ]

        persisted_usage = dict(rag_res["token_usage"]) if isinstance(rag_res.get("token_usage"), dict) else {}
        persisted_usage["_portal_meta"] = {
            "documented_facts": documented_facts,
            "ai_interpretation": ai_interpretation,
            "missing_evidence": missing_evidence,
            "follow_ups": follow_ups,
        }

        msg_id = uuid.uuid4()
        await execute_statement(
            """
            INSERT INTO messages (
                id, organization_id, conversation_id, role, content, citations,
                model_used, latency_ms, token_usage
            )
            VALUES (%s, %s, %s, 'assistant', %s, %s::jsonb, %s, %s, %s::jsonb)
            """,
            (
                str(msg_id),
                org_id,
                str(conv_id),
                rag_res["answer"],
                json.dumps(ui_citations),
                f"{rag_res['provider_used']}:{rag_res['model_used']}",
                rag_res["latency_ms"],
                json.dumps(persisted_usage),
            ),
            organization_id=org_id,
        )

        new_summary = f"{summary or ''}\nQ: {question[:120]} | A: {rag_res['answer'][:160]}".strip()[-1200:]
        await execute_statement(
            "UPDATE conversations SET summary = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
            (new_summary, str(conv_id), org_id),
            organization_id=org_id,
        )

        return {
            "conversationId": str(conv_id),
            "message": {
                "id": str(msg_id),
                "role": "assistant",
                "content": rag_res["answer"],
                "citations": ui_citations,
                "documented_facts": documented_facts,
                "ai_interpretation": ai_interpretation,
                "missing_evidence": missing_evidence,
                "follow_ups": follow_ups,
            },
        }

    async def _build_authorized_knowledge_context(
        self,
        *,
        user: AuthenticatedUser,
        query: str,
        project_id: UUID | None = None,
    ) -> tuple[list[SearchHit], str | None]:
        """Build RBAC-scoped catalog context & representative hits across all stored DB records."""
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)
        pid_str = str(project_id) if project_id else None

        docs = await execute_query(
            f"""
            SELECT d.id, d.project_id, COALESCE(p.name, 'Project') AS project_name,
                   d.filename, COALESCE(d.title, d.filename) AS title,
                   COALESCE(d.category, 'Project Report') AS category,
                   COALESCE(d.summary, '') AS summary, d.status, d.created_at,
                   (SELECT COUNT(*) FROM document_chunks dc WHERE dc.document_id = d.id) AS chunk_count
            FROM documents d
            LEFT JOIN projects p ON p.id = d.project_id
            WHERE d.organization_id = %s
              AND ({proj_sql.replace('project_id', 'd.project_id')})
              AND (%s::uuid IS NULL OR d.project_id = %s::uuid)
            ORDER BY d.created_at DESC
            LIMIT 60
            """,
            (org_id, *proj_params, pid_str, pid_str),
            organization_id=org_id,
        )
        decisions = await execute_query(
            f"""
            SELECT dec.id, dec.project_id, dec.document_id, dec.title, dec.summary,
                   dec.reasoning, dec.decision_maker, COALESCE(p.name, 'Project') AS project_name,
                   COALESCE(d.filename, dec.title) AS filename
            FROM decisions dec
            LEFT JOIN projects p ON p.id = dec.project_id
            LEFT JOIN documents d ON d.id = dec.document_id
            WHERE dec.organization_id = %s
              AND ({proj_sql.replace('project_id', 'dec.project_id')})
              AND (%s::uuid IS NULL OR dec.project_id = %s::uuid)
            ORDER BY dec.created_at DESC
            LIMIT 40
            """,
            (org_id, *proj_params, pid_str, pid_str),
            organization_id=org_id,
        )
        events = await execute_query(
            f"""
            SELECT ke.id, ke.project_id, ke.document_id, ke.event_type, ke.title,
                   ke.description, ke.problem_summary, ke.solution_summary,
                   COALESCE(p.name, 'Project') AS project_name,
                   COALESCE(d.filename, ke.title) AS filename
            FROM knowledge_events ke
            LEFT JOIN projects p ON p.id = ke.project_id
            LEFT JOIN documents d ON d.id = ke.document_id
            WHERE ke.organization_id = %s
              AND ({proj_sql.replace('project_id', 'ke.project_id')})
              AND (%s::uuid IS NULL OR ke.project_id = %s::uuid)
            ORDER BY ke.created_at DESC
            LIMIT 40
            """,
            (org_id, *proj_params, pid_str, pid_str),
            organization_id=org_id,
        )

        if not docs and not decisions and not events:
            return [], None

        q_lower = (query or "").lower()
        q_terms = {t for t in re.findall(r"[a-zA-Z0-9_]{3,}", q_lower)} - {
            "what", "which", "where", "when", "about", "there", "these", "those",
            "from", "with", "that", "this", "have", "does", "details", "give",
            "only", "many", "some", "into", "across", "existing", "stored",
        }
        inventory_triggers = {
            "all", "every", "list", "existing", "records", "documents", "files",
            "database", "db", "stored", "everything", "overview", "summarize",
            "summary", "inventory", "decisions", "problems", "solutions", "projects",
        }
        is_inventory = bool(q_terms & inventory_triggers) or (len(q_terms) <= 2 and any(w in q_lower for w in ("all", "list", "db", "record", "doc")))

        # Representative chunks across matching or all authorized documents
        chunk_rows = await execute_query(
            f"""
            SELECT DISTINCT ON (dc.document_id)
                   dc.id AS chunk_id, dc.document_id, dc.project_id,
                   d.filename, COALESCE(d.title, d.filename) AS doc_title,
                   COALESCE(d.category, 'Project Report') AS category,
                   COALESCE(d.summary, '') AS doc_summary,
                   dc.page_number, dc.section_title, dc.content, d.created_at AS upload_date
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE dc.organization_id = %s
              AND d.organization_id = %s
              AND d.status = 'completed'
              AND ({proj_sql.replace('project_id', 'd.project_id')})
              AND (%s::uuid IS NULL OR d.project_id = %s::uuid)
            ORDER BY dc.document_id, dc.chunk_index ASC
            """,
            (org_id, org_id, *proj_params, pid_str, pid_str),
            organization_id=org_id,
        )

        supplemental_hits: list[SearchHit] = []
        matched_chunks: list[tuple[int, dict[str, Any]]] = []
        for ch in chunk_rows:
            haystack = f"{ch['doc_title']} {ch['filename']} {ch['category']} {ch['doc_summary']} {ch['content']}".lower()
            term_hits = sum(1 for t in q_terms if t in haystack)
            if term_hits > 0 or is_inventory:
                matched_chunks.append((term_hits, ch))

        matched_chunks.sort(key=lambda item: (item[0], str(item[1].get("upload_date") or "")), reverse=True)
        for term_hits, ch in matched_chunks[:12]:
            score = round(0.45 + min(0.4, term_hits * 0.12), 4) if term_hits > 0 else 0.35
            supplemental_hits.append(
                SearchHit(
                    chunk_id=UUID(str(ch["chunk_id"])),
                    document_id=UUID(str(ch["document_id"])),
                    project_id=UUID(str(ch["project_id"])),
                    filename=str(ch["filename"]),
                    page_number=ch.get("page_number"),
                    section_title=ch.get("section_title") or str(ch["doc_title"]),
                    content=f"[{ch['doc_title']} | {ch['category']}] {str(ch['content'])[:450]}",
                    upload_date=ch.get("upload_date"),
                    vector_score=score,
                    keyword_score=score,
                    combined_score=score,
                )
            )

        inv_lines: list[str] = [
            f"Authorized Knowledge Base Summary: {len(docs)} documents, {len(decisions)} decisions, {len(events)} problems/solutions/events."
        ]
        if docs:
            inv_lines.append("Documents:")
            for d in docs[:35]:
                summary_snippet = " ".join(str(d.get("summary") or "").split())[:90]
                inv_lines.append(
                    f"- [{d['project_name']}] {d['title']} ({d['filename']}, {d['category']}, chunks={int(d.get('chunk_count') or 0)})"
                    + (f" — {summary_snippet}" if summary_snippet else "")
                )
        if decisions:
            inv_lines.append("Decisions:")
            for dec in decisions[:20]:
                dec_sum = " ".join(str(dec.get("summary") or dec.get("reasoning") or "").split())[:100]
                inv_lines.append(
                    f"- [{dec['project_name']}] {dec['title']}: {dec_sum} (source={dec['filename']})"
                )
        if events:
            inv_lines.append("Problems, Solutions & Events:")
            for ev in events[:20]:
                detail = " ".join(
                    str(ev.get("solution_summary") or ev.get("problem_summary") or ev.get("description") or "").split()
                )[:100]
                inv_lines.append(
                    f"- [{ev['project_name']}] ({ev['event_type']}) {ev['title']}: {detail} (source={ev['filename']})"
                )

        inventory_text = "\n".join(inv_lines) if (is_inventory or matched_chunks) else None
        return supplemental_hits, inventory_text

    # ------------------------------------------------------------------
    # Discoveries, Graph, Timeline, Submissions
    # ------------------------------------------------------------------
    async def list_discoveries_for_ui(self, user: AuthenticatedUser) -> list[dict[str, Any]]:
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)
        rows = await execute_query(
            f"""
            SELECT d.*, sp.name AS source_project_name, hp.name AS historical_project_name,
                   COALESCE(hd.filename, 'Historical Archive') AS historical_source
            FROM discoveries d
            LEFT JOIN projects sp ON sp.id = d.source_project_id
            LEFT JOIN projects hp ON hp.id = d.historical_project_id
            LEFT JOIN documents hd ON hd.id = d.historical_document_id
            WHERE d.organization_id = %s AND ({proj_sql.replace('project_id', 'd.source_project_id')})
            ORDER BY d.relevance_score DESC, d.created_at DESC
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        return [self._map_discovery_row(r) for r in rows]

    @staticmethod
    def _map_discovery_row(r: dict[str, Any]) -> dict[str, Any]:
        fb = r.get("feedback_status", "pending")
        ui_status = "new" if fb == "pending" else ("dismissed" if fb == "not_relevant" else "reviewed")
        return {
            "id": str(r["id"]),
            "project_id": str(r["source_project_id"]),
            "trigger_type": r.get("discovery_type") or "problem",
            "historical_project_name": r.get("historical_project_name") or "Historical Archive",
            "historical_problem": r.get("historical_issue"),
            "original_document_id": str(r["historical_document_id"]) if r.get("historical_document_id") else None,
            "current_issue": r["current_issue"],
            "historical_solution": r.get("original_solution") or r["historical_issue"],
            "historical_source": r.get("historical_source") or "Historical Record",
            "historical_date": (r.get("historical_date") or r.get("created_at")).isoformat()
            if (r.get("historical_date") or r.get("created_at"))
            else datetime.now(timezone.utc).isoformat(),
            "similarity": round(float(r.get("similarity_score") or 0.0) * 100),
            "rationale": r["reason_for_connection"],
            "recommendation": r["recommended_next_action"],
            "uncertainty_note": (
                "Historical record may be outdated; verify applicability before applying."
                if r.get("is_potentially_outdated")
                else "Semantic similarity is not proof of an identical root cause. Review the original source before applying."
            ),
            "match_kind": "outdated_record" if r.get("is_potentially_outdated") else "forgotten_solution",
            "supporting_excerpts": [r["historical_issue"][:260]] if r.get("historical_issue") else [],
            "status": ui_status,
            "created_at": r["created_at"].isoformat() if r.get("created_at") else "",
            "projects": {"id": str(r["source_project_id"]), "name": r.get("source_project_name") or "Project"},
        }

    async def get_graph_for_ui(self, user: AuthenticatedUser) -> dict[str, Any]:
        org_id = str(user.organization_id)
        proj_sql, proj_params = _scope_project_filter(user)
        ent_rows = await execute_query(
            f"""
            SELECT * FROM entities
            WHERE organization_id = %s AND (project_id IS NULL OR ({proj_sql}))
            ORDER BY created_at DESC LIMIT 120
            """,
            (org_id, *proj_params),
            organization_id=org_id,
        )
        visible_ids = {str(e["id"]) for e in ent_rows}
        rel_rows = await execute_query(
            "SELECT * FROM knowledge_relations WHERE organization_id = %s ORDER BY created_at DESC LIMIT 200",
            (org_id,),
            organization_id=org_id,
        )
        rel_rows = [
            r for r in rel_rows
            if str(r["source_entity_id"]) in visible_ids and str(r["target_entity_id"]) in visible_ids
        ]
        type_map = {
            "person": "employee",
            "team": "employee",
            "technology": "event",
            "project": "project",
            "document": "document",
            "decision": "decision",
            "problem": "problem",
            "solution": "solution",
            "event": "event",
        }
        nodes = [
            {
                "id": str(e["id"]),
                "label": e["name"],
                "type": type_map.get(e["entity_type"], "event"),
                "detail": e.get("description") or f"{e['entity_type'].title()} node in organizational memory.",
                "meta": e["entity_type"].title(),
                "projectId": str(e["project_id"]) if e.get("project_id") else None,
            }
            for e in ent_rows
        ]
        links = [
            {
                "id": str(r["id"]),
                "source": str(r["source_entity_id"]),
                "target": str(r["target_entity_id"]),
                "label": r["relation_type"].replace("_", " ").lower(),
            }
            for r in rel_rows
        ]
        return {"nodes": nodes, "links": links}
