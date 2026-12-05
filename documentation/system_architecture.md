# PROJECT ECHO — System Architecture

## Overview
PROJECT ECHO is a backend-only **Organizational Memory Intelligence System** built for the **TRIVORA 2026 Hackathon** using an **Adaption-First AI Architecture**.

## Layered Architecture

```
Client / API Caller
        │
        ▼
FastAPI Gateway (/api/v1)
  ├── Security Middleware (Supabase JWT Auth, Membership Verification, RBAC, Rate Limiting, Prompt-Injection Sanitization)
  ├── Health & Readiness Routes (/health/*)
  ├── Ingestion Routes (/documents/*) ──► Private Supabase Storage (organizational-documents)
  │                                  ──► Background Worker (Extract -> Clean -> Chunk -> BGE Embed -> Memory -> Graph -> Discovery -> Conflicts)
  ├── Retrieval & Chat Routes (/search, /chat, /knowledge/*)
  │     └── Hybrid RAG: BGE-small (384-dim pgvector) + PostgreSQL FTS (ts_rank_cd) -> Rerank -> Adaption Hosted Inference -> Citation Validator
  ├── Intelligence Routes (/decisions, /projects/{id}/memory, /timeline, /graph/*, /discoveries/*, /conflicts/*, /notifications/*)
  └── Adaption & Evaluation Routes (/adaption/*, /evaluation/*)
        │
        ├──► Adaption Labs Platform (https://api.prod.adaptionlabs.ai)
        │      ├── Hosted Inference (`responses.create` & `chat.completions.create`)
        │      ├── Adaptive Data (`datasets.upload_file`, `adapt`, `download`)
        │      └── AutoScientist (`autoscientist.create`, `get`, `download`)
        │
        └──► Supabase Cloud
               ├── PostgreSQL 15 + pgvector (384 dims) + GIN FTS + Recursive CTEs + Row Level Security
               └── Private Storage Bucket (`organizational-documents`)
```

## Key Design Principles
1. **Strict Tenant Isolation:** Every organizational table stores `organization_id`, enforced both in SQL queries and PostgreSQL RLS policies (`echo_current_organization_id()`).
2. **Untrusted Document Boundary:** Uploaded text is sanitized (`sanitize_untrusted_text`) and wrapped in `<document_evidence>` XML tags before entering prompts.
3. **Zero Silent Fallbacks:** Adaption Labs is the primary reasoning provider. Optional local/secondary providers (`Ollama`, `Gemini`) are never invoked silently unless `AI_ALLOW_FALLBACK=true`.
4. **Proactive Forgotten Knowledge Discovery:** Combines cross-project vector similarity, technology/entity overlap, solution presence, age/staleness checks, and Adaption reasoning with SHA-256 deduplication and 24-hour notification cooldowns.
