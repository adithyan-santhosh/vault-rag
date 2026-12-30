"""Cross-tenant isolation tests across query, document, and audit APIs."""

import pytest

from tests.conftest import login_as


@pytest.mark.asyncio
async def test_acme_admin_cannot_retrieve_globex_secret_memo(client):
    acme_headers, _ = await login_as(client, "alice@acme.demo")
    globex_headers, _ = await login_as(client, "frank@globex.demo")

    query = "Project Helios NordicGrid Robotics acquisition EUR 140 million"

    globex_resp = await client.post("/api/query", headers=globex_headers, json={"query": query, "top_k": 5})
    assert globex_resp.status_code == 200
    globex_data = globex_resp.json()
    assert any("Project Helios" in c["document_title"] for c in globex_data["citations"])
    assert "NordicGrid" in globex_data["answer"]

    acme_resp = await client.post("/api/query", headers=acme_headers, json={"query": query, "top_k": 5})
    assert acme_resp.status_code == 200
    acme_data = acme_resp.json()
    assert all("Globex" not in c["document_title"] for c in acme_data["citations"])
    assert "NordicGrid" not in acme_data["answer"]
    assert "EUR 140 million" not in acme_data["answer"]


@pytest.mark.asyncio
async def test_cross_tenant_document_endpoints_return_404(client):
    acme_headers, _ = await login_as(client, "alice@acme.demo")
    globex_headers, _ = await login_as(client, "frank@globex.demo")

    docs_resp = await client.get("/api/documents", headers=globex_headers)
    assert docs_resp.status_code == 200
    globex_doc_id = docs_resp.json()[0]["id"]

    # Acme admin must not be able to tell whether this document ID even exists.
    assert (await client.get(f"/api/documents/{globex_doc_id}", headers=acme_headers)).status_code == 404
    assert (
        await client.patch(
            f"/api/documents/{globex_doc_id}/acl",
            headers=acme_headers,
            json={"classification_level": 1, "allowed_roles": [], "allowed_departments": []},
        )
    ).status_code == 404
    assert (await client.delete(f"/api/documents/{globex_doc_id}", headers=acme_headers)).status_code == 404


@pytest.mark.asyncio
async def test_audit_logs_are_strictly_tenant_scoped(client):
    acme_headers, _ = await login_as(client, "alice@acme.demo")
    globex_headers, _ = await login_as(client, "frank@globex.demo")

    unique_marker = "globex-audit-marker-982341"
    await client.post("/api/query", headers=globex_headers, json={"query": unique_marker})

    acme_audit = await client.get("/api/audit?limit=100", headers=acme_headers)
    assert acme_audit.status_code == 200
    for item in acme_audit.json()["items"]:
        assert item["tenant_id"] == "acme"
        assert item["query_text"] != unique_marker

    globex_audit = await client.get(f"/api/audit?search={unique_marker}", headers=globex_headers)
    assert globex_audit.status_code == 200
    assert globex_audit.json()["total"] >= 1
    assert all(item["tenant_id"] == "globex" for item in globex_audit.json()["items"])
