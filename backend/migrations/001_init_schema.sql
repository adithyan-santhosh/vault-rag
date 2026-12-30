-- 001_init_schema.sql
-- Core schema for VaultRAG: tenants, users, documents, document_chunks (pgvector), and audit_logs.
-- Placeholder {{EMBEDDING_DIM}} is replaced at migration time from EMBEDDING_DIM (default 384).

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS tenants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    email TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    roles TEXT[] NOT NULL DEFAULT ARRAY['viewer']::TEXT[],
    department TEXT NOT NULL DEFAULT 'general',
    clearance_level SMALLINT NOT NULL DEFAULT 1 CHECK (clearance_level BETWEEN 1 AND 4),
    is_demo BOOLEAN NOT NULL DEFAULT false,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_users_tenant ON users(tenant_id);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

CREATE TABLE IF NOT EXISTS documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL REFERENCES users(id),
    title TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    content_type TEXT NOT NULL DEFAULT 'text/plain',
    content_hash TEXT NOT NULL,
    raw_size_bytes INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    classification_level SMALLINT NOT NULL DEFAULT 2 CHECK (classification_level BETWEEN 1 AND 4),
    allowed_roles TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    allowed_departments TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (tenant_id, content_hash)
);

CREATE INDEX IF NOT EXISTS idx_documents_tenant ON documents(tenant_id);
CREATE INDEX IF NOT EXISTS idx_documents_acl ON documents(tenant_id, classification_level);
CREATE INDEX IF NOT EXISTS idx_documents_roles ON documents USING gin(allowed_roles);
CREATE INDEX IF NOT EXISTS idx_documents_depts ON documents USING gin(allowed_departments);

CREATE TABLE IF NOT EXISTS document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    owner_id UUID NOT NULL REFERENCES users(id),
    chunk_index INTEGER NOT NULL,
    content TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    embedding vector({{EMBEDDING_DIM}}) NOT NULL,
    embedding_model TEXT NOT NULL DEFAULT 'local-hash-ngram-v1',
    -- Denormalized ACL metadata copied onto every chunk for join-free pre-filtering + RLS
    classification_level SMALLINT NOT NULL DEFAULT 2 CHECK (classification_level BETWEEN 1 AND 4),
    allowed_roles TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    allowed_departments TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_id, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_chunks_tenant_doc ON document_chunks(tenant_id, document_id);
CREATE INDEX IF NOT EXISTS idx_chunks_tenant_class ON document_chunks(tenant_id, classification_level);
CREATE INDEX IF NOT EXISTS idx_chunks_roles ON document_chunks USING gin(allowed_roles);
CREATE INDEX IF NOT EXISTS idx_chunks_depts ON document_chunks USING gin(allowed_departments);
CREATE INDEX IF NOT EXISTS idx_chunks_embedding_hnsw
    ON document_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE TABLE IF NOT EXISTS audit_logs (
    id BIGSERIAL PRIMARY KEY,
    event_id UUID NOT NULL DEFAULT gen_random_uuid() UNIQUE,
    tenant_id TEXT NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
    user_id UUID,
    user_email TEXT,
    roles_snapshot TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    department_snapshot TEXT NOT NULL DEFAULT '',
    clearance_snapshot SMALLINT NOT NULL DEFAULT 0,
    action TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'ok',
    resource_type TEXT,
    resource_id TEXT,
    query_text TEXT,
    retrieved_chunk_ids UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
    retrieved_document_ids UUID[] NOT NULL DEFAULT ARRAY[]::UUID[],
    similarity_scores REAL[] NOT NULL DEFAULT ARRAY[]::REAL[],
    denied_candidates_count INTEGER NOT NULL DEFAULT 0,
    provider_used TEXT,
    latency_ms DOUBLE PRECISION,
    request_id TEXT,
    metadata JSONB NOT NULL DEFAULT '{}'::JSONB,
    prev_hash TEXT NOT NULL,
    row_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_audit_tenant_id_desc ON audit_logs(tenant_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_audit_tenant_action ON audit_logs(tenant_id, action);
CREATE INDEX IF NOT EXISTS idx_audit_user ON audit_logs(tenant_id, user_id);
