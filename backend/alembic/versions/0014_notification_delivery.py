"""Notification delivery: channels, a durable outbox, three enums, six audit labels.

Why the outbox is a table and not a queue
-----------------------------------------
Redis is already here and arq is already draining it, so putting the
notification on the queue looks like the shorter path. It is the wrong
one. The notification has to be written in the **same transaction** as
the change it describes — the alert, the approval, the staged rule change
— or the two can disagree: a committed change nobody was told about, or
worse, a notification about a change that rolled back. A Redis enqueue
cannot participate in a PostgreSQL transaction, so the durable record goes
in PostgreSQL and the queue only decides *when* the worker looks.

The two indexes that matter
---------------------------
``uq_notification_deliveries_dedupe`` is what makes enqueueing idempotent:
the producer inserts with ``ON CONFLICT DO NOTHING`` rather than checking
first, so a retried request or a re-run screening produces one
notification instead of two, with no read-then-write race in between.

``ix_notification_deliveries_due`` is partial — ``WHERE status =
'pending'``. The delivered rows are the overwhelming majority within a
week of go-live and the drain query never looks at them, so indexing them
would be paying to maintain an index of exactly the rows nobody reads.

Why ``RESTRICT`` on the channel reference
-----------------------------------------
A delivery row answers "was anybody told, and where?". ``CASCADE`` would
let deleting a channel erase that answer for every notification it ever
received, which is the record an examiner asks for when a critical alert
went unescalated. The service never deletes a channel — it disables it —
and this constraint is what makes that a property of the database rather
than a habit of the code.

Secrets in a JSONB column
-------------------------
``config`` holds the webhook signing secret and the SMTP password as
Fernet ciphertext with an ``enc:v1:`` prefix, never as plaintext. The
column is not special to PostgreSQL, so the guarantee is in the
application: every write goes through ``NotificationService._seal`` and
the API has no path that returns either value. See
``src/notifications/crypto.py`` for what that does and does not protect
against.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

CHANNELS = "notification_channels"
DELIVERIES = "notification_deliveries"

KIND_ENUM = "notification_channel_kind"
STATUS_ENUM = "notification_delivery_status"
EVENT_ENUM = "notification_event"

KIND_LABELS: tuple[str, ...] = ("webhook", "email")
#: No ``retrying``: the difference between "never tried" and "waiting to
#: try again" is ``attempts`` and ``next_attempt_at``, and a status for it
#: would be a second place to keep the same fact true.
STATUS_LABELS: tuple[str, ...] = ("pending", "delivered", "dead")
#: Every event is something a human is expected to act on. Routine
#: progress is deliberately absent: a channel that carries routine traffic
#: is a channel whose alerts get muted.
EVENT_LABELS: tuple[str, ...] = (
    "alert.critical",
    "filing.pending_approval",
    "filing.submitted",
    "rule_change.pending",
    "watchlist_version.pending",
    "exemption.pending",
)

#: Where a compliance signal is sent is a control, so configuring it is
#: audited — including a test send, which is still traffic leaving the
#: institution.
NEW_AUDIT_ACTIONS: tuple[str, ...] = (
    "notification_channel_created",
    "notification_channel_updated",
    "notification_channel_enabled",
    "notification_channel_disabled",
    "notification_channel_tested",
    "notification_delivery_retried",
)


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


def upgrade() -> None:
    _create_enum(KIND_ENUM, KIND_LABELS)
    _create_enum(STATUS_ENUM, STATUS_LABELS)
    _create_enum(EVENT_ENUM, EVENT_LABELS)

    for action in NEW_AUDIT_ACTIONS:
        op.execute(f"""ALTER TYPE "{SCHEMA}".audit_action ADD VALUE IF NOT EXISTS '{action}'""")

    op.create_table(
        CHANNELS,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column(
            "kind",
            postgresql.ENUM(name=KIND_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
        ),
        # Disabled on creation, always: credentials that have not been
        # tested must not start receiving critical alerts.
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column(
            "events",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "config",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("created_by", sa.String(length=36), nullable=False),
        sa.Column("updated_by", sa.String(length=36), nullable=True),
        sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_failure_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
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
        sa.CheckConstraint("jsonb_array_length(events) > 0", name="events_not_empty"),
        sa.ForeignKeyConstraint(["created_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["updated_by"], [f"{SCHEMA}.users.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Webhook and email destinations, configured in the console",
    )
    op.create_index("uq_notification_channels_name", CHANNELS, ["name"], unique=True, schema=SCHEMA)
    op.create_index(
        "ix_notification_channels_enabled",
        CHANNELS,
        ["enabled"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("enabled"),
    )

    op.create_table(
        DELIVERIES,
        sa.Column(
            "id",
            sa.String(length=36),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()::text"),
        ),
        sa.Column("channel_id", sa.String(length=36), nullable=False),
        sa.Column(
            "event",
            postgresql.ENUM(name=EVENT_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
        ),
        sa.Column("entity_type", sa.String(length=40), nullable=False),
        sa.Column("entity_id", sa.String(length=64), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("dedupe_key", sa.String(length=160), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(name=STATUS_ENUM, schema=SCHEMA, create_type=False),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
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
        sa.CheckConstraint(
            "(status = 'delivered') = (delivered_at IS NOT NULL)",
            name="delivered_has_a_time",
        ),
        sa.CheckConstraint("attempts >= 0", name="attempts_not_negative"),
        sa.ForeignKeyConstraint(["channel_id"], [f"{SCHEMA}.{CHANNELS}.id"], ondelete="RESTRICT"),
        schema=SCHEMA,
        comment="Durable notification outbox; written with the change it describes",
    )
    op.create_index(
        "uq_notification_deliveries_dedupe",
        DELIVERIES,
        ["dedupe_key"],
        unique=True,
        schema=SCHEMA,
    )
    op.create_index(
        "ix_notification_deliveries_due",
        DELIVERIES,
        ["next_attempt_at"],
        unique=False,
        schema=SCHEMA,
        postgresql_where=sa.text("status = 'pending'"),
    )
    op.create_index(
        "ix_notification_deliveries_channel",
        DELIVERIES,
        ["channel_id", "created_at"],
        unique=False,
        schema=SCHEMA,
    )


def downgrade() -> None:
    """Drop both tables and the three types. The audit labels stay.

    Same reason as every revision before this one: removing a value from
    ``audit_action`` means rewriting rows of an append-only, hash-chained
    table, and rewriting those rows is the exact event the chain exists to
    detect. An unused label is inert.
    """
    op.drop_index("ix_notification_deliveries_channel", table_name=DELIVERIES, schema=SCHEMA)
    op.drop_index("ix_notification_deliveries_due", table_name=DELIVERIES, schema=SCHEMA)
    op.drop_index("uq_notification_deliveries_dedupe", table_name=DELIVERIES, schema=SCHEMA)
    op.drop_table(DELIVERIES, schema=SCHEMA)

    op.drop_index("ix_notification_channels_enabled", table_name=CHANNELS, schema=SCHEMA)
    op.drop_index("uq_notification_channels_name", table_name=CHANNELS, schema=SCHEMA)
    op.drop_table(CHANNELS, schema=SCHEMA)

    for enum_name in (EVENT_ENUM, STATUS_ENUM, KIND_ENUM):
        op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{enum_name}')
