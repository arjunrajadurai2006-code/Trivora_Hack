# PROJECT ECHO — Database Structure

PostgreSQL schema is version-controlled in `backend/database_migrations/001_*.sql` through `015_*.sql`.

## Tables

| Migration | Tables Created | Purpose |
|---|---|---|
| `001` | Extensions `pgcrypto`, `vector`, `pg_trgm` | UUIDs, 384-dim vectors, trigram support |
| `002` | `organizations` | Multi-tenant root entity |
| `003` | `users`, `projects` | Role-based members (`owner`, `admin`, `member`, `viewer`) & projects |
| `004` | `documents`, `document_chunks`, `processing_jobs` | File metadata, SHA-256 hash/versioning, `VECTOR(384)` & generated `TSVECTOR` |
| `005` | `entities`, `knowledge_relations`, `audit_logs` | Knowledge graph nodes, typed edges, security audit trail |
| `006` | `decisions`, `decision_history`, `knowledge_events`, `conflicts` | Immutable decision history, cross-project events, unresolved conflicts |
| `007` | `discoveries` | Forgotten Knowledge Discovery matches with `dedup_hash` |
| `008` | `conversations`, `messages` | Bounded conversation context & citations |
| `009` | `notifications` | User alerts with `cooldown_key` deduplication |
| `010` | Indexes | HNSW (`vector_cosine_ops`), GIN (`search_vector`), tenant & dedup B-trees |
| `011` | RLS Policies | `echo_current_organization_id()` across all organizational tables |
| `012` | SQL Functions | `match_document_chunks`, `hybrid_search_chunks`, `match_knowledge_events`, `get_related_entities_recursive` |
| `013` | `evaluation_datasets`, `evaluation_cases`, `evaluation_runs`, `evaluation_results` | Ground-truth eval storage & run tracking |
| `014` | `model_experiments` | AutoScientist experiment tracking isolated from production |
| `015` | `adaption_datasets`, `adaption_training_runs` | Adaptive Data & AutoScientist job/approval audit trail |
