import asyncpg
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from pgvector.asyncpg import register_vector

from app.config import get_settings
from app.db import close_db_pool, init_db_pool
from app.main import app
from app.migrate import run_migrations
from app.seed import DEMO_PASSWORD, seed_database


@pytest_asyncio.fixture(scope="session", autouse=True)
async def setup_database():
    settings = get_settings()
    await run_migrations(settings)
    await seed_database(settings)
    await init_db_pool(settings)
    yield
    await close_db_pool()


@pytest_asyncio.fixture(scope="session")
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest_asyncio.fixture
async def app_conn():
    settings = get_settings()
    conn = await asyncpg.connect(dsn=settings.database_url)
    await register_vector(conn)
    try:
        yield conn
    finally:
        await conn.close()


@pytest_asyncio.fixture
async def admin_conn():
    settings = get_settings()
    conn = await asyncpg.connect(dsn=settings.admin_database_url)
    await register_vector(conn)
    try:
        yield conn
    finally:
        await conn.close()


async def login_as(client: AsyncClient, email: str) -> tuple[dict[str, str], dict]:
    resp = await client.post(
        "/api/auth/login",
        json={"email": email, "password": DEMO_PASSWORD},
    )
    assert resp.status_code == 200, f"Login failed for {email}: {resp.text}"
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["user"]
