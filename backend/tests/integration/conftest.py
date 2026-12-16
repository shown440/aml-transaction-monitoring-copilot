"""Fixtures for tests that need real PostgreSQL and Redis.

These run against actual services rather than mocks, because what they
verify *is* the database: a native enum rejecting an unknown status, a
``CHECK`` constraint refusing a self-approved filing, a trigger making the
audit log append-only, ``ON CONFLICT`` making ingest idempotent. A mock
would assert that the test's own fake behaves as the test expects, and
would have told us nothing.

Each run gets a throwaway database, created and dropped around the
session, so tests never see another run's rows and can be run in parallel
with a different worker id.

The whole module skips cleanly when PostgreSQL is unreachable, so
``pytest`` still works on a laptop with nothing installed. CI provides the
services, so the coverage gate is met there.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import Settings
from src.database import build_engine, build_session_factory

#: Databases are named per-session so concurrent runs cannot collide.
_TEST_DB = f"aml_copilot_test_{uuid.uuid4().hex[:8]}"


def _base_settings() -> Settings:
    """Settings pointed at the test database.

    Connection details come from the environment so the same tests run
    against a developer's local PostgreSQL and against CI's service
    container with no code change.
    """
    return Settings(
        _env_file=None,  # type: ignore[call-arg]
        app_env="test",
        jwt_secret_key="integration-test-secret-key-at-least-32-chars",
        llm_enabled=False,
        postgres_host=os.environ.get("POSTGRES_HOST", "localhost"),
        postgres_port=int(os.environ.get("POSTGRES_PORT", "5432")),
        postgres_user=os.environ.get("POSTGRES_USER", os.environ.get("USER", "postgres")),
        postgres_password=os.environ.get("POSTGRES_PASSWORD", ""),
        postgres_db=_TEST_DB,
        redis_host=os.environ.get("REDIS_HOST", "localhost"),
        redis_port=int(os.environ.get("REDIS_PORT", "6379")),
        # A separate logical database, so a test flush cannot wipe a
        # developer's working cache.
        redis_db_cache=15,
    )


async def _server_reachable(settings: Settings) -> bool:
    maintenance = settings.model_copy(update={"postgres_db": "postgres"})
    engine = build_engine(maintenance)
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
    finally:
        await engine.dispose()


# ``loop_scope="session"`` as well as ``scope="session"``: a session-scoped
# async fixture cannot run on pytest-asyncio's default function-scoped event
# loop, and the mismatch surfaces as a confusing ScopeMismatch at setup.
@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def db_settings() -> AsyncIterator[Settings]:
    """Create a throwaway database, migrate it, drop it afterwards."""
    settings = _base_settings()

    if not await _server_reachable(settings):
        pytest.skip(
            "PostgreSQL is not reachable; set POSTGRES_* to run the integration suite",
            allow_module_level=True,
        )

    maintenance = settings.model_copy(update={"postgres_db": "postgres"})
    admin_engine = build_engine(maintenance)
    # CREATE DATABASE cannot run inside a transaction block.
    async with admin_engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        await connection.execute(text(f'CREATE DATABASE "{_TEST_DB}"'))
    await admin_engine.dispose()

    # In a worker thread, deliberately. alembic/env.py drives the async
    # engine with asyncio.run(), and asyncio.run() refuses to start inside
    # an already-running loop — which this session-scoped async fixture is.
    # A thread gives the migration its own loop.
    await asyncio.to_thread(_run_migrations, settings)

    yield settings

    admin_engine = build_engine(maintenance)
    async with admin_engine.connect() as connection:
        await connection.execution_options(isolation_level="AUTOCOMMIT")
        # Terminate stragglers, or DROP DATABASE blocks on an open session.
        await connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :db AND pid <> pg_backend_pid()"
            ),
            {"db": _TEST_DB},
        )
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{_TEST_DB}"'))
    await admin_engine.dispose()


def _run_migrations(settings: Settings) -> None:
    """Apply Alembic migrations to the throwaway database.

    The real migrations, not ``metadata.create_all``. Partitioning, the
    audit triggers and the privilege grants exist only in the migration,
    and they are precisely what these tests are here to exercise — so a
    schema built any other way would test the wrong thing.

    Blocking by design: the caller runs it on a thread, because
    ``alembic/env.py`` opens its own event loop.
    """
    from alembic.config import Config

    from alembic import command
    from src.constants import BACKEND_ROOT

    config = Config(str(BACKEND_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_ROOT / "alembic"))
    # The async DSN — env.py now drives Alembic through asyncpg.
    config.set_main_option("sqlalchemy.url", settings.database_url)
    # env.py reads settings through get_settings(); point it at this database.
    os.environ["POSTGRES_DB"] = settings.postgres_db
    os.environ["POSTGRES_USER"] = settings.postgres_user
    os.environ["POSTGRES_PASSWORD"] = settings.postgres_password
    os.environ["POSTGRES_HOST"] = settings.postgres_host
    os.environ["POSTGRES_PORT"] = str(settings.postgres_port)
    from src.config import get_settings

    get_settings.cache_clear()
    command.upgrade(config, "head")


@pytest_asyncio.fixture(loop_scope="session")
async def session(db_settings: Settings) -> AsyncIterator[AsyncSession]:
    """A session per test, rolled back at the end.

    Rollback rather than truncation: it is faster, and it keeps each test
    independent without a cleanup step that could itself fail and leave
    rows behind.

    The audit log is the documented exception — its sequence is a real
    PostgreSQL sequence and does not roll back — so tests that count audit
    rows read relative positions, never absolute ones.
    """
    engine = build_engine(db_settings)
    factory = build_session_factory(engine)
    async with factory() as test_session:
        yield test_session
        await test_session.rollback()
    await engine.dispose()


@pytest_asyncio.fixture(loop_scope="session")
async def redis_client(db_settings: Settings):
    from src.common.cache import build_redis

    client = build_redis(db_settings)
    try:
        await client.ping()
    except Exception:
        pytest.skip("Redis is not reachable; set REDIS_* to run these tests")
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()
