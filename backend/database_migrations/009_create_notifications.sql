-- 009_create_notifications.sql
-- Notifications with deduplication cooldown keys.

CREATE TABLE IF NOT EXISTS notifications (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    organization_id UUID NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    user_id UUID REFERENCES users(id) ON DELETE CASCADE,
    discovery_id UUID REFERENCES discoveries(id) ON DELETE CASCADE,
    conflict_id UUID REFERENCES conflicts(id) ON DELETE CASCADE,
    notification_type TEXT NOT NULL CHECK (
        notification_type IN ('forgotten_knowledge', 'conflict_detected', 'document_processed', 'evaluation_completed', 'system')
    ),
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    read_at TIMESTAMPTZ,
    cooldown_key TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
