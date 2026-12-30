-- 002_rls_and_audit.sql
-- Defense-in-depth Row-Level Security (RLS) policies, fail-closed session helpers,
-- SECURITY DEFINER auth/stat helpers, and append-only audit log protection.

-- ============================================================================
-- Session context helpers (all fail closed when session variables are unset)
-- ============================================================================

CREATE OR REPLACE FUNCTION app_current_tenant_id()
RETURNS TEXT
LANGUAGE sql STABLE
AS $$
    SELECT NULLIF(current_setting('app.current_tenant_id', true), '');
$$;

CREATE OR REPLACE FUNCTION app_current_user_id()
RETURNS UUID
LANGUAGE plpgsql STABLE
AS $$
DECLARE
    v TEXT := NULLIF(current_setting('app.current_user_id', true), '');
BEGIN
    IF v IS NULL THEN
        RETURN NULL;
    END IF;
    RETURN v::UUID;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION app_current_roles()
RETURNS TEXT[]
LANGUAGE sql STABLE
AS $$
    SELECT CASE
        WHEN NULLIF(current_setting('app.current_roles', true), '') IS NULL
            THEN ARRAY[]::TEXT[]
        ELSE string_to_array(current_setting('app.current_roles', true), ',')
    END;
$$;

CREATE OR REPLACE FUNCTION app_current_department()
RETURNS TEXT
LANGUAGE sql STABLE
AS $$
    SELECT COALESCE(NULLIF(current_setting('app.current_department', true), ''), '');
$$;

CREATE OR REPLACE FUNCTION app_current_clearance()
RETURNS SMALLINT
LANGUAGE plpgsql STABLE
AS $$
DECLARE
    v TEXT := NULLIF(current_setting('app.current_clearance', true), '');
BEGIN
    IF v IS NULL THEN
        RETURN 0;
    END IF;
    RETURN v::SMALLINT;
EXCEPTION WHEN invalid_text_representation THEN
    RETURN 0;
END;
$$;

CREATE OR REPLACE FUNCTION app_is_admin()
RETURNS BOOLEAN
LANGUAGE sql STABLE
AS $$
    SELECT COALESCE(current_setting('app.is_admin', true), 'false') = 'true'
        OR ('admin' = ANY(app_current_roles()));
$$;

-- Central access decision function reused by both RLS policies and queries.
-- Rules:
--   1. Always require exact tenant match (even admins cannot cross tenants).
--   2. Tenant admin can access all resources within their own tenant.
--   3. Document owner can access their own document within their own tenant.
--   4. Otherwise require clearance >= classification, role overlap (or empty list = any),
--      AND department match (or empty list = any).
CREATE OR REPLACE FUNCTION can_access_resource(
    p_tenant_id TEXT,
    p_owner_id UUID,
    p_classification_level SMALLINT,
    p_allowed_roles TEXT[],
    p_allowed_departments TEXT[]
)
RETURNS BOOLEAN
LANGUAGE sql STABLE
AS $$
    SELECT
        app_current_tenant_id() IS NOT NULL
        AND p_tenant_id = app_current_tenant_id()
        AND (
            app_is_admin()
            OR (app_current_user_id() IS NOT NULL AND p_owner_id = app_current_user_id())
            OR (
                p_classification_level <= app_current_clearance()
                AND (
                    COALESCE(array_length(p_allowed_roles, 1), 0) = 0
                    OR p_allowed_roles && app_current_roles()
                )
                AND (
                    COALESCE(array_length(p_allowed_departments, 1), 0) = 0
                    OR app_current_department() = ANY(p_allowed_departments)
                )
            )
        );
$$;

-- ============================================================================
-- Enable & FORCE Row-Level Security on tenant-scoped tables
-- ============================================================================

ALTER TABLE users ENABLE ROW LEVEL SECURITY;
ALTER TABLE users FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS users_tenant_isolation ON users;
CREATE POLICY users_tenant_isolation ON users
    FOR SELECT
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
    );

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS documents_select_policy ON documents;
CREATE POLICY documents_select_policy ON documents
    FOR SELECT
    USING (can_access_resource(tenant_id, owner_id, classification_level, allowed_roles, allowed_departments));

DROP POLICY IF EXISTS documents_insert_policy ON documents;
CREATE POLICY documents_insert_policy ON documents
    FOR INSERT
    WITH CHECK (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND app_current_user_id() IS NOT NULL
        AND owner_id = app_current_user_id()
    );

DROP POLICY IF EXISTS documents_update_policy ON documents;
CREATE POLICY documents_update_policy ON documents
    FOR UPDATE
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND (app_is_admin() OR owner_id = app_current_user_id())
    )
    WITH CHECK (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
    );

DROP POLICY IF EXISTS documents_delete_policy ON documents;
CREATE POLICY documents_delete_policy ON documents
    FOR DELETE
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND (app_is_admin() OR owner_id = app_current_user_id())
    );

ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS chunks_select_policy ON document_chunks;
CREATE POLICY chunks_select_policy ON document_chunks
    FOR SELECT
    USING (can_access_resource(tenant_id, owner_id, classification_level, allowed_roles, allowed_departments));

DROP POLICY IF EXISTS chunks_insert_policy ON document_chunks;
CREATE POLICY chunks_insert_policy ON document_chunks
    FOR INSERT
    WITH CHECK (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND app_current_user_id() IS NOT NULL
        AND owner_id = app_current_user_id()
    );

DROP POLICY IF EXISTS chunks_update_policy ON document_chunks;
CREATE POLICY chunks_update_policy ON document_chunks
    FOR UPDATE
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND (app_is_admin() OR owner_id = app_current_user_id())
    )
    WITH CHECK (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
    );

