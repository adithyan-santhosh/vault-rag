"""Intra-tenant RBAC, clearance, top-k starvation, ACL revocation, and prompt-boundary tests."""

from uuid import uuid4

import pytest

from app.providers.base import RetrievedChunk
from app.routers import query as query_router
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_hr_restricted_doc_blocked_for_engineer_and_viewer(client):
    hr_headers, _ = await login_as(client, "carol@acme.demo")
    eng_headers, _ = await login_as(client, "bob@acme.demo")
    fin_headers, _ = await login_as(client, "dave@acme.demo")
    viewer_headers, _ = await login_as(client, "eve@acme.demo")

    q = "Project Birch severance retention bonus restructuring"

    hr_res = (await client.post("/api/query", headers=hr_headers, json={"query": q})).json()
    assert any("Restructuring" in c["document_title"] for c in hr_res["citations"])
    assert "Project Birch" in hr_res["answer"]

    for headers in (eng_headers, fin_headers, viewer_headers):
        res = (await client.post("/api/query", headers=headers, json={"query": q})).json()
        assert "Project Birch" not in res["answer"]
        assert all("Restructuring" not in c["document_title"] for c in res["citations"])
        assert (res["filtered_out_count"] or 0) >= 1


@pytest.mark.asyncio
async def test_finance_confidential_doc_only_for_finance_and_admin(client):
    fin_headers, _ = await login_as(client, "dave@acme.demo")
    admin_headers, _ = await login_as(client, "alice@acme.demo")
    eng_headers, _ = await login_as(client, "bob@acme.demo")

    q = "FY26 ARR USD 84.5 million cash runway operating margin"

    for headers in (fin_headers, admin_headers):
        res = (await client.post("/api/query", headers=headers, json={"query": q})).json()
        assert any("Revenue Forecast" in c["document_title"] for c in res["citations"])

    eng_res = (await client.post("/api/query", headers=eng_headers, json={"query": q})).json()
    assert all("Revenue Forecast" not in c["document_title"] for c in eng_res["citations"])
    assert "84.5 million" not in eng_res["answer"]


@pytest.mark.asyncio
async def test_prefilter_prevents_topk_starvation(client):
    """Restricted higher-similarity docs must NOT crowd out authorized lower-similarity docs."""
    admin_headers, _ = await login_as(client, "alice@acme.demo")
    viewer_headers, _ = await login_as(client, "eve@acme.demo")

    tag = f"starvationprobe{uuid4().hex[:8]}"
    created_ids: list[str] = []

    try:
        # Insert 3 restricted docs with very high keyword density
        for i in range(3):
            r = await client.post(
                "/api/documents",
                headers=admin_headers,
                json={
                    "title": f"Restricted Probe {i} {tag}",
                    "content": f"{tag} {tag} {tag} {tag} restricted secret alpha-{i}",
                    "classification_level": 4,
                    "allowed_roles": ["admin"],
                    "allowed_departments": ["executive"],
                },
            )
            assert r.status_code == 201
            created_ids.append(r.json()["id"])

        # Insert 1 public doc with lower keyword density
        r_pub = await client.post(
            "/api/documents",
            headers=admin_headers,
            json={
                "title": f"Public Guide {tag}",
                "content": (
                    f"This general handbook mentions {tag} once alongside office hours, "
                    "parking passes, cafeteria schedules, badge replacement, and travel booking."
                ),
                "classification_level": 1,
                "allowed_roles": [],
                "allowed_departments": [],
            },
        )
        assert r_pub.status_code == 201
        created_ids.append(r_pub.json()["id"])

        # With top_k=2, a buggy post-filter would return 0 results for Eve!
        resp = await client.post(
            "/api/query",
            headers=viewer_headers,
            json={"query": f"{tag} {tag} {tag}", "top_k": 2, "min_similarity": 0.01},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["citations"]) == 1
        assert f"Public Guide {tag}" == data["citations"][0]["document_title"]
        assert "restricted secret" not in data["answer"]
    finally:
        for doc_id in created_ids:
            await client.delete(f"/api/documents/{doc_id}", headers=admin_headers)


@pytest.mark.asyncio
async def test_acl_update_immediately_revokes_access(client):
    admin_headers, _ = await login_as(client, "alice@acme.demo")
    viewer_headers, _ = await login_as(client, "eve@acme.demo")

    token = f"aclrevoke{uuid4().hex[:8]}"
    create_resp = await client.post(
        "/api/documents",
        headers=admin_headers,
        json={
            "title": f"Dynamic ACL Doc {token}",
            "content": f"Special policy marker {token} applies to rotating schedules.",
            "classification_level": 1,
            "allowed_roles": [],
            "allowed_departments": [],
        },
    )
    assert create_resp.status_code == 201
    doc_id = create_resp.json()["id"]

    try:
        # Initially visible to viewer
        before = (
            await client.post("/api/query", headers=viewer_headers, json={"query": token})
        ).json()
        assert any(c["document_id"] == doc_id for c in before["citations"])

        # Restrict ACL to admin/executive only
        patch_resp = await client.patch(
            f"/api/documents/{doc_id}/acl",
            headers=admin_headers,
            json={
                "classification_level": 4,
                "allowed_roles": ["admin"],
                "allowed_departments": ["executive"],
            },
        )
        assert patch_resp.status_code == 200

        # Access must be revoked immediately on both search and direct fetch
        after = (
            await client.post("/api/query", headers=viewer_headers, json={"query": token})
        ).json()
        assert all(c["document_id"] != doc_id for c in after["citations"])
        assert (await client.get(f"/api/documents/{doc_id}", headers=viewer_headers)).status_code == 404
    finally:
        await client.delete(f"/api/documents/{doc_id}", headers=admin_headers)


@pytest.mark.asyncio
async def test_unauthorized_chunks_never_reach_llm_prompt(client, monkeypatch):
    captured: list[RetrievedChunk] = []

    class SpyLLM:
        provider_name = "spy-llm"

        async def generate_answer(self, query: str, chunks: list[RetrievedChunk]) -> str:
            captured.extend(chunks)
            return "spy response"

    monkeypatch.setattr(query_router, "get_llm_provider", lambda settings=None: SpyLLM())

    viewer_headers, _ = await login_as(client, "eve@acme.demo")
    resp = await client.post(
        "/api/query",
        headers=viewer_headers,
        json={"query": "Project Birch severance NordicGrid USD 84.5 million vacation"},
    )
    assert resp.status_code == 200
    assert resp.json()["provider_used"] == "spy-llm"

    combined = "\n".join(c.content for c in captured)
    assert "Project Birch" not in combined
    assert "NordicGrid" not in combined
    assert "84.5 million" not in combined
    assert all(c.classification_level == 1 for c in captured)
