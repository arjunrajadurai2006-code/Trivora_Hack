-- 010_create_indexes.sql
-- Performance indexes for vector similarity, full-text search, tenant isolation, and deduplication.

CREATE INDEX IF NOT EXISTS idx_users_org ON users(organization_id);
CREATE INDEX IF NOT EXISTS idx_projects_org ON projects(organization_id);

CREATE INDEX IF NOT EXISTS idx_documents_org_proj ON documents(organization_id, project_id);
CREATE INDEX IF NOT EXISTS idx_documents_org_hash ON documents(organization_id, file_hash);
CREATE INDEX IF NOT EXISTS idx_documents_status ON documents(organization_id, status);

CREATE INDEX IF NOT EXISTS idx_chunks_org_proj ON document_chunks(organization_id, project_id);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON document_chunks(document_id, chunk_index);
CREATE INDEX IF NOT EXISTS idx_chunks_search_vector ON document_chunks USING GIN(search_vector);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw ON document_chunks USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_jobs_org_status ON processing_jobs(organization_id, status);

CREATE INDEX IF NOT EXISTS idx_entities_org_type ON entities(organization_id, entity_type);
CREATE INDEX IF NOT EXISTS idx_relations_org_src ON knowledge_relations(organization_id, source_entity_id);
CREATE INDEX IF NOT EXISTS idx_relations_org_tgt ON knowledge_relations(organization_id, target_entity_id);

CREATE INDEX IF NOT EXISTS idx_decisions_org_proj ON decisions(organization_id, project_id, status);
CREATE INDEX IF NOT EXISTS idx_decision_history_decision ON decision_history(decision_id, version);
CREATE INDEX IF NOT EXISTS idx_events_org_proj ON knowledge_events(organization_id, project_id);
CREATE INDEX IF NOT EXISTS idx_events_embedding_hnsw ON knowledge_events USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_conflicts_org_status ON conflicts(organization_id, resolution_status);
CREATE INDEX IF NOT EXISTS idx_discoveries_org_proj ON discoveries(organization_id, source_project_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_org_user ON conversations(organization_id, user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id, created_at ASC);
CREATE INDEX IF NOT EXISTS idx_notifications_org_user ON notifications(organization_id, user_id, is_read, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_notifications_cooldown ON notifications(organization_id, cooldown_key, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_org_created ON audit_logs(organization_id, created_at DESC);
