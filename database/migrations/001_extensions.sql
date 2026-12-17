-- Z-Brain 001: required PostgreSQL extensions
-- Safe to run on local Postgres and on Supabase (IF NOT EXISTS).

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

COMMENT ON EXTENSION vector IS 'pgvector — stores and searches claim/chunk embeddings';
