"""Initial schema: enums, tables, partitioning, audit immutability.

Four things here cannot be expressed in the ORM and are therefore written
as SQL:

1. ``transactions`` is ``PARTITION BY RANGE (occurred_at)``, with monthly
   partitions and a helper function to create more.
2. ``audit_log`` gets ``BEFORE UPDATE OR DELETE`` triggers that raise, so
   the table is append-only.
3. ``UPDATE`` and ``DELETE`` on ``audit_log`` are revoked from the
   application role, so even SQL injection through the app cannot attempt
   a rewrite.
4. Native PostgreSQL enum types, created before the tables that use them.

Revision ID: 0001
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from src.config import get_settings

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = get_settings().postgres_schema

# ── Enum definitions ──────────────────────────────────────────────────
# Created once, referenced by every table. The ORM models declare
# ``create_type=False`` so SQLAlchemy never tries to create them again.
ENUMS: dict[str, tuple[str, ...]] = {
    "user_role": ("analyst", "supervisor", "compliance_officer", "admin"),
    "risk_level": ("low", "medium", "high", "critical"),
    "txn_type": (
        "cash_deposit",
        "cash_withdrawal",
        "wire_in",
        "wire_out",
        "atm",
        "transfer",
    ),
    "channel": ("branch", "atm", "online", "agent", "mobile"),
    "typology": (
        "structuring",
        "rapid_movement",
        "high_risk_jurisdiction",
        "round_amount",
        "dormant_reactivation",
        "velocity_spike",
        "threshold_breach",
        "income_mismatch",
        "none",
    ),
    "alert_status": (
        "open",
        "in_review",
        "escalated",
        "pending_approval",
        "filed",
        "closed_false_positive",
        "closed_no_action",
    ),
    "disposition_outcome": ("true_positive", "false_positive", "needs_more_info"),
    "filing_type": ("ctr", "str"),
    "filing_status": ("draft", "pending_approval", "approved", "rejected", "submitted"),
    "narrative_status": (
        "pending",
        "generated",
        "fallback",
        "guardrail_rejected",
        "failed",
    ),
    "audit_action": (
        "login_succeeded",
        "login_failed",
        "logout",
        "token_refreshed",
        "user_created",
        "user_updated",
        "user_deactivated",
        "transactions_ingested",
        "screening_run",
        "alert_raised",
        "alert_status_changed",
        "alert_assigned",
        "disposition_recorded",
        "narrative_generated",
        "narrative_regenerated",
        "filing_drafted",
        "filing_approved",
        "filing_rejected",
        "filing_submitted",
        "threshold_changed",
        "data_exported",
    ),
}


def _enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, schema=SCHEMA, create_type=False)


def upgrade() -> None:
    op.execute(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"')
    # gen_random_uuid() for server-side primary keys.
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")

    for name, values in ENUMS.items():
        labels = ", ".join(f"'{value}'" for value in values)
        op.execute(
            f"""
            DO $$ BEGIN
                CREATE TYPE "{SCHEMA}".{name} AS ENUM ({labels});
            EXCEPTION WHEN duplicate_object THEN NULL;
            END $$;
            """
        )

    _create_users()
    _create_customers()
    _create_transactions()
    _create_screening_runs()
    _create_alerts()
    _create_rule_hits()
    _create_narratives()
    _create_dispositions()
    _create_filings()
    _create_audit_log()
    _harden_audit_log()


def downgrade() -> None:
    for table in (
        "audit_log",
        "filings",
        "alert_dispositions",
        "narratives",
        "rule_hits",
        "alerts",
        "screening_runs",
        "transactions",
        "customers",
        "users",
    ):
        op.execute(f'DROP TABLE IF EXISTS "{SCHEMA}".{table} CASCADE')
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".create_transaction_partition(date)')
    op.execute(f'DROP FUNCTION IF EXISTS "{SCHEMA}".forbid_audit_mutation() CASCADE')
    for name in ENUMS:
        op.execute(f'DROP TYPE IF EXISTS "{SCHEMA}".{name}')


# ══════════════════════════════════════════════════════════════════════
#  Tables
# ══════════════════════════════════════════════════════════════════════


def _create_users() -> None:
    op.create_table(
        "users",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", _enum("user_role"), nullable=False, server_default="analyst"),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("failed_login_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("password_changed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("length(email) >= 3", name="email_min_length"),
        sa.CheckConstraint("failed_login_count >= 0", name="failed_login_non_negative"),
        schema=SCHEMA,
    )
    # Functional unique index: "Analyst@bank.com" and "analyst@bank.com"
    # must not become two accounts for one person.
    op.execute(f'CREATE UNIQUE INDEX uq_users_email_lower ON "{SCHEMA}".users (lower(email))')
    op.create_index("ix_users_role_active", "users", ["role", "is_active"], schema=SCHEMA)


def _create_customers() -> None:
    op.create_table(
        "customers",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("customer_id", sa.String(64), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("account_opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("kyc_risk_rating", _enum("risk_level"), nullable=False, server_default="low"),
        sa.Column("occupation", sa.String(120), nullable=False, server_default=""),
        # Nullable on purpose: NULL means "not declared", which R007 must
        # treat as unknown. A 0.00 default would make every incomplete KYC
        # record an infinite income mismatch.
        sa.Column("declared_monthly_income", sa.Numeric(20, 2)),
        sa.Column("is_pep", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("country", sa.String(2), nullable=False, server_default="BD"),
        sa.Column("is_synthetic", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "declared_monthly_income IS NULL OR declared_monthly_income >= 0",
            name="income_non_negative",
        ),
        sa.CheckConstraint("char_length(country) = 2", name="country_iso2"),
        schema=SCHEMA,
    )
    op.create_index("ix_customers_customer_id", "customers", ["customer_id"], schema=SCHEMA)
    op.create_index(
        "ix_customers_risk_pep", "customers", ["kyc_risk_rating", "is_pep"], schema=SCHEMA
    )
    op.create_index("ix_customers_country", "customers", ["country"], schema=SCHEMA)


def _create_transactions() -> None:
    """Partitioned parent table plus monthly partitions.

    ``op.create_table`` cannot emit ``PARTITION BY``, so the DDL is
    explicit. The primary key must include the partition key — a
    PostgreSQL requirement — which is why it is composite.
    """
    op.execute(
        f"""
        CREATE TABLE "{SCHEMA}".transactions (
            txn_id                VARCHAR(64)  NOT NULL,
            occurred_at           TIMESTAMPTZ  NOT NULL,
            account_no            VARCHAR(64)  NOT NULL,
            customer_id           VARCHAR(64)  NOT NULL,
            amount                NUMERIC(20,2) NOT NULL,
            txn_type              "{SCHEMA}".txn_type NOT NULL,
            channel               "{SCHEMA}".channel  NOT NULL DEFAULT 'branch',
            counterparty_country  VARCHAR(2)   NOT NULL DEFAULT 'BD',
            counterparty_name     VARCHAR(200),
            branch_code           VARCHAR(16)  NOT NULL DEFAULT '0001',
            narration             VARCHAR(500),
            is_synthetic          BOOLEAN      NOT NULL DEFAULT FALSE,
            created_at            TIMESTAMPTZ  NOT NULL DEFAULT now(),
            updated_at            TIMESTAMPTZ  NOT NULL DEFAULT now(),
            CONSTRAINT pk_transactions PRIMARY KEY (txn_id, occurred_at),
            CONSTRAINT ck_transactions_amount_positive CHECK (amount > 0),
            CONSTRAINT ck_transactions_country_iso2 CHECK (char_length(counterparty_country) = 2)
        ) PARTITION BY RANGE (occurred_at)
        """
    )

    # Helper so a scheduled job can extend the calendar without a migration.
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{SCHEMA}".create_transaction_partition(month_start DATE)
        RETURNS void AS $$
        DECLARE
            partition_name TEXT;
            month_end      DATE;
        BEGIN
            month_start := date_trunc('month', month_start)::date;
            month_end   := (month_start + INTERVAL '1 month')::date;
            partition_name := 'transactions_' || to_char(month_start, 'YYYY_MM');

            IF NOT EXISTS (
                SELECT 1 FROM pg_class c
                JOIN pg_namespace n ON n.oid = c.relnamespace
                WHERE c.relname = partition_name AND n.nspname = '{SCHEMA}'
            ) THEN
                -- Bounds are pinned to UTC midnight explicitly. Passing a
                -- DATE would let PostgreSQL resolve it in the session
                -- timezone, putting the boundary at 00:00 local and
                -- filing late-month UTC rows into the next partition.
                EXECUTE format(
                    'CREATE TABLE %I.%I PARTITION OF %I.transactions '
                    'FOR VALUES FROM (%L) TO (%L)',
                    '{SCHEMA}', partition_name, '{SCHEMA}',
                    to_char(month_start, 'YYYY-MM-DD') || ' 00:00:00+00',
                    to_char(month_end,   'YYYY-MM-DD') || ' 00:00:00+00'
                );
            END IF;
        END;
        $$ LANGUAGE plpgsql
        """
    )

    # 24 months back, 18 forward. The look-ahead matters: an INSERT with
    # no matching partition fails outright, so running out of calendar is
    # an outage, not a degradation.
    op.execute(
        f"""
        DO $$
        DECLARE m DATE;
        BEGIN
            FOR m IN
                SELECT generate_series(
                    date_trunc('month', now() AT TIME ZONE 'UTC') - INTERVAL '24 months',
                    date_trunc('month', now() AT TIME ZONE 'UTC') + INTERVAL '18 months',
                    INTERVAL '1 month'
                )::date
            LOOP
                PERFORM "{SCHEMA}".create_transaction_partition(m);
            END LOOP;
        END $$
        """
    )

    # A DEFAULT partition catches rows outside the declared calendar, so a
    # backfill of very old data is a data-quality question rather than a
    # failed insert. It is intentionally unindexed beyond the PK: rows
    # landing here are an anomaly to investigate, not a query path.
    op.execute(
        f'CREATE TABLE "{SCHEMA}".transactions_default PARTITION OF "{SCHEMA}".transactions DEFAULT'
    )

    op.create_index(
        "ix_transactions_account_time", "transactions", ["account_no", "occurred_at"], schema=SCHEMA
    )
    op.create_index(
        "ix_transactions_customer_time",
        "transactions",
        ["customer_id", "occurred_at"],
        schema=SCHEMA,
    )
    op.execute(
        f"""
        CREATE INDEX ix_transactions_high_risk_country
        ON "{SCHEMA}".transactions (counterparty_country, occurred_at)
        WHERE counterparty_country <> 'BD'
        """
    )
    op.execute(
        f"""
        CREATE INDEX ix_transactions_large_cash
        ON "{SCHEMA}".transactions (occurred_at, amount)
        WHERE txn_type IN ('cash_deposit', 'cash_withdrawal')
        """
    )


