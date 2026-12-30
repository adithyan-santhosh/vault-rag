from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import asyncpg
from pgvector.asyncpg import register_vector

from app.config import Settings, get_settings
from app.security import Principal

_pool: asyncpg.Pool | None = None


async def _init_connection(conn: asyncpg.Connection) -> None:
    await register_vector(conn)


async def init_db_pool(settings: Settings | None = None) -> asyncpg.Pool:
    global _pool
    if _pool is not None:
        return _pool
    cfg = settings or get_settings()
    _pool = await asyncpg.create_pool(
        dsn=cfg.database_url,
        min_size=2,
        max_size=12,
        init=_init_connection,
    )
    return _pool


async def close_db_pool() -> None:
    global _pool
    if _pool is not None:
        await _pool.close()
        _pool = None


def get_pool() -> asyncpg.Pool:
    if _pool is None:
        raise RuntimeError("Database pool has not been initialized")
    return _pool


async def apply_rls_context(conn: asyncpg.Connection, principal: Principal) -> None:
    """Bind immutable Principal claims to transaction-local PostgreSQL settings.

    Uses `set_config(..., is_local=true)` so claims automatically expire when the
    transaction ends and can never leak across pooled connections.
    """
    await conn.execute(
        """
        SELECT
            set_config('app.current_tenant_id', $1, true),
            set_config('app.current_user_id', $2, true),
            set_config('app.current_roles', $3, true),
            set_config('app.current_department', $4, true),
            set_config('app.current_clearance', $5, true),
            set_config('app.is_admin', $6, true)
        """,
        principal.tenant_id,
        str(principal.user_id),
        ",".join(principal.roles),
        principal.department,
        str(principal.clearance_level),
        "true" if principal.is_admin else "false",
    )


@asynccontextmanager
async def tenant_connection(
    principal: Principal,
    pool: asyncpg.Pool | None = None,
) -> AsyncIterator[asyncpg.Connection]:
    """Acquire a pooled app_user connection inside a transaction scoped by RLS."""
    active_pool = pool or get_pool()
    async with active_pool.acquire() as conn, conn.transaction():
        await apply_rls_context(conn, principal)
        yield conn


@asynccontextmanager
async def anonymous_connection(
    pool: asyncpg.Pool | None = None,
) -> AsyncIterator[asyncpg.Connection]:
    """Acquire a connection with no tenant context (fails closed for RLS tables).

    Used strictly for pre-auth SECURITY DEFINER functions like login lookup.
    """
    active_pool = pool or get_pool()
    async with active_pool.acquire() as conn, conn.transaction():
        yield conn
