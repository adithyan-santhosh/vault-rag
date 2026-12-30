"""FastAPI application entrypoint for VaultRAG."""

from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import anonymous_connection, close_db_pool, init_db_pool
from app.routers import audit, auth, documents, query
from app.schemas import HealthResponse


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    await init_db_pool(settings)
    yield
    await close_db_pool()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VaultRAG API",
        description=(
            "Permission-aware multi-tenant RAG service with PostgreSQL pgvector, "
            "Row-Level Security, pre-retrieval RBAC filtering, and tamper-evident audit logging."
        ),
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = req_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        async with anonymous_connection() as conn:
            row = await conn.fetchrow(
                """
                SELECT current_user AS role_name,
                       (SELECT NOT rolbypassrls AND NOT rolsuper
                        FROM pg_roles WHERE rolname = current_user) AS rls_safe
                """
            )
        return HealthResponse(
            status="ok",
            database="connected",
            rls_role=str(row["role_name"]),
            rls_bypass_disabled=bool(row["rls_safe"]),
            embedding_provider=settings.embedding_provider,
            llm_provider=settings.llm_provider,
            demo_mode=settings.demo_mode,
        )

    app.include_router(auth.router)
    app.include_router(documents.router)
    app.include_router(query.router)
    app.include_router(audit.router)
    return app


app = create_app()
