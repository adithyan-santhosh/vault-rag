"""RAG orchestration: embed -> pre-filtered RLS retrieval -> LLM -> immutable audit."""

import time

import asyncpg

from app.config import Settings
from app.providers.base import EmbeddingProvider, LLMProvider
from app.schemas import CitedChunk, QueryResponse
from app.security import CLASSIFICATION_LABELS, Principal
from app.services.audit import record_audit_event
from app.services.retrieval import retrieve_authorized_chunks


async def run_rag_query(
    conn: asyncpg.Connection,
    principal: Principal,
    embedding_provider: EmbeddingProvider,
    llm_provider: LLMProvider,
    settings: Settings,
    *,
    query: str,
    top_k: int = 5,
    min_similarity: float = 0.08,
    request_id: str | None = None,
) -> QueryResponse:
    started = time.perf_counter()

    query_vec = await embedding_provider.embed_query(query)

    # Always compute same-tenant denied candidate count for internal audit logging.
    chunks, denied_count = await retrieve_authorized_chunks(
        conn,
        principal,
        query_vec,
        top_k=top_k,
        min_similarity=min_similarity,
        include_denied_count=True,
    )

    # Strict prompt boundary: only authorized chunks ever reach the LLM provider.
    answer = await llm_provider.generate_answer(query, chunks)

    latency_ms = round((time.perf_counter() - started) * 1000, 2)

    audit_event_id = await record_audit_event(
        conn,
        principal,
        action="query",
        status="ok",
        resource_type="rag_query",
        query_text=query,
        retrieved_chunk_ids=[c.chunk_id for c in chunks],
        retrieved_document_ids=list(dict.fromkeys(c.document_id for c in chunks)),
        similarity_scores=[c.similarity for c in chunks],
        denied_candidates_count=denied_count,
        provider_used=llm_provider.provider_name,
        latency_ms=latency_ms,
        request_id=request_id,
        metadata={
            "top_k": top_k,
            "min_similarity": min_similarity,
            "embedding_model": embedding_provider.model_name,
            "returned_count": len(chunks),
        },
    )

    expose_filter_stats = principal.is_admin or settings.demo_show_filter_stats
    filter_note = None
    if expose_filter_stats and denied_count > 0:
        filter_note = (
            f"{denied_count} additional similar chunk(s) in your tenant were excluded "
            "before reaching the LLM by role, department, or clearance rules."
        )
        if not principal.is_admin:
            filter_note += " (Aggregate count shown because DEMO_SHOW_FILTER_STATS=true.)"

    citations = [
        CitedChunk(
            citation=c.citation,
            chunk_id=c.chunk_id,
            document_id=c.document_id,
            document_title=c.document_title,
            source_filename=c.source_filename,
            chunk_index=c.chunk_index,
            content=c.content,
            similarity=c.similarity,
            classification_level=c.classification_level,
            classification_label=CLASSIFICATION_LABELS.get(c.classification_level, "unknown"),
            allowed_roles=list(c.allowed_roles),
            allowed_departments=list(c.allowed_departments),
        )
        for c in chunks
    ]

    return QueryResponse(
        request_id=request_id or "",
        audit_event_id=audit_event_id,
        query=query,
        answer=answer,
        citations=citations,
        total_returned=len(citations),
        filtered_out_count=denied_count if expose_filter_stats else None,
        filter_stats_note=filter_note,
        provider_used=llm_provider.provider_name,
        embedding_model=embedding_provider.model_name,
        latency_ms=latency_ms,
        security_context={
            "tenant_id": principal.tenant_id,
            "roles": list(principal.roles),
            "department": principal.department,
            "clearance_level": principal.clearance_level,
            "clearance_label": CLASSIFICATION_LABELS.get(principal.clearance_level, "unknown"),
            "rls_enforced": True,
        },
    )
