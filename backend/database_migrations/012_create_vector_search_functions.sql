-- 012_create_vector_search_functions.sql
-- Secure organization-isolated vector, hybrid search, and recursive knowledge graph functions.

CREATE OR REPLACE FUNCTION public.match_document_chunks(
    p_organization_id UUID,
    p_query_embedding VECTOR(384),
    p_match_count INTEGER DEFAULT 10,
    p_project_id UUID DEFAULT NULL,
    p_date_from TIMESTAMPTZ DEFAULT NULL,
    p_date_to TIMESTAMPTZ DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    document_id UUID,
    project_id UUID,
    filename TEXT,
    page_number INTEGER,
    section_title TEXT,
    content TEXT,
    upload_date TIMESTAMPTZ,
    vector_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        dc.id AS chunk_id,
        dc.document_id,
        dc.project_id,
        d.filename,
        dc.page_number,
        dc.section_title,
        dc.content,
        d.created_at AS upload_date,
        1.0 - (dc.embedding <=> p_query_embedding) AS vector_score
    FROM document_chunks dc
    INNER JOIN documents d ON d.id = dc.document_id
    WHERE dc.organization_id = p_organization_id
      AND d.organization_id = p_organization_id
      AND d.status = 'completed'
      AND dc.embedding IS NOT NULL
      AND (p_project_id IS NULL OR dc.project_id = p_project_id)
      AND (p_date_from IS NULL OR d.created_at >= p_date_from)
      AND (p_date_to IS NULL OR d.created_at <= p_date_to)
    ORDER BY dc.embedding <=> p_query_embedding ASC
    LIMIT p_match_count;
$$;

CREATE OR REPLACE FUNCTION public.hybrid_search_chunks(
    p_organization_id UUID,
    p_query_text TEXT,
    p_query_embedding VECTOR(384),
    p_match_count INTEGER DEFAULT 10,
    p_project_id UUID DEFAULT NULL,
    p_date_from TIMESTAMPTZ DEFAULT NULL,
    p_date_to TIMESTAMPTZ DEFAULT NULL,
    p_vector_weight DOUBLE PRECISION DEFAULT 0.65,
    p_keyword_weight DOUBLE PRECISION DEFAULT 0.35
)
RETURNS TABLE (
    chunk_id UUID,
    document_id UUID,
    project_id UUID,
    filename TEXT,
    page_number INTEGER,
    section_title TEXT,
    content TEXT,
    upload_date TIMESTAMPTZ,
    vector_score DOUBLE PRECISION,
    keyword_score DOUBLE PRECISION,
    combined_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
AS $$
    WITH scored AS (
        SELECT
            dc.id AS chunk_id,
            dc.document_id,
            dc.project_id,
            d.filename,
            dc.page_number,
            dc.section_title,
            dc.content,
            d.created_at AS upload_date,
            CASE
                WHEN dc.embedding IS NOT NULL THEN GREATEST(0.0, 1.0 - (dc.embedding <=> p_query_embedding))
                ELSE 0.0
            END AS vector_score,
            CASE
                WHEN COALESCE(TRIM(p_query_text), '') <> ''
                THEN ts_rank_cd(dc.search_vector, websearch_to_tsquery('english', p_query_text))
                ELSE 0.0
            END AS raw_kw_score
        FROM document_chunks dc
        INNER JOIN documents d ON d.id = dc.document_id
        WHERE dc.organization_id = p_organization_id
          AND d.organization_id = p_organization_id
          AND d.status = 'completed'
          AND (p_project_id IS NULL OR dc.project_id = p_project_id)
          AND (p_date_from IS NULL OR d.created_at >= p_date_from)
          AND (p_date_to IS NULL OR d.created_at <= p_date_to)
    ),
    normalized AS (
        SELECT
            *,
            CASE
                WHEN MAX(raw_kw_score) OVER () > 0
                THEN raw_kw_score / MAX(raw_kw_score) OVER ()
                ELSE 0.0
            END AS keyword_score
        FROM scored
    )
    SELECT
        chunk_id,
        document_id,
        project_id,
        filename,
        page_number,
        section_title,
        content,
        upload_date,
        vector_score,
        keyword_score,
        (p_vector_weight * vector_score) + (p_keyword_weight * keyword_score) AS combined_score
    FROM normalized
    ORDER BY combined_score DESC
    LIMIT p_match_count;
$$;

CREATE OR REPLACE FUNCTION public.match_knowledge_events(
    p_organization_id UUID,
    p_query_embedding VECTOR(384),
    p_exclude_project_id UUID DEFAULT NULL,
    p_match_count INTEGER DEFAULT 10
)
RETURNS TABLE (
    event_id UUID,
    project_id UUID,
    document_id UUID,
    event_type TEXT,
    title TEXT,
    description TEXT,
    problem_summary TEXT,
    solution_summary TEXT,
    technologies JSONB,
    event_date TIMESTAMPTZ,
    similarity_score DOUBLE PRECISION
)
LANGUAGE sql
STABLE
AS $$
    SELECT
        ke.id AS event_id,
        ke.project_id,
        ke.document_id,
        ke.event_type,
        ke.title,
        ke.description,
        ke.problem_summary,
        ke.solution_summary,
        ke.technologies,
        ke.event_date,
        1.0 - (ke.embedding <=> p_query_embedding) AS similarity_score
    FROM knowledge_events ke
    WHERE ke.organization_id = p_organization_id
      AND ke.embedding IS NOT NULL
      AND (p_exclude_project_id IS NULL OR ke.project_id <> p_exclude_project_id)
    ORDER BY ke.embedding <=> p_query_embedding ASC
    LIMIT p_match_count;
$$;

CREATE OR REPLACE FUNCTION public.get_related_entities_recursive(
    p_organization_id UUID,
    p_root_entity_id UUID,
    p_max_depth INTEGER DEFAULT 2
)
RETURNS TABLE (
    entity_id UUID,
    entity_type TEXT,
    name TEXT,
    relation_type TEXT,
    depth INTEGER,
    path UUID[]
)
LANGUAGE sql
STABLE
AS $$
    WITH RECURSIVE graph_walk AS (
        SELECT
            e.id AS entity_id,
            e.entity_type,
            e.name,
            'ROOT'::TEXT AS relation_type,
            0 AS depth,
            ARRAY[e.id] AS path
        FROM entities e
        WHERE e.organization_id = p_organization_id
          AND e.id = p_root_entity_id

        UNION ALL

        SELECT
            next_e.id AS entity_id,
            next_e.entity_type,
            next_e.name,
            kr.relation_type,
            gw.depth + 1 AS depth,
            gw.path || next_e.id
        FROM graph_walk gw
        INNER JOIN knowledge_relations kr
            ON kr.organization_id = p_organization_id
           AND (kr.source_entity_id = gw.entity_id OR kr.target_entity_id = gw.entity_id)
        INNER JOIN entities next_e
            ON next_e.organization_id = p_organization_id
           AND next_e.id = CASE
                WHEN kr.source_entity_id = gw.entity_id THEN kr.target_entity_id
                ELSE kr.source_entity_id
               END
        WHERE gw.depth < p_max_depth
          AND NOT (next_e.id = ANY(gw.path))
    )
    SELECT entity_id, entity_type, name, relation_type, depth, path
    FROM graph_walk;
$$;
