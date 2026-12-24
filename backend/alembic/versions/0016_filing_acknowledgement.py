"""Regulator acknowledgement: one enum, three columns, one log table, two events, one audit label.

Why the regulator's side is not the filing's ``status``
-------------------------------------------------------
``filing_status`` ends at ``submitted`` and stays that way. It is the
**institution's** lifecycle, and the institution's part finishes when the
document leaves. What the regulator then says lives in ``ack_state``, and
the two must never be merged: ``filing_status = 'rejected'`` means the
compliance officer refused a draft that never reached anybody, while
``ack_state = 'rejected'`` means the regulator refused a filing that *was*
transmitted and the obligation is still unmet. One column covering both
would make "was this reported?" unanswerable.

Why three denormalised columns on ``filings``
---------------------------------------------
The log is the record; these are the index over it. Each one earns its
place by being what a list or an alert rule filters on:

* ``ack_state`` — the outstanding query is an index scan on this rather
  than a join against the log for every row;
* ``ack_due_at`` — the deadline, **stored** at submission from the SLA in
  force then, so changing ``FILING_ACK_SLA_DAYS`` does not retroactively
  make last month's filings late or on time;
* ``acknowledged_at`` — the regulator's own confirmation date, which is
  what correspondence quotes.

All three are nullable, and ``ack_state`` being ``NULL`` is meaningful: an
unsent filing is not awaiting anything, and defaulting a draft to
``awaiting`` would put every draft into the overdue query.

Why ``RESTRICT`` on the filing reference
-----------------------------------------
A response from the regulator outlives any wish to tidy up the filing it
refers to. ``CASCADE`` would let deleting a filing erase the record that
the regulator replied to it, which is the record an examiner asks for.

Why ``received_at`` and ``recorded_at`` are both stored
--------------------------------------------------------
The first is theirs, the second is ours. A letter dated the 3rd that
somebody logs on the 9th was received on the 3rd, so the SLA is measured
against ``received_at`` — and the gap between the two is itself worth
seeing, because a response logged three weeks late is a control weakness
of a different kind.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

FILINGS = "filings"
ACKS = "filing_acknowledgements"

ACK_ENUM = "filing_ack_state"

#: ``awaiting`` is a *starting* state rather than a response, which is why
#: the service refuses it as an input: logging it would be recording that
#: the regulator told us they had not replied.
ACK_LABELS: tuple[str, ...] = ("awaiting", "acknowledged", "queried", "rejected")

#: Two events, both about a filing that was already sent. The overdue one
#: is raised by a daily job rather than by a request, because nothing
#: happening is not an event any request can notice.
NEW_EVENTS: tuple[str, ...] = ("filing.regulator_rejected", "filing.acknowledgement_overdue")

#: One audit label with the state in the payload: "what did the regulator
#: say about this filing" is a question about a thread, and four labels
#: would make it four queries.
NEW_AUDIT_ACTIONS: tuple[str, ...] = ("filing_acknowledgement_recorded",)

#: Mirrors ``AcknowledgementService.MIN_NOTE_LENGTH``. A literal, because
#: a migration describes the schema as it was at this revision.
MIN_NOTE_LENGTH = 10


def upgrade() -> None:
    rendered = ", ".join(f"'{label}'" for label in ACK_LABELS)
    op.execute(
        f"""
        DO $$ BEGIN
            CREATE TYPE "{SCHEMA}".{ACK_ENUM} AS ENUM ({rendered});
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )

    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")
    for event in NEW_EVENTS:
        op.execute(
            f"""ALTER TYPE "{SCHEMA}".notification_event ADD VALUE IF NOT EXISTS '{event}'"""
        )

    ack_state = postgresql.ENUM(name=ACK_ENUM, schema=SCHEMA, create_type=False)
    op.add_column(FILINGS, sa.Column("ack_state", ack_state, nullable=True), schema=SCHEMA)
    op.add_column(
        FILINGS,
        sa.Column("ack_due_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )
    op.add_column(
        FILINGS,
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        schema=SCHEMA,
    )

    # Partial, because the rows that matter are a small and shrinking
    # subset: everything acknowledged is history the outstanding query
    # never reads, and indexing it would be paying to maintain an index of
    # exactly the rows nobody looks at.
    op.create_index(
        "ix_filings_outstanding_ack",
        FILINGS,
        ["ack_due_at"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("ack_state IN ('awaiting', 'queried')"),
    )

    # Backfill: filings already submitted are, by definition, awaiting a
    # response. The deadline is computed from each filing's own
    # submission date rather than from today, so an old filing is
    # correctly overdue the moment this migration lands instead of being
    # given a fresh five days it never had.
    op.execute(
        f"""
        UPDATE "{SCHEMA}".{FILINGS}
           SET ack_state = 'awaiting',
               ack_due_at = submitted_at + interval '{get_settings().filing_ack_sla_days} days'
         WHERE status = 'submitted'
           AND submitted_at IS NOT NULL
           AND ack_state IS NULL
        """
    )
    # A filing submitted *with* a reference already in hand was
    # acknowledged at submission: the reference is the acknowledgement.
    op.execute(
        f"""
        UPDATE "{SCHEMA}".{FILINGS}
           SET ack_state = 'acknowledged',
               acknowledged_at = submitted_at
         WHERE status = 'submitted'
           AND regulator_ack_ref IS NOT NULL
           AND ack_state = 'awaiting'
        """
    )

    op.create_table(
        ACKS,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("filing_id", sa.String(length=36), nullable=False),
        sa.Column("state", ack_state, nullable=False),
        sa.Column("reference", sa.String(length=64), nullable=True),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", sa.String(length=36), nullable=False),
        sa.CheckConstraint(
            "state NOT IN ('acknowledged', 'rejected') OR reference IS NOT NULL",
            name="ack_outcome_requires_reference",
        ),
        sa.CheckConstraint(
            "reference IS NULL OR length(reference) > 0",
            name="ack_reference_not_blank",
        ),
        sa.CheckConstraint(
            f"state <> 'queried' OR length(note) >= {MIN_NOTE_LENGTH}",
            name="ack_query_requires_detail",
        ),
        sa.ForeignKeyConstraint(["filing_id"], [f"{SCHEMA}.{FILINGS}.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["recorded_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Append-only log of what the regulator said about a filing",
    )
    op.create_index(
        "ix_filing_acks_filing_received",
        ACKS,
        ["filing_id", "received_at"],
        schema=SCHEMA,
    )
    op.create_index("ix_filing_acks_state_received", ACKS, ["state", "received_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_filing_acks_state_received", ACKS, schema=SCHEMA)
    op.drop_index("ix_filing_acks_filing_received", ACKS, schema=SCHEMA)
    op.drop_table(ACKS, schema=SCHEMA)

    op.drop_index("ix_filings_outstanding_ack", FILINGS, schema=SCHEMA)
    op.drop_column(FILINGS, "acknowledged_at", schema=SCHEMA)
    op.drop_column(FILINGS, "ack_due_at", schema=SCHEMA)
    op.drop_column(FILINGS, "ack_state", schema=SCHEMA)

    op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{ACK_ENUM}')

    # The audit label and the two notification events are left in place,
    # for the reason given in 0015: a value PostgreSQL has already written
    # into rows cannot be removed from an enum without rewriting the
    # column, and the audit trail is the last table that should be
    # rewritten to undo a feature.
