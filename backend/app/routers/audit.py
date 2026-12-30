"""Audit log inspection and SHA-256 hash-chain verification endpoints."""

import json

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.db import tenant_connection
from app.schemas import AuditListResponse, AuditLogEntry, AuditVerifyResponse
from app.security import Principal, get_current_principal
from app.services.audit import verify_tenant_audit_chain

router = APIRouter(prefix="/api/audit", tags=["audit"])


def _row_to_entry(row) -> AuditLogEntry:
    meta = row["metadata"]
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            meta = {}
    return AuditLogEntry(
        id=int(row["id"]),
        event_id=row["event_id"],
        tenant_id=row["tenant_id"],
        user_id=row["user_id"],
        user_email=row["user_email"],
        roles_snapshot=list(row["roles_snapshot"] or []),
        department_snapshot=row["department_snapshot"] or "",
        clearance_snapshot=int(row["clearance_snapshot"]),
        action=row["action"],
        status=row["status"],
        resource_type=row["resource_type"],
        resource_id=row["resource_id"],
        query_text=row["query_text"],
        retrieved_chunk_ids=list(row["retrieved_chunk_ids"] or []),
        retrieved_document_ids=list(row["retrieved_document_ids"] or []),
        similarity_scores=[float(s) for s in (row["similarity_scores"] or [])],
        denied_candidates_count=int(row["denied_candidates_count"] or 0),
        provider_used=row["provider_used"],
        latency_ms=float(row["latency_ms"]) if row["latency_ms"] is not None else None,
        request_id=row["request_id"],
        metadata=meta if isinstance(meta, dict) else {},
        prev_hash=row["prev_hash"],
        row_hash=row["row_hash"],
        created_at=row["created_at"],
    )


@router.get("", response_model=AuditListResponse)
async def list_audit_logs(
    action: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(get_current_principal),
) -> AuditListResponse:
    conditions = ["tenant_id = $1"]
    params: list = [principal.tenant_id]

    if action and action.strip():
        params.append(action.strip())
        conditions.append(f"action = ${len(params)}")

    if search and search.strip():
        params.append(f"%{search.strip()}%")
        idx = len(params)
        conditions.append(
            f"(COALESCE(query_text, '') ILIKE ${idx} "
            f"OR COALESCE(user_email, '') ILIKE ${idx} "
            f"OR COALESCE(resource_id, '') ILIKE ${idx})"
        )

    where_sql = " AND ".join(conditions)

    async with tenant_connection(principal) as conn:
        total = int(
            await conn.fetchval(f"SELECT COUNT(*) FROM audit_logs WHERE {where_sql}", *params) or 0
        )
        list_params = [*params, limit, offset]
        rows = await conn.fetch(
            f"""
            SELECT *
            FROM audit_logs
            WHERE {where_sql}
            ORDER BY id DESC
            LIMIT ${len(list_params) - 1} OFFSET ${len(list_params)}
            """,
            *list_params,
        )

    return AuditListResponse(
        items=[_row_to_entry(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/verify", response_model=AuditVerifyResponse)
async def verify_audit_chain(
    principal: Principal = Depends(get_current_principal),
) -> AuditVerifyResponse:
    if not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only tenant admins may verify the full tenant audit hash chain",
        )
    async with tenant_connection(principal) as conn:
        return await verify_tenant_audit_chain(conn, principal.tenant_id)
