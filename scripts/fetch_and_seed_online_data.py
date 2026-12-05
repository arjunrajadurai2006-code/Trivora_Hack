"""Fetch rich technical knowledge online and ingest into PROJECT ECHO Demo Org.

Usage (from PROJECT-ECHO/backend):
    ./.venv/Scripts/python.exe ../scripts/fetch_and_seed_online_data.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import uuid
from pathlib import Path

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from configuration.settings import get_settings  # noqa: E402
from database.database_helpers import vector_to_pg_literal  # noqa: E402
from database.postgres_connection import close_postgres_pool, execute_query, execute_statement, init_postgres_pool  # noqa: E402
from services.document_extraction_service import ExtractedDocument, ExtractedPage  # noqa: E402
from services.embedding_service import EmbeddingService  # noqa: E402
from services.knowledge_graph_service import KnowledgeGraphService  # noqa: E402
from services.portal_service import (  # noqa: E402
    DEMO_ORG_ID,
    DEMO_ORION_ID,
    DEMO_PHOENIX_ID,
    DEMO_USERS,
    PortalService,
)
from services.text_chunking_service import TextChunkingService  # noqa: E402
from storage.document_storage import DocumentStorageService  # noqa: E402
from utilities.file_hashing import compute_sha256_bytes  # noqa: E402

DEMO_ADMIN_ID = DEMO_USERS["ADMIN"]["id"]
DEMO_MANAGER_ID = DEMO_USERS["MANAGER"]["id"]
DEMO_EMPLOYEE_ID = DEMO_USERS["EMPLOYEE"]["id"]

DEMO_ATLAS_ID = uuid.UUID("00000000-0000-0000-0000-000000000d03")
DEMO_NOVA_ID = uuid.UUID("00000000-0000-0000-0000-000000000d04")

ONLINE_ARTICLES: list[dict[str, object]] = [
    {
        "wiki_title": "PostgreSQL",
        "filename": "postgresql_mvcc_architecture_guide.txt",
        "title": "PostgreSQL MVCC, Indexing & Transaction Pooling Reference",
        "category": "Architecture",
        "project_id": DEMO_PHOENIX_ID,
        "author_id": DEMO_ADMIN_ID,
        "status": "APPROVED",
        "context_note": (
            "Project Phoenix Architecture Standard: Production workloads connect through Supabase PgBouncer "
            "transaction pooling on port 6543 using prepare_threshold=None, pool_size=5, and statement_timeout=15000ms. "
            "HNSW vector indexes paired with GIN tsvector indexes deliver sub-40ms hybrid search."
        ),
    },
    {
        "wiki_title": "Redis",
        "filename": "redis_distributed_caching_runbook.txt",
        "title": "Redis Caching, Eviction & Thundering Herd Mitigation",
        "category": "Runbook",
        "project_id": DEMO_ORION_ID,
        "author_id": DEMO_MANAGER_ID,
        "status": "APPROVED",
        "context_note": (
            "Project Orion Caching Standard: Use Redis allkeys-lru eviction with randomized TTL jitter (+-15%) "
            "and singleflight request coalescing to prevent cache stampedes during high-throughput telemetry bursts."
        ),
    },
    {
        "wiki_title": "Kubernetes",
        "filename": "kubernetes_orchestration_autoscaling.txt",
        "title": "Kubernetes Pod Autoscaling & Zero-Downtime Rollouts",
        "category": "Architecture",
        "project_id": DEMO_ATLAS_ID,
        "author_id": DEMO_MANAGER_ID,
        "status": "SUBMITTED",
        "context_note": (
            "Project Atlas Infrastructure Policy: Enforce PodDisruptionBudgets (minAvailable: 2), readinessProbe "
            "preStop hooks (sleep 5s), and HorizontalPodAutoscaler targets at 65% CPU across stateless API deployments."
        ),
    },
    {
        "wiki_title": "Retrieval-augmented generation",
        "filename": "adaption_rag_hybrid_retrieval_spec.txt",
        "title": "Adaption Labs Hybrid RAG & Citation Grounding Specification",
        "category": "Specification",
        "project_id": DEMO_NOVA_ID,
        "author_id": DEMO_ADMIN_ID,
        "status": "APPROVED",
        "context_note": (
            "Project Nova AI Specification: Adaption Labs (deepseek-v4-flash) executes primary RAG synthesis, "
            "receiving top-6 hybrid BGE-small dense + BM25/tsvector sparse chunks with strict [1]..[n] inline citations."
        ),
    },
    {
        "wiki_title": "Vector database",
        "filename": "pgvector_hnsw_embedding_benchmarks.txt",
        "title": "pgvector HNSW Quantization & BGE-small Embedding Pipeline",
        "category": "Research",
        "project_id": DEMO_NOVA_ID,
        "author_id": DEMO_ADMIN_ID,
        "status": "UNDER_REVIEW",
        "context_note": (
            "Project Nova Embedding Decision: Standardized on 384-dimensional BAAI/bge-small-en-v1.5 with "
            "cosine similarity (<=>) and m=16, ef_construction=64 HNSW indexing inside Supabase PostgreSQL."
        ),
    },
    {
        "wiki_title": "Circuit breaker design pattern",
        "filename": "circuit_breaker_resilience_postmortem.txt",
        "title": "Upstream Timeout Cascade Post-Mortem & Circuit Breaker ADR",
        "category": "Post-Mortem",
        "project_id": DEMO_PHOENIX_ID,
        "author_id": DEMO_EMPLOYEE_ID,
        "status": "APPROVED",
        "context_note": (
            "INC-509 Post-Mortem (Project Phoenix): Unbounded retries against a degraded downstream webhook saturated "
            "worker pools. Resolved by adding half-open circuit breakers (5 failures in 30s) and bounded jittered backoff."
        ),
    },
    {
        "wiki_title": "Microservices",
        "filename": "microservices_observability_opentelemetry.txt",
        "title": "Distributed Tracing & OpenTelemetry Service Boundaries",
        "category": "Design",
        "project_id": DEMO_ORION_ID,
        "author_id": DEMO_EMPLOYEE_ID,
        "status": "SUBMITTED",
        "context_note": (
            "Project Orion Telemetry Guideline: Propagate W3C traceparent headers and x-request-id across FastAPI "
            "and background ingestion workers while scrubbing authorization tokens and PII before span export."
        ),
    },
    {
        "wiki_title": "Site reliability engineering",
        "filename": "sre_error_budgets_incident_response.txt",
        "title": "SRE SLO Error Budgets & Incident Response Playbook",
        "category": "Playbook",
        "project_id": DEMO_ATLAS_ID,
        "author_id": DEMO_MANAGER_ID,
        "status": "APPROVED",
        "context_note": (
            "Project Atlas SRE Standard: Maintain 99.95% monthly availability SLO; freeze non-critical releases when "
            "error budget burn rate exceeds 2x over a 6-hour rolling window."
        ),
    },
]


def fetch_wikipedia_extract(client: httpx.Client, title: str) -> str:
    """Fetch clean plain-text extract from public Wikipedia Action API."""
    resp = client.get(
        "https://en.wikipedia.org/w/api.php",
        params={
            "action": "query",
            "prop": "extracts",
            "explaintext": "1",
            "titles": title,
            "format": "json",
        },
        headers={"User-Agent": "ProjectEchoDataCollector/1.0 (https://github.com/trivora-hack)"},
    )
    resp.raise_for_status()
    pages = resp.json().get("query", {}).get("pages", {})
    for page in pages.values():
        extract = (page.get("extract") or "").strip()
        if extract:
            return extract[:9000]
    raise RuntimeError(f"Empty extract for Wikipedia article: {title}")


async def main() -> None:
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    settings = get_settings()
    await init_postgres_pool(settings)
    portal = PortalService(settings)
    await portal.ensure_demo_workspace()

    org_id = str(DEMO_ORG_ID)

    # Ensure Atlas & Nova projects exist alongside Phoenix & Orion with distinct role assignments
    extra_projects = [
        (DEMO_ATLAS_ID, "Project Atlas", "demo-atlas", "Cloud infrastructure, Kubernetes autoscaling, and SRE reliability engineering."),
        (DEMO_NOVA_ID, "Project Nova", "demo-nova", "Adaption Labs AI inference, hybrid RAG pipelines, and pgvector benchmarking."),
    ]
    for pid, name, slug, desc in extra_projects:
        await execute_statement(
            """
            INSERT INTO projects (id, organization_id, name, slug, description, status, created_by)
            VALUES (%s, %s, %s, %s, %s, 'active', %s)
            ON CONFLICT (id) DO NOTHING
            """,
            (str(pid), org_id, name, slug, desc, str(DEMO_ADMIN_ID)),
            organization_id=org_id,
        )

    # Distinct role scoping: Admin -> all 4, Manager -> Phoenix/Orion/Atlas, Employee -> Phoenix/Orion
    for pid, uid, trole in [
        (DEMO_ATLAS_ID, DEMO_ADMIN_ID, "lead"),
        (DEMO_ATLAS_ID, DEMO_MANAGER_ID, "lead"),
        (DEMO_NOVA_ID, DEMO_ADMIN_ID, "lead"),
    ]:
        await execute_statement(
            """
            INSERT INTO project_members (id, organization_id, project_id, user_id, team_role)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (project_id, user_id) DO NOTHING
            """,
            (str(uuid.uuid4()), org_id, str(pid), str(uid), trole),
            organization_id=org_id,
        )

    # Fetch online Wikipedia articles & combine with internal engineering context
    print("Fetching online engineering knowledge articles via Wikipedia API...")
    fetched_articles: list[tuple[dict[str, object], str]] = []
    with httpx.Client(timeout=20.0, follow_redirects=True) as http:
        for item in ONLINE_ARTICLES:
            wiki_title = str(item["wiki_title"])
            extract = fetch_wikipedia_extract(http, wiki_title)
            full_text = (
                f"{item['title']}\n"
                f"Source: Public Engineering Corpus ({wiki_title})\n"
                f"Internal Policy Note:\n{item['context_note']}\n\n"
                f"Detailed Technical Reference:\n{extract}\n"
            )
            fetched_articles.append((item, full_text))
            print(f"  Fetched '{wiki_title}' ({len(full_text)} chars)")

    storage = DocumentStorageService(settings)
    chunker = TextChunkingService(settings)
    embedder = EmbeddingService(settings)
    kg = KnowledgeGraphService(settings)

    ingested_docs: list[dict[str, str]] = []
    for item, content_text in fetched_articles:
        pid = uuid.UUID(str(item["project_id"]))
        author_id = uuid.UUID(str(item["author_id"]))
        filename = str(item["filename"])
        title = str(item["title"])
        category = str(item["category"])
        sub_status = str(item["status"])
        payload = content_text.encode("utf-8")
        sha = compute_sha256_bytes(payload)

        existing = await execute_query(
            "SELECT id, storage_path FROM documents WHERE organization_id = %s AND file_hash = %s LIMIT 1",
            (org_id, sha),
            organization_id=org_id,
        )
        if existing:
            doc_id = uuid.UUID(str(existing[0]["id"]))
            chunk_check = await execute_query(
                "SELECT COUNT(*) AS c FROM document_chunks WHERE document_id = %s",
                (str(doc_id),),
                organization_id=org_id,
            )
            if int(chunk_check[0]["c"]) > 0:
                ingested_docs.append({"id": str(doc_id), "project_id": str(pid), "title": title, "filename": filename})
                continue
        else:
            doc_id = uuid.uuid4()
            storage_path = f"{org_id}/{pid}/{doc_id}/{filename}"
            if settings.supabase_url and settings.supabase_secret_key:
                storage.upload_document(storage_path, payload, "text/plain")
            await execute_statement(
                """
                INSERT INTO documents (
                    id, organization_id, project_id, uploaded_by, filename, title, category, summary,
                    storage_path, mime_type, file_size_bytes, file_hash, status, page_count, metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'text/plain', %s, %s, 'completed', 1, %s::jsonb)
                """,
                (
                    str(doc_id),
                    org_id,
                    str(pid),
                    str(author_id),
                    filename,
                    title,
                    category,
                    str(item["context_note"])[:320],
                    storage_path,
                    len(payload),
                    sha,
                    json.dumps({"source": f"Wikipedia:{item['wiki_title']}", "entities": {"technologies": [str(item["wiki_title"])]}}),
                ),
                organization_id=org_id,
            )

        # Ensure submission record linked to document_id
        sub_existing = await execute_query(
            "SELECT id FROM submissions WHERE document_id = %s AND organization_id = %s LIMIT 1",
            (str(doc_id), org_id),
            organization_id=org_id,
        )
        if not sub_existing:
            sub_id = uuid.uuid4()
            await execute_statement(
                """
                INSERT INTO submissions (
                    id, organization_id, project_id, author_id, document_id, type,
                    title, content, file_name, status, review_notes
                )
                VALUES (%s, %s, %s, %s, %s, 'document', %s, %s, %s, %s, %s)
                """,
                (
                    str(sub_id),
                    org_id,
                    str(pid),
                    str(author_id),
                    str(doc_id),
                    title,
                    str(item["context_note"]),
                    filename,
                    sub_status,
                    "Verified & indexed in organizational memory" if sub_status == "APPROVED" else "",
                ),
                organization_id=org_id,
            )

        # Chunk & Embed with BGE-small
        extracted = ExtractedDocument(
            filename=filename,
            full_text=content_text,
            pages=[ExtractedPage(page_number=1, text=content_text)],
            page_count=1,
        )
        chunks = chunker.chunk_document(extracted, chunk_size=750, chunk_overlap=110)
        chunk_texts = [c.content for c in chunks]
        vectors, _ = embedder.embed_texts(chunk_texts)
        await execute_statement(
            "DELETE FROM document_chunks WHERE document_id = %s AND organization_id = %s",
            (str(doc_id), org_id),
            organization_id=org_id,
        )
        for c, vec in zip(chunks, vectors):
            await execute_statement(
                """
                INSERT INTO document_chunks (
                    id, organization_id, project_id, document_id, chunk_index,
                    page_number, section_title, content, token_count, embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                """,
                (
                    str(uuid.uuid4()),
                    org_id,
                    str(pid),
                    str(doc_id),
                    c.chunk_index,
                    c.page_number or 1,
                    title[:120],
                    c.content,
                    c.token_count,
                    vector_to_pg_literal(vec),
                ),
                organization_id=org_id,
            )

        print(f"  Indexed '{filename}' -> {len(chunks)} BGE-small chunks")
        ingested_docs.append({"id": str(doc_id), "project_id": str(pid), "title": title, "filename": filename})

    # Seed Rich Decisions, Knowledge Events & Connected Knowledge Graph Entities
    print("Seeding Knowledge Graph entities, relations, decisions, and solutions...")
    graph_specs = [
        {
            "project_id": DEMO_PHOENIX_ID,
            "project_name": "Project Phoenix",
            "doc_title": "PostgreSQL MVCC, Indexing & Transaction Pooling Reference",
            "decision": ("ADR-101: PgBouncer Transaction Mode & HNSW Vector Indexing", "Standardized Supabase PgBouncer port 6543 with prepare_threshold=None and HNSW m=16."),
            "problem": ("INC-412: Prepared Statement Collision & Pool Exhaustion", "FastAPI psycopg3 workers raised DuplicatePreparedStatement under high concurrency."),
            "solution": ("SOL-412: Disable Prepared Threshold & Cap Pool Connections", "Configure prepare_threshold=None, pool_size=5, and statement_timeout=15000ms."),
            "person": "Aarav Sharma (Staff Architect)",
            "tech": "PostgreSQL / pgvector",
        },
        {
            "project_id": DEMO_ORION_ID,
            "project_name": "Project Orion",
            "doc_title": "Redis Caching, Eviction & Thundering Herd Mitigation",
            "decision": ("ADR-204: Redis allkeys-lru & Request Coalescing", "Adopted singleflight key locks and randomized TTL jitter across telemetry read caches."),
            "problem": ("INC-518: Telemetry Cache Stampede During Burst Ingest", "Synchronized cache expiration triggered 8x PostgreSQL CPU spikes at minute boundaries."),
            "solution": ("SOL-518: Singleflight Coalescing + 15% TTL Jitter", "Smooths cache expirations and eliminates duplicate backend queries on hot partitions."),
            "person": "Maya Patel (Platform Manager)",
            "tech": "Redis",
        },
        {
            "project_id": DEMO_ATLAS_ID,
            "project_name": "Project Atlas",
            "doc_title": "Kubernetes Pod Autoscaling & Zero-Downtime Rollouts",
            "decision": ("ADR-309: Zero-Downtime HPA & PodDisruptionBudgets", "All stateless API pods require preStop sleep 5s, minAvailable=2 PDB, and 65% CPU HPA."),
            "problem": ("INC-602: 502 Bad Gateway During Rolling Node Drains", "In-flight HTTP requests dropped before kube-proxy endpoints converged during scaling."),
            "solution": ("SOL-602: Graceful preStop Drain Hook & Readiness Gates", "Delays SIGTERM by 5 seconds while readiness probe fails immediately."),
            "person": "Maya Patel (Platform Manager)",
            "tech": "Kubernetes",
        },
        {
            "project_id": DEMO_NOVA_ID,
            "project_name": "Project Nova",
            "doc_title": "Adaption Labs Hybrid RAG & Citation Grounding Specification",
            "decision": ("ADR-401: Adaption deepseek-v4-flash + BGE-small Hybrid RAG", "Use local BGE-small 384d + tsvector retrieval paired with Adaption hosted deepseek-v4-flash."),
            "problem": ("INC-710: Uncited Hallucinated Claims in Early Prototypes", "Pure parametric prompting failed to attribute claims to internal architecture specs."),
            "solution": ("SOL-710: Strict Inline Bracket Citations & Abstention Guard", "Enforce [1]..[n] verified chunk mappings and automatic abstention below threshold."),
            "person": "Aarav Sharma (Staff Architect)",
            "tech": "Adaption Labs",
        },
    ]

    doc_by_title = {d["title"]: d["id"] for d in ingested_docs}
    for spec in graph_specs:
        pid = spec["project_id"]
        doc_ref_id = doc_by_title[spec["doc_title"]]
        d_title, d_summary = spec["decision"]
        p_title, p_desc = spec["problem"]
        s_title, s_desc = spec["solution"]

        # Decisions table
        dec_exists = await execute_query(
            "SELECT id FROM decisions WHERE organization_id = %s AND project_id = %s AND title = %s LIMIT 1",
            (org_id, str(pid), d_title),
            organization_id=org_id,
        )
        if not dec_exists:
            await execute_statement(
                """
                INSERT INTO decisions (
                    id, organization_id, project_id, document_id, title, summary, reasoning, decision_maker, status
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'active')
                """,
                (str(uuid.uuid4()), org_id, str(pid), str(doc_ref_id), d_title, d_summary, d_summary, spec["person"]),
                organization_id=org_id,
            )

        # Problem & Solution knowledge_events
        for etype, etitle, edesc in [
            ("incident", p_title, p_desc),
            ("solution", s_title, s_desc),
        ]:
            ev_exists = await execute_query(
                "SELECT id FROM knowledge_events WHERE organization_id = %s AND project_id = %s AND title = %s LIMIT 1",
                (org_id, str(pid), etitle),
                organization_id=org_id,
            )
            if not ev_exists:
                ev_vec, _ = embedder.embed_query(f"{etitle}\n{edesc}")
                await execute_statement(
                    """
                    INSERT INTO knowledge_events (
                        id, organization_id, project_id, document_id, event_type, title, description,
                        problem_summary, solution_summary, severity, verified, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
                    """,
                    (
                        str(uuid.uuid4()),
                        org_id,
                        str(pid),
                        str(doc_ref_id),
                        etype,
                        etitle,
                        edesc,
                        p_desc if etype == "incident" else None,
                        s_desc if etype == "solution" else None,
                        "high" if etype == "incident" else "medium",
                        etype == "solution",
                        vector_to_pg_literal(ev_vec),
                    ),
                    organization_id=org_id,
                )

        # Entities & Relations for Knowledge Graph visualization
        proj_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="project", name=spec["project_name"], description=f"Active workspace for {spec['project_name']}")
        person_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="person", name=spec["person"], description="Engineering owner & reviewer")
        doc_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="document", name=spec["doc_title"], description="Indexed technical reference fetched from online knowledge base")
        dec_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="decision", name=d_title, description=d_summary)
        prob_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="problem", name=p_title, description=p_desc)
        sol_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="solution", name=s_title, description=s_desc)
        tech_eid = await kg.upsert_entity(organization_id=org_id, project_id=pid, entity_type="event", name=spec["tech"], description=f"Core platform technology for {spec['project_name']}")

        for src, tgt, rtype in [
            (proj_eid, doc_eid, "CONTAINS_DOCUMENT"),
            (proj_eid, dec_eid, "MADE_DECISION"),
            (proj_eid, prob_eid, "REPORTED_PROBLEM"),
            (prob_eid, sol_eid, "PROBLEM_HAS_SOLUTION"),
            (person_eid, dec_eid, "AUTHORED_DECISION"),
            (dec_eid, tech_eid, "USES_TECHNOLOGY"),
        ]:
            await kg.upsert_relation(organization_id=org_id, source_entity_id=src, target_entity_id=tgt, relation_type=rtype)

    # Seed cross-project Forgotten Knowledge Discovery connecting Atlas/Orion -> Phoenix
    disc_check = await execute_query(
        "SELECT id FROM discoveries WHERE organization_id = %s AND dedup_hash = 'demo-atlas-circuit-breaker-phoenix' LIMIT 1",
        (org_id,),
        organization_id=org_id,
    )
    if not disc_check:
        await execute_statement(
            """
            INSERT INTO discoveries (
                id, organization_id, source_project_id, historical_project_id,
                discovery_type, current_issue, historical_issue, original_solution,
                similarity_score, relevance_score, confidence_level,
                reason_for_connection, recommended_next_action, historical_date,
                source_references, dedup_hash, feedback_status
            )
            VALUES (
                %s, %s, %s, %s,
                'potentially_reusable_solution',
                'Project Atlas gateway retries amplify latency spikes during upstream Kubernetes pod drains.',
                'INC-509 (Project Phoenix): Unbounded webhook retries caused thread-pool starvation under partial outage.',
                'Apply half-open circuit breaker (5 failures / 30s) plus jittered backoff from circuit_breaker_resilience_postmortem.txt.',
                0.85, 0.84, 'high',
                'Both distributed services share upstream HTTP retry saturation patterns under partial availability.',
                'Reuse Phoenix circuit-breaker configuration and Atlas preStop graceful drain hook together.',
                '2025-12-10T00:00:00Z',
                '[{"filename": "circuit_breaker_resilience_postmortem.txt"}]'::jsonb,
                'demo-atlas-circuit-breaker-phoenix',
                'pending'
            )
            ON CONFLICT (organization_id, dedup_hash) DO NOTHING
            """,
            (str(uuid.uuid4()), org_id, str(DEMO_ATLAS_ID), str(DEMO_PHOENIX_ID)),
            organization_id=org_id,
        )

    counts = await execute_query(
        """
        SELECT
            (SELECT COUNT(*) FROM projects WHERE organization_id = %s) AS projects,
            (SELECT COUNT(*) FROM documents WHERE organization_id = %s) AS documents,
            (SELECT COUNT(*) FROM document_chunks WHERE organization_id = %s) AS chunks,
            (SELECT COUNT(*) FROM decisions WHERE organization_id = %s) AS decisions,
            (SELECT COUNT(*) FROM knowledge_events WHERE organization_id = %s) AS events,
            (SELECT COUNT(*) FROM entities WHERE organization_id = %s) AS entities,
            (SELECT COUNT(*) FROM discoveries WHERE organization_id = %s) AS discoveries
        """,
        (org_id,) * 7,
        organization_id=org_id,
    )
    print("DEMO ORG DATASET TOTALS:", counts[0])
    await close_postgres_pool()


if __name__ == "__main__":
    asyncio.run(main())
