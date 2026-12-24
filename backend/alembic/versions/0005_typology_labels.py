"""Add the typology labels the new detection rules need.

Three labels, added together and deliberately ahead of the rules that
use them: ``pep_exposure`` for R008, ``sanctions_match`` for watchlist
name screening and ``layering_network`` for counterparty-network
detection.

Why this revision does nothing else
-----------------------------------
PostgreSQL permits ``ALTER TYPE ... ADD VALUE`` inside a transaction from
version 12, but it refuses to *use* the new label until that transaction
commits. Seeding a rule that carries one of these typologies therefore
cannot happen here — it happens in the next revision, and Alembic is
configured with ``transaction_per_migration`` so the two never share a
transaction.

``IF NOT EXISTS`` because a label may already be present on a database
that was created from the current ORM metadata rather than migrated, and
a migration that fails on a correct database is a migration nobody trusts
to run.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from alembic import op

from src.config import get_settings

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Label → the rule that will read it. Kept here so the reason a label
#: exists is visible from the migration that introduced it.
NEW_TYPOLOGIES: tuple[tuple[str, str], ...] = (
    ("pep_exposure", "R008 — material cash activity by a politically exposed person"),
    ("sanctions_match", "watchlist name screening"),
    ("layering_network", "counterparty-network layering detection"),
)


def upgrade() -> None:
    for label, _reason in NEW_TYPOLOGIES:
        op.execute(f"""ALTER TYPE "{SCHEMA}".typology ADD VALUE IF NOT EXISTS '{label}'""")


def downgrade() -> None:
    """No-op, and that is the honest answer.

    PostgreSQL cannot remove a value from an enum. Doing it properly means
    recreating the type and rewriting every column that uses it — on
    ``alerts`` and ``narratives``, both of which hold history — and any
    row already carrying one of these labels would have to be destroyed or
    rewritten to something untrue. A downgrade that silently falsifies an
    alert's typology is worse than a downgrade that declines to act, so
    the labels stay. They are inert until a rule emits one.
    """
