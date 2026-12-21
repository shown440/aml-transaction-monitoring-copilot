"""Declarative base, naming conventions and shared column types.

The naming convention is the load-bearing part. Without one, PostgreSQL
invents constraint names and Alembic autogenerates migrations that cannot
drop what a previous migration created — the downgrade path quietly rots.
Fixing the pattern here means every index and constraint has a
deterministic name in every environment.

The money type is the other. ``NUMERIC(20, 2)`` with a ``Decimal`` Python
side, never ``Float``. A ``DOUBLE PRECISION`` column holding a reporting
threshold is a latent compliance defect, so the type system forbids it
rather than relying on reviewers to notice.
"""

from __future__ import annotations

from asyncio import shield
from collections.abc import AsyncIterator
from contextlib import suppress
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from sqlalchemy import DateTime, MetaData, Numeric, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.pool import NullPool

from src.common.logging import get_logger
from src.config import Settings
from src.constants import HASH_HEX_LENGTH, MONEY_PRECISION, MONEY_SCALE

#: Deterministic constraint names. ``ix`` / ``uq`` / ``ck`` / ``fk`` / ``pk``
#: prefixes make a failing constraint self-describing in a log line.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base for every ORM model.

    The schema is namespaced (``aml_core``) rather than living in
    ``public``. That keeps application tables separate from extensions and
    from any reporting views a BI tool might add, and it makes a
    least-privilege grant expressible in one statement.
    """

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    type_annotation_map = {
        Decimal: Numeric(MONEY_PRECISION, MONEY_SCALE),
        dict[str, Any]: JSONB,
        datetime: DateTime(timezone=True),
    }

    def __repr__(self) -> str:
        identity = getattr(self, "id", None) or getattr(self, "pk", None)
        return f"<{type(self).__name__} {identity}>"


# ── Reusable column annotations ──────────────────────────────────────

#: Monetary amount. ``NUMERIC(20, 2)`` ⇄ ``Decimal``, exact at every step.
MoneyColumn = Annotated[Decimal, mapped_column(Numeric(MONEY_PRECISION, MONEY_SCALE))]

#: Timezone-aware instant. ``TIMESTAMPTZ``, stored in UTC.
#:
#: Not ``TIMESTAMP``: a naive column makes a 48-hour structuring window
#: ambiguous across a server move or a DST boundary, which is a detection
#: bug rather than a formatting one.
TimestampColumn = Annotated[datetime, mapped_column(DateTime(timezone=True))]

#: SHA-256 digest as fixed-width hex — audit chain and evidence hashes.
HashColumn = Annotated[str, mapped_column(String(HASH_HEX_LENGTH))]

#: Structured evidence and audit payloads. ``JSONB``, not ``JSON``: it is
#: binary-stored, deduplicates keys, and supports GIN indexing, so
#: "find every alert whose evidence mentions this branch" stays answerable.
JsonbColumn = Annotated[dict[str, Any], mapped_column(JSONB)]


class TimestampMixin:
    """``created_at`` / ``updated_at``, maintained by the database.

    Defaults are server-side (``now()``), not Python-side. Two reasons:
    a bulk ``INSERT ... SELECT`` that bypasses the ORM still gets correct
    timestamps, and every row is stamped by one clock — the database's —
    rather than by whichever application container happened to serve the
    request and whatever drift its host carries.
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


def uuid_pk() -> Mapped[str]:
    """Primary key column: a server-generated UUID.

    ``gen_random_uuid()`` from pgcrypto, generated in the database so a
    row inserted by a migration or a psql session gets a valid key without
    the application being in the loop.

    UUID rather than ``BIGSERIAL`` for the surface entities: an alert id in
    a URL should not disclose how many alerts the institution has raised,
    and it lets records merge across environments without key collisions.
    The audit log is the deliberate exception — it needs a monotonic
    sequence, so it keeps a ``BIGSERIAL``.
    """
    return mapped_column(
        String(36),
        primary_key=True,
        server_default=text("gen_random_uuid()::text"),
    )


