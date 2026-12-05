# PROJECT ECHO — Organizational Memory Intelligence System (Backend)

**TRIVORA 2026 Hackathon | Adaption-First AI Architecture**

PROJECT ECHO transforms scattered organizational documents, meeting notes, and incident post-mortems into a centralized, tenant-isolated, proactively searchable institutional memory.

## Core Architecture

- **API Framework:** FastAPI + Pydantic v2 + Uvicorn (Python 3.12)
- **Primary AI Inference & Optimization:** [Adaption Labs](https://docs.adaptionlabs.ai/) (`adaption>=0.20.0`)
  - Hosted Reasoning (`POST /api/v1/responses` & `chat.completions.create`, default `deepseek-v4-flash`)
  - Dataset Optimization (`Adaptive Data`) with mandatory credit-estimate & approval gate
  - Automated Fine-Tuning Experiments (`AutoScientist`)
- **Independent Embedding Pipeline:** Local `BAAI/bge-small-en-v1.5` (`384` dims, cached in `model_cache/`)
- **Cloud Database, Auth & Private Storage:** Supabase PostgreSQL (`pgvector` + `tsvector` Hybrid RAG + RLS) & private bucket `organizational-documents`
- **Core Innovation:** **Forgotten Knowledge Discovery** — proactively detects cross-project recurring issues & historical solutions using multi-signal scoring (vector similarity + technology overlap + solution presence + Adaption explanation) with deduplication & cooldown notifications.

## Quick Start

```bash
cd PROJECT-ECHO/backend
.venv\Scripts\activate          # Windows
cp .env.example .env            # Fill ADAPTION_API_KEY and SUPABASE_* credentials
python ../scripts/download_embedding_model.py
python ../scripts/run_database_migrations.py
uvicorn main:app --reload --port 8000
```

## Automated Tests

```bash
cd PROJECT-ECHO/backend
.venv\Scripts\pytest -v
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
