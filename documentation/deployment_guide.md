# PROJECT ECHO — Deployment Guide (Docker & Render)

## Production Architecture
- **API Web Service:** FastAPI + Uvicorn (`uvicorn main:app --host 0.0.0.0 --port 8000`)
- **Background Worker Service:** `python -m background_jobs.retry_failed_jobs`
- **Database & Storage:** External Supabase PostgreSQL (`pgvector`) + private bucket `organizational-documents`
- **Primary AI Provider:** Adaption Labs (`ADAPTION_API_KEY`, `ADAPTION_MODEL=deepseek-v4-flash`) — no local Ollama required in production.

## Docker Build & Local Compose
```bash
cd PROJECT-ECHO/backend
cp .env.example .env
docker compose up --build
```

## Render Deployment Checklist
1. **Web Service (Docker):**
   - Root Directory: `PROJECT-ECHO/backend`
   - Dockerfile Path: `./Dockerfile`
   - Health Check Path: `/api/v1/health`
2. **Background Worker (Docker):**
   - Root Directory: `PROJECT-ECHO/backend`
   - Start Command: `python -m background_jobs.retry_failed_jobs`
3. **Mandatory Environment Variables:**
   - `ENVIRONMENT=production`
   - `ADAPTION_API_KEY`
   - `ADAPTION_MODEL=deepseek-v4-flash`
   - `ADAPTION_BASE_URL=https://api.prod.adaptionlabs.ai`
   - `SUPABASE_URL`
   - `SUPABASE_PUBLISHABLE_KEY`
   - `SUPABASE_SECRET_KEY`
   - `SUPABASE_DB_URL` (use port `6543` transaction pooler for API; port `5432` for running migrations)
4. **Apply Migrations Before First Traffic:**
   ```bash
   python scripts/run_database_migrations.py
   ```
