"""Alembic environment.

The database URL comes from the application's own validated settings, not
from ``alembic.ini``. One source of truth means a migration can never run
against a different database than the service — a mistake that is easy to
make and expensive to discover.

Migrations run on **asyncpg**, the same driver the application uses
-----------------------------------------------------------------
Alembic's migration context is synchronous, so the usual shortcut is to
point it at a second, blocking driver (``psycopg2``). That works, and it
costs a second PostgreSQL driver in the image and a second dependency to
keep patched — and if it is ever missing, ``alembic upgrade head`` fails
at container start with a bare ``ModuleNotFoundError`` and the whole stack
refuses to come up.

So instead the async engine is opened here and handed to Alembic through
``connection.run_sync()``, which is the documented asyncio pattern. One
driver, one dependency, and the migration path exercises the same
connection stack as the application.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, pool, text
from sqlalchemy.ext.asyncio import async_engine_from_config

from src.config import get_settings
from src.database import Base

# Every domain's ORM module is imported for its side effect: a model that
# is never imported is invisible to Base.metadata, and autogenerate would
# then propose dropping its table. The old single aggregator module is
# gone with the domain split, so the imports are listed explicitly — one
# line per domain, which is also the shortest readable inventory of what
# the schema contains.
from src.alerts import filing_models as _alerts_filing_models  # noqa: F401
from src.alerts import models as _alerts_models  # noqa: F401
from src.audit import models as _audit_models  # noqa: F401
from src.filing import models as _filing_models  # noqa: F401
from src.auth import models as _auth_models  # noqa: F401
from src.screening import models as _screening_models  # noqa: F401
from src.screening import rule_models as _screening_rule_models  # noqa: F401
from src.watchlist import models as _watchlist_models  # noqa: F401
from src.casework import models as _casework_models  # noqa: F401
from src.notifications import models as _notification_models  # noqa: F401
from src.tuning import models as _tuning_models  # noqa: F401

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
# The async DSN, deliberately: see the module docstring.
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def include_object(obj: object, name: str, type_: str, reflected: bool, compare_to: object) -> bool:
    """Keep autogenerate away from objects it would get wrong.

    Monthly partitions of ``transactions`` are created by a function, not
    declared in the ORM. Autogenerate sees them as unknown tables and
    proposes dropping them — which would delete transaction history. They
    are excluded explicitly.
    """
    return not (type_ == "table" and name.startswith("transactions_"))


def _configure(connection: Connection | None = None) -> None:
    """Shared Alembic context configuration for both modes."""
    context.configure(
        connection=connection,
        url=None if connection is not None else settings.database_url,
        target_metadata=target_metadata,
        include_schemas=True,
        include_object=include_object,
        version_table_schema=settings.postgres_schema,
        # Detect column type and server-default changes, not just added and
        # dropped columns. A NUMERIC silently becoming a FLOAT is exactly
        # the drift this project cannot tolerate.
        compare_type=True,
        compare_server_default=True,
        # One transaction per revision, not one for the whole upgrade.
        #
        # Required, not stylistic: PostgreSQL refuses to *use* an enum
        # label in the same transaction that added it. A revision that
        # adds a typology and a later one that seeds a rule carrying it
        # would fail when applied together — and "works on an empty
        # database, fails on a deployed one" is the worst shape a
        # migration bug can take. Each revision now commits on its own,
        # so a failure leaves the revisions before it applied and the
        # version table honest about where the chain stopped.
        transaction_per_migration=True,
        literal_binds=connection is None,
        dialect_opts={"paramstyle": "named"} if connection is None else {},
    )


def run_migrations_offline() -> None:
    """Emit SQL to stdout instead of applying it.

    Useful where a DBA must review and apply changes by hand, which is the
    normal change process in a bank.
    """
    _configure()
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Run the migrations on an already-open, synchronous-facing connection.

    Called through ``run_sync``, so ``connection`` is the sync-style facade
    SQLAlchemy exposes over the async connection. Alembic cannot tell the
    difference, which is the point.
    """
    # The schema must exist before Alembic writes its version table into
    # it, so this runs ahead of configure().
    connection.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{settings.postgres_schema}"'))
    connection.commit()

    _configure(connection)
    with context.begin_transaction():
        connection.execute(text(f'SET search_path TO "{settings.postgres_schema}", public'))
        context.run_migrations()


async def run_migrations_online() -> None:
    """Open the async engine and drive Alembic through it."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        # NullPool: a migration is a single short-lived unit of work, and a
        # pool left open would keep the process alive after it finishes.
        poolclass=pool.NullPool,
        connect_args={
            # Server-side prepared statements break through transaction
            # pooling proxies such as PgBouncer, which a deployment may put
            # in front of this service without telling the application.
            "statement_cache_size": 0,
            "server_settings": {"application_name": "aml-copilot-migrate"},
        },
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
