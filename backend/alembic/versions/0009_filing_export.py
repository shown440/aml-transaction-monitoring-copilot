"""Filing export: templates, their versions, and the rendered artefacts.

Three tables and two enum types. The ``filings`` table already existed —
with its maker-checker constraints — since the initial schema; what was
missing was any way to turn a filing into a document, which is what these
tables add.

``filing_templates`` is unique on (filing type, export format). That is
the constraint that keeps "which template produced this document?"
answerable with one row rather than with a judgement.

``filing_template_versions`` carries the body as ``JSONB`` plus the
half-open interval it was in force. Resolution by interval, not by a
status flag, is what lets a document exported in March name the template
as it stood in March after the template has moved on twice.

``filing_exports`` stores the rendered bytes in ``bytea`` with their
SHA-256, one row per filing per format, never replaced. The artefact is
the evidence; a re-render is only *almost* the same document, and the gap
between "almost" and "the same" is exactly the question an examiner asks.

Why the audit labels are added here
-----------------------------------
``ALTER TYPE ... ADD VALUE`` may run inside a transaction, but the new
label cannot be *used* until that transaction commits. Nothing in this
revision writes an audit row, so adding the labels alongside the tables
is safe. ``alembic/env.py`` sets ``transaction_per_migration=True`` for
the same reason, and that is what makes a later revision able to use
them.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: New enum types, created before the tables that reference them.
NEW_ENUMS: dict[str, tuple[str, ...]] = {
    "filing_export_format": ("xml", "csv", "pdf"),
    "filing_template_status": ("pending", "active", "superseded", "rejected"),
}

#: Audit actions this domain records. Template authoring and activation
#: are separate labels because they are separate people: an examiner
#: asking "who put this template into force" must not have to infer the
#: answer from a generic "template changed".
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "filing_template_created",
    "filing_template_enabled",
    "filing_template_disabled",
    "filing_template_version_authored",
    "filing_template_version_activated",
    "filing_template_version_rejected",
    "filing_exported",
    "filing_export_downloaded",
)


def _enum(name: str) -> postgresql.ENUM:
    """Reference an enum type that already exists in the schema."""
    return postgresql.ENUM(name=name, schema=SCHEMA, create_type=False)


def upgrade() -> None:
    for name, values in NEW_ENUMS.items():
        labels = ", ".join(f"'{value}'" for value in values)
        op.execute(
            f"""
            DO $$ BEGIN
                CREATE TYPE "{SCHEMA}".{name} AS ENUM ({labels});
            EXCEPTION WHEN duplicate_object THEN NULL;
            END $$;
            """
        )

    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    _add_customer_identity_columns()
    _create_templates()
    _create_template_versions()
    _create_exports()


def _add_customer_identity_columns() -> None:
    """Identity fields on ``customers``, for the report's subject.

    Every FIU intake schema has mandatory identity elements for the
    person a report is about, and a report that leaves them empty is
    rejected at intake rather than queried afterwards. The columns are
    nullable because an incomplete KYC record is a real state that a
    filing may still have to be drafted on; ``branch_code`` is not,
    because every relationship is held somewhere and the institution's
    default branch is the honest answer when nothing more specific is
    recorded.

    Added in this revision rather than its own because they exist *for*
    filing export: a column added for a feature should arrive with the
    feature, so a reviewer reading the diff can see why it is there.
    """
    op.add_column(
        "customers", sa.Column("national_id", sa.String(32), nullable=True), schema=SCHEMA
    )
    op.add_column("customers", sa.Column("date_of_birth", sa.Date(), nullable=True), schema=SCHEMA)
    op.add_column(
        "customers",
        sa.Column("branch_code", sa.String(16), nullable=False, server_default="0001"),
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Drop the three tables, the two enum types, and the KYC columns.

    The audit labels stay. PostgreSQL cannot remove an enum value without
    recreating the type, and recreating ``audit_action`` means rewriting
    the append-only, hash-chained audit log — which is not a trade worth
    making to tidy a downgrade.
    """
    for table in ("filing_exports", "filing_template_versions", "filing_templates"):
        op.drop_table(table, schema=SCHEMA)

    for name in NEW_ENUMS:
        op.execute(f"""DROP TYPE IF EXISTS "{SCHEMA}".{name}""")

    for column in ("branch_code", "date_of_birth", "national_id"):
        op.drop_column("customers", column, schema=SCHEMA)


def _create_templates() -> None:
    op.create_table(
        "filing_templates",
        sa.Column(
            # Generated in the database, as every other surface
            # entity's key is: a row inserted by a migration or a psql
            # session gets a valid key without the application.
            "id",
            sa.String(36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("filing_type", _enum("filing_type"), nullable=False),
        sa.Column("export_format", _enum("filing_export_format"), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("current_version", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("filing_type", "export_format", name="uq_filing_templates_type_format"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_filing_templates_enabled", "filing_templates", ["is_enabled"], schema=SCHEMA
    )


def _create_template_versions() -> None:
    op.create_table(
        "filing_template_versions",
        sa.Column(
            # Generated in the database, as every other surface
            # entity's key is: a row inserted by a migration or a psql
            # session gets a valid key without the application.
            "id",
            sa.String(36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "template_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.filing_templates.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", _enum("filing_template_status"), nullable=False),
        sa.Column("body", postgresql.JSONB(), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "authored_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "activated_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=False, server_default=""),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("template_id", "version", name="uq_filing_template_versions_number"),
        sa.CheckConstraint(
            "activated_by IS NULL OR activated_by <> authored_by",
            name="template_maker_checker_distinct",
        ),
        sa.CheckConstraint(
            "(activated_by IS NULL) = (decided_at IS NULL)",
            name="template_decision_fields_consistent",
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR decision_reason <> ''",
            name="template_rejection_requires_reason",
        ),
        sa.CheckConstraint(
            "(valid_from IS NOT NULL) = (status IN ('active', 'superseded'))",
            name="template_validity_matches_status",
        ),
        sa.CheckConstraint("version >= 1", name="template_version_positive"),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_filing_template_versions_status",
        "filing_template_versions",
        ["template_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_filing_template_versions_validity",
        "filing_template_versions",
        ["template_id", "valid_from", "valid_to"],
        schema=SCHEMA,
    )


def _create_exports() -> None:
    op.create_table(
        "filing_exports",
        sa.Column(
            # Generated in the database, as every other surface
            # entity's key is: a row inserted by a migration or a psql
            # session gets a valid key without the application.
            "id",
            sa.String(36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column(
            "filing_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.filings.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "template_version_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.filing_template_versions.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("export_format", _enum("filing_export_format"), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column(
            "substitutions",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default="{}",
        ),
        sa.Column(
            "rendered_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("rendered_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("filing_id", "export_format", name="uq_filing_exports_filing_format"),
        sa.CheckConstraint("byte_size > 0", name="export_not_empty"),
        schema=SCHEMA,
    )
    op.create_index("ix_filing_exports_rendered", "filing_exports", ["rendered_at"], schema=SCHEMA)
