"""Signed checkpoints over the audit chain's head.

Why a second table rather than columns on ``audit_log``
-------------------------------------------------------
A checkpoint is a statement *about* the chain, made at a different
cadence and by a different actor — a scheduled job, not a request. Hanging
it off the chain rows would mean a nullable signature column on every
audit entry, almost all of them empty, and an index to find the few that
are not.

Why there is no foreign key to ``audit_log``
--------------------------------------------
``head_sequence`` names the row this checkpoint pins, and deliberately
does not reference it. A foreign key would be a promise that the audit row
still exists, and the one case a checkpoint has to remain meaningful in is
precisely the case where that row was altered or deleted. A constraint
that prevented the table from describing the attack would be a constraint
working against its own table's purpose.

Why the same three layers as ``audit_log``
-------------------------------------------
Triggers that refuse ``UPDATE`` and ``DELETE``, plus a ``REVOKE`` from the
application role. A checkpoint an attacker can quietly delete pins
nothing: they would rewrite the chain, drop the checkpoints that disagree,
and the remaining ones would all verify. The gap left by a deleted
checkpoint is visible only because the rest are exportable and copies live
outside this database — which is why the export endpoint is part of this
feature rather than a convenience on top of it.

Why the new audit label is added here
-------------------------------------
``ALTER TYPE ... ADD VALUE`` runs inside a transaction on PostgreSQL 12 and
later, but the new label cannot be *used* until that transaction commits.
Nothing in this revision writes an audit row, so adding the label beside
the table is safe — and it has to be added here, because the first thing
the checkpoint service does after this migration is record one.

The trigger function is its own, not ``forbid_audit_mutation``. That one
reports ``OLD.sequence``, a column this table does not have, so reusing it
would still block the write but with a confusing error about a missing
field instead of a clear statement about an append-only table.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from src.config import get_settings

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema


#: Recording that a checkpoint was signed is itself an auditable event —
#: which is deliberate: the next checkpoint covers the record that the
#: previous one was made, so a signing that was quietly skipped leaves a
#: hole the chain itself describes.
NEW_AUDIT_ACTIONS = ("audit_checkpoint_signed",)


def upgrade() -> None:
    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    op.create_table(
        "audit_checkpoints",
        sa.Column(
            "id",
            sa.String(length=36),
            server_default=sa.text("gen_random_uuid()::text"),
            nullable=False,
        ),
        sa.Column("head_sequence", sa.BigInteger(), nullable=False),
        sa.Column("chain_head_hash", sa.String(length=64), nullable=False),
        sa.Column("signed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("environment", sa.String(length=32), nullable=False),
        sa.Column("algorithm", sa.String(length=32), nullable=False),
        sa.Column("signature", sa.String(length=128), nullable=False),
        sa.Column("public_key_fingerprint", sa.String(length=32), nullable=False),
        sa.Column("public_key_pem", sa.String(length=256), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_checkpoints"),
        sa.CheckConstraint(
            "char_length(chain_head_hash) = 64", name="ck_audit_checkpoints_head_hash_is_sha256"
        ),
        sa.CheckConstraint("head_sequence > 0", name="ck_audit_checkpoints_head_sequence_positive"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_audit_checkpoints_signed_at",
        "audit_checkpoints",
        ["signed_at"],
        schema=SCHEMA,
    )

    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{SCHEMA}".forbid_checkpoint_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION
                'audit_checkpoints is append-only: % on checkpoint % is not permitted',
                TG_OP, COALESCE(OLD.id, NEW.id)
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_audit_checkpoints_no_update
        BEFORE UPDATE ON "{SCHEMA}".audit_checkpoints
        FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".forbid_checkpoint_mutation()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_audit_checkpoints_no_delete
        BEFORE DELETE ON "{SCHEMA}".audit_checkpoints
        FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".forbid_checkpoint_mutation()
        """
    )
    op.execute(f'REVOKE UPDATE, DELETE, TRUNCATE ON "{SCHEMA}".audit_checkpoints FROM PUBLIC')
    op.execute(
        f"""
        DO $$ BEGIN
            EXECUTE format(
                'REVOKE UPDATE, DELETE, TRUNCATE ON "{SCHEMA}".audit_checkpoints FROM %I',
                current_user
            );
        EXCEPTION WHEN OTHERS THEN
            -- A superuser cannot revoke its own privileges; expected in
            -- local development and harmless.
            RAISE NOTICE 'could not revoke audit_checkpoints write privileges from %',
                current_user;
        END $$
        """
    )


def downgrade() -> None:
    op.execute(
        f'DROP TRIGGER IF EXISTS trg_audit_checkpoints_no_update ON "{SCHEMA}".audit_checkpoints'
    )
    op.execute(
        f'DROP TRIGGER IF EXISTS trg_audit_checkpoints_no_delete ON "{SCHEMA}".audit_checkpoints'
    )
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".forbid_checkpoint_mutation() CASCADE')
    op.drop_index("ix_audit_checkpoints_signed_at", table_name="audit_checkpoints", schema=SCHEMA)
    op.drop_table("audit_checkpoints", schema=SCHEMA)
