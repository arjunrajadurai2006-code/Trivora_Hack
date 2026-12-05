-- 014_create_experiment_tables.sql
-- Model training experiment tracking (isolated from production inference).

CREATE TABLE IF NOT EXISTS model_experiments (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    adaption_dataset_id TEXT,
    training_run_id TEXT,
    base_model TEXT NOT NULL,
    training_method TEXT NOT NULL DEFAULT 'instruction',
    training_status TEXT NOT NULL DEFAULT 'pending',
    checkpoint_location TEXT,
    dataset_version TEXT,
    metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_details TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE model_experiments ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS org_isolation_model_experiments ON model_experiments;
CREATE POLICY org_isolation_model_experiments ON model_experiments
    USING (organization_id = public.echo_current_organization_id())
    WITH CHECK (organization_id = public.echo_current_organization_id());
