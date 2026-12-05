-- 006_create_decisions_and_events.sql
-- Organizational decisions (with immutable history), knowledge events, and conflicts.

CREATE TABLE IF NOT EXISTS decisions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_id UUID REFERENCES document_chunks(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    reasoning TEXT,
    alternatives_considered JSONB NOT NULL DEFAULT '[]'::jsonb,
    decision_maker TEXT,
    decision_date TIMESTAMPTZ,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'superseded', 'deprecated', 'disputed')),
    superseded_by UUID REFERENCES decisions(id) ON DELETE SET NULL,
    version INTEGER NOT NULL DEFAULT 1,
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.8,
    source_quote TEXT,
    model_used TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS decision_history (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    decision_id UUID NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    previous_status TEXT,
    new_status TEXT NOT NULL,
    change_reason TEXT,
    snapshot JSONB NOT NULL,
    changed_by_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS knowledge_events (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    event_type TEXT NOT NULL DEFAULT 'project_update',
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    event_date TIMESTAMPTZ,
    participants JSONB NOT NULL DEFAULT '[]'::jsonb,
    technologies JSONB NOT NULL DEFAULT '[]'::jsonb,
    problem_summary TEXT,
    solution_summary TEXT,
    embedding VECTOR(384),
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS conflicts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
    original_statement TEXT NOT NULL,
    conflicting_statement TEXT NOT NULL,
    original_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    conflicting_document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    original_date TIMESTAMPTZ,
    conflicting_date TIMESTAMPTZ,
    conflict_category TEXT NOT NULL CHECK (
        conflict_category IN (
            'decision_conflict', 'outdated_information',
            'contradictory_instruction', 'changed_requirement', 'conflicting_fact'
        )
    ),
    confidence DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    explanation TEXT NOT NULL,
    resolution_status TEXT NOT NULL DEFAULT 'unresolved' CHECK (
        resolution_status IN ('unresolved', 'under_review', 'resolved_keep_original', 'resolved_keep_new', 'dismissed')
    ),
    resolution_notes TEXT,
    model_used TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
