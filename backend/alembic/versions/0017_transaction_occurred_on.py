"""Give ``transactions`` an indexed UTC day column, online.

What this migration is for
--------------------------
R005's learned baseline asks one question of the transaction table, once
per screening run: *how many transactions did each of these accounts have
on each day?* Expressed over ``occurred_at`` that question is
``GROUP BY (timezone('UTC', occurred_at))::date``, which no index can
serve — every run reads the rows and recomputes the cast. A stored
``occurred_on DATE``, indexed next to ``account_no``, turns the same
question into an index range scan per account.

Why it is written the way it is
-------------------------------
``transactions`` is ``RANGE`` partitioned by month and is the one table in
this schema that will be large. Every step below is chosen so the
migration can run against a live database without taking a lock that
stops ingest:

1. **The column is added without a default.** Since PostgreSQL 11 that is
   a catalogue change and nothing more — no table rewrite, no long
   ``ACCESS EXCLUSIVE`` hold. Adding ``DEFAULT (...)`` or ``NOT NULL`` in
   the same statement is what would rewrite every partition.

2. **A row trigger fills it before the backfill starts.** Order matters:
   with the trigger in place first, any row inserted *while* the backfill
   runs already carries its day, so the backfill only has to deal with
   rows that existed when it began. Defined on the partitioned parent,
   which PostgreSQL propagates to every partition — including partitions
   the maintenance job creates later, which is what keeps this correct
   without the job knowing anything about it.

3. **The backfill is batched and committed per batch.** One
   ``UPDATE`` over the whole table would hold a transaction open for the
   length of the backfill, bloat every partition at once and block
   ``VACUUM`` throughout. Batching by ``ctid`` is the standard way to
   walk a heap in bounded pieces; the loop runs outside the migration's
   transaction via ``autocommit_block`` so each batch is durable on its
   own and an interrupted migration resumes rather than restarting.

4. **``NOT NULL`` arrives as a validated CHECK, not as ``SET NOT NULL``.**
   ``SET NOT NULL`` scans the whole table under ``ACCESS EXCLUSIVE``.
   ``ADD CONSTRAINT ... NOT VALID`` takes that lock for a moment and
   enforces the rule on new rows immediately; ``VALIDATE CONSTRAINT``
   then does the scan under ``SHARE UPDATE EXCLUSIVE``, which readers and
   writers both tolerate. The end state is the same guarantee.

5. **The index is built per partition with ``CONCURRENTLY``, then
   attached.** ``CREATE INDEX`` on a partitioned parent locks every
   partition for the whole build and cannot be concurrent. The online
   form is: create the parent index ``ON ONLY`` (it is born invalid and
   indexes nothing), build each partition's index ``CONCURRENTLY``, then
   ``ATTACH`` them. PostgreSQL marks the parent index valid by itself
   once every partition is covered — and any partition created after this
   automatically gets its own copy, because that is what attaching to a
   partitioned index means.

What this migration deliberately does not do
--------------------------------------------
It does not rename anything. The expand-and-contract pattern for an
online rename is real and worth knowing, but inventing a rename to
demonstrate it would leave a pointless column name behind in a financial
schema forever. The harder half of that discipline — changing a large,
live, partitioned table without an outage — is what is exercised here,
for a column the system actually needs.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Rows per backfill batch.
#:
#: Large enough that the loop is not dominated by round trips, small
#: enough that one batch is a short transaction on any hardware. The
#: number is a judgement, not a measurement, and it is the one knob worth
#: changing if this is ever run against a table of hundreds of millions.
BATCH_SIZE = 20_000

TRIGGER_FUNCTION = f'"{SCHEMA}".set_transaction_occurred_on'
PARENT_INDEX = "ix_transactions_account_day"


def _monthly_partitions() -> list[str]:
    """Every partition of ``transactions``, the default one included.

    Read from the catalogue rather than generated from a date range: the
    migration must cover exactly the partitions that exist, including any
    the maintenance job added since deployment and the ``DEFAULT``
    partition, which holds rows too and would otherwise be left without
    an index.
    """
    rows = op.get_bind().execute(
        sa.text(
            """
        SELECT child.relname
        FROM pg_inherits
        JOIN pg_class AS child  ON child.oid  = pg_inherits.inhrelid
        JOIN pg_class AS parent ON parent.oid = pg_inherits.inhparent
        JOIN pg_namespace AS ns ON ns.oid     = parent.relnamespace
        WHERE parent.relname = 'transactions' AND ns.nspname = :schema
        ORDER BY child.relname
            """
        ),
        {"schema": SCHEMA},
    )
    return [row[0] for row in rows]


def upgrade() -> None:
    # ── 1. The column: a catalogue change, nothing more ──
    op.execute(f'ALTER TABLE "{SCHEMA}".transactions ADD COLUMN occurred_on DATE')
    op.execute(
        f"""
        COMMENT ON COLUMN "{SCHEMA}".transactions.occurred_on IS
        'UTC calendar day of occurred_at. Maintained by a trigger; never written by the application.'
        """
    )

    # ── 2. The trigger, before anything is backfilled ──
    #
    # The expression is the SQL spelling of ``src.common.clock.day_bucket``.
    # If the two ever disagreed, a rule would compare a day against a
    # baseline drawn from different twenty-four hours.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION {TRIGGER_FUNCTION}()
        RETURNS trigger AS $$
        BEGIN
            NEW.occurred_on := (NEW.occurred_at AT TIME ZONE 'UTC')::date;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql
        """
    )
    # Derived, never supplied: the trigger overwrites whatever arrives,
    # on UPDATE as well as INSERT, so the column cannot drift out of step
    # with the timestamp it describes even if a future caller sets it.
    op.execute(
        f"""
        CREATE TRIGGER trg_transactions_occurred_on
        BEFORE INSERT OR UPDATE OF occurred_at ON "{SCHEMA}".transactions
        FOR EACH ROW EXECUTE FUNCTION {TRIGGER_FUNCTION}()
        """
    )

    # ── 3. The backfill, in committed batches ──
    partitions = _monthly_partitions()
    with op.get_context().autocommit_block():
        connection = op.get_bind()
        for partition in partitions:
            while True:
                result = connection.exec_driver_sql(
                    f"""
                    UPDATE "{SCHEMA}".{partition}
                    SET occurred_on = (occurred_at AT TIME ZONE 'UTC')::date
                    WHERE ctid = ANY (ARRAY(
                        SELECT ctid FROM "{SCHEMA}".{partition}
                        WHERE occurred_on IS NULL
                        LIMIT {BATCH_SIZE}
                    ))
                    """
                )
                if not result.rowcount:
                    break

    # ── 4. NOT NULL, without the full-table exclusive lock ──
    op.execute(
        f"""
        ALTER TABLE "{SCHEMA}".transactions
        ADD CONSTRAINT ck_transactions_occurred_on
        CHECK (occurred_on IS NOT NULL) NOT VALID
        """
    )
    op.execute(
        f'ALTER TABLE "{SCHEMA}".transactions VALIDATE CONSTRAINT ck_transactions_occurred_on'
    )

    # ── 5. The index, built per partition and attached ──
    #
    # ``(account_no, occurred_on)`` in that order: every caller asks about
    # a set of accounts over a window, so the account is the equality
    # column and the day is the range. Reversed, each account's days would
    # be scattered across the index.
    op.execute(
        f'CREATE INDEX {PARENT_INDEX} ON ONLY "{SCHEMA}".transactions (account_no, occurred_on)'
    )
    with op.get_context().autocommit_block():
        connection = op.get_bind()
        for partition in partitions:
            child_index = f"ix_{partition}_account_day"
            connection.exec_driver_sql(
                f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {child_index} "
                f'ON "{SCHEMA}".{partition} (account_no, occurred_on)'
            )
            connection.exec_driver_sql(
                f'ALTER INDEX "{SCHEMA}".{PARENT_INDEX} ATTACH PARTITION "{SCHEMA}".{child_index}'
            )


def downgrade() -> None:
    # Dropping the parent index drops every attached partition index with
    # it; detaching them first would leave orphans behind.
    op.execute(f'DROP INDEX IF EXISTS "{SCHEMA}".{PARENT_INDEX}')
    op.execute(
        f'ALTER TABLE "{SCHEMA}".transactions DROP CONSTRAINT IF EXISTS ck_transactions_occurred_on'
    )
    op.execute(f'DROP TRIGGER IF EXISTS trg_transactions_occurred_on ON "{SCHEMA}".transactions')
    op.execute(f"DROP FUNCTION IF EXISTS {TRIGGER_FUNCTION}()")
    op.execute(f'ALTER TABLE "{SCHEMA}".transactions DROP COLUMN IF EXISTS occurred_on')
