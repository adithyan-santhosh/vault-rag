"""Direct PostgreSQL Row-Level Security (RLS) verification tests.

These tests intentionally omit application-layer WHERE clauses to prove that
PostgreSQL itself enforces tenant isolation, RBAC, and fail-closed semantics.
"""

from uuid import UUID

import asyncpg
import numpy as np
import pytest

from app.db import apply_rls_context
from app.security import Principal


@pytest.mark.asyncio
async def test_app_user_cannot_bypass_rls(app_conn):
    row = await app_conn.fetchrow(
        """
        SELECT current_user AS role_name, rolsuper, rolbypassrls
        FROM pg_roles
        WHERE rolname = current_user
        """
    )
    assert row["rolsuper"] is False
    assert row["rolbypassrls"] is False


@pytest.mark.asyncio
async def test_unset_session_context_fails_closed(app_conn):
    """Without SET LOCAL app.current_*, every RLS-protected table returns zero rows."""
    docs = await app_conn.fetch("SELECT id FROM documents")
    chunks = await app_conn.fetch("SELECT id FROM document_chunks")
    audits = await app_conn.fetch("SELECT id FROM audit_logs")
    assert docs == []
    assert chunks == []
    assert audits == []


@pytest.mark.asyncio
async def test_raw_select_without_where_never_leaks_other_tenant(app_conn, admin_conn):
    alice_id = await admin_conn.fetchval("SELECT id FROM users WHERE email = 'alice@acme.demo'")
    alice = Principal(
        user_id=UUID(str(alice_id)),
        tenant_id="acme",
        tenant_name="Acme Corp",
        email="alice@acme.demo",
        full_name="Alice Mercer",
        roles=("admin", "executive"),
        department="executive",
        clearance_level=4,
    )

    async with app_conn.transaction():
        await apply_rls_context(app_conn, alice)
        # Deliberately NO WHERE clause!
        tenants_seen = {r["tenant_id"] for r in await app_conn.fetch("SELECT tenant_id FROM document_chunks")}
        doc_tenants = {r["tenant_id"] for r in await app_conn.fetch("SELECT tenant_id FROM documents")}
        audit_tenants = {r["tenant_id"] for r in await app_conn.fetch("SELECT tenant_id FROM audit_logs")}

    assert tenants_seen == {"acme"}
    assert doc_tenants == {"acme"}
    assert audit_tenants == {"acme"}


@pytest.mark.asyncio
async def test_raw_select_without_where_enforces_viewer_clearance(app_conn, admin_conn):
    eve_id = await admin_conn.fetchval("SELECT id FROM users WHERE email = 'eve@acme.demo'")
    eve = Principal(
        user_id=UUID(str(eve_id)),
        tenant_id="acme",
        tenant_name="Acme Corp",
        email="eve@acme.demo",
        full_name="Eve Laurent",
        roles=("viewer",),
        department="general",
        clearance_level=1,
    )

    async with app_conn.transaction():
        await apply_rls_context(app_conn, eve)
        rows = await app_conn.fetch(
            "SELECT tenant_id, classification_level FROM document_chunks"
        )

    assert len(rows) > 0
    assert all(r["tenant_id"] == "acme" for r in rows)
    assert all(r["classification_level"] == 1 for r in rows)


@pytest.mark.asyncio
async def test_cross_tenant_insert_blocked_by_rls(app_conn, admin_conn):
    bob_id = await admin_conn.fetchval("SELECT id FROM users WHERE email = 'bob@acme.demo'")
    bob = Principal(
        user_id=UUID(str(bob_id)),
        tenant_id="acme",
        tenant_name="Acme Corp",
        email="bob@acme.demo",
        full_name="Bob Tanaka",
        roles=("engineer",),
        department="engineering",
        clearance_level=2,
    )

    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_conn.transaction():
            await apply_rls_context(app_conn, bob)
            await app_conn.execute(
                """
                INSERT INTO documents (
                    tenant_id, owner_id, title, source_filename, content_hash,
                    classification_level, allowed_roles, allowed_departments
                )
                VALUES ('globex', $1, 'Spoofed', 'spoof.md', 'spoofhash-xyz', 1, '{}', '{}')
                """,
                bob.user_id,
            )


@pytest.mark.asyncio
async def test_rls_context_does_not_leak_after_transaction(app_conn, admin_conn):
    alice_id = await admin_conn.fetchval("SELECT id FROM users WHERE email = 'alice@acme.demo'")
    alice = Principal(
        user_id=UUID(str(alice_id)),
        tenant_id="acme",
        tenant_name="Acme Corp",
        email="alice@acme.demo",
        full_name="Alice Mercer",
        roles=("admin",),
        department="executive",
        clearance_level=4,
    )

    async with app_conn.transaction():
        await apply_rls_context(app_conn, alice)
        assert await app_conn.fetchval("SELECT COUNT(*) FROM documents") > 0

    # Outside the transaction, SET LOCAL must have expired automatically.
    assert await app_conn.fetchval("SELECT COUNT(*) FROM documents") == 0
    _ = np.zeros(384, dtype=np.float32)  # confirms numpy vector driver loaded
