"""Append-only, SHA-256 hash-chained audit logging service."""

import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from app.schemas import AuditVerifyResponse
from app.security import Principal


def compute_audit_row_hash(
    *,
    prev_hash: str,
    event_id: str,
    tenant_id: str,
    user_id: str | None,
    action: str,
    status: str,
    resource_type: str | None,
    resource_id: str | None,
    query_text: str | None,
    retrieved_chunk_ids: list[str],
    denied_candidates_count: int,
    request_id: str | None,
) -> str:
    payload = {
        "prev_hash": prev_hash,
        "event_id": event_id,
        "tenant_id": tenant_id,
        "user_id": user_id,
        "action": action,
        "status": status,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "query_text": query_text,
        "retrieved_chunk_ids": retrieved_chunk_ids,
        "denied_candidates_count": int(denied_candidates_count),
        "request_id": request_id,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


async def record_audit_event(
    conn: asyncpg.Connection,
    principal: Principal,
    *,
    action: str,
    status: str = "ok",
    resource_type: str | None = None,
    resource_id: str | None = None,
    query_text: str | None = None,
    retrieved_chunk_ids: list[UUID] | None = None,
    retrieved_document_ids: list[UUID] | None = None,
    similarity_scores: list[float] | None = None,
    denied_candidates_count: int = 0,
    provider_used: str | None = None,
    latency_ms: float | None = None,
    request_id: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> UUID:
    """Append an immutable, hash-chained event inside the current tenant transaction."""
    event_id = uuid4()
    chunk_ids = list(retrieved_chunk_ids or [])
    doc_ids = list(retrieved_document_ids or [])
    scores = [round(float(s), 6) for s in (similarity_scores or [])]

    # Serialize per-tenant chain appends to avoid forks under concurrent requests.
    await conn.execute("SELECT pg_advisory_xact_lock(hashtext($1))", f"audit:{principal.tenant_id}")
    prev_hash = await conn.fetchval("SELECT get_latest_audit_hash()")
    if not prev_hash:
        prev_hash = "GENESIS"

    row_hash = compute_audit_row_hash(
        prev_hash=prev_hash,
        event_id=str(event_id),
        tenant_id=principal.tenant_id,
        user_id=str(principal.user_id),
        action=action,
        status=status,
        resource_type=resource_type,
        resource_id=resource_id,
        query_text=query_text,
        retrieved_chunk_ids=[str(cid) for cid in chunk_ids],
        denied_candidates_count=denied_candidates_count,
        request_id=request_id,
    )

    await conn.execute(
        """
        INSERT INTO audit_logs (
            event_id,
            tenant_id,
            user_id,
            user_email,
            roles_snapshot,
            department_snapshot,
            clearance_snapshot,
            action,
            status,
            resource_type,
            resource_id,
            query_text,
            retrieved_chunk_ids,
            retrieved_document_ids,
            similarity_scores,
            denied_candidates_count,
            provider_used,
            latency_ms,
            request_id,
            metadata,
            prev_hash,
            row_hash
        )
        VALUES (
            $1, $2, $3, $4, $5, $6, $7, $8, $9, $10,
            $11, $12, $13, $14, $15, $16, $17, $18, $19, $20::jsonb,
            $21, $22
        )
        """,
        event_id,
        principal.tenant_id,
        principal.user_id,
        principal.email,
        list(principal.roles),
        principal.department,
        int(principal.clearance_level),
        action,
        status,
        resource_type,
        resource_id,
        query_text,
        chunk_ids,
        doc_ids,
        scores,
        int(denied_candidates_count),
        provider_used,
        latency_ms,
        request_id,
        json.dumps(metadata or {}),
        prev_hash,
        row_hash,
    )
    return event_id


async def verify_tenant_audit_chain(
    conn: asyncpg.Connection,
    tenant_id: str,
) -> AuditVerifyResponse:
    """Recompute and verify every link in the current tenant's audit hash chain."""
    rows = await conn.fetch(
        """
        SELECT
            id, event_id, tenant_id, user_id, action, status,
            resource_type, resource_id, query_text, retrieved_chunk_ids,
            denied_candidates_count, request_id, prev_hash, row_hash
        FROM audit_logs
        WHERE tenant_id = $1
        ORDER BY id ASC
        """,
        tenant_id,
    )

    expected_prev = "GENESIS"
    for row in rows:
        if row["prev_hash"] != expected_prev:
            return AuditVerifyResponse(
                tenant_id=tenant_id,
                verified=False,
                checked_entries=len(rows),
                broken_at_id=int(row["id"]),
                message=(
                    f"Hash chain link broken at audit entry #{row['id']}: "
                    f"expected prev_hash={expected_prev[:12]}..., "
                    f"found {row['prev_hash'][:12]}..."
                ),
            )
        recomputed = compute_audit_row_hash(
            prev_hash=row["prev_hash"],
            event_id=str(row["event_id"]),
            tenant_id=row["tenant_id"],
            user_id=str(row["user_id"]) if row["user_id"] is not None else None,
            action=row["action"],
            status=row["status"],
            resource_type=row["resource_type"],
            resource_id=row["resource_id"],
            query_text=row["query_text"],
            retrieved_chunk_ids=[str(cid) for cid in (row["retrieved_chunk_ids"] or [])],
            denied_candidates_count=int(row["denied_candidates_count"]),
            request_id=row["request_id"],
        )
        if recomputed != row["row_hash"]:
            return AuditVerifyResponse(
                tenant_id=tenant_id,
                verified=False,
                checked_entries=len(rows),
                broken_at_id=int(row["id"]),
                message=f"Tampered payload detected at audit entry #{row['id']}",
            )
        expected_prev = row["row_hash"]

    return AuditVerifyResponse(
        tenant_id=tenant_id,
        verified=True,
        checked_entries=len(rows),
        message=(
            f"All {len(rows)} audit entries verified against SHA-256 hash chain."
            if rows
            else "No audit entries recorded yet for this tenant."
        ),
    )
