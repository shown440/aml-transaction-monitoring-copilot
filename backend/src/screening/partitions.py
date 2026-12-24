"""Keeping the transaction partition calendar ahead of the data.

Why this module exists
----------------------
``transactions`` is ``RANGE`` partitioned by month. The initial migration
pre-creates twenty-four months back and eighteen forward and ships a
helper, ``create_transaction_partition(date)``, so the calendar can be
extended without a migration — and then nothing called it. A partition
calendar that nobody extends is a dated bomb: eighteen months after
deployment the newest partition expires, and from that moment every
insert whose ``occurred_at`` falls past it lands in the ``DEFAULT``
partition.

**Why the default partition is not a safety net.** It stops the insert
from failing, which is the one thing that makes the failure quiet. Rows in
it are outside every monthly bound, so they are invisible to partition
pruning: a query that should have touched one month scans the default
partition in full, and the table that was partitioned for performance
starts behaving like the unpartitioned one it replaced. Worse, attaching
the correct partition later *fails* while overlapping rows sit in the
default, so the longer nobody notices, the harder the repair.

What this does about it
-----------------------
Three things, deliberately small:

* **Extends the calendar**, idempotently, from the current month to the
  configured horizon. The work is the migration's own plpgsql helper, so
  the bound arithmetic — including the UTC pinning of each boundary —
  lives in exactly one place and cannot drift between a migration and a
  job.
* **Measures the runway**, in months, so "we have four months left"
  becomes a number on a dashboard rather than a discovery.
* **Counts the default partition**, because a non-empty default partition
  is the symptom that the calendar already ran short.

The job runs daily and does nothing on all but one day a month. That is
the correct cost: the alternative is a cron entry a human has to remember
to add, and a calendar whose expiry is eighteen months away is exactly the
kind of thing that is forgotten.

Why the names are parsed rather than the bounds
-----------------------------------------------
A partition's bounds can be read back from ``pg_get_expr(relpartbound)``,
but only as the text PostgreSQL chooses to render them, which is a parsing
problem that changes between versions. The names are ours — the helper
builds ``transactions_YYYY_MM`` from the month it was given — so reading
the calendar off the names is reading our own data in our own format. The
one thing that must stay true is that the helper and the pattern here
agree, which the tests assert directly.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from src.common.clock import ensure_utc
from src.common.logging import get_logger

__all__ = ["PartitionCalendar", "PartitionMaintenance"]

log = get_logger(__name__)

#: ``transactions_2026_07``. Anchored so ``transactions_default`` — which
#: inherits from the same parent — can never be read as a month.
_MONTHLY_PARTITION = re.compile(r"^transactions_(\d{4})_(\d{2})$")

#: Rows that landed outside every declared month.
DEFAULT_PARTITION: str = "transactions_default"


def _months_between(earlier: date, later: date) -> int:
    """Whole months from ``earlier`` to ``later``, which may be negative."""
    return (later.year - earlier.year) * 12 + (later.month - earlier.month)


@dataclass(frozen=True, slots=True)
class PartitionCalendar:
    """The state of the calendar at one instant."""

    #: Monthly partitions that exist, excluding the default.
    monthly_partitions: int
    #: Months of runway: how many whole months past the current one are
    #: already covered. Zero means the current month is the last one, and
    #: the next month's first insert goes to the default partition.
    months_ahead: int
    #: The first month with no partition, or ``None`` when the table is
    #: not partitioned as expected.
    first_uncovered_month: date | None
    #: Rows sitting in the default partition. Any non-zero value is a
    #: finding, not a statistic.
    default_partition_rows: int


class PartitionMaintenance:
    """Reads and extends the transaction partition calendar.

    Given a session rather than an engine: it is called from a background
    job that already owns one, and from the metrics repository that owns
    another. Nothing here opens its own connection.
    """

    def __init__(self, session: AsyncSession, *, schema: str) -> None:
        self._session = session
        # Interpolated into DDL, where a bind parameter is not allowed.
        # It comes from settings, never from a request, and is quoted so a
        # schema name needing quotes still works.
        self._schema = schema

    # ── Reading ──────────────────────────────────────────────────────

    async def _monthly_partitions(self) -> list[date]:
        """The first day of every month that has a partition, sorted."""
        rows = await self._session.execute(
            text(
                """
                SELECT child.relname AS name
                FROM pg_inherits
                JOIN pg_class  AS child  ON child.oid  = pg_inherits.inhrelid
                JOIN pg_class  AS parent ON parent.oid = pg_inherits.inhparent
                JOIN pg_namespace AS ns  ON ns.oid     = parent.relnamespace
                WHERE parent.relname = 'transactions' AND ns.nspname = :schema
                """
            ),
            {"schema": self._schema},
        )
        months: list[date] = []
        for row in rows:
            match = _MONTHLY_PARTITION.match(row.name)
            if match is not None:
                months.append(date(int(match.group(1)), int(match.group(2)), 1))
        return sorted(months)

    async def default_partition_rows(self) -> int:
        """How many rows missed the calendar.

        ``count(*)`` rather than the planner's estimate. The number is
        expected to be zero, the table is expected to be empty, and an
        estimate that reads 0 on a table holding 40 rows would hide
        exactly the condition this exists to surface.
        """
        value = await self._session.scalar(
            text(f'SELECT count(*) FROM "{self._schema}".{DEFAULT_PARTITION}')  # noqa: S608
        )
        return int(value or 0)

    async def calendar(self, *, as_of: datetime) -> PartitionCalendar:
        """The calendar's state, for a metric or an operator."""
        current_month = ensure_utc(as_of).date().replace(day=1)
        months = await self._monthly_partitions()
        rows = await self.default_partition_rows()

        if not months:
            return PartitionCalendar(
                monthly_partitions=0,
                months_ahead=0,
                first_uncovered_month=current_month,
                default_partition_rows=rows,
            )

        # Contiguity matters, not the maximum. A calendar with a hole in
        # the middle and a partition two years out has no runway at all:
        # the first insert into the gap is the one that fails.
        covered = set(months)
        probe = current_month
        while probe in covered:
            probe = _next_month(probe)

        return PartitionCalendar(
            monthly_partitions=len(months),
            months_ahead=max(_months_between(current_month, probe) - 1, 0),
            first_uncovered_month=probe,
            default_partition_rows=rows,
        )

    # ── Extending ────────────────────────────────────────────────────

    async def ensure_calendar(self, *, as_of: datetime, months_ahead: int) -> list[str]:
        """Create every missing month from now to the horizon.

        :returns: the names created, newest last. Empty on the many days
            when there is nothing to do, which is what the job logs.

        The helper function is ``CREATE TABLE ... IF NOT EXISTS`` in
        spirit — it checks ``pg_class`` first — so calling it for a month
        that already exists is free and safe. That is what makes this
        runnable daily and re-runnable after a failure.
        """
        current_month = ensure_utc(as_of).date().replace(day=1)
        existing = set(await self._monthly_partitions())

        wanted: list[date] = []
        probe = current_month
        for _ in range(months_ahead + 1):
            wanted.append(probe)
            probe = _next_month(probe)

        created: list[str] = []
        for month in wanted:
            if month in existing:
                continue
            await self._session.execute(
                text(f'SELECT "{self._schema}".create_transaction_partition(:month)'),
                {"month": month},
            )
            created.append(f"transactions_{month:%Y_%m}")

        if created:
            log.info(
                "transaction partitions created",
                created=created,
                months_ahead=months_ahead,
            )
        return created


def _next_month(month: date) -> date:
    return date(month.year + (month.month // 12), month.month % 12 + 1, 1)
