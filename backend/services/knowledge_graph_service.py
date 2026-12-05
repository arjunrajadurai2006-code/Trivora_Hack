"""PostgreSQL Knowledge Graph Engine with recursive multi-hop traversal."""

from __future__ import annotations

import json
import uuid
from typing import Any
from uuid import UUID

from configuration.settings import Settings, get_settings
from database.postgres_connection import execute_query
from utilities.text_cleaning import normalize_identifier


class KnowledgeGraphService:
    """Stores and queries organizational entities and typed relationships in PostgreSQL."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def upsert_entity(
        self,
        *,
        organization_id: UUID | str,
        project_id: UUID | str | None,
        entity_type: str,
        name: str,
        description: str | None = None,
        source_document_id: UUID | str | None = None,
        attributes: dict[str, Any] | None = None,
    ) -> UUID:
        canonical = normalize_identifier(name) or str(uuid.uuid4())
        rows = await execute_query(
            """
            INSERT INTO entities (
                id, organization_id, project_id, entity_type, name,
                canonical_name, description, attributes, source_document_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (organization_id, entity_type, canonical_name)
            DO UPDATE SET
                description = COALESCE(EXCLUDED.description, entities.description),
                updated_at = NOW()
            RETURNING id
            """,
            (
                str(uuid.uuid4()),
                str(organization_id),
                str(project_id) if project_id else None,
                entity_type,
                name.strip()[:200],
                canonical[:200],
                description,
                json.dumps(attributes or {}),
                str(source_document_id) if source_document_id else None,
            ),
            organization_id=str(organization_id),
        )
        return UUID(str(rows[0]["id"]))

    async def upsert_relation(
        self,
        *,
        organization_id: UUID | str,
        source_entity_id: UUID | str,
        target_entity_id: UUID | str,
        relation_type: str,
        evidence: str | None = None,
        source_document_id: UUID | str | None = None,
        weight: float = 1.0,
    ) -> None:
        await execute_query(
            """
            INSERT INTO knowledge_relations (
                id, organization_id, source_entity_id, target_entity_id,
                relation_type, weight, evidence, source_document_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (organization_id, source_entity_id, target_entity_id, relation_type)
            DO UPDATE SET weight = GREATEST(knowledge_relations.weight, EXCLUDED.weight)
            RETURNING id
            """,
            (
                str(uuid.uuid4()),
                str(organization_id),
                str(source_entity_id),
                str(target_entity_id),
                relation_type,
                weight,
                evidence,
                str(source_document_id) if source_document_id else None,
            ),
            organization_id=str(organization_id),
        )

    async def index_extracted_knowledge(
        self,
        *,
        organization_id: UUID | str,
        project_id: UUID | str,
        project_name: str,
        document_id: UUID | str,
        filename: str,
        memory_payload: dict[str, Any],
    ) -> dict[str, int]:
        """Populate entity nodes and edges from extracted decisions, events, and entities."""
        proj_eid = await self.upsert_entity(
            organization_id=organization_id,
            project_id=project_id,
            entity_type="project",
            name=project_name,
            source_document_id=document_id,
        )
        doc_eid = await self.upsert_entity(
            organization_id=organization_id,
            project_id=project_id,
            entity_type="document",
            name=filename,
            source_document_id=document_id,
        )
        await self.upsert_relation(
            organization_id=organization_id,
            source_entity_id=doc_eid,
            target_entity_id=proj_eid,
            relation_type="ENTITY_MENTIONED_IN_DOCUMENT",
            source_document_id=document_id,
        )

        entity_count = 2
        relation_count = 1
        entities_block = memory_payload.get("entities", {}) or {}

        for person in entities_block.get("people", []) or []:
            if not isinstance(person, str) or not person.strip():
                continue
            p_eid = await self.upsert_entity(
                organization_id=organization_id,
                project_id=project_id,
                entity_type="person",
                name=person,
                source_document_id=document_id,
            )
            await self.upsert_relation(
                organization_id=organization_id,
                source_entity_id=p_eid,
                target_entity_id=proj_eid,
                relation_type="PERSON_WORKS_ON_PROJECT",
                source_document_id=document_id,
            )
            entity_count += 1
            relation_count += 1

        for tech in entities_block.get("technologies", []) or []:
            if not isinstance(tech, str) or not tech.strip():
                continue
            t_eid = await self.upsert_entity(
                organization_id=organization_id,
                project_id=project_id,
                entity_type="technology",
                name=tech,
                source_document_id=document_id,
            )
            await self.upsert_relation(
                organization_id=organization_id,
                source_entity_id=t_eid,
                target_entity_id=doc_eid,
                relation_type="ENTITY_MENTIONED_IN_DOCUMENT",
                source_document_id=document_id,
            )
            entity_count += 1
            relation_count += 1

        for dec in memory_payload.get("decisions", []) or []:
            d_eid = await self.upsert_entity(
                organization_id=organization_id,
                project_id=project_id,
                entity_type="decision",
                name=dec["title"],
                description=dec.get("summary"),
                source_document_id=document_id,
            )
            await self.upsert_relation(
                organization_id=organization_id,
                source_entity_id=proj_eid,
                target_entity_id=d_eid,
                relation_type="PROJECT_HAS_DECISION",
                source_document_id=document_id,
            )
            await self.upsert_relation(
                organization_id=organization_id,
                source_entity_id=doc_eid,
                target_entity_id=d_eid,
                relation_type="DOCUMENT_RECORDS_DECISION",
                source_document_id=document_id,
            )
            entity_count += 1
            relation_count += 2

        for evt in memory_payload.get("events", []) or []:
            if evt.get("problem_summary") and evt.get("solution_summary"):
                prob_eid = await self.upsert_entity(
                    organization_id=organization_id,
                    project_id=project_id,
                    entity_type="problem",
                    name=evt["title"],
                    description=evt["problem_summary"],
                    source_document_id=document_id,
                )
                sol_eid = await self.upsert_entity(
                    organization_id=organization_id,
                    project_id=project_id,
                    entity_type="solution",
                    name=f"Solution: {evt['title']}",
                    description=evt["solution_summary"],
                    source_document_id=document_id,
                )
                await self.upsert_relation(
                    organization_id=organization_id,
                    source_entity_id=prob_eid,
                    target_entity_id=sol_eid,
                    relation_type="PROBLEM_HAS_SOLUTION",
                    source_document_id=document_id,
                )
                entity_count += 2
                relation_count += 1

        return {"entities_upserted": entity_count, "relations_upserted": relation_count}

    async def list_entities(
        self,
        *,
        organization_id: UUID | str,
        entity_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return await execute_query(
            """
            SELECT * FROM entities
            WHERE organization_id = %s
              AND (%s::text IS NULL OR entity_type = %s::text)
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            (str(organization_id), entity_type, entity_type, limit, offset),
            organization_id=str(organization_id),
        )

    async def list_relationships(
        self,
        *,
        organization_id: UUID | str,
        relation_type: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        return await execute_query(
            """
            SELECT kr.*, s.name AS source_name, s.entity_type AS source_type,
                   t.name AS target_name, t.entity_type AS target_type
            FROM knowledge_relations kr
            JOIN entities s ON s.id = kr.source_entity_id
            JOIN entities t ON t.id = kr.target_entity_id
            WHERE kr.organization_id = %s
              AND (%s::text IS NULL OR kr.relation_type = %s::text)
            ORDER BY kr.created_at DESC
            LIMIT %s OFFSET %s
            """,
            (str(organization_id), relation_type, relation_type, limit, offset),
            organization_id=str(organization_id),
        )

    async def get_entity_neighborhood(
        self,
        *,
        organization_id: UUID | str,
        entity_id: UUID,
        max_depth: int = 2,
    ) -> dict[str, Any] | None:
        root = await execute_query(
            "SELECT * FROM entities WHERE id = %s AND organization_id = %s LIMIT 1",
            (str(entity_id), str(organization_id)),
            organization_id=str(organization_id),
        )
        if not root:
            return None
        connected = await execute_query(
            "SELECT * FROM public.get_related_entities_recursive(%s::uuid, %s::uuid, %s)",
            (str(organization_id), str(entity_id), max_depth),
            organization_id=str(organization_id),
        )
        return {"entity": root[0], "connected": connected}
