"""Case file: notes, attachment metadata, attachment bytes, two enums, five audit labels.

Why the bytes are in their own table
------------------------------------
``case_attachments`` carries every fact about a document; a document's
content lives one row away in ``case_attachment_blobs``, keyed by the
same id. Two reasons, and the second is the important one.

The first is reading. A five-megabyte ``bytea`` is stored out of line in
TOAST and is not read unless the column is selected — but *every*
``SELECT *`` selects it, and ``SELECT *`` is what an ORM default, a
repository helper and a psql session all emit. With the column in
another table, listing a case file cannot accidentally pull twenty
documents into memory, because the column is not in the table being read.

The second is erasure. Withdrawing a document deletes one row from the
blob table and leaves the metadata row untouched, so the bytes are
destroyed while the record of who uploaded them, what they were called,
how large they were and what their digest was survives. An ``UPDATE
... SET content = NULL`` would have left the same information in a row
that no longer distinguishes "withdrawn" from "never stored", and a
``DELETE`` from a single combined table would have destroyed the record
along with the bytes. Neither is what a compliance record needs.

Why the duplicate guard is a partial unique index
-------------------------------------------------
``uq_case_attachments_alert_digest`` covers ``(alert_id,
content_sha256) WHERE withdrawn_at IS NULL``. Attaching the same file to
the same case twice is a mistake rather than a second piece of evidence,
so the database refuses it; but a document withdrawn by accident must be
uploadable again, and a total unique index would have made that
impossible without deleting the record of the withdrawal.

Why ``RESTRICT`` on every person and ``CASCADE`` on the case
------------------------------------------------------------
A note names its author and a document names its uploader, and both are
statements somebody is accountable for: ``RESTRICT`` means the user row
cannot be deleted out from under an accountable act. The alert reference
is ``CASCADE`` because a case file has no meaning without its case — this
is the behaviour for a purge, where orphaned notes about a deleted alert
would be the worse outcome.

Why the length floors are constraints rather than only validation
-----------------------------------------------------------------
``note_body_length`` and the two reason constraints are enforced here as
well as in the API. The API is one way in; a migration, a backfill script
and a manual ``INSERT`` are three others, and "spoke to customer" as the
entire record of a customer contact is exactly what the floor exists to
prevent.

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

NOTES = "case_notes"
ATTACHMENTS = "case_attachments"
BLOBS = "case_attachment_blobs"

NOTE_KIND_ENUM = "case_note_kind"
ATTACHMENT_KIND_ENUM = "case_attachment_kind"

#: The four distinct *acts* an institution performs around an alert.
#: Regulator correspondence is its own label rather than a flag on
#: "observation" because it is the subset an examiner asks for by name.
NOTE_KIND_LABELS: tuple[str, ...] = (
    "observation",
    "customer_contact",
    "internal_escalation",
    "regulator_correspondence",
)
#: What the document *is*, which ``application/pdf`` cannot say.
ATTACHMENT_KIND_LABELS: tuple[str, ...] = (
    "statement",
    "identity_document",
    "correspondence",
    "transaction_extract",
    "other",
)

#: The download label is the one that earns its place: a conventional
#: audit trail records writes, and the act with the most exposure here is
#: a read — a customer's bank statement leaving the application.
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "case_note_added",
    "case_note_retracted",
    "case_attachment_added",
    "case_attachment_downloaded",
    "case_attachment_withdrawn",
)

#: Mirrors ``src.casework.constants``. Written as literals because a
#: migration must describe the schema as it was at this revision, and
#: importing the constant would make an old migration change meaning the
#: day somebody edits the application.
MIN_NOTE_LENGTH = 15
MAX_NOTE_LENGTH = 4000
MAX_FILENAME_LENGTH = 180
MIN_REASON_LENGTH = 10


def _create_enum(name: str, labels: tuple[str, ...]) -> None:
    rendered = ", ".join(f"'{label}'" for label in labels)
    op.execute(
        f"""
        DO $$ BEGIN
            CREATE TYPE "{SCHEMA}".{name} AS ENUM ({rendered});
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    ]


