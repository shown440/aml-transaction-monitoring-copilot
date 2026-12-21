"""Watchlists: lists, uploaded versions, entries and exemptions.

Four tables and the shape of the control they implement.

``watchlists`` is one row per source the institution screens against. The
code reaches the evidence of every match, so it is pattern-checked and
upper-case: ``OFAC-SDN`` reads the same in a filing years later.

``watchlist_versions`` is the uploaded history. A version is ``pending``
until a second person activates it, and activation writes a validity
interval rather than a flag — which is what lets a replay of a March
alert screen against March's list even though that version is
``superseded`` today. Nothing is deleted: a version that raised an alert
has to stay resolvable.

``watchlist_entries`` holds the names, normalised once at upload. A
trigram index on the normalised name backs the administrator's
similarity search; the engine does not use it, because the engine reads
every active name once per run and indexes them in memory.

``watchlist_exemptions`` records a customer discounted against one listed
name, with two signatures and an expiry. Scoped by the publisher's id and
the list code rather than by the entry row, because a new upload replaces
the entry rows — an exemption keyed on them would resurrect every cleared
match at the next list refresh.

Extensions
----------
``pg_trgm`` and ``unaccent`` are created here. Both are trusted
extensions on PostgreSQL 13+, so an unprivileged application role can
install them, and both are required by the similarity search rather than
nice to have: ``ILIKE '%name%'`` cannot use an index and cannot find
"Khalid" from "Khaled" at all.

Why the audit labels are added in this revision
-----------------------------------------------
``ALTER TYPE ... ADD VALUE`` may run inside a transaction but the new
label cannot be *used* until that transaction commits. Nothing here
writes an audit row, so adding the ten watchlist actions alongside the
tables is safe; the revision that seeds data comes after.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: New enum types, created before the tables that reference them.
NEW_ENUMS: dict[str, tuple[str, ...]] = {
    "watchlist_source": ("ofac", "un", "eu", "domestic", "internal"),
    "watchlist_entity_type": ("person", "organisation", "vessel", "aircraft", "unknown"),
    "watchlist_version_status": ("pending", "active", "superseded", "rejected"),
}

#: Audit actions the watchlist service records. Every one of them is a
#: change to what the institution screens against, which is why none of
#: them is inferable from the tables alone.
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "watchlist_created",
    "watchlist_updated",
    "watchlist_enabled",
    "watchlist_disabled",
    "watchlist_version_uploaded",
    "watchlist_version_activated",
    "watchlist_version_rejected",
    "watchlist_exemption_requested",
    "watchlist_exemption_approved",
    "watchlist_exemption_revoked",
)


def _enum(name: str) -> postgresql.ENUM:
    """Reference an enum type that already exists in the schema."""
    return postgresql.ENUM(name=name, schema=SCHEMA, create_type=False)


def upgrade() -> None:
    # Trusted extensions: installable by the application role itself on
    # PostgreSQL 13+, so this does not require a superuser deploy step.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")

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

    _create_watchlists()
    _create_watchlist_versions()
    _create_watchlist_entries()
    _create_watchlist_exemptions()


def downgrade() -> None:
    """Drop the tables and the three enum types the tables own.

    The audit labels stay, for the reason every label in this project
    stays: PostgreSQL cannot remove an enum value without recreating the
    type and rewriting the append-only audit log, and rewriting a hash
    chain to make a downgrade tidy is not a trade anybody should accept.
    The extensions stay too — other work may depend on them, and dropping
    a shared extension on a downgrade is a side effect nobody asked for.
    """
    for table in (
        "watchlist_exemptions",
        "watchlist_entries",
        "watchlist_versions",
        "watchlists",
    ):
        op.drop_table(table, schema=SCHEMA)
    for name in NEW_ENUMS:
        op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{name}')


def _create_watchlists() -> None:
    op.create_table(
        "watchlists",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("source", _enum("watchlist_source"), nullable=False),
        sa.Column("description", sa.String(600), nullable=False, server_default=""),
        sa.Column("is_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        # 0 until a version is activated. A list with no active version
        # screens nothing, which is the correct state for a list whose
        # first upload is still awaiting approval.
        sa.Column("current_version", sa.Integer, nullable=False, server_default="0"),
        sa.Column(
            "created_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(r"code ~ '^[A-Z0-9][A-Z0-9_-]{1,31}$'", name="code_format"),
        sa.CheckConstraint("current_version >= 0", name="version_non_negative"),
        schema=SCHEMA,
        comment="Sanctions and watchlist sources, one row per list",
    )
    op.create_index("ix_watchlists_code", "watchlists", ["code"], schema=SCHEMA)
    op.create_index("ix_watchlists_enabled", "watchlists", ["is_enabled"], schema=SCHEMA)


def _create_watchlist_versions() -> None:
    op.create_table(
        "watchlist_versions",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column(
            "watchlist_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.watchlists.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("version", sa.Integer, nullable=False),
        sa.Column("status", _enum("watchlist_version_status"), nullable=False),
        sa.Column("entry_count", sa.Integer, nullable=False, server_default="0"),
        # The diff against what was live, computed at upload time. A
        # publisher's truncated feed and a legitimate de-listing look
        # identical in the file; these two numbers are what let the person
        # approving tell them apart.
        sa.Column("added_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("removed_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("source_filename", sa.String(255), nullable=False, server_default=""),
        sa.Column("source_format", sa.String(16), nullable=False, server_default="csv"),
        sa.Column(
            "uploaded_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "activated_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("upload_notes", sa.String(500), nullable=False, server_default=""),
        # The window this version screened in. Resolution is by interval,
        # not by status, so a replay reaches the list as it stood then.
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint("watchlist_id", "version", name="uq_watchlist_version"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.CheckConstraint("entry_count >= 0", name="entry_count_non_negative"),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="validity_interval_ordered"
        ),
        # Maker-checker, in the schema rather than only in the service: a
        # code path that forgets the check is a bug, a constraint that
        # forgets it is impossible.
        sa.CheckConstraint(
            "activated_by IS NULL OR activated_by <> uploaded_by",
            name="activation_needs_a_second_person",
        ),
        sa.CheckConstraint(
            """
            (status = 'pending'    AND activated_by IS NULL AND valid_from IS NULL)
         OR (status = 'rejected'  AND valid_from IS NULL)
         OR (status IN ('active', 'superseded') AND valid_from IS NOT NULL)
            """,
            name="status_matches_lifecycle",
        ),
        schema=SCHEMA,
        comment="Immutable history of uploaded list versions",
    )
    op.create_index(
        "ix_watchlist_versions_status",
        "watchlist_versions",
        ["watchlist_id", "status"],
        schema=SCHEMA,
    )
    op.create_index(
        "ix_watchlist_versions_validity",
        "watchlist_versions",
        ["watchlist_id", "valid_from", "valid_to"],
        schema=SCHEMA,
    )


def _create_watchlist_entries() -> None:
    op.create_table(
        "watchlist_entries",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column(
            "version_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.watchlist_versions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(64), nullable=False),
        sa.Column("full_name", sa.String(300), nullable=False),
        # Normalised and keyed at upload time, not at screening time: a
        # list is parsed once and screened millions of times.
        sa.Column("normalised_name", sa.String(300), nullable=False),
        sa.Column("phonetic_keys", sa.String(300), nullable=False, server_default=""),
        sa.Column("entity_type", _enum("watchlist_entity_type"), nullable=False),
        sa.Column("country", sa.String(2), nullable=True),
        sa.Column("date_of_birth", sa.Date, nullable=True),
        sa.Column(
            "programs",
            postgresql.ARRAY(sa.String(64)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column(
            "aliases",
            postgresql.ARRAY(sa.String(300)),
            nullable=False,
            server_default=sa.text("'{}'::varchar[]"),
        ),
        sa.Column("remarks", sa.String(1000), nullable=False, server_default=""),
        sa.UniqueConstraint("version_id", "external_id", name="uq_entry_per_version"),
        schema=SCHEMA,
        comment="Listed names of one version, normalised for matching",
    )
    op.create_index(
        "ix_watchlist_entries_version", "watchlist_entries", ["version_id"], schema=SCHEMA
    )
    # Trigram index for the administrator's similarity search. The engine
    # does not use it: it reads every active name once per run and blocks
    # them in memory, which is what makes screening at volume affordable.
    op.execute(
        f"""
        CREATE INDEX IF NOT EXISTS ix_watchlist_entries_name_trgm
        ON "{SCHEMA}".watchlist_entries USING gin (normalised_name gin_trgm_ops)
        """
    )


def _create_watchlist_exemptions() -> None:
    op.create_table(
        "watchlist_exemptions",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("entry_external_id", sa.String(64), nullable=False),
        sa.Column("watchlist_code", sa.String(32), nullable=False),
        sa.Column("listed_name", sa.String(300), nullable=False, server_default=""),
        sa.Column("reason", sa.String(500), nullable=False),
        # Inactive until approved. Until then the match keeps alerting,
        # which is the correct behaviour for a decision that has been
        # argued but not accepted.
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "requested_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column(
            "approved_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.UniqueConstraint(
            "customer_id", "entry_external_id", "watchlist_code", name="uq_exemption"
        ),
        sa.CheckConstraint("char_length(reason) >= 8", name="reason_substantive"),
        sa.CheckConstraint(
            "approved_by IS NULL OR approved_by <> requested_by",
            name="approval_needs_a_second_person",
        ),
        sa.CheckConstraint(
            "expires_at IS NULL OR approved_at IS NULL OR expires_at > approved_at",
            name="expiry_after_approval",
        ),
        schema=SCHEMA,
        comment="Discounted name matches: one customer, one listed entry",
    )
    op.create_index(
        "ix_watchlist_exemptions_customer",
        "watchlist_exemptions",
        ["customer_id", "is_active"],
        schema=SCHEMA,
    )
