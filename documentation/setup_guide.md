# PROJECT ECHO — Setup Guide

## 1. Prerequisites
- Python 3.12 (`py -3.12`)
- Supabase project (PostgreSQL with `pgvector` + Storage)
- Adaption Labs API Key (`ADAPTION_API_KEY`)

## 2. Virtual Environment & Dependencies
```bash
cd PROJECT-ECHO/backend
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

## 3. Environment Configuration
```bash
copy .env.example .env
```
Populate `ADAPTION_API_KEY`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, and `SUPABASE_DB_URL` in `backend/.env`.

## 4. Download Embedding Model (`BAAI/bge-small-en-v1.5`)
```bash
python ../scripts/download_embedding_model.py
```

## 5. Run Database Migrations & Seed Sample Data
```bash
python ../scripts/run_database_migrations.py
python ../scripts/create_sample_data.py
```

## 6. Verify Integrations & Run Tests
```bash
python ../scripts/test_adaption_connection.py
python ../scripts/check_ai_models.py
pytest -v
```
