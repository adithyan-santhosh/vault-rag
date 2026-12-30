"""RAG query endpoint enforcing permission-aware pre-filtered retrieval and audit logging."""

from fastapi import APIRouter, Depends, Request

from app.config import Settings, get_settings
from app.db import tenant_connection
from app.providers.embeddings import get_embedding_provider
from app.providers.llm import get_llm_provider
from app.schemas import QueryRequest, QueryResponse
from app.security import Principal, get_current_principal
from app.services.rag import run_rag_query

router = APIRouter(prefix="/api/query", tags=["query"])


@router.post("", response_model=QueryResponse)
async def execute_query(
    body: QueryRequest,
    request: Request,
    principal: Principal = Depends(get_current_principal),
    settings: Settings = Depends(get_settings),
) -> QueryResponse:
    embedding_provider = get_embedding_provider(settings)
    llm_provider = get_llm_provider(settings)

    async with tenant_connection(principal) as conn:
        return await run_rag_query(
            conn,
            principal,
            embedding_provider,
            llm_provider,
            settings,
            query=body.query,
            top_k=min(body.top_k, settings.max_top_k),
            min_similarity=body.min_similarity,
            request_id=getattr(request.state, "request_id", None),
        )
