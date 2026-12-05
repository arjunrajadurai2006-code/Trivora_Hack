-- 011_enable_row_level_security.sql
-- Multi-tenant Row Level Security (RLS) across all organizational tables.

CREATE OR REPLACE FUNCTION public.echo_current_organization_id()
RETURNS UUID
LANGUAGE plpgsql
STABLE
AS $$
DECLARE
    v_setting TEXT;
    v_uid UUID;
    v_org UUID;
BEGIN
    v_setting := NULLIF(current_setting('app.current_organization_id', true), '');
    IF v_setting IS NOT NULL THEN
        RETURN v_setting::UUID;
    END IF;

    IF to_regprocedure('auth.uid()') IS NOT NULL THEN
        EXECUTE 'SELECT auth.uid()' INTO v_uid;
        IF v_uid IS NOT NULL THEN
            SELECT organization_id INTO v_org
            FROM public.users
            WHERE id = v_uid
            LIMIT 1;
            RETURN v_org;
        END IF;
    END IF;

    RETURN NULL;
END;
$$;

ALTER TABLE organizations ENABLE ROW LEVEL SECURITY;
ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE projects ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge_relations ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE decision_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE knowledge_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE conflicts ENABLE ROW LEVEL SECURITY;
ALTER TABLE discoveries ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS org_isolation_organizations ON organizations;
CREATE POLICY org_isolation_organizations ON organizations
    USING (id = public.echo_current_organization_id());

DO $$
DECLARE
    tbl TEXT;
    org_tables TEXT[] := ARRAY[
        'users', 'projects', 'documents', 'document_chunks', 'processing_jobs',
        'entities', 'knowledge_relations', 'audit_logs', 'decisions', 'decision_history',
        'knowledge_events', 'conflicts', 'discoveries', 'conversations', 'messages', 'notifications'
    ];
BEGIN
    FOREACH tbl IN ARRAY org_tables LOOP
        EXECUTE format('DROP POLICY IF EXISTS org_isolation_%I ON %I', tbl, tbl);
        EXECUTE format(
            'CREATE POLICY org_isolation_%I ON %I USING (organization_id = public.echo_current_organization_id()) WITH CHECK (organization_id = public.echo_current_organization_id())',
            tbl, tbl
        );
    END LOOP;
END
$$;
