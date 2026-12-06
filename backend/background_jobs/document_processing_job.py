"""Asynchronous background document ingestion pipeline."""

from __future__ import annotations

import json
import logging
import uuid
from uuid import UUID

from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query, execute_statement
from services.conflict_detection_service import ConflictDetectionService
from services.document_extraction_service import DocumentExtractionService
from services.embedding_service import EmbeddingService
from services.forgotten_knowledge_service import ForgottenKnowledgeService
from services.knowledge_graph_service import KnowledgeGraphService
from services.notification_service import NotificationService
from services.organizational_memory_service import OrganizationalMemoryService
from services.text_chunking_service import TextChunkingService
from storage.document_storage import DocumentStorageService

logger = logging.getLogger(__name__)


async def process_document_job(
    *,
    organization_id: UUID,
    document_id: UUID,
    job_id: UUID | None = None,
    raw_bytes: bytes | None = None,
    settings: Settings | None = None,
) -> dict[str, object]:
    """Execute full non-blocking ingestion: extract -> chunk -> embed -> memory -> graph -> discovery -> conflicts."""
    cfg = settings or get_settings()
    try:
        await execute_statement(
            "UPDATE documents SET status = 'processing', updated_at = NOW() WHERE id = %s AND organization_id = %s",
            (str(document_id), str(organization_id)),
            organization_id=str(organization_id),
        )
        if job_id:
            await execute_statement(
                """
                UPDATE processing_jobs
                SET status = 'processing', attempts = attempts + 1, started_at = NOW(), updated_at = NOW()
                WHERE id = %s AND organization_id = %s
                """,
                (str(job_id), str(organization_id)),
                organization_id=str(organization_id),
            )

        doc_rows = await execute_query(
            """
            SELECT d.*, p.name AS project_name
            FROM documents d
            JOIN projects p ON p.id = d.project_id
            WHERE d.id = %s AND d.organization_id = %s
            LIMIT 1
            """,
            (str(document_id), str(organization_id)),
            organization_id=str(organization_id),
        )
        if not doc_rows:
            raise RuntimeError(f"Document {document_id} not found.")
        doc = doc_rows[0]

        payload = raw_bytes
        if payload is None:
            storage_path = str(doc.get("storage_path") or "")
            if storage_path.startswith("manual/"):
                chunk_rows = await execute_query(
                    """
                    SELECT content FROM document_chunks
                    WHERE document_id = %s AND organization_id = %s
                    ORDER BY chunk_index ASC
                    """,
                    (str(document_id), str(organization_id)),
                    organization_id=str(organization_id),
                )
                fallback_text = "\n\n".join(str(r["content"]) for r in chunk_rows if r.get("content"))
                if not fallback_text.strip():
                    fallback_text = str(doc.get("summary") or "").strip()
                if not fallback_text:
                    raise RuntimeError("No stored file or text content available for reprocessing.")
                payload = fallback_text.encode("utf-8")
            else:
                storage = DocumentStorageService(cfg)
                payload = storage.download_document(storage_path)

        extractor = DocumentExtractionService()
        extracted = extractor.extract(doc["filename"], payload)
        if not extracted.full_text.strip():
            raise RuntimeError(
                "No extractable text found in document (image-only PDF without OCR or whitespace-only file)."
            )

        chunker = TextChunkingService(cfg)
        chunks = chunker.chunk_document(extracted)
        if not chunks:
            raise RuntimeError("Document text could not be segmented into searchable knowledge chunks.")

        for chunk in chunks:
            await execute_statement(
                """
                INSERT INTO document_chunks (
                    id, organization_id, project_id, document_id, chunk_index,
                    page_number, section_title, content, token_count, metadata
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)
                ON CONFLICT (document_id, chunk_index) DO NOTHING
                """,
                (
                    str(uuid.uuid4()),
                    str(organization_id),
                    str(doc["project_id"]),
                    str(document_id),
                    chunk.chunk_index,
                    chunk.page_number,
                    chunk.section_title,
                    chunk.content,
                    chunk.token_count,
                    json.dumps({"ocr_pages": extracted.ocr_pages}),
                ),
                organization_id=str(organization_id),
            )

        embed_service = EmbeddingService(cfg)
        embed_res = await embed_service.generate_and_store_chunk_embeddings(
            organization_id=organization_id,
            document_id=document_id,
        )

        memory_res: dict[str, object] = {"decisions": [], "events": [], "entities": {}}
        enrichment_warnings: list[str] = []
        kg_service = KnowledgeGraphService(cfg)
        doc_display_name = str(doc.get("title") or doc["filename"])

        if cfg.adaption_api_key:
            try:
                mem_service = OrganizationalMemoryService(cfg)
                memory_res = await mem_service.extract_and_store_memory(
                    organization_id=organization_id,
                    project_id=doc["project_id"],
                    document_id=document_id,
                    filename=doc_display_name,
                    document_text=extracted.full_text,
                )
            except Exception as exc:
                logger.warning("Memory extraction skipped/degraded for %s: %s", document_id, exc)
                enrichment_warnings.append(f"memory_extraction: {exc}")

            try:
                await kg_service.index_extracted_knowledge(
                    organization_id=organization_id,
                    project_id=doc["project_id"],
                    project_name=doc["project_name"],
                    document_id=document_id,
                    filename=doc_display_name,
                    memory_payload=memory_res,
                )
            except Exception as exc:
                logger.warning("Knowledge graph indexing failed for %s: %s", document_id, exc)
                enrichment_warnings.append(f"knowledge_graph: {exc}")

            try:
                discovery_service = ForgottenKnowledgeService(cfg)
                await discovery_service.analyze_and_discover(
                    organization_id=organization_id,
                    project_id=UUID(str(doc["project_id"])),
                    document_id=document_id,
                    issue_text=extracted.full_text[:3000],
                    notify_user_id=UUID(str(doc["uploaded_by"])) if doc.get("uploaded_by") else None,
                )
            except Exception as exc:
                logger.warning("Forgotten knowledge scan skipped/degraded for %s: %s", document_id, exc)
                enrichment_warnings.append(f"discovery: {exc}")

            try:
                conflict_service = ConflictDetectionService(cfg)
                await conflict_service.analyze_conflicts(
                    organization_id=organization_id,
                    project_id=UUID(str(doc["project_id"])),
                    document_id=document_id,
                    statement_text=extracted.full_text[:2500],
                )
            except Exception as exc:
                logger.warning("Conflict scan skipped/degraded for %s: %s", document_id, exc)
                enrichment_warnings.append(f"conflict_detection: {exc}")
        else:
            try:
                await kg_service.index_extracted_knowledge(
                    organization_id=organization_id,
                    project_id=doc["project_id"],
                    project_name=doc["project_name"],
                    document_id=document_id,
                    filename=doc_display_name,
                    memory_payload=memory_res,
                )
            except Exception as exc:
                logger.warning("Base graph indexing failed for %s: %s", document_id, exc)

        raw_entities = memory_res.get("entities") if isinstance(memory_res.get("entities"), dict) else {}
        extracted_summary = ""
        if isinstance(memory_res.get("decisions"), list) and memory_res["decisions"]:
            first_dec = memory_res["decisions"][0]
            if isinstance(first_dec, dict):
                extracted_summary = str(first_dec.get("summary") or first_dec.get("title") or "")
        if not extracted_summary and extracted.full_text:
            extracted_summary = extracted.full_text[:280].strip()

        enriched_meta: dict[str, object] = {
            "entities": raw_entities,
            "decisions_count": len(memory_res.get("decisions", [])) if isinstance(memory_res.get("decisions"), list) else 0,
            "events_count": len(memory_res.get("events", [])) if isinstance(memory_res.get("events"), list) else 0,
        }
        if enrichment_warnings:
            enriched_meta["enrichment_warnings"] = enrichment_warnings

        await execute_statement(
            """
            UPDATE documents
            SET status = 'completed',
                page_count = %s,
                summary = COALESCE(NULLIF(TRIM(summary), ''), %s),
                metadata = COALESCE(metadata, '{}'::jsonb) || %s::jsonb,
                error_message = NULL,
                updated_at = NOW()
            WHERE id = %s AND organization_id = %s
            """,
            (
                extracted.page_count,
                extracted_summary,
                json.dumps(enriched_meta),
                str(document_id),
                str(organization_id),
            ),
            organization_id=str(organization_id),
        )
        if job_id:
            await execute_statement(
                """
                UPDATE processing_jobs
                SET status = 'completed', completed_at = NOW(), error_message = NULL, updated_at = NOW()
                WHERE id = %s AND organization_id = %s
                """,
                (str(job_id), str(organization_id)),
                organization_id=str(organization_id),
            )

        notif = NotificationService(cfg)
        await notif.create_notification_with_cooldown(
            organization_id=organization_id,
            user_id=doc.get("uploaded_by"),
            notification_type="document_processed",
            title=f"Document Processed: {doc['filename']}",
            message=f"Indexed {len(chunks)} chunks and extracted {len(memory_res.get('decisions', []))} decisions.",
            cooldown_key=f"doc_processed:{document_id}",
        )

        return {
            "document_id": str(document_id),
            "status": "completed",
            "chunks_created": len(chunks),
            "embeddings": embed_res,
        }
    except Exception as exc:
        logger.exception("Document ingestion failed for %s: %s", document_id, exc)
        try:
            await execute_statement(
                "UPDATE documents SET status = 'failed', error_message = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
                (str(exc)[:1000], str(document_id), str(organization_id)),
                organization_id=str(organization_id),
            )
            if job_id:
                await execute_statement(
                    "UPDATE processing_jobs SET status = 'failed', error_message = %s, updated_at = NOW() WHERE id = %s AND organization_id = %s",
                    (str(exc)[:1000], str(job_id), str(organization_id)),
                    organization_id=str(organization_id),
                )
        except Exception:
            pass
        return {"document_id": str(document_id), "status": "failed", "error": str(exc)}
