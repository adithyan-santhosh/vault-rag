"""Atomic document ingestion and ACL synchronization service."""

import hashlib
from typing import Any
from uuid import UUID

import asyncpg
import numpy as np

from app.config import Settings
from app.providers.base import EmbeddingProvider
from app.security import Principal, normalize_str_list
from app.services.audit import record_audit_event
from app.services.chunker import chunk_text


class DuplicateDocumentError(Exception):
    """Raised when an identical document hash already exists in the same tenant."""


async def ingest_document(
    conn: asyncpg.Connection,
    principal: Principal,
    embedding_provider: EmbeddingProvider,
    settings: Settings,
    *,
    title: str,
    text: str,
    source_filename: str,
    content_type: str = "text/plain",
    raw_size_bytes: int | None = None,
    classification_level: int = 2,
    allowed_roles: list[str] | None = None,
    allowed_departments: list[str] | None = None,
    request_id: str | None = None,
    record_audit: bool = True,
) -> dict[str, Any]:
    """Chunk, embed, attach ACL metadata, and persist document + chunks atomically."""
    roles = normalize_str_list(allowed_roles)
    depts = normalize_str_list(allowed_departments)
    clean_text = text.strip()
    if not clean_text:
        raise ValueError("Document contains no extractable text")

    content_hash = hashlib.sha256(clean_text.encode("utf-8")).hexdigest()
    size_bytes = raw_size_bytes if raw_size_bytes is not None else len(clean_text.encode("utf-8"))

    chunks = chunk_text(
        clean_text,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    if not chunks:
        raise ValueError("Document produced zero chunks")

    # Prepend title so every chunk retains strong document identity in vector space.
    embedding_inputs = [f"{title}\n\n{ch.content}" for ch in chunks]
    vectors = await embedding_provider.embed_texts(embedding_inputs)

    try:
        doc_row = await conn.fetchrow(
            """
            INSERT INTO documents (
                tenant_id, owner_id, title, source_filename, content_type,
                content_hash, raw_size_bytes, chunk_count,
                classification_level, allowed_roles, allowed_departments
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
            RETURNING *
            """,
            principal.tenant_id,
            principal.user_id,
            title.strip(),
            source_filename.strip(),
            content_type,
            content_hash,
            size_bytes,
            len(chunks),
            int(classification_level),
            roles,
            depts,
        )
    except asyncpg.UniqueViolationError as exc:
        raise DuplicateDocumentError(
            "A document with identical content already exists in your tenant."
        ) from exc

    doc_id: UUID = doc_row["id"]

    records = [
        (
            doc_id,
            principal.tenant_id,
            principal.user_id,
            ch.index,
            ch.content,
            ch.token_count,
            np.asarray(vec, dtype=np.float32),
            embedding_provider.model_name,
            int(classification_level),
            roles,
            depts,
        )
        for ch, vec in zip(chunks, vectors, strict=True)
    ]

    await conn.executemany(
        """
        INSERT INTO document_chunks (
            document_id, tenant_id, owner_id, chunk_index, content,
            token_count, embedding, embedding_model,
            classification_level, allowed_roles, allowed_departments
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
        """,
        records,
    )

    if record_audit:
        await record_audit_event(
            conn,
            principal,
            action="document_upload",
            status="ok",
            resource_type="document",
            resource_id=str(doc_id),
            retrieved_document_ids=[doc_id],
            request_id=request_id,
            metadata={
                "title": title.strip(),
                "source_filename": source_filename.strip(),
                "chunk_count": len(chunks),
                "classification_level": int(classification_level),
                "allowed_roles": roles,
                "allowed_departments": depts,
            },
        )

    return dict(doc_row)


async def update_document_acl(
    conn: asyncpg.Connection,
    principal: Principal,
    document_id: UUID,
    *,
    title: str | None = None,
    classification_level: int,
    allowed_roles: list[str] | None = None,
    allowed_departments: list[str] | None = None,
    request_id: str | None = None,
) -> dict[str, Any] | None:
    """Atomically update ACL metadata on both parent document and all its chunks."""
    roles = normalize_str_list(allowed_roles)
    depts = normalize_str_list(allowed_departments)

    doc_row = await conn.fetchrow(
        """
        UPDATE documents
        SET
            title = COALESCE($2, title),
            classification_level = $3,
            allowed_roles = $4,
            allowed_departments = $5,
            updated_at = now()
        WHERE id = $1
          AND tenant_id = $6
        RETURNING *
        """,
        document_id,
        title.strip() if title else None,
        int(classification_level),
        roles,
        depts,
        principal.tenant_id,
    )
    if doc_row is None:
        return None

    await conn.execute(
        """
        UPDATE document_chunks
        SET
            classification_level = $2,
            allowed_roles = $3,
            allowed_departments = $4
        WHERE document_id = $1
          AND tenant_id = $5
        """,
        document_id,
        int(classification_level),
        roles,
        depts,
        principal.tenant_id,
    )

    await record_audit_event(
        conn,
        principal,
        action="document_acl_update",
        status="ok",
        resource_type="document",
        resource_id=str(document_id),
        retrieved_document_ids=[document_id],
        request_id=request_id,
        metadata={
            "title": doc_row["title"],
            "classification_level": int(classification_level),
            "allowed_roles": roles,
            "allowed_departments": depts,
        },
    )

    return dict(doc_row)
