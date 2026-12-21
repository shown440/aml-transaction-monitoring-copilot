"""Rule definitions, their version history, and the maker-checker queue.

Three tables and seven audit actions, so a compliance administrator can
retune detection without a deploy — and so the institution can still
prove, afterwards, exactly which rule set produced any given alert.

The seeding is the part worth reading twice
-------------------------------------------
The seven built-in rules are inserted with the parameters they *already*
read from the settings. So the moment this migration finishes, the engine
resolves the same thresholds it resolved the moment before, and no
historical verdict changes. That is the whole safety argument for making
rules data: if turning the table on could shift a threshold, every alert
raised before this migration would become unreproducible, and the
project's central claim — same inputs, same verdict — would stop being
true at the exact point an examiner is most likely to test it.

Seeding also opens each rule's first version row with ``valid_from`` set
to the moment of migration and ``valid_to`` NULL. Alerts raised *before*
that moment have no version row covering them, which the resolver treats
as "fall back to the settings" — the correct answer, because settings are
what produced them.

Enum values are added, never renamed
------------------------------------
``audit_action`` gains seven labels. Renaming or removing one would
orphan existing audit rows, and the audit log is append-only by trigger —
there is no way to migrate its contents even if that were acceptable.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings
from src.screening.rule_seed import seed_rule_definition

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

#: New rule-administration enum types, created here.
NEW_ENUMS: dict[str, tuple[str, ...]] = {
    "rule_change_kind": ("create", "update", "enable", "disable"),
    "rule_change_status": ("pending", "approved", "rejected"),
}

#: Added to the existing ``audit_action`` type. Every administrative act
#: on a rule is a distinct action: "a rule changed" is not a useful audit
#: entry when the question is whether somebody switched detection off.
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "rule_created",
    "rule_updated",
    "rule_enabled",
    "rule_disabled",
    "rule_change_requested",
    "rule_change_approved",
    "rule_change_rejected",
)

#: ``rule_id`` → the template that evaluates it, plus the settings fields
#: its parameters are read from. Mirrors ``parameters_spec`` on each rule
#: class. Spelled out rather than imported: a migration that imports the
#: rule engine stops running the day a rule class is refactored, and a
#: migration that cannot run is a database nobody can rebuild.
BUILTINS: tuple[dict[str, object], ...] = (
    {
        "rule_id": "R001",
        "template_id": "cash_threshold",
        "rule_name": "CTR Threshold Breach",
        "description": "A single cash deposit or withdrawal at or above the reporting threshold. Mandatorily reportable; not in itself an indicator of suspicion.",
        "severity": "medium",
        "typology": "threshold_breach",
        "regulation_ref": "BFIU Circular — Cash Transaction Report (CTR)",
        "score_param": "ctr_score",
        "params": ("ctr_threshold", "ctr_score"),
    },
    {
        "rule_id": "R002",
        "template_id": "structuring",
        "rule_name": "Structuring / Smurfing Pattern",
        "description": "Multiple cash transactions sized just below the reporting threshold inside a sliding time window — individually unreportable, collectively evasive.",
        "severity": "high",
        "typology": "structuring",
        "regulation_ref": "BFIU — Suspicious Transaction Report (STR), structuring",
        "score_param": "structuring_score",
        "params": (
            "structuring_window_hours",
            "structuring_min_count",
            "structuring_band_pct",
            "structuring_score",
        ),
    },
    {
        "rule_id": "R003",
        "template_id": "high_risk_jurisdiction",
        "rule_name": "High-Risk Jurisdiction Exposure",
        "description": "Cross-border activity with a jurisdiction on the configured high-risk list. Triggers enhanced due diligence on the counterparty relationship.",
        "severity": "high",
        "typology": "high_risk_jurisdiction",
        "regulation_ref": "FATF high-risk and increased-monitoring jurisdictions",
        "score_param": "high_risk_score",
        "params": ("high_risk_countries", "high_risk_score"),
    },
    {
        "rule_id": "R004",
        "template_id": "rapid_movement",
        "rule_name": "Rapid Movement of Funds (Pass-Through)",
        "description": "A material credit followed by near-total outflow inside a short window, indicating the account is being used as a conduit rather than for savings.",
        "severity": "high",
        "typology": "rapid_movement",
        "regulation_ref": "BFIU — STR, pass-through / layering indicator",
        "score_param": "rapid_movement_score",
        "params": (
            "rapid_movement_min_credit",
            "rapid_movement_outflow_ratio",
            "rapid_movement_window_hours",
            "rapid_movement_score",
        ),
    },
    {
        "rule_id": "R005",
        "template_id": "velocity_spike",
        "rule_name": "Transaction Velocity Spike",
        "description": "Transaction count on a single day exceeding the configured limit, regardless of amount — the signature of an account used to fan funds in or out.",
        "severity": "medium",
        "typology": "velocity_spike",
        "regulation_ref": "Internal — behavioural velocity monitoring",
        "score_param": "velocity_score",
        "params": ("velocity_max_txn_per_day", "velocity_score"),
    },
    {
        "rule_id": "R006",
        "template_id": "round_amounts",
        "rule_name": "Repeated Round-Amount Transactions",
        "description": "Several large transactions at exact round multiples. A corroborating signal: scored LOW so it strengthens another finding rather than standing alone.",
        "severity": "low",
        "typology": "round_amount",
        "regulation_ref": "Internal — artificial amount pattern",
        "score_param": "round_amount_score",
        "params": (
            "round_amount_min",
            "round_amount_multiple",
            "round_amount_min_count",
            "round_amount_score",
        ),
    },
    {
        "rule_id": "R007",
        "template_id": "income_mismatch",
        "rule_name": "Turnover vs Declared Income Mismatch",
        "description": "Observed account turnover exceeds the declared KYC income by the configured multiplier. Silent when no income is on record — unknown is not zero.",
        "severity": "medium",
        "typology": "income_mismatch",
        "regulation_ref": "BFIU — KYC / customer profile consistency",
        "score_param": "income_mismatch_score",
        "params": ("income_mismatch_multiplier", "income_mismatch_score"),
    },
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

    # ADD VALUE is permitted inside a transaction on PostgreSQL 12 and
    # later as long as the new label is not *used* in the same
    # transaction. Nothing here inserts an audit row, so this is safe.
    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    _create_rule_definitions()
    _create_rule_definition_versions()
    _create_rule_change_requests()
    _seed_builtins()


def downgrade() -> None:
    for table in ("rule_change_requests", "rule_definition_versions", "rule_definitions"):
        op.execute(f'DROP TABLE IF EXISTS "{SCHEMA}".{table} CASCADE')
    for name in NEW_ENUMS:
        op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{name}')
    # The seven ``audit_action`` labels stay. PostgreSQL cannot remove an
    # enum value, and even if it could, audit rows referencing them are
    # protected by an append-only trigger. A downgrade that cannot be
    # clean should be honest about it rather than fail halfway.


# ══════════════════════════════════════════════════════════════════════
#  Tables
# ══════════════════════════════════════════════════════════════════════


def _create_rule_definitions() -> None:
    op.create_table(
        "rule_definitions",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("rule_id", sa.String(8), nullable=False, unique=True),
        sa.Column("template_id", sa.String(64), nullable=False),
        sa.Column("rule_name", sa.String(160), nullable=False),
        sa.Column("description", sa.String(600), nullable=False, server_default=""),
        sa.Column("regulation_ref", sa.String(240), nullable=False),
        sa.Column("severity", _enum("risk_level"), nullable=False),
        sa.Column("typology", _enum("typology"), nullable=False),
        sa.Column("score", sa.Integer, nullable=False),
        # Money inside this document is an exact decimal *string*. A JSON
        # number would arrive back as a float and a float threshold is a
        # missed filing waiting to happen.
        sa.Column(
            "parameters", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")
        ),
        sa.Column("is_enabled", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("is_builtin", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("current_version", sa.Integer, nullable=False, server_default="1"),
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
        # Mirrors the pattern on ``RuleHit.rule_id``: an id accepted here
        # and rejected when the rule fires fails at the worst moment.
        sa.CheckConstraint(r"rule_id ~ '^R[0-9]{3}$'", name="rule_id_format"),
        sa.CheckConstraint("score >= 0 AND score <= 100", name="score_range"),
        sa.CheckConstraint("current_version >= 1", name="version_positive"),
        schema=SCHEMA,
        comment="Administrator-managed rule instances, logic lives in code",
    )
    op.create_index("ix_rule_definitions_rule_id", "rule_definitions", ["rule_id"], schema=SCHEMA)
    # Every screening run asks for the enabled set and nothing else.
    op.create_index(
        "ix_rule_definitions_enabled", "rule_definitions", ["is_enabled"], schema=SCHEMA
    )


def _create_rule_definition_versions() -> None:
    op.create_table(
        "rule_definition_versions",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("rule_id", sa.String(8), nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        # The whole definition, not a diff. Replaying a diff chain to
        # answer "what was in force in March?" makes every later answer
        # depend on every earlier link being intact.
        sa.Column("snapshot", postgresql.JSONB, nullable=False),
        sa.Column("valid_from", sa.DateTime(timezone=True), nullable=False),
        sa.Column("valid_to", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "changed_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("change_reason", sa.String(500), nullable=False, server_default=""),
        sa.Column("check_report", postgresql.JSONB, nullable=True),
        sa.Column(
            "approved_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("rule_id", "version", name="uq_rule_version"),
        sa.CheckConstraint("version >= 1", name="version_positive"),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from", name="validity_interval_ordered"
        ),
        schema=SCHEMA,
        comment="Immutable history of every rule definition, for as-of replay",
    )
    op.create_index(
        "ix_rule_definition_versions_rule_id",
        "rule_definition_versions",
        ["rule_id"],
        schema=SCHEMA,
    )
    # The as-of resolver filters on exactly these three columns.
    op.create_index(
        "ix_rule_versions_validity",
        "rule_definition_versions",
        ["rule_id", "valid_from", "valid_to"],
        schema=SCHEMA,
    )
    # At most one version of a rule may be open at a time. Without this,
    # a concurrent double update would leave two rows claiming to be in
    # force and the resolver would return the same rule twice — changing
    # the evidence hash and therefore the alert id.
    op.create_index(
        "uq_rule_versions_one_open",
        "rule_definition_versions",
        ["rule_id"],
        unique=True,
        postgresql_where=sa.text("valid_to IS NULL"),
        schema=SCHEMA,
    )


def _create_rule_change_requests() -> None:
    op.create_table(
        "rule_change_requests",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("rule_id", sa.String(8), nullable=False),
        sa.Column("kind", _enum("rule_change_kind"), nullable=False),
        sa.Column("status", _enum("rule_change_status"), nullable=False, server_default="pending"),
        # Held, not applied: a pending change must have no effect on any
        # screening run, or staging it would be theatre.
        sa.Column("proposed", postgresql.JSONB, nullable=False),
        sa.Column("current", postgresql.JSONB, nullable=True),
        sa.Column(
            "loosenings", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")
        ),
        sa.Column("check_report", postgresql.JSONB, nullable=True),
        sa.Column(
            "requested_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("request_reason", sa.String(500), nullable=False),
        sa.Column(
            "decided_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.String(500), nullable=False, server_default=""),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # The guarantee the filings table makes, for the same reason: two
        # user ids must mean two people. Enforced by the database, because
        # a service-layer check is one refactor away from being skipped.
        sa.CheckConstraint(
            "decided_by IS NULL OR decided_by <> requested_by",
            name="approver_is_not_requester",
        ),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_by IS NULL)", name="decision_matches_status"
        ),
        schema=SCHEMA,
        comment="Maker-checker queue for rule changes that reduce detection",
    )
    op.create_index(
        "ix_rule_change_requests_rule_id", "rule_change_requests", ["rule_id"], schema=SCHEMA
    )
    op.create_index(
        "ix_rule_change_requests_status",
        "rule_change_requests",
        ["status", "created_at"],
        schema=SCHEMA,
    )
    # One open request per rule. Two pending changes to the same rule
    # would be approved in an order nobody chose, and the second would
    # silently overwrite the first.
    op.create_index(
        "uq_rule_change_requests_one_pending",
        "rule_change_requests",
        ["rule_id"],
        unique=True,
        postgresql_where=sa.text("status = 'pending'"),
        schema=SCHEMA,
    )


# ══════════════════════════════════════════════════════════════════════
#  Seeding the built-ins
# ══════════════════════════════════════════════════════════════════════


def _seed_builtins() -> None:
    """Insert R001–R007 with the parameters the engine reads right now.

    The inserts themselves live in ``alembic/rule_seed.py``, shared with
    every later revision that seeds a built-in rule. Three hand-copied
    versions of the same two statements would be three chances for a
    seeded rule to disagree with its predecessors about how a ratio is
    stored, and a ratio stored as a JSON float is refused outright by the
    audit hashing layer.
    """
    settings = get_settings()
    connection = op.get_bind()

    for entry in BUILTINS:
        seed_rule_definition(
            connection,
            schema=SCHEMA,
            entry=entry,
            settings=settings,
            change_reason="Seeded from the shipped configuration; behaviour unchanged",
        )
