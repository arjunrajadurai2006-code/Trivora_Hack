# PROJECT ECHO — Organizational Memory Intelligence System

**TRIVORA 2026 Hackathon | Full-Stack Next.js 13 + FastAPI + Adaption Labs + Supabase**

PROJECT ECHO transforms scattered organizational documents, meeting notes, and incident post-mortems into a centralized, tenant-isolated, proactively searchable institutional memory across an integrated web portal (`frontend/`) and AI API server (`backend/`).

## Core Architecture

- **Frontend Web Portal (`frontend/`):** Next.js 13.5.1 App Router, TypeScript, Tailwind CSS, `@supabase/ssr`, centralized API client (`lib/api/client.ts`), same-origin `/api/*` rewrite proxy (`next.config.js`), and role-based route protection (`middleware.ts`).
- **Backend API Server (`backend/`):** FastAPI + Pydantic v2 + Uvicorn (Python 3.12), exposing both `/api/*` portal contracts (`api/portal_routes.py`) and `/api/v1/*` core intelligence services.
- **Primary AI Inference & Optimization:** [Adaption Labs](https://docs.adaptionlabs.ai/) (`adaption>=0.20.0`, default model `deepseek-v4-flash`) powering RAG Q&A, citation synthesis, knowledge extraction, timeline summarization, and Forgotten Knowledge Discovery explanations.
- **Independent Embedding Pipeline:** Local `BAAI/bge-small-en-v1.5` (`384` dims, cached in `model_cache/`).
- **Cloud Database, Auth & Private Storage:** Supabase PostgreSQL (`pgvector` + `tsvector` Hybrid RAG + Row-Level Security), Supabase Auth, signed Demo Organization session cookies (`echo_session`), and private bucket `organizational-documents`.
- **Role-Based Access Control:** `ADMIN`, `MANAGER`, and `EMPLOYEE` across both route middleware (`frontend/middleware.ts`) and FastAPI route dependencies (`backend/configuration/security.py`).

## Quick Start

### 1. Backend Setup (`PROJECT-ECHO/backend`)

```powershell
cd PROJECT-ECHO/backend
cp .env.example .env            # Fill ADAPTION_API_KEY, SESSION_SECRET, and SUPABASE_* credentials
.venv\Scripts\python.exe ../scripts/download_embedding_model.py
.venv\Scripts\python.exe ../scripts/run_database_migrations.py
.venv\Scripts\python.exe run_server.py --host 127.0.0.1 --port 8000
```

> **Windows Note:** Always use `run_server.py` (or `SelectorEventLoop`) on Windows so async `psycopg_pool` does not encounter `ProactorEventLoop` errors.

### 2. Frontend Setup (`PROJECT-ECHO/frontend`)

```powershell
cd PROJECT-ECHO/frontend
cp .env.example .env.local      # Set BACKEND_API_URL=http://127.0.0.1:8000 and NEXT_PUBLIC_SUPABASE_*
npm install
npm run dev                     # Development on http://localhost:3000
# Or production build:
npm run build
npm run start                   # Serves integrated app on http://localhost:3000
```

### Environment Variables

- **Backend (`backend/.env`):** `ADAPTION_API_KEY`, `ADAPTION_MODEL` (`deepseek-v4-flash`), `ADAPTION_BASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, `SUPABASE_DB_URL`, `SESSION_SECRET`, `CORS_ORIGINS`.
- **Frontend (`frontend/.env.local`):** `BACKEND_API_URL` (`http://127.0.0.1:8000`), `NEXT_PUBLIC_API_URL` (`http://localhost:8000`), `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`, `NEXT_PUBLIC_APP_URL`.

## Automated Checks & Verification

```powershell
# Backend tests
cd PROJECT-ECHO/backend
.venv\Scripts\pytest -v

# Frontend typecheck & production build
cd PROJECT-ECHO/frontend
npm run typecheck
npm run build
```

## Documentation

- [System Architecture](documentation/system_architecture.md)
- [Database Structure](documentation/database_structure.md)
- [API Documentation](documentation/api_documentation.md)
- [AI Model Documentation](documentation/ai_model_documentation.md)
- [Adaption Integration](documentation/adaption_integration.md)
- [Evaluation Methodology](documentation/evaluation_methodology.md)
- [Setup Guide](documentation/setup_guide.md)
- [Deployment Guide](documentation/deployment_guide.md)
- [Hackathon Demo](documentation/hackathon_demo.md)
