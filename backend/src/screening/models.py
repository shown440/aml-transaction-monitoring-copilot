"""Transactions — the highest-volume table, and the one worth designing.

Partitioning
------------
``RANGE`` partitioned by month on ``occurred_at``. Three payoffs:

**Index locality.** Screening reads a recent window. With one monolithic
table the B-tree spans every month ever ingested; with monthly partitions
the planner prunes to the one or two it needs and the hot index stays in
memory.

**Retention is metadata.** AML records carry a statutory retention period,
after which disposal must be demonstrable. ``DROP TABLE
transactions_2019_01`` is instant and complete. ``DELETE FROM
transactions WHERE occurred_at < '2020-01-01'`` on a few hundred million
rows is hours of I/O, a bloated table and a vacuum problem.

**Bulk ingest.** Loading a month touches one partition's indexes.

The cost, stated honestly: the primary key must include the partition key,
so it is composite ``(txn_id, occurred_at)``. Every foreign key into this
table would therefore need both columns — which is exactly why alerts
reference transaction ids as an array rather than by foreign key.

The amount column
-----------------
``NUMERIC(20, 2)``, never ``DOUBLE PRECISION``. A float cannot hold
``0.01`` exactly, and a reporting threshold compared against an inexact
value is a missed filing, not a rounding nuisance.
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Float,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    String,
)
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.constants import RiskLevel

if TYPE_CHECKING:
    # Import only for the type checker. At runtime SQLAlchemy resolves
    # "Alert" from its mapper registry, which keeps the dependency
    # one-way: alerts depends on screening, never the reverse.
    from src.alerts.models import Alert
from src.database import (
    Base,
    HashColumn,
    JsonbColumn,
    MoneyColumn,
    TimestampColumn,
    TimestampMixin,
    uuid_pk,
)
from src.screening.constants import Channel, TxnType


class Transaction(Base, TimestampMixin):
    """One transaction, as ingested.

    Immutable once written. A correction is a new record plus an
    adjustment, never an ``UPDATE``: a screening run that cannot be
    reproduced because its inputs were edited afterwards is not evidence
    of anything.
    """

    __tablename__ = "transactions"
    __table_args__ = (
        # Composite PK: PostgreSQL requires the partition key in every
        # unique constraint on a partitioned table.
        PrimaryKeyConstraint("txn_id", "occurred_at", name="pk_transactions"),
        # The screening access path: every transaction for one account,
        # in order. Covers the rule engine's only query shape.
        Index("ix_transactions_account_time", "account_no", "occurred_at"),
        Index("ix_transactions_customer_time", "customer_id", "occurred_at"),
        # Partial index: cross-border rows are a small fraction of volume,
        # so R003's lookup gets an index a fraction of the table's size.
        Index(
            "ix_transactions_high_risk_country",
            "counterparty_country",
            "occurred_at",
            postgresql_where="counterparty_country <> 'BD'",
        ),
        # Partial index for the CTR path: large cash movements only.
        Index(
            "ix_transactions_large_cash",
            "occurred_at",
            "amount",
            postgresql_where="txn_type IN ('cash_deposit', 'cash_withdrawal')",
        ),
        # The network access path: edges out of an account, in time order.
        # Partial, because most transactions have no counterparty account
        # at all (cash has none), so the index covers the minority of rows
        # that can form an edge rather than the whole table.
        Index(
            "ix_transactions_counterparty_account",
            "counterparty_account_no",
            "occurred_at",
            postgresql_where="counterparty_account_no IS NOT NULL",
        ),
        CheckConstraint("amount > 0", name="amount_positive"),
        CheckConstraint("char_length(counterparty_country) = 2", name="country_iso2"),
    )

    #: The source system's transaction reference. Natural key, not a
    #: surrogate: re-ingesting the same feed must be idempotent, and the
    #: only identifier both systems agree on is this one.
    txn_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: Partition key. Business time — when the transaction happened — not
    #: ingest time. Partitioning on ingest time would scatter one
    #: account's history across partitions by the accident of when a
    #: batch arrived.
    occurred_at: Mapped[TimestampColumn] = mapped_column(nullable=False)

    #: The UTC calendar day of ``occurred_at``, stored so it can be
    #: indexed. ``GROUP BY (timezone('UTC', occurred_at))::date`` is a
    #: question no index can serve, and R005's learned baseline asks it of
    #: every account in every run.
    #:
    #: **Derived, never written.** A trigger sets it on insert and on any
    #: update of ``occurred_at``, so the column cannot drift out of step
    #: with the timestamp it describes — not even if a future caller
    #: supplies it. It is mapped here to be discoverable and queryable,
    #: not to be assigned. See migration ``0017``.
    occurred_on: Mapped[date] = mapped_column(Date, nullable=True)

    account_no: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)

    #: Always positive. Direction is carried by ``txn_type``, which removes
    #: a whole class of sign-handling bug from every rule.
    amount: Mapped[MoneyColumn] = mapped_column(nullable=False)

    txn_type: Mapped[TxnType] = mapped_column(
        ENUM(
            TxnType,
            name="txn_type",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    channel: Mapped[Channel] = mapped_column(
        ENUM(
            Channel,
            name="channel",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=Channel.BRANCH,
    )

    counterparty_country: Mapped[str] = mapped_column(String(2), nullable=False, default="BD")
    counterparty_name: Mapped[str | None] = mapped_column(String(200), nullable=True)

    #: The other side's account number, when the source system knows it.
    #:
    #: Nullable because most transactions have no second account: a cash
    #: deposit has none at all, and an inbound wire often carries a name
    #: and no resolvable account. Network detection builds its edges from
    #: this column alone, never from the name — matching parties by name
    #: would merge every customer who shares one into a single node, and
    #: a laundering ring invented out of a common surname is worse than no
    #: ring at all.
    counterparty_account_no: Mapped[str | None] = mapped_column(String(64), nullable=True)
    branch_code: Mapped[str] = mapped_column(String(16), nullable=False, default="0001")
    narration: Mapped[str | None] = mapped_column(String(500), nullable=True)

    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    def __repr__(self) -> str:
        return f"<Transaction {self.txn_id} {self.amount} {self.txn_type}>"


class Customer(Base, TimestampMixin):
    """KYC profile of an account holder.

    ``declared_monthly_income`` is nullable on purpose, and the
    distinction is the whole reason R007 is safe: NULL means *not
    declared*, which the rule must treat as unknown. A ``0.00`` default
    would make every incomplete KYC record an infinite income mismatch and
    bury the real alerts.
    """

    __tablename__ = "customers"
    __table_args__ = (
        Index("ix_customers_risk_pep", "kyc_risk_rating", "is_pep"),
        Index("ix_customers_country", "country"),
        CheckConstraint(
            "declared_monthly_income IS NULL OR declared_monthly_income >= 0",
            name="income_non_negative",
        ),
        CheckConstraint("char_length(country) = 2", name="country_iso2"),
    )

    id: Mapped[str] = uuid_pk()

    #: The bank's own customer identifier (CIF). Unique, and the join key
    #: used by transactions — not the surrogate UUID, so an ingest feed
    #: does not need to resolve internal keys first.
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)

    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    account_opened_at: Mapped[TimestampColumn] = mapped_column(nullable=False)

    kyc_risk_rating: Mapped[RiskLevel] = mapped_column(
        ENUM(
            RiskLevel,
            name="risk_level",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=RiskLevel.LOW,
    )
    occupation: Mapped[str] = mapped_column(String(120), nullable=False, default="")

    declared_monthly_income: Mapped[MoneyColumn | None] = mapped_column(nullable=True)

    #: Politically Exposed Person. An enhanced-due-diligence factor for an
    #: analyst, deliberately not a rule trigger: holding public office is
    #: not a predicate offence, and scoring it as one would flag every
    #: official in the portfolio.
    is_pep: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    country: Mapped[str] = mapped_column(String(2), nullable=False, default="BD")

    # ── Identity fields a filing has to carry ────────────────────────
    #
    # Every FIU intake schema — goAML included — has mandatory identity
    # elements for the subject of a report, and a report that leaves them
    # blank is rejected at intake rather than queried later. They are
    # nullable because a filing may legitimately have to be drafted on a
    # relationship whose KYC record is incomplete: that is itself
    # reportable information, and inventing a value to fill the element
    # would be the one failure worse than an empty one.
    #: National identity number as recorded at onboarding.
    national_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    #: A date, not a timestamp: a date of birth has no time of day, and
    #: storing one would invite a timezone shifting somebody's birthday.
    date_of_birth: Mapped[date | None] = mapped_column(Date, nullable=True)
    #: Branch holding the relationship. Distinct from a transaction's
    #: branch, which is where that transaction happened.
    branch_code: Mapped[str] = mapped_column(String(16), nullable=False, default="0001")

    #: True for generated demo data. Lets the UI badge it and lets a real
    #: deployment refuse to mix fabricated records into live screening.
    is_synthetic: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class ScreeningRun(Base, TimestampMixin):
    """One execution of the engine over a batch.

    Exists so an alert can answer "which run produced me, over what
    inputs, with which thresholds". ``settings_fingerprint`` is the part
    that matters: thresholds are configuration, so reproducing a historical
    verdict means knowing the configuration it ran under. Without it,
    "deterministic" holds only until someone edits ``.env``.
    """

    __tablename__ = "screening_runs"
    __table_args__ = (Index("ix_screening_runs_started", "started_at"),)

    id: Mapped[str] = uuid_pk()
    run_ref: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)

    #: Reference time the run screened against. Replaying with this value
    #: reproduces the verdict; replaying against "now" legitimately differs.
    as_of: Mapped[TimestampColumn] = mapped_column(nullable=False)
    started_at: Mapped[TimestampColumn] = mapped_column(nullable=False)
    finished_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    transactions_screened: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    accounts_screened: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alerts_raised: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rules_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    narrative_duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    llm_calls_made: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    #: Hash of the active threshold configuration. See the class docstring.
    settings_fingerprint: Mapped[HashColumn] = mapped_column(nullable=False)
    #: Hash of the rule set as resolved for this run — ids, templates,
    #: versions and parameters. Settings are no longer the whole story
    #: once rules are stored and versioned: a rule switched off changes
    #: the verdict while leaving every threshold in ``.env`` untouched,
    #: and this is what distinguishes the two in a divergent replay.
    #: Empty on runs recorded before rules became administrable.
    rule_set_fingerprint: Mapped[str] = mapped_column(
        String(64), nullable=False, default="", server_default=""
    )
    #: Detection metrics, populated only for a run over labelled synthetic
    #: data. NULL on production data, where ground truth does not exist.
    metrics: Mapped[JsonbColumn | None] = mapped_column(nullable=True)
    triggered_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    # String target, not an import: the alerts domain already depends on
    # screening for its contracts, and importing Alert here would close
    # that into a cycle. SQLAlchemy resolves the name at mapper config.
    alerts: Mapped[list[Alert]] = relationship(back_populates="run", lazy="raise_on_sql")
