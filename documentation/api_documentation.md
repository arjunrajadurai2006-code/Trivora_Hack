# PROJECT ECHO — API Documentation (`/api/v1`)

Interactive OpenAPI/Swagger documentation is available at `/docs` when running the server.

## Authentication
All protected endpoints require:
- `Authorization: Bearer <supabase_jwt>`
- Optional `x-organization-id: <uuid>` (verified against `users.organization_id`; spoofed headers return HTTP `403`).

## Endpoint Groups

### Health
- `GET /api/v1/health` — Service readiness & active primary AI model
- `GET /api/v1/health/database` — PostgreSQL + `pgvector` status
- `GET /api/v1/health/storage` — Supabase Storage bucket verification
- `GET /api/v1/health/models` — Adaption, BGE-small, and optional Ollama status
- `GET /api/v1/health/queue` — Background job queue counts
- `GET /api/v1/health/adaption` — Adaption SDK connectivity & hosted/training model access

### Documents
- `POST /api/v1/documents/upload` — Multipart file upload (PDF/DOCX/TXT/MD, max 25 MB, SHA-256 deduplication, async background ingestion)
- `POST /api/v1/documents/upload-text` — JSON meeting transcript or plain text ingestion
- `GET /api/v1/documents` — Paginated document list
- `GET /api/v1/documents/{document_id}` — Document metadata
- `DELETE /api/v1/documents/{document_id}` — Delete document (owner/admin only)
- `POST /api/v1/documents/{document_id}/reprocess` — Trigger background reprocessing
- `GET /api/v1/documents/{document_id}/status` — Processing & chunk status

### Chat, Search & Knowledge
- `POST /api/v1/chat` — Contextual Hybrid RAG chat with validated citations
- `POST /api/v1/search` — Hybrid vector + full-text search with reranking
- `GET /api/v1/knowledge/{knowledge_id}` — Inspect chunk or knowledge event
- `GET /api/v1/knowledge/sources/{document_id}` — Retrieve all chunks for a source document

### Memory, Decisions & Knowledge Graph
- `GET /api/v1/decisions` / `GET /api/v1/decisions/{decision_id}` — Decision records + immutable version history
- `GET /api/v1/projects/{project_id}/memory` — Project-level decisions and events
- `GET /api/v1/timeline` — Organization-wide chronological memory feed
- `GET /api/v1/graph/entities` / `GET /api/v1/graph/relationships` / `GET /api/v1/graph/entity/{entity_id}` — Graph exploration & recursive traversal

### Forgotten Knowledge Discovery, Conflicts & Notifications
- `POST /api/v1/discoveries/analyze` — Proactively discover relevant cross-project historical knowledge
- `GET /api/v1/discoveries` / `GET /api/v1/discoveries/{discovery_id}` / `POST /api/v1/discoveries/{discovery_id}/feedback`
- `POST /api/v1/conflicts/analyze` / `GET /api/v1/conflicts` / `GET /api/v1/conflicts/{conflict_id}`
- `GET /api/v1/notifications` / `POST /api/v1/notifications/{notification_id}/read`

### Adaption Labs & Evaluation Engine
- `GET /api/v1/adaption/health` / `GET /api/v1/adaption/datasets`
- `POST /api/v1/adaption/datasets/upload`
- `POST /api/v1/adaption/datasets/adapt/estimate` / `POST /api/v1/adaption/datasets/adapt`
- `GET /api/v1/adaption/datasets/{dataset_id}/status` / `POST /api/v1/adaption/datasets/{dataset_id}/download`
- `POST /api/v1/adaption/training/recommend` / `POST /api/v1/adaption/training` / `GET /api/v1/adaption/training/{run_id}` / `POST /api/v1/adaption/training/{run_id}/download`
- `POST /api/v1/evaluation/datasets/build` / `GET /api/v1/evaluation/datasets`
- `POST /api/v1/evaluation/run` / `GET /api/v1/evaluation/runs` / `GET /api/v1/evaluation/runs/{run_id}` / `GET /api/v1/evaluation/runs/{run_id}/report`
- `GET /api/v1/evaluation/compare/{baseline_id}/{experiment_id}`
