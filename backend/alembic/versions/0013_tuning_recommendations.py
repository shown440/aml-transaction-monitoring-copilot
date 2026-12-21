"""Threshold tuning: the recommendation table, its status enum, three audit labels.

What this adds, and what it deliberately does not
-------------------------------------------------
One table. No trigger, no scheduled job, no column that could make a
recommendation take effect on its own. A proposal reaches the engine only
when an administrator posts it through rule administration, where the
pre-activation checks and the maker-checker control already live — so
this revision adds a place to record evidence and decisions, and nothing
that can act.

Why the table carries the rule version
--------------------------------------
A proposal is arithmetic against one threshold. If the rule moves before
anybody acts on it, the arithmetic describes a rule that no longer
exists. Storing ``rule_version`` is what lets the service refuse to apply
a stale proposal instead of quietly applying it to a different threshold
than the one a reviewer was shown.

The two constraints worth reading
---------------------------------
``decision_matches_status`` ties a *decision* to a decider. Applied and
dismissed are decisions, and each must name the person who made it — a
decision with no decider is the shape an audit gap takes, and a ``CHECK``
is the only guard that also holds against a direct SQL write.
``superseded`` is deliberately outside the pair: nothing decided it. The
rule moved, or a newer recommendation replaced this one, and recording a
name against that transition would attribute to a person something the
system did on its own.

``dismissal_is_explained`` requires a reason on a dismissal. Accepting a
rule's noise is a defensible judgement; accepting it anonymously and
without a reason is the finding an examiner writes up.

Why the foreign key to a change request is ``SET NULL``
-------------------------------------------------------
The recommendation is the evidence and the change request is the
consequence. If a change request is ever removed, losing the link is
acceptable; losing the evidence is not, and ``CASCADE`` would delete the
record of why somebody proposed something.

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

TABLE = "tuning_recommendations"
STATUS_ENUM = "tuning_recommendation_status"

#: ``superseded`` is a status, not a deletion: a proposal that the rule
#: outgrew is still the evidence somebody was looking at on the day.
STATUS_LABELS: tuple[str, ...] = ("open", "applied", "dismissed", "superseded")

#: Generating a recommendation changes no rule and is still audited.
#: "The system suggested this and nobody acted for five months" is a
#: finding, and it is only answerable if the suggestion left a trace.
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "tuning_recommended",
    "tuning_recommendation_applied",
    "tuning_recommendation_dismissed",
)


def upgrade() -> None:
    labels = ", ".join(f"'{label}'" for label in STATUS_LABELS)
    op.execute(
        f"""
        DO $$ BEGIN
            CREATE TYPE "{SCHEMA}".{STATUS_ENUM} AS ENUM ({labels});
        EXCEPTION WHEN duplicate_object THEN NULL;
        END $$;
        """
    )

    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    op.create_table(
        TABLE,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("rule_id", sa.String(length=8), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(name=STATUS_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
            server_default="open",
        ),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("window_days", sa.Integer(), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column(
            "proposed_parameters",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "basis",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "expected_effect",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("applied_change_request_id", sa.String(length=36), nullable=True),
        sa.Column("applied_version", sa.Integer(), nullable=True),
        sa.Column("decided_by", sa.String(length=36), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_reason", sa.Text(), nullable=False, server_default=""),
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
        sa.CheckConstraint(r"rule_id ~ '^R[0-9]{3}$'", name="rule_id_format"),
        sa.CheckConstraint(
            "(status IN ('applied', 'dismissed')) = (decided_by IS NOT NULL)",
            name="decision_matches_status",
        ),
        sa.CheckConstraint(
            "status <> 'dismissed' OR length(decision_reason) >= 10",
            name="dismissal_is_explained",
        ),
        sa.ForeignKeyConstraint(
            ["applied_change_request_id"],
            [f"{SCHEMA}.rule_change_requests.id"],
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["decided_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Disposition-derived threshold proposals; advisory only",
    )

    op.create_index(
        "ix_tuning_recommendations_status",
        TABLE,
        ["status", "created_at"],
        unique=False,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_tuning_recommendations_rule",
        TABLE,
        ["rule_id", "status"],
        unique=False,
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Drop the table and its status type. The audit labels stay.

    Removing a value from ``audit_action`` means recreating the type and
    rewriting every audit row that references it — on an append-only,
    hash-chained table, where rewriting a row is precisely the thing the
    chain exists to detect. The labels are inert once nothing writes them.
    """
    op.drop_index("ix_tuning_recommendations_rule", table_name=TABLE, schema=SCHEMA)
    op.drop_index("ix_tuning_recommendations_status", table_name=TABLE, schema=SCHEMA)
    op.drop_table(TABLE, schema=SCHEMA)
    op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{STATUS_ENUM}')
