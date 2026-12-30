"""Audit log completeness, append-only enforcement, and SHA-256 hash-chain tests."""

from uuid import uuid4

import asyncpg
import pytest

from app.db import apply_rls_context
from app.security import Principal
from app.services.audit import verify_tenant_audit_chain
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_query_writes_complete_audit_record(client):
    eng_headers, eng_user = await login_as(client, "bob@acme.demo")
    marker = f"auditcheck-{uuid4().hex[:8]}"

    q_resp = await client.post(
        "/api/query",
        headers=eng_headers,
        json={"query": f"Kubernetes blue-green deployment {marker}"},
    )
    assert q_resp.status_code == 200
    q_data = q_resp.json()

    a_resp = await client.get(f"/api/audit?search={marker}", headers=eng_headers)
    assert a_resp.status_code == 200
    items = a_resp.json()["items"]
    assert len(items) == 1

    entry = items[0]
    assert entry["event_id"] == q_data["audit_event_id"]
    assert entry["tenant_id"] == "acme"
    assert entry["user_email"] == eng_user["email"]
    assert entry["roles_snapshot"] == ["engineer"]
    assert entry["department_snapshot"] == "engineering"
    assert entry["clearance_snapshot"] == 2
    assert entry["action"] == "query"
    assert len(entry["retrieved_chunk_ids"]) == len(q_data["citations"])
    assert len(entry["row_hash"]) == 64


@pytest.mark.asyncio
async def test_audit_log_is_append_only_for_app_user(app_conn, admin_conn):
    alice_id = await admin_conn.fetchval("SELECT id FROM users WHERE email = 'alice@acme.demo'")
    alice = Principal(
        user_id=alice_id,
        tenant_id="acme",
        tenant_name="Acme Corp",
        email="alice@acme.demo",
        full_name="Alice Mercer",
        roles=("admin",),
        department="executive",
        clearance_level=4,
    )

    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_conn.transaction():
            await apply_rls_context(app_conn, alice)
            await app_conn.execute("UPDATE audit_logs SET query_text = 'tampered'")

    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        async with app_conn.transaction():
            await apply_rls_context(app_conn, alice)
            await app_conn.execute("DELETE FROM audit_logs")


@pytest.mark.asyncio
async def test_audit_hash_chain_verification_endpoint(client):
    admin_headers, _ = await login_as(client, "alice@acme.demo")
    eng_headers, _ = await login_as(client, "bob@acme.demo")

    # Non-admin cannot verify the whole tenant chain
    assert (await client.get("/api/audit/verify", headers=eng_headers)).status_code == 403

    verify_resp = await client.get("/api/audit/verify", headers=admin_headers)
    assert verify_resp.status_code == 200
    data = verify_resp.json()
    assert data["tenant_id"] == "acme"
    assert data["verified"] is True
    assert data["checked_entries"] > 0


@pytest.mark.asyncio
async def test_audit_hash_chain_detects_tampering(admin_conn):
    """Temporarily disable trigger inside a rolled-back tx to confirm tamper detection."""
    with pytest.raises(RuntimeError, match="force_rollback"):
        async with admin_conn.transaction():
            row_id = await admin_conn.fetchval(
                "SELECT id FROM audit_logs WHERE tenant_id = 'acme' ORDER BY id DESC LIMIT 1"
            )
            assert row_id is not None
            await admin_conn.execute("ALTER TABLE audit_logs DISABLE TRIGGER trg_audit_logs_immutable")
            await admin_conn.execute(
                "UPDATE audit_logs SET query_text = 'FORGED QUERY TEXT' WHERE id = $1",
                row_id,
            )
            result = await verify_tenant_audit_chain(admin_conn, "acme")
            assert result.verified is False
            assert result.broken_at_id == row_id
            # Always rollback so the database remains untampered
            raise RuntimeError("force_rollback")
