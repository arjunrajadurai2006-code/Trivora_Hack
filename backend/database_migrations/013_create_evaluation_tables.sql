-- 013_create_evaluation_tables.sql
-- Evaluation datasets, cases, runs, and granular case results.

CREATE TABLE IF NOT EXISTS evaluation_datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '1.0.0',
    split TEXT NOT NULL DEFAULT 'eval' CHECK (split IN ('train', 'eval', 'test')),
    source_type TEXT NOT NULL DEFAULT 'project_echo' CHECK (source_type IN ('project_echo', 'adaption_adapted', 'synthetic')),
    adaption_dataset_id TEXT,
    file_path TEXT,
    row_count INTEGER NOT NULL DEFAULT 0,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluation_cases (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    dataset_id UUID NOT NULL REFERENCES evaluation_datasets(id) ON DELETE CASCADE,
    task_type TEXT NOT NULL,
    instruction TEXT NOT NULL,
    input_text TEXT NOT NULL,
    context TEXT,
    expected_output TEXT NOT NULL,
    expected_source_document TEXT,
    project_id UUID REFERENCES projects(id) ON DELETE SET NULL,
    is_synthetic BOOLEAN NOT NULL DEFAULT FALSE,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    dataset_id UUID NOT NULL REFERENCES evaluation_datasets(id) ON DELETE CASCADE,
    run_label TEXT NOT NULL,
    provider TEXT NOT NULL DEFAULT 'adaption',
    model_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'running', 'completed', 'failed')),
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_summary JSONB NOT NULL DEFAULT '{}'::jsonb,
    report_json_path TEXT,
    report_markdown_path TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluation_results (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    run_id UUID NOT NULL REFERENCES evaluation_runs(id) ON DELETE CASCADE,
    case_id UUID NOT NULL REFERENCES evaluation_cases(id) ON DELETE CASCADE,
    actual_output TEXT,
    retrieved_sources JSONB NOT NULL DEFAULT '[]'::jsonb,
    scores JSONB NOT NULL DEFAULT '{}'::jsonb,
    latency_ms DOUBLE PRECISION,
    passed BOOLEAN NOT NULL DEFAULT FALSE,
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE evaluation_datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE evaluation_cases ENABLE ROW LEVEL SECURITY;
ALTER TABLE evaluation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE evaluation_results ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE
    tbl TEXT;
    eval_tables TEXT[] := ARRAY['evaluation_datasets', 'evaluation_cases', 'evaluation_runs', 'evaluation_results'];
BEGIN
    FOREACH tbl IN ARRAY eval_tables LOOP
        EXECUTE format('DROP POLICY IF EXISTS org_isolation_%I ON %I', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY org_isolation_%I ON %I USING (organization_id = public.echo_current_organization_id()) WITH CHECK (organization_id = public.echo_current_organization_id())',
            tbl, tbl
        );
    END LOOP;
END
$$;