def _create_screening_runs() -> None:
    op.create_table(
        "screening_runs",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("run_ref", sa.String(32), nullable=False, unique=True),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("transactions_screened", sa.Integer, nullable=False, server_default="0"),
        sa.Column("accounts_screened", sa.Integer, nullable=False, server_default="0"),
        sa.Column("alerts_raised", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rules_duration_ms", sa.Float, nullable=False, server_default="0"),
        sa.Column("narrative_duration_ms", sa.Float, nullable=False, server_default="0"),
        sa.Column("llm_calls_made", sa.Integer, nullable=False, server_default="0"),
        # Hash of the thresholds in force. Without it a divergent replay
        # cannot be attributed to a configuration change.
        sa.Column("settings_fingerprint", sa.String(64), nullable=False),
        sa.Column("metrics", postgresql.JSONB),
        sa.Column(
            "triggered_by", sa.String(36), sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL")
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_screening_runs_started", "screening_runs", ["started_at"], schema=SCHEMA)


def _create_alerts() -> None:
    op.create_table(
        "alerts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "run_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.screening_runs.id", ondelete="SET NULL"),
        ),
        sa.Column("account_no", sa.String(64), nullable=False),
        sa.Column("customer_id", sa.String(64), nullable=False),
        sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
        sa.Column("txn_ids", postgresql.ARRAY(sa.String(64)), nullable=False),
        sa.Column("rule_ids", postgresql.ARRAY(sa.String(8)), nullable=False),
        sa.Column("total_score", sa.Integer, nullable=False),
        sa.Column("risk_level", _enum("risk_level"), nullable=False),
        sa.Column("requires_ctr", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("requires_str", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("status", _enum("alert_status"), nullable=False, server_default="open"),
        sa.Column(
            "assigned_to", sa.String(36), sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL")
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("total_score >= 0", name="score_non_negative"),
        # CTR is only ever set because the threshold rule fired.
        sa.CheckConstraint(
            "NOT (requires_ctr IS TRUE AND 'R001' <> ALL(rule_ids))",
            name="ctr_requires_r001",
        ),
        # The deduplication guarantee: one alert per (account, evidence).
        sa.UniqueConstraint("account_no", "evidence_hash", name="uq_alerts_account_evidence"),
        schema=SCHEMA,
    )
    op.create_index("ix_alerts_status_score", "alerts", ["status", "total_score"], schema=SCHEMA)
    op.create_index(
        "ix_alerts_account_created", "alerts", ["account_no", "created_at"], schema=SCHEMA
    )
    op.create_index("ix_alerts_assigned_status", "alerts", ["assigned_to", "status"], schema=SCHEMA)
    op.create_index("ix_alerts_risk_level", "alerts", ["risk_level"], schema=SCHEMA)
    op.execute(
        f'CREATE INDEX ix_alerts_pending_ctr ON "{SCHEMA}".alerts (created_at) '
        "WHERE requires_ctr IS TRUE"
    )
    op.execute(
        f'CREATE INDEX ix_alerts_pending_str ON "{SCHEMA}".alerts (created_at) '
        "WHERE requires_str IS TRUE"
    )
    # GIN on the denormalised rule ids: "every structuring alert" is an
    # index lookup, with no join to rule_hits.
    op.execute(f'CREATE INDEX ix_alerts_rule_ids_gin ON "{SCHEMA}".alerts USING gin (rule_ids)')


def _create_rule_hits() -> None:
    op.create_table(
        "rule_hits",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column(
            "alert_id",
            sa.String(32),
            sa.ForeignKey(f"{SCHEMA}.alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(8), nullable=False),
        sa.Column("rule_name", sa.String(120), nullable=False),
        sa.Column("severity", _enum("risk_level"), nullable=False),
        sa.Column("score", sa.Integer, nullable=False),
        sa.Column("typology", _enum("typology"), nullable=False),
        sa.Column("evidence", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("regulation_ref", sa.String(200), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint("score >= 0 AND score <= 100", name="score_in_range"),
        schema=SCHEMA,
    )
    op.create_index("ix_rule_hits_alert", "rule_hits", ["alert_id"], schema=SCHEMA)
    op.create_index(
        "ix_rule_hits_rule_created", "rule_hits", ["rule_id", "created_at"], schema=SCHEMA
    )
    # Lets an investigator search inside evidence — "every alert whose
    # evidence mentions this branch" — without a sequential scan.
    op.execute(
        f'CREATE INDEX ix_rule_hits_evidence_gin ON "{SCHEMA}".rule_hits USING gin (evidence)'
    )


def _create_narratives() -> None:
    op.create_table(
        "narratives",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column(
            "alert_id",
            sa.String(32),
            sa.ForeignKey(f"{SCHEMA}.alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("typology", _enum("typology"), nullable=False),
        sa.Column("typology_confidence", sa.Float, nullable=False, server_default="1.0"),
        sa.Column("summary_en", sa.Text, nullable=False, server_default=""),
        sa.Column("summary_bn", sa.Text, nullable=False, server_default=""),
        sa.Column("str_draft_en", sa.Text, nullable=False, server_default=""),
        sa.Column(
            "recommended_actions", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"
        ),
        sa.Column("status", _enum("narrative_status"), nullable=False),
        sa.Column("model_used", sa.String(120), nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column("generation_ms", sa.Float, nullable=False, server_default="0"),
        sa.Column(
            "guardrail_notes", postgresql.ARRAY(sa.Text), nullable=False, server_default="{}"
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.CheckConstraint(
            "typology_confidence >= 0 AND typology_confidence <= 1",
            name="confidence_in_range",
        ),
        schema=SCHEMA,
    )
    op.create_index(
        "ix_narratives_alert_created", "narratives", ["alert_id", "created_at"], schema=SCHEMA
    )
    op.create_index("ix_narratives_status", "narratives", ["status"], schema=SCHEMA)


def _create_dispositions() -> None:
    op.create_table(
        "alert_dispositions",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column(
            "alert_id",
            sa.String(32),
            sa.ForeignKey(f"{SCHEMA}.alerts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        # RESTRICT: a judgement must always name the person accountable.
        sa.Column(
            "decided_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("outcome", _enum("disposition_outcome"), nullable=False),
        sa.Column("rationale", sa.Text, nullable=False),
        sa.Column("previous_status", _enum("alert_status"), nullable=False),
        sa.Column("new_status", _enum("alert_status"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # "FP" is not a rationale a regulator will accept three years on.
        sa.CheckConstraint("length(rationale) >= 10", name="rationale_substantive"),
        schema=SCHEMA,
    )
    op.create_index("ix_dispositions_alert", "alert_dispositions", ["alert_id"], schema=SCHEMA)
    op.create_index(
        "ix_dispositions_outcome_created",
        "alert_dispositions",
        ["outcome", "created_at"],
        schema=SCHEMA,
    )


def _create_filings() -> None:
    op.create_table(
        "filings",
        sa.Column(
            "id", sa.String(36), primary_key=True, server_default=sa.text("gen_random_uuid()::text")
        ),
        sa.Column("filing_ref", sa.String(32), nullable=False, unique=True),
        sa.Column(
            "alert_id",
            sa.String(32),
            sa.ForeignKey(f"{SCHEMA}.alerts.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("filing_type", _enum("filing_type"), nullable=False),
        sa.Column("status", _enum("filing_status"), nullable=False, server_default="draft"),
        sa.Column("narrative_text", sa.Text, nullable=False),
        sa.Column("evidence_hash", sa.String(64), nullable=False),
        sa.Column(
            "narrative_id",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.narratives.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "drafted_by",
            sa.String(36),
            sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("drafted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "approved_by", sa.String(36), sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="RESTRICT")
        ),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("submitted_at", sa.DateTime(timezone=True)),
        sa.Column("regulator_ack_ref", sa.String(64)),
        sa.Column("rejection_reason", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        # ── The maker-checker control, in the database ──
        sa.CheckConstraint(
            "approved_by IS NULL OR approved_by <> drafted_by",
            name="maker_checker_distinct_actors",
        ),
        sa.CheckConstraint(
            "(approved_by IS NULL) = (approved_at IS NULL)",
            name="approval_fields_consistent",
        ),
        sa.CheckConstraint(
            "submitted_at IS NULL OR approved_by IS NOT NULL",
            name="submission_requires_approval",
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR rejection_reason IS NOT NULL",
            name="rejection_requires_reason",
        ),
        schema=SCHEMA,
    )
    op.create_index("ix_filings_status_created", "filings", ["status", "created_at"], schema=SCHEMA)
    op.create_index("ix_filings_alert", "filings", ["alert_id"], schema=SCHEMA)
    op.create_index("ix_filings_type_status", "filings", ["filing_type", "status"], schema=SCHEMA)
    # One live filing of each type per alert; rejected drafts excluded so
    # a rework does not require deleting history.
    op.execute(
        f"""
        CREATE UNIQUE INDEX uq_filings_alert_type_live
        ON "{SCHEMA}".filings (alert_id, filing_type)
        WHERE status <> 'rejected'
        """
    )


def _create_audit_log() -> None:
    op.create_table(
        "audit_log",
        # BIGSERIAL, not a UUID: the chain needs a total, gapless order,
        # and a gap is itself a tampering signal.
        sa.Column("sequence", sa.BigInteger, primary_key=True, autoincrement=True),
        sa.Column(
            "actor_id", sa.String(36), sa.ForeignKey(f"{SCHEMA}.users.id", ondelete="SET NULL")
        ),
        # Denormalised identity snapshot: the trail must answer "who did
        # this" even after the user row is gone.
        sa.Column("actor_email", sa.String(255)),
        sa.Column("actor_role", sa.String(32)),
        sa.Column("action", _enum("audit_action"), nullable=False),
        sa.Column("entity_type", sa.String(40), nullable=False),
        sa.Column("entity_id", sa.String(64)),
        sa.Column("payload", postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("row_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("ip_address", postgresql.INET),
        sa.Column("user_agent", sa.String(300)),
        sa.Column("request_id", sa.String(64)),
        sa.CheckConstraint("char_length(row_hash) = 64", name="row_hash_is_sha256"),
        sa.CheckConstraint("char_length(prev_hash) = 64", name="prev_hash_is_sha256"),
        sa.CheckConstraint("sequence > 0", name="sequence_positive"),
        schema=SCHEMA,
    )
    op.create_index("ix_audit_log_occurred", "audit_log", ["occurred_at"], schema=SCHEMA)
    op.create_index(
        "ix_audit_log_actor_occurred", "audit_log", ["actor_id", "occurred_at"], schema=SCHEMA
    )
    op.create_index(
        "ix_audit_log_action_occurred", "audit_log", ["action", "occurred_at"], schema=SCHEMA
    )
    op.create_index(
        "ix_audit_log_entity",
        "audit_log",
        ["entity_type", "entity_id", "occurred_at"],
        schema=SCHEMA,
    )


def _harden_audit_log() -> None:
    """Make the audit log append-only at the database level.

    The hash chain makes tampering *detectable*. These triggers make it
    *difficult*: an ``UPDATE`` or ``DELETE`` aborts the transaction
    outright. Defence in depth — if someone drops the triggers, the chain
    still exposes the edit; if someone bypasses the application, the
    triggers still refuse the write.
    """
    op.execute(
        f"""
        CREATE OR REPLACE FUNCTION "{SCHEMA}".forbid_audit_mutation()
        RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION
                'audit_log is append-only: % on sequence % is not permitted',
                TG_OP, COALESCE(OLD.sequence, NEW.sequence)
                USING ERRCODE = 'integrity_constraint_violation';
        END;
        $$ LANGUAGE plpgsql
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_audit_log_no_update
        BEFORE UPDATE ON "{SCHEMA}".audit_log
        FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".forbid_audit_mutation()
        """
    )
    op.execute(
        f"""
        CREATE TRIGGER trg_audit_log_no_delete
        BEFORE DELETE ON "{SCHEMA}".audit_log
        FOR EACH ROW EXECUTE FUNCTION "{SCHEMA}".forbid_audit_mutation()
        """
    )
    # Third layer: the application role simply does not hold the
    # privilege, so an SQL injection through the app cannot even attempt
    # the rewrite that the triggers would refuse.
    op.execute(f'REVOKE UPDATE, DELETE, TRUNCATE ON "{SCHEMA}".audit_log FROM PUBLIC')
    op.execute(
        f"""
        DO $$ BEGIN
            EXECUTE format(
                'REVOKE UPDATE, DELETE, TRUNCATE ON "{SCHEMA}".audit_log FROM %I',
                current_user
            );
        EXCEPTION WHEN OTHERS THEN
            -- A superuser cannot revoke its own privileges; that is
            -- expected in local development and harmless.
            RAISE NOTICE 'could not revoke audit_log write privileges from %', current_user;
        END $$
        """
    )
