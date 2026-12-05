-- 015_create_adaption_tracking.sql
-- Adaption Labs Adaptive Data datasets and AutoScientist training runs tracking.

CREATE TABLE IF NOT EXISTS adaption_datasets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    adaption_dataset_id TEXT NOT NULL UNIQUE,
    adaption_run_id TEXT,
    name TEXT NOT NULL,
    file_format TEXT NOT NULL DEFAULT 'jsonl',
    row_count INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    estimated_credits DOUBLE PRECISION,
    estimated_minutes DOUBLE PRECISION,
    credit_approved BOOLEAN NOT NULL DEFAULT FALSE,
    approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
    adapted_file_path TEXT,
    column_mapping JSONB NOT NULL DEFAULT '{}'::jsonb,
    recipe_specification JSONB NOT NULL DEFAULT '{}'::jsonb,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS adaption_training_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    adaption_run_id TEXT NOT NULL UNIQUE,
    adaption_dataset_id TEXT NOT NULL,
    model TEXT,
    training_method TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    iterations_completed INTEGER,
    max_iterations INTEGER,
    target_win_rate DOUBLE PRECISION,
    best_win_rate DOUBLE PRECISION,
    best_hyperparams JSONB NOT NULL DEFAULT '{}'::jsonb,
    download_available BOOLEAN NOT NULL DEFAULT FALSE,
    checkpoint_path TEXT,
    credit_approved BOOLEAN NOT NULL DEFAULT FALSE,
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_adaption_datasets_org ON adaption_datasets(organization_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_adaption_runs_org ON adaption_training_runs(organization_id, created_at DESC);

ALTER TABLE adaption_datasets ENABLE ROW LEVEL SECURITY;
ALTER TABLE adaption_training_runs ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS org_isolation_adaption_datasets ON adaption_datasets;
CREATE POLICY org_isolation_adaption_datasets ON adaption_datasets
    USING (organization_id = public.echo_current_organization_id())
    WITH CHECK (organization_id = public.echo_current_organization_id());

DROP POLICY IF EXISTS org_isolation_adaption_training_runs ON adaption_training_runs;
CREATE POLICY org_isolation_adaption_training_runs ON adaption_training_runs
    USING (organization_id = public.echo_current_organization_id())
    WITH CHECK (organization_id = public.echo_current_organization_id());
