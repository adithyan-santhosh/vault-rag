"""Idempotent SQL migration runner and least-privilege app_user setup."""

import asyncio
import re
from pathlib import Path

import asyncpg

from app.config import Settings, get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
_IDENT_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _validate_identifier(name: str) -> str:
    if not _IDENT_RE.match(name):
        raise ValueError(f"Unsafe SQL identifier: {name!r}")
    return name


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


async def run_migrations(settings: Settings | None = None) -> None:
    cfg = settings or get_settings()
    app_user = _validate_identifier(cfg.app_db_user)
    app_password_sql = _quote_literal(cfg.app_db_password)

    conn = await asyncpg.connect(dsn=cfg.admin_database_url)
    try:
        # Ensure schema_migrations exists before querying applied versions.
        await conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version TEXT PRIMARY KEY,
                applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            );
            """
        )

        migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
        for path in migration_files:
            version = path.name
            sql_text = path.read_text(encoding="utf-8")
            sql_text = sql_text.replace("{{EMBEDDING_DIM}}", str(int(cfg.embedding_dim)))

            already = await conn.fetchval(
                "SELECT 1 FROM schema_migrations WHERE version = $1",
                version,
            )
            if already:
                continue

            print(f"[migrate] Applying {version}...")
            async with conn.transaction():
                await conn.execute(sql_text)
                await conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES ($1)",
                    version,
                )

        # Create/update the restricted runtime DB role (explicitly NOBYPASSRLS).
        role_exists = await conn.fetchval(
            "SELECT 1 FROM pg_roles WHERE rolname = $1",
            app_user,
        )
        if not role_exists:
            await conn.execute(
                f"""
                CREATE ROLE {app_user}
                LOGIN PASSWORD {app_password_sql}
                NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
                """
            )
        else:
            await conn.execute(
                f"""
                ALTER ROLE {app_user}
                LOGIN PASSWORD {app_password_sql}
                NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS NOINHERIT;
                """
            )

        # Apply strict least-privilege grants for the runtime role.
        await conn.execute(f"GRANT USAGE ON SCHEMA public TO {app_user};")
        await conn.execute(
            f"REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {app_user};"
        )
        await conn.execute(
            f"GRANT SELECT ON tenants, users TO {app_user};"
        )
        await conn.execute(
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON documents, document_chunks TO {app_user};"
        )
        await conn.execute(
            f"GRANT SELECT, INSERT ON audit_logs TO {app_user};"
        )
        await conn.execute(
            f"GRANT USAGE, SELECT ON SEQUENCE audit_logs_id_seq TO {app_user};"
        )
        await conn.execute(
            f"GRANT EXECUTE ON FUNCTION lookup_user_for_auth(TEXT) TO {app_user};"
        )
        await conn.execute(
            f"GRANT EXECUTE ON FUNCTION list_demo_personas() TO {app_user};"
        )
        await conn.execute(
            f"GRANT EXECUTE ON FUNCTION count_denied_similar_chunks(vector, DOUBLE PRECISION, INTEGER) TO {app_user};"
        )
        await conn.execute(
            f"GRANT EXECUTE ON FUNCTION get_latest_audit_hash() TO {app_user};"
        )
        print(f"[migrate] Migrations complete. Least-privilege role '{app_user}' configured.")
    finally:
        await conn.close()


if __name__ == "__main__":
    asyncio.run(run_migrations())
