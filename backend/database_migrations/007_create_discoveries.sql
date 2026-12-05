-- 007_create_discoveries.sql
-- Forgotten Knowledge Discovery records with deduplication & relevance metadata.

CREATE TABLE IF NOT EXISTS discoveries (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    source_project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    historical_project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    historical_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    historical_event_id UUID REFERENCES knowledge_events(id) ON DELETE SET NULL,
    discovery_type TEXT NOT NULL CHECK (
        discovery_type IN (
            'similar_problem', 'related_discussion',
            'potentially_reusable_solution', 'confirmed_recurring_problem'
        )
    ),
    current_issue TEXT NOT NULL,
    historical_issue TEXT NOT NULL,
    original_solution TEXT,
    similarity_score DOUBLE PRECISION NOT NULL,
    relevance_score DOUBLE PRECISION NOT NULL,
    confidence_level TEXT NOT NULL CHECK (confidence_level IN ('high', 'medium', 'low')),
    is_potentially_outdated BOOLEAN NOT NULL DEFAULT FALSE,
    reason_for_connection TEXT NOT NULL,
    recommended_next_action TEXT NOT NULL,
    historical_date TIMESTAMPTZ,
    source_references JSONB NOT NULL DEFAULT '[]'::jsonb,
    dedup_hash TEXT NOT NULL,
    model_used TEXT,
    feedback_status TEXT NOT NULL DEFAULT 'pending' CHECK (
        feedback_status IN ('pending', 'helpful', 'not_relevant', 'outdated', 'applied')
    ),
    feedback_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (organization_id, dedup_hash)
);
