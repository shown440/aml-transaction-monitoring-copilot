"""Refuse ``TRUNCATE`` on the audit tables, not only ``UPDATE`` and ``DELETE``.

What was wrong
--------------
``audit_log`` and ``audit_checkpoints`` were described as append-only and
enforced that with two row-level triggers each — ``BEFORE UPDATE`` and
``BEFORE DELETE`` — plus a ``REVOKE`` of ``UPDATE, DELETE, TRUNCATE``.

``TRUNCATE`` fires neither trigger. It is not a row-level operation, so a
``FOR EACH ROW`` trigger never sees it, and the privilege it needs belongs
to the table's owner, which the application role is. The ``REVOKE`` in
revision 0001 says as much in its own comment: a role cannot revoke its
own privileges, and the statement is allowed to fail with a notice.

The result was that one statement erased the entire audit trail with no
error, no trigger, and nothing in the table left to show that it had
happened. It was found by running it against the live database rather than
by a test — the suite exercised ``UPDATE`` and ``DELETE``, which were the
two paths already guarded.

Why a second function
---------------------
A statement-level trigger has no ``OLD`` or ``NEW`` record, so
``forbid_audit_mutation`` cannot be reused: it reports ``OLD.sequence``,
which would raise a missing-field error instead of the message a DBA needs
to read. This one names the table and the operation, which is all the
context a ``TRUNCATE`` has.

Both audit tables get the guard. A checkpoint set an attacker can empty
pins nothing: they would rewrite the chain, truncate the checkpoints that
disagree, and everything that remained would verify. Exported checkpoints
held outside the database are what make that visible, and this trigger is
what makes it hard.

What this does not do
---------------------
``DROP TABLE``, ``ALTER TABLE ... DETACH``, and dropping the trigger itself
all remain available to whoever holds the table. No trigger defends against
its own removal. That is why the head is signed with a key the database
never holds — a schema-level attack is detectable from outside, which is
the layer this one cannot reach.
"""

from __future__ import annotations

from alembic import op

from src.config import get_settings

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: Every table that claims to be append-only.
GUARDED_TABLES = ("audit_log", "audit_checkpoints")


def upgrade() -> None:
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{SCHEMA}".forbid_audit_truncate()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION
                '% is append-only: TRUNCATE is not permitted', TG_TABLE_NAME
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    for table in GUARDED_TABLES:
        # FOR EACH STATEMENT is not a preference here: PostgreSQL rejects a
        # row-level trigger on TRUNCATE outright, which is the reason the
        # operation slipped past two row-level guards in the first place.
        op.execute(
            f"""
            CREATE TRIGGER trg_{table}_no_truncate
            BEFORE TRUNCATE ON "{SCHEMA}".{table}
            FOR EACH STATEMENT EXECUTE FUNCTION "{SCHEMA}".forbid_audit_truncate()
            """
        )


def downgrade() -> None:
    for table in GUARDED_TABLES:
        op.execute(f'DROP TRIGGER IF EXISTS trg_{table}_no_truncate ON "{SCHEMA}".{table}')
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".forbid_audit_truncate()')
