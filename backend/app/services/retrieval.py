"""Permission-aware pre-filtered vector retrieval service."""

import asyncpg
import numpy as np

from app.providers.base import RetrievedChunk
from app.security import Principal


async def retrieve_authorized_chunks(
    conn: asyncpg.Connection,
    principal: Principal,
    query_embedding: list[float],
    *,
    top_k: int = 5,
    min_similarity: float = 0.08,
    include_denied_count: bool = False,
) -> tuple[list[RetrievedChunk], int]:
    """Retrieve top-k chunks filtered by tenant + ACL BEFORE vector LIMIT is applied.

    Runs inside an RLS-enforced transaction (defense-in-depth): even if the explicit
    WHERE clause were omitted, PostgreSQL Row-Level Security blocks unauthorized rows.
    """
    vec = np.asarray(query_embedding, dtype=np.float32)

    # Boost recall when selective ACL predicates narrow candidate vectors.
    await conn.execute("SET LOCAL hnsw.ef_search = 100")

    rows = await conn.fetch(
        """
        SELECT
            dc.id AS chunk_id,
            dc.document_id,
            d.title AS document_title,
            d.source_filename,
            dc.chunk_index,
            dc.content,
            dc.classification_level,
            dc.allowed_roles,
            dc.allowed_departments,
            (1 - (dc.embedding <=> $1)) AS similarity
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE dc.tenant_id = $2
          AND can_access_resource(
              dc.tenant_id,
              dc.owner_id,
              dc.classification_level,
              dc.allowed_roles,
              dc.allowed_departments
          )
          AND (1 - (dc.embedding <=> $1)) >= $3
        ORDER BY dc.embedding <=> $1 ASC
        LIMIT $4
        """,
        vec,
        principal.tenant_id,
        float(min_similarity),
        int(top_k),
    )

    chunks = [
        RetrievedChunk(
            citation=f"C{idx}",
            chunk_id=row["chunk_id"],
            document_id=row["document_id"],
            document_title=row["document_title"],
            source_filename=row["source_filename"],
            chunk_index=int(row["chunk_index"]),
            content=row["content"],
            similarity=round(float(row["similarity"]), 4),
            classification_level=int(row["classification_level"]),
            allowed_roles=tuple(row["allowed_roles"]),
            allowed_departments=tuple(row["allowed_departments"]),
        )
        for idx, row in enumerate(rows, start=1)
    ]

    denied_count = 0
    if include_denied_count:
        denied_count = int(
            await conn.fetchval(
                "SELECT count_denied_similar_chunks($1, $2, 50)",
                vec,
                float(min_similarity),
            )
            or 0
        )

    return chunks, denied_count