def upgrade() -> None:
    _create_enum(NOTE_KIND_ENUM, NOTE_KIND_LABELS)
    _create_enum(ATTACHMENT_KIND_ENUM, ATTACHMENT_KIND_LABELS)

    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    op.create_table(
        NOTES,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("alert_id", sa.String(length=32), nullable=False),
        sa.Column("author_id", sa.String(length=36), nullable=False),
        sa.Column(
            "kind",
            postgresql.ENUM(name=NOTE_KIND_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
        ),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("retracted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("retracted_by", sa.String(length=36), nullable=True),
        sa.Column("retraction_reason", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint(
            f"length(body) >= {MIN_NOTE_LENGTH} AND length(body) <= {MAX_NOTE_LENGTH}",
            name="note_body_length",
        ),
        sa.CheckConstraint(
            f"length(retraction_reason) >= {MIN_REASON_LENGTH}",
            name="note_retraction_reason_substantive",
        ),
        # One constraint rather than three nullable columns and a hope: a
        # row with a reason but no reverser is a row nobody can interpret.
        sa.CheckConstraint(
            "(retracted_at IS NULL) = (retracted_by IS NULL) "
            "AND (retracted_at IS NULL) = (retraction_reason IS NULL)",
            name="note_retraction_complete",
        ),
        sa.ForeignKeyConstraint(["alert_id"], [f"{SCHEMA}.alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["author_id"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["retracted_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Append-only human record attached to an alert",
    )
    op.create_index("ix_case_notes_alert_created", NOTES, ["alert_id", "created_at"], schema=SCHEMA)
    op.create_index("ix_case_notes_kind_created", NOTES, ["kind", "created_at"], schema=SCHEMA)

    op.create_table(
        ATTACHMENTS,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("alert_id", sa.String(length=32), nullable=False),
        sa.Column("uploaded_by", sa.String(length=36), nullable=False),
        sa.Column(
            "kind",
            postgresql.ENUM(name=ATTACHMENT_KIND_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
        ),
        sa.Column("filename", sa.String(length=MAX_FILENAME_LENGTH), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(length=64), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_by", sa.String(length=36), nullable=True),
        sa.Column("withdrawal_reason", sa.Text(), nullable=True),
        *_timestamps(),
        sa.CheckConstraint("byte_size > 0", name="attachment_not_empty"),
        sa.CheckConstraint(
            f"length(filename) > 0 AND length(filename) <= {MAX_FILENAME_LENGTH}",
            name="attachment_filename_length",
        ),
        sa.CheckConstraint(
            f"length(withdrawal_reason) >= {MIN_REASON_LENGTH}",
            name="attachment_withdrawal_reason_substantive",
        ),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL) = (withdrawn_by IS NULL) "
            "AND (withdrawn_at IS NULL) = (withdrawal_reason IS NULL)",
            name="attachment_withdrawal_complete",
        ),
        sa.ForeignKeyConstraint(["alert_id"], [f"{SCHEMA}.alerts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["uploaded_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["withdrawn_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Documents held against a case — metadata only, bytes in case_attachment_blobs",
    )
    op.create_index(
        "ix_case_attachments_alert_created",
        ATTACHMENTS,
        ["alert_id", "created_at"],
        schema=SCHEMA,
    )
    op.create_index(
        "uq_case_attachments_alert_digest",
        ATTACHMENTS,
        ["alert_id", "content_sha256"],
        unique=True,
        schema=SCHEMA,
        postgresql_where=sa.text("withdrawn_at IS NULL"),
    )

    op.create_table(
        BLOBS,
        # Primary key *and* foreign key: the one-to-one is enforced by the
        # schema rather than by the application remembering to check.
        sa.Column("attachment_id", sa.String(length=36), primary_key=True),
        sa.Column("content", postgresql.BYTEA(), nullable=False),
        sa.ForeignKeyConstraint(
            ["attachment_id"], [f"{SCHEMA}.{ATTACHMENTS}.id"], ondelete="CASCADE"
        ),
        schema=SCHEMA,
        comment="The stored bytes of one attachment, and nothing else",
    )


def downgrade() -> None:
    # Blobs first: the foreign key points at the metadata table.
    op.drop_table(BLOBS, schema=SCHEMA)

    op.drop_index("uq_case_attachments_alert_digest", ATTACHMENTS, schema=SCHEMA)
    op.drop_index("ix_case_attachments_alert_created", ATTACHMENTS, schema=SCHEMA)
    op.drop_table(ATTACHMENTS, schema=SCHEMA)

    op.drop_index("ix_case_notes_kind_created", NOTES, schema=SCHEMA)
    op.drop_index("ix_case_notes_alert_created", NOTES, schema=SCHEMA)
    op.drop_table(NOTES, schema=SCHEMA)

    op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{ATTACHMENT_KIND_ENUM}')
    op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{NOTE_KIND_ENUM}')

    # The audit labels are deliberately left in place. Removing a value
    # from an enum PostgreSQL has already written into rows is not
    # possible without rewriting the column, and an audit trail is the
    # last table in this schema that should be rewritten to undo a
    # feature.