DROP POLICY IF EXISTS chunks_delete_policy ON document_chunks;
CREATE POLICY chunks_delete_policy ON document_chunks
    FOR DELETE
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND (app_is_admin() OR owner_id = app_current_user_id())
    );

ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY;

-- Admins see all audit logs in their tenant; non-admins only see their own events.
DROP POLICY IF EXISTS audit_select_policy ON audit_logs;
CREATE POLICY audit_select_policy ON audit_logs
    FOR SELECT
    USING (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
        AND (
            app_is_admin()
            OR (app_current_user_id() IS NOT NULL AND user_id = app_current_user_id())
        )
    );

DROP POLICY IF EXISTS audit_insert_policy ON audit_logs;
CREATE POLICY audit_insert_policy ON audit_logs
    FOR INSERT
    WITH CHECK (
        app_current_tenant_id() IS NOT NULL
        AND tenant_id = app_current_tenant_id()
    );

-- ============================================================================
-- Append-only enforcement on audit_logs (blocks UPDATE and DELETE for all roles)
-- ============================================================================

CREATE OR REPLACE FUNCTION prevent_audit_log_mutation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs is append-only; % is not permitted', TG_OP
        USING ERRCODE = '42501';
END;
$$;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
    BEFORE UPDATE OR DELETE ON audit_logs
    FOR EACH ROW
    EXECUTE FUNCTION prevent_audit_log_mutation();

-- ============================================================================
-- SECURITY DEFINER helpers for minimal pre-auth lookup & aggregate filter stats
-- ============================================================================

CREATE OR REPLACE FUNCTION lookup_user_for_auth(p_email TEXT)
RETURNS TABLE (
    id UUID,
    tenant_id TEXT,
    tenant_name TEXT,
    email TEXT,
    full_name TEXT,
    password_hash TEXT,
    roles TEXT[],
    department TEXT,
    clearance_level SMALLINT,
    is_demo BOOLEAN
)
LANGUAGE sql SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        u.id,
        u.tenant_id,
        t.name AS tenant_name,
        u.email,
        u.full_name,
        u.password_hash,
        u.roles,
        u.department,
        u.clearance_level,
        u.is_demo
    FROM users u
    JOIN tenants t ON t.id = u.tenant_id
    WHERE lower(u.email) = lower(p_email)
    LIMIT 1;
$$;

CREATE OR REPLACE FUNCTION list_demo_personas()
RETURNS TABLE (
    id UUID,
    tenant_id TEXT,
    tenant_name TEXT,
    email TEXT,
    full_name TEXT,
    roles TEXT[],
    department TEXT,
    clearance_level SMALLINT
)
LANGUAGE sql SECURITY DEFINER
SET search_path = public
AS $$
    SELECT
        u.id,
        u.tenant_id,
        t.name AS tenant_name,
        u.email,
        u.full_name,
        u.roles,
        u.department,
        u.clearance_level
    FROM users u
    JOIN tenants t ON t.id = u.tenant_id
    WHERE u.is_demo = true
    ORDER BY u.tenant_id, u.clearance_level DESC, u.email;
$$;

-- Returns ONLY an aggregate count of semantically similar chunks within the SAME tenant
-- that were excluded by ACL/clearance rules. Never exposes IDs, titles, or content.
CREATE OR REPLACE FUNCTION count_denied_similar_chunks(
    p_query_embedding vector,
    p_min_similarity DOUBLE PRECISION,
    p_pool_limit INTEGER DEFAULT 50
)
RETURNS INTEGER
LANGUAGE sql SECURITY DEFINER
SET search_path = public
AS $$
    SELECT COALESCE(COUNT(*)::INTEGER, 0)
    FROM (
        SELECT
            dc.tenant_id,
            dc.owner_id,
            dc.classification_level,
            dc.allowed_roles,
            dc.allowed_departments,
            (1 - (dc.embedding <=> p_query_embedding)) AS sim
        FROM document_chunks dc
        WHERE app_current_tenant_id() IS NOT NULL
          AND dc.tenant_id = app_current_tenant_id()
        ORDER BY dc.embedding <=> p_query_embedding
        LIMIT p_pool_limit
    ) candidates
    WHERE candidates.sim >= p_min_similarity
      AND NOT can_access_resource(
          candidates.tenant_id,
          candidates.owner_id,
          candidates.classification_level,
          candidates.allowed_roles,
          candidates.allowed_departments
      );
$$;

-- Returns ONLY the latest row_hash for the current tenant so non-admin users can append
-- to the single per-tenant hash chain without reading other users' audit rows.
CREATE OR REPLACE FUNCTION get_latest_audit_hash()
RETURNS TEXT
LANGUAGE sql SECURITY DEFINER
SET search_path = public
AS $$
    SELECT COALESCE(
        (
            SELECT a.row_hash
            FROM audit_logs a
            WHERE app_current_tenant_id() IS NOT NULL
              AND a.tenant_id = app_current_tenant_id()
            ORDER BY a.id DESC
            LIMIT 1
        ),
        'GENESIS'
    );
$$;

-- Lock down default PUBLIC execution of helper functions where sensitive
REVOKE ALL ON FUNCTION lookup_user_for_auth(TEXT) FROM PUBLIC;
REVOKE ALL ON FUNCTION list_demo_personas() FROM PUBLIC;
REVOKE ALL ON FUNCTION count_denied_similar_chunks(vector, DOUBLE PRECISION, INTEGER) FROM PUBLIC;
REVOKE ALL ON FUNCTION get_latest_audit_hash() FROM PUBLIC;