# ══════════════════════════════════════════════════════════════════════
#  Engine, session factory and the request-scoped session
#
#  Declarative base and connection management live together because they
#  are one concern: how this application talks to PostgreSQL. The skill's
#  root ``database.py`` is exactly that — shared metadata plus the engine
#  and session factory.
# ══════════════════════════════════════════════════════════════════════


log = get_logger(__name__)


def connect_args_for(settings: Settings, *, for_worker: bool = False) -> dict[str, Any]:
    """Driver-level connection arguments, separated so they are testable.

    These are the guard rails PostgreSQL enforces regardless of what the
    application code does, which makes them worth asserting on directly
    rather than inferring from engine internals.
    """
    return {
        "server_settings": {
            "application_name": "aml-copilot-worker" if for_worker else "aml-copilot-api",
            "statement_timeout": str(settings.db_statement_timeout_ms),
            # Fail fast on lock contention instead of blocking a request
            # thread behind someone else's long transaction.
            "lock_timeout": "5000",
            # Backstop for an abandoned transaction; see the setting's
            # comment in config.py. Application-side rollback covers the
            # paths the application controls — a process killed outright
            # controls nothing, so the server enforces this one.
            "idle_in_transaction_session_timeout": str(settings.db_idle_in_transaction_timeout_ms),
            "search_path": f"{settings.postgres_schema},public",
        },
        # Server-side prepared statements break through transaction-pooling
        # proxies such as PgBouncer, which a deployment may put in front of
        # this service without telling the application.
        "statement_cache_size": 0,
    }


def build_engine(settings: Settings, *, for_worker: bool = False) -> AsyncEngine:
    """Create the async engine.

    ``for_worker`` uses ``NullPool``. An arq worker forks processes, and a
    pooled connection inherited across a fork is shared by two processes
    that both believe they own it — which surfaces as corrupted result
    sets rather than as a clean error.
    """
    connect_args = connect_args_for(settings, for_worker=for_worker)

    if for_worker:
        return create_async_engine(
            settings.database_url,
            echo=settings.db_echo_sql,
            poolclass=NullPool,
            connect_args=connect_args,
        )

    return create_async_engine(
        settings.database_url,
        echo=settings.db_echo_sql,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_timeout=settings.db_pool_timeout_seconds,
        # Recycle before a load balancer or PostgreSQL idle timeout kills a
        # connection underneath us; the alternative is intermittent
        # "server closed the connection unexpectedly" on the first query.
        pool_recycle=settings.db_pool_recycle_seconds,
        pool_pre_ping=True,
        connect_args=connect_args,
    )


def build_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


async def session_scope(
    factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Request-scoped session: commit on success, roll back on failure.

    Used by the FastAPI dependency and by scripts, so a one-off job and an
    HTTP request share the same transaction semantics.
    """
    session = factory()
    try:
        yield session
        await session.commit()
    except SQLAlchemyError:
        await session.rollback()
        log.exception("database error, transaction rolled back")
        raise
    except Exception:
        # Also roll back on a domain error. A rejected state transition
        # must not leave the writes that preceded it in the same handler.
        await session.rollback()
        raise
    except BaseException:
        # Cancellation is the path that actually leaks. ``CancelledError``
        # derives from ``BaseException``, so a client that disconnects
        # mid-request skipped both branches above: nothing committed,
        # nothing rolled back, and the transaction stayed open on the
        # server holding its locks. One such backend blocked a migration
        # for a day in this project's own stack.
        #
        # The rollback is shielded because the task is already being
        # cancelled — an unshielded ``await`` here would be cancelled at
        # once and leave the transaction exactly as open as before.
        with suppress(Exception):
            await shield(session.rollback())
        raise
    finally:
        with suppress(Exception):
            await shield(session.close())


async def check_connectivity(engine: AsyncEngine) -> bool:
    """Readiness probe. Never raises, so a health endpoint cannot 500."""
    from sqlalchemy import text

    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
        return True
    except SQLAlchemyError as exc:
        log.error("database unreachable", error=str(exc)[:200])
        return False
