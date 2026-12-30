"""Document management endpoints with strict tenant isolation and ACL enforcement."""

import json
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
    status,
)

from app.config import Settings, get_settings
from app.db import tenant_connection
from app.providers.embeddings import get_embedding_provider
from app.schemas import (
    DocumentACLUpdateRequest,
    DocumentChunkResponse,
    DocumentCreateTextRequest,
    DocumentDetailResponse,
    DocumentResponse,
)
from app.security import CLASSIFICATION_LABELS, Principal, get_current_principal
from app.services.audit import record_audit_event
from app.services.chunker import extract_text_from_bytes
from app.services.ingestion import (
    DuplicateDocumentError,
    ingest_document,
    update_document_acl,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB


def _parse_list_field(raw: str) -> list[str]:
    stripped = raw.strip()
    if not stripped:
        return []
    if stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
            if isinstance(parsed, list):
                return [str(item).strip() for item in parsed if str(item).strip()]
        except json.JSONDecodeError:
            pass
    return [part.strip() for part in stripped.split(",") if part.strip()]


def _serialize_doc(row, principal: Principal) -> DocumentResponse:
    level = int(row["classification_level"])
    return DocumentResponse(
        id=row["id"],
        tenant_id=row["tenant_id"],
        owner_id=row["owner_id"],
        title=row["title"],
        source_filename=row["source_filename"],
        content_type=row["content_type"],
        raw_size_bytes=int(row["raw_size_bytes"]),
        chunk_count=int(row["chunk_count"]),
        classification_level=level,
        classification_label=CLASSIFICATION_LABELS.get(level, "unknown"),
        allowed_roles=list(row["allowed_roles"]),
        allowed_departments=list(row["allowed_departments"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        can_manage=principal.is_admin or (row["owner_id"] == principal.user_id),
    )


@router.get("", response_model=list[DocumentResponse])
async def list_documents(
    principal: Principal = Depends(get_current_principal),
) -> list[DocumentResponse]:
    async with tenant_connection(principal) as conn:
        rows = await conn.fetch(
            """
            SELECT *
            FROM documents
            WHERE tenant_id = $1
            ORDER BY updated_at DESC, created_at DESC
            """,
            principal.tenant_id,
        )
    return [_serialize_doc(row, principal) for row in rows]


@router.post("", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def create_document_text(
    body: DocumentCreateTextRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> DocumentResponse:
    if body.classification_level > principal.clearance_level and not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot upload a document with classification higher than your clearance level",
        )

    embedding_provider = get_embedding_provider(settings)
    filename = body.source_filename or f"{body.title.lower().replace(' ', '_')[:60]}.md"

    try:
        async with tenant_connection(principal) as conn:
            doc = await ingest_document(
                conn,
                principal,
                embedding_provider,
                settings,
                title=body.title,
                text=body.content,
                source_filename=filename,
                content_type="text/markdown",
                classification_level=body.classification_level,
                allowed_roles=body.allowed_roles,
                allowed_departments=body.allowed_departments,
                request_id=getattr(request.state, "request_id", None),
            )
    except DuplicateDocumentError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _serialize_doc(doc, principal)


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document_file(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(""),
    classification_level: int = Form(2),
    allowed_roles: str = Form(""),
    allowed_departments: str = Form(""),
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> DocumentResponse:
    if classification_level < 1 or classification_level > 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="classification_level must be between 1 and 4",
        )
    if classification_level > principal.clearance_level and not principal.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot upload a document with classification higher than your clearance level",
        )

    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Uploaded file is empty")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds 10 MB limit",
        )

    filename = file.filename or "uploaded.txt"
    content_type = file.content_type or "text/plain"

    try:
        text = extract_text_from_bytes(filename, raw_bytes, content_type=content_type)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    doc_title = title.strip() or filename.rsplit(".", 1)[0].replace("_", " ").replace("-", " ").title()
    embedding_provider = get_embedding_provider(settings)

    try:
        async with tenant_connection(principal) as conn:
            doc = await ingest_document(
                conn,
                principal,
                embedding_provider,
                settings,
                title=doc_title,
                text=text,
                source_filename=filename,
                content_type=content_type,
                raw_size_bytes=len(raw_bytes),
                classification_level=classification_level,
                allowed_roles=_parse_list_field(allowed_roles),
                allowed_departments=_parse_list_field(allowed_departments),
                request_id=getattr(request.state, "request_id", None),
            )
    except DuplicateDocumentError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    return _serialize_doc(doc, principal)


@router.get("/{document_id}", response_model=DocumentDetailResponse)
async def get_document_detail(
    document_id: UUID,
    principal: Principal = Depends(get_current_principal),
) -> DocumentDetailResponse:
    async with tenant_connection(principal) as conn:
        doc = await conn.fetchrow(
            "SELECT * FROM documents WHERE id = $1 AND tenant_id = $2",
            document_id,
            principal.tenant_id,
        )
        if doc is None:
            # Return 404 identically for missing, unauthorized, and cross-tenant IDs.
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        chunk_rows = await conn.fetch(
            """
            SELECT id, chunk_index, content, token_count,
                   classification_level, allowed_roles, allowed_departments
            FROM document_chunks
            WHERE document_id = $1 AND tenant_id = $2
            ORDER BY chunk_index ASC
            """,
            document_id,
            principal.tenant_id,
        )

    base = _serialize_doc(doc, principal)
    chunks = [
        DocumentChunkResponse(
            id=row["id"],
            chunk_index=int(row["chunk_index"]),
            content=row["content"],
            token_count=int(row["token_count"]),
            classification_level=int(row["classification_level"]),
            classification_label=CLASSIFICATION_LABELS.get(int(row["classification_level"]), "unknown"),
            allowed_roles=list(row["allowed_roles"]),
            allowed_departments=list(row["allowed_departments"]),
        )
        for row in chunk_rows
    ]
    return DocumentDetailResponse(**base.model_dump(), chunks=chunks)


@router.patch("/{document_id}/acl", response_model=DocumentResponse)
async def patch_document_acl(
    document_id: UUID,
    body: DocumentACLUpdateRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> DocumentResponse:
    async with tenant_connection(principal) as conn:
        existing = await conn.fetchrow(
            "SELECT id, owner_id, title FROM documents WHERE id = $1 AND tenant_id = $2",
            document_id,
            principal.tenant_id,
        )
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        if not principal.is_admin and existing["owner_id"] != principal.user_id:
            await record_audit_event(
                conn,
                principal,
                action="access_denied",
                status="denied",
                resource_type="document",
                resource_id=str(document_id),
                request_id=getattr(request.state, "request_id", None),
                metadata={"attempted_action": "update_acl"},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only tenant admins or document owners may update ACL metadata",
            )

        updated = await update_document_acl(
            conn,
            principal,
            document_id,
            title=body.title,
            classification_level=body.classification_level,
            allowed_roles=body.allowed_roles,
            allowed_departments=body.allowed_departments,
            request_id=getattr(request.state, "request_id", None),
        )

    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")
    return _serialize_doc(updated, principal)


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    request: Request,
    principal: Principal = Depends(get_current_principal),
) -> None:
    async with tenant_connection(principal) as conn:
        existing = await conn.fetchrow(
            "SELECT id, owner_id, title FROM documents WHERE id = $1 AND tenant_id = $2",
            document_id,
            principal.tenant_id,
        )
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

        if not principal.is_admin and existing["owner_id"] != principal.user_id:
            await record_audit_event(
                conn,
                principal,
                action="access_denied",
                status="denied",
                resource_type="document",
                resource_id=str(document_id),
                request_id=getattr(request.state, "request_id", None),
                metadata={"attempted_action": "delete_document"},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only tenant admins or document owners may delete documents",
            )

        await conn.execute(
            "DELETE FROM documents WHERE id = $1 AND tenant_id = $2",
            document_id,
            principal.tenant_id,
        )
        await record_audit_event(
            conn,
            principal,
            action="document_delete",
            status="ok",
            resource_type="document",
            resource_id=str(document_id),
            request_id=getattr(request.state, "request_id", None),
            metadata={"title": existing["title"]},
        )
