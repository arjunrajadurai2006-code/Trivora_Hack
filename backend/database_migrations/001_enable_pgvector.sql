-- 001_enable_pgvector.sql
-- Enable required PostgreSQL extensions for PROJECT ECHO.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
