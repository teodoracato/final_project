import os
from collections.abc import AsyncIterator, Callable
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import event
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.api.uploads import get_max_upload_bytes
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from app.storage.file_storage import LocalFileStorage, get_file_storage

# Defaults to an in-memory SQLite database so tests run without Docker.
# CI sets TEST_DATABASE_URL to PostgreSQL, the same engine production uses.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite+aiosqlite://")

# The fixtures drop every table in the target database. Refuse to run against a
# database whose name does not look like a test database, so a mistyped variable
# can never wipe a development database.
if (
    not TEST_DATABASE_URL.startswith("sqlite")
    and "test" not in TEST_DATABASE_URL.rsplit("/", 1)[-1]
):
    raise RuntimeError(
        f"Refusing to run tests: database name in TEST_DATABASE_URL must contain 'test' "
        f"(got {TEST_DATABASE_URL.rsplit('/', 1)[-1]!r})."
    )


def _make_engine() -> AsyncEngine:
    if TEST_DATABASE_URL.startswith("sqlite"):
        engine = create_async_engine(
            TEST_DATABASE_URL,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        # SQLite ignores foreign keys (and so ON DELETE CASCADE) unless each connection turns
        # them on. PostgreSQL always enforces them; this makes the local tests behave the same.
        @event.listens_for(engine.sync_engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _connection_record) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    return create_async_engine(TEST_DATABASE_URL)


@pytest.fixture
async def engine() -> AsyncIterator[AsyncEngine]:
    engine = _make_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    """A database session for calling the service layer directly."""
    async with async_sessionmaker(engine, expire_on_commit=False)() as db_session:
        yield db_session


@pytest.fixture
def file_storage(tmp_path: Path) -> LocalFileStorage:
    """File storage in a temporary folder that pytest deletes after the test."""
    return LocalFileStorage(tmp_path)


@pytest.fixture
def limit_upload_size() -> Callable[[int], None]:
    """Lower the upload size limit for one test. The client fixture clears it afterwards."""

    def set_limit(max_bytes: int) -> None:
        app.dependency_overrides[get_max_upload_bytes] = lambda: max_bytes

    return set_limit


@pytest.fixture
async def client(engine: AsyncEngine, file_storage: LocalFileStorage) -> AsyncIterator[AsyncClient]:
    """An HTTP client for the API, wired to the test database."""
    session_maker = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_session() -> AsyncIterator[AsyncSession]:
        async with session_maker() as db_session:
            yield db_session

    app.dependency_overrides[get_session] = override_get_session
    app.dependency_overrides[get_file_storage] = lambda: file_storage
    transport = ASGITransport(app=app)
    try:
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            yield ac
    finally:
        app.dependency_overrides.clear()
