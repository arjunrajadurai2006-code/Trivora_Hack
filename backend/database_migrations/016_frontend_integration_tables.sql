-- 016_frontend_integration_tables.sql
-- Safe additive schema extensions for full frontend + backend integration.
-- Preserves all existing tables and data.

-- 1. Extend users table for department and uppercase RBAC roles (ADMIN, MANAGER, EMPLOYEE)
ALTER TABLE users ADD COLUMN IF NOT EXISTS department TEXT NOT NULL DEFAULT 'Engineering';

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'users_role_check' AND conrelid = 'users'::regclass
    ) THEN
        ALTER TABLE users DROP CONSTRAINT users_role_check;
    END IF;
    ALTER TABLE users ADD CONSTRAINT users_role_check
        CHECK (role IN ('owner', 'admin', 'member', 'viewer', 'ADMIN', 'MANAGER', 'EMPLOYEE'));
END
$$;

-- 2. Extend documents table for Library metadata & submission linkage
ALTER TABLE documents ADD COLUMN IF NOT EXISTS title TEXT;
ALTER TABLE documents ADD COLUMN IF NOT EXISTS category TEXT NOT NULL DEFAULT 'Project Report';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS summary TEXT NOT NULL DEFAULT '';
ALTER TABLE documents ADD COLUMN IF NOT EXISTS submission_id UUID;

UPDATE documents SET title = COALESCE(title, filename) WHERE title IS NULL;

-- 3. Extend knowledge_events for problem severity & verified solution tracking
ALTER TABLE knowledge_events ADD COLUMN IF NOT EXISTS severity TEXT NOT NULL DEFAULT 'medium';
ALTER TABLE knowledge_events ADD COLUMN IF NOT EXISTS verified BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE knowledge_events ADD COLUMN IF NOT EXISTS verified_by UUID REFERENCES users(id) ON DELETE SET NULL;
ALTER TABLE knowledge_events ADD COLUMN IF NOT EXISTS verified_at TIMESTAMPTZ;

-- 4. Project team memberships (for Manager/Employee project scoping)
CREATE TABLE IF NOT EXISTS project_members (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    team_role TEXT NOT NULL DEFAULT 'member' CHECK (team_role IN ('lead', 'member')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (project_id, user_id)
);

-- 5. Universal submissions & review workflow
CREATE TABLE IF NOT EXISTS submissions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    author_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    type TEXT NOT NULL DEFAULT 'report',
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    file_name TEXT,
    status TEXT NOT NULL DEFAULT 'SUBMITTED' CHECK (
        status IN ('DRAFT', 'SUBMITTED', 'UNDER_REVIEW', 'APPROVED', 'REJECTED')
    ),
    version INTEGER NOT NULL DEFAULT 1,
    review_notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS submission_reviews (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    submission_id UUID NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    submission_version INTEGER NOT NULL DEFAULT 1,
    reviewer_id UUID REFERENCES users(id) ON DELETE SET NULL,
    reviewer_role TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    decision TEXT NOT NULL,
    comments TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 6. Per-user notification & digest preferences
CREATE TABLE IF NOT EXISTS user_preferences (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    forgotten_alerts_enabled BOOLEAN NOT NULL DEFAULT TRUE,
    weekly_digest_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 7. Indexes & Row Level Security
CREATE INDEX IF NOT EXISTS idx_project_members_org_user ON project_members(organization_id, user_id);
CREATE INDEX IF NOT EXISTS idx_submissions_org_proj ON submissions(organization_id, project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_submission_reviews_sub ON submission_reviews(submission_id, created_at ASC);

ALTER TABLE project_members ENABLE ROW LEVEL SECURITY;
ALTER TABLE submissions ENABLE ROW LEVEL SECURITY;
ALTER TABLE submission_reviews ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_preferences ENABLE ROW LEVEL SECURITY;

DO $$
DECLARE
    tbl TEXT;
    new_tables TEXT[] := ARRAY['project_members', 'submissions', 'submission_reviews', 'user_preferences'];
BEGIN
    FOREACH tbl IN ARRAY new_tables LOOP
        EXECUTE format('DROP POLICY IF EXISTS org_isolation_%I ON %I', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY org_isolation_%I ON %I USING (organization_id = public.echo_current_organization_id()) WITH CHECK (organization_id = public.echo_current_organization_id())',
            tbl, tbl
        );
    END LOOP;
END
$$;
