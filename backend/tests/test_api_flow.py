"""General API contract, authentication, and upload lifecycle tests."""

from uuid import uuid4

import pytest

from tests.conftest import login_as


@pytest.mark.asyncio
async def test_health_reports_rls_safe_role(client):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["rls_bypass_disabled"] is True
    assert data["rls_role"] == "app_user"


@pytest.mark.asyncio
async def test_protected_endpoints_require_jwt(client):
    assert (await client.get("/api/documents")).status_code == 401
    assert (await client.post("/api/query", json={"query": "hello"})).status_code == 401
    assert (await client.get("/api/audit")).status_code == 401
    assert (
        await client.get("/api/documents", headers={"Authorization": "Bearer not-a-real-jwt"})
    ).status_code == 401


@pytest.mark.asyncio
async def test_invalid_password_rejected(client):
    resp = await client.post(
        "/api/auth/login",
        json={"email": "alice@acme.demo", "password": "wrong-password"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_file_upload_duplicate_and_delete(client):
    eng_headers, _ = await login_as(client, "bob@acme.demo")
    unique = uuid4().hex[:10]
    content = f"# Upload Test {unique}\n\nService retry backoff starts at 250ms.".encode("utf-8")

    # Reject unsupported extension
    bad = await client.post(
        "/api/documents/upload",
        headers=eng_headers,
        files={"file": ("malware.exe", b"mz", "application/octet-stream")},
        data={"classification_level": "2"},
    )
    assert bad.status_code == 400

    # Reject classification above user clearance for non-admin
    too_high = await client.post(
        "/api/documents/upload",
        headers=eng_headers,
        files={"file": (f"note_{unique}.md", content, "text/markdown")},
        data={"classification_level": "4"},
    )
    assert too_high.status_code == 403

    # Valid upload
    ok = await client.post(
        "/api/documents/upload",
        headers=eng_headers,
        files={"file": (f"note_{unique}.md", content, "text/markdown")},
        data={
            "title": f"Retry Policy {unique}",
            "classification_level": "2",
            "allowed_roles": "engineer,admin",
            "allowed_departments": "engineering",
        },
    )
    assert ok.status_code == 201
    doc_id = ok.json()["id"]

    # Duplicate hash within same tenant rejected with 409
    dup = await client.post(
        "/api/documents/upload",
        headers=eng_headers,
        files={"file": (f"note_dup_{unique}.md", content, "text/markdown")},
        data={"classification_level": "2"},
    )
    assert dup.status_code == 409

    # Cleanup
    dele = await client.delete(f"/api/documents/{doc_id}", headers=eng_headers)
    assert dele.status_code == 204
