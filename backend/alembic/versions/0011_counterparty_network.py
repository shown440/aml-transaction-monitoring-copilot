"""Counterparty network: the edge column, its index and two enum labels.

What a graph needs that this schema did not have
------------------------------------------------
``transactions`` recorded the counterparty's *name* and *country* and
nothing that identifies the account on the other side. A name is not an
identity — two customers called "Mohammad Rahman" are not one node — so
network detection had nothing to build an edge from. This revision adds
``counterparty_account_no``, nullable, because most transactions have no
second account at all: a cash deposit has none, and an inbound wire often
carries a name with no resolvable account.

Why the index is partial
------------------------
Only the minority of rows that can form an edge are worth indexing. The
predicate keeps the index roughly the size of the transfer population
rather than the size of the table, on a partitioned table where that
difference is multiplied by the partition count.

The two enum labels
-------------------
``txn_type`` gained ``transfer_in`` and ``transfer_out``. The existing
``transfer`` label states no direction, and a transfer with no direction
cannot become an arrow on a graph — guessing one would put relationships
in a laundering diagram that nobody put there. The old label stays and
stays directionless; historical rows keep their meaning.

``typology`` gained ``circular_funds`` for R011. ``layering_network``,
which R010 uses, was added in revision ``0005``.

Why nothing is seeded here
--------------------------
``ALTER TYPE ... ADD VALUE`` may run inside a transaction, but PostgreSQL
refuses to *use* the new label until that transaction commits. The rules
that carry these typologies are therefore seeded in ``0012``, and
``alembic/env.py`` sets ``transaction_per_migration=True`` so the two
never share a transaction.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Enum type → the labels to add, with the reason each exists.
NEW_LABELS: tuple[tuple[str, str, str], ...] = (
    ("txn_type", "transfer_in", "an account-to-account credit with a stated direction"),
    ("txn_type", "transfer_out", "an account-to-account debit with a stated direction"),
    ("typology", "circular_funds", "R011 — funds returning through other accounts"),
)

INDEX_NAME = "ix_transactions_counterparty_account"


def upgrade() -> None:
    op.add_column(
        "transactions",
        sa.Column("counterparty_account_no", sa.String(length=64), nullable=True),
        schema=SCHEMA,
    )

    # Partial: cash rows and name-only wires carry no counterparty
    # account, and they are the bulk of the table.
    op.create_index(
        INDEX_NAME,
        "transactions",
        ["counterparty_account_no", "occurred_at"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("counterparty_account_no IS NOT NULL"),
    )

    for enum_name, label, _reason in NEW_LABELS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".{enum_name} ADD VALUE IF NOT EXISTS '{label}'""")


def downgrade() -> None:
    """Drop the column and the index. The enum labels stay.

    PostgreSQL cannot remove a value from an enum type without recreating
    it, and recreating ``txn_type`` means rewriting every row of a
    partitioned transactions table — on a downgrade, for two labels that
    are inert the moment nothing references them. Rows already carrying
    ``transfer_in`` would additionally have to be rewritten to something
    untrue, and a downgrade that falsifies a transaction's type is worse
    than one that declines to act.

    The column is a different matter: dropping it loses only the edges,
    and the rules that read them are removed by ``0012``'s downgrade
    first, so a downgraded database is consistent rather than carrying
    rules whose input no longer exists.
    """
    op.drop_index(INDEX_NAME, table_name="transactions", schema=SCHEMA)
    op.drop_column("transactions", "counterparty_account_no", schema=SCHEMA)
