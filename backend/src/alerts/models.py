"""Alerts, rule hits, narratives, dispositions — the case record.

The alert is the output of the deterministic engine and the unit of work
for an analyst. Everything the LLM produces hangs off it as a separate
row, never inside it: a narrative is an *annotation* on a decision that
was already made, and keeping them in different tables makes that
impossible to confuse.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY, ENUM
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.alerts.constants import AlertStatus, DispositionOutcome, NarrativeStatus
from src.constants import RiskLevel, Typology

if TYPE_CHECKING:
    from src.screening.models import ScreeningRun
from src.database import Base, HashColumn, JsonbColumn, TimestampColumn, TimestampMixin, uuid_pk


def _enum(python_enum: type, name: str) -> ENUM:
    """Native PostgreSQL enum bound to a Python enum.

    Native enums rather than ``VARCHAR`` + ``CHECK``: the database rejects
    an unknown status at write time, so a typo in a migration or a manual
    ``UPDATE`` cannot put a case into a state the workflow has no
    transition out of.
    """
    return ENUM(
        python_enum,
        name=name,
        create_type=False,
        values_callable=lambda e: [member.value for member in e],
    )


class Alert(Base, TimestampMixin):
    """A deterministic verdict on one account's activity."""

    __tablename__ = "alerts"
    __table_args__ = (
        # The analyst queue: open cases, worst first.
        Index("ix_alerts_status_score", "status", "total_score"),
        Index("ix_alerts_account_created", "account_no", "created_at"),
        Index("ix_alerts_assigned_status", "assigned_to", "status"),
        Index("ix_alerts_risk_level", "risk_level"),
        # Reporting obligations, as partial indexes: both are small
        # subsets, and both are the basis of a regulatory deadline, so the
        # "what do we still owe the regulator" query must be cheap.
        Index("ix_alerts_pending_ctr", "created_at", postgresql_where="requires_ctr IS TRUE"),
        Index("ix_alerts_pending_str", "created_at", postgresql_where="requires_str IS TRUE"),
        # One alert per (account, evidence). The deduplication guarantee:
        # re-screening unchanged activity upserts instead of queueing the
        # same case again.
        UniqueConstraint("account_no", "evidence_hash", name="uq_alerts_account_evidence"),
        CheckConstraint("total_score >= 0", name="score_non_negative"),
        CheckConstraint(
            "NOT (requires_ctr IS TRUE AND 'R001' <> ALL(rule_ids))",
            name="ctr_requires_r001",
        ),
    )

    #: Derived from the evidence hash, not random — see
    #: ``core.hashing.derive_alert_id``.
    id: Mapped[str] = mapped_column(String(32), primary_key=True)

    run_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("screening_runs.id", ondelete="SET NULL"), nullable=True
    )
    account_no: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_id: Mapped[str] = mapped_column(String(64), nullable=False)

    as_of: Mapped[TimestampColumn] = mapped_column(nullable=False)

    #: Transaction ids in scope, as an array rather than a join table.
    #: ``transactions`` is partitioned, so a foreign key would need the
    #: partition key too; and the alert's scope is a fixed historical fact,
    #: not a mutable association.
    txn_ids: Mapped[list[str]] = mapped_column(ARRAY(String(64)), nullable=False)
    #: Denormalised for queue filtering — "show me every structuring
    #: alert" must not join to ``rule_hits``.
    rule_ids: Mapped[list[str]] = mapped_column(ARRAY(String(8)), nullable=False)

    total_score: Mapped[int] = mapped_column(Integer, nullable=False)
    risk_level: Mapped[RiskLevel] = mapped_column(_enum(RiskLevel, "risk_level"), nullable=False)

    #: Mechanical threshold fact.
    requires_ctr: Mapped[bool] = mapped_column(nullable=False, default=False)
    #: Suspicion judgement. Independent of ``requires_ctr`` by design.
    requires_str: Mapped[bool] = mapped_column(nullable=False, default=False)

    evidence_hash: Mapped[HashColumn] = mapped_column(nullable=False)

    status: Mapped[AlertStatus] = mapped_column(
        _enum(AlertStatus, "alert_status"), nullable=False, default=AlertStatus.OPEN
    )
    assigned_to: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    closed_at: Mapped[TimestampColumn | None] = mapped_column(nullable=True)

    # ``raise_on_sql`` rather than ``noload`` on every relationship that
    # is not explicitly eager-loaded. Both refuse to lazy-load, which is
    # mandatory here: an implicit lazy load inside an async session emits
    # SQL on a greenlet that cannot await it. The difference is the
    # failure mode. ``noload`` answers ``None``/``[]`` — a silent wrong
    # answer, and on an alert's narratives or dispositions a silent wrong
    # answer is an audit defect. ``raise_on_sql`` raises instead, so the
    # missing eager load is found in a test rather than in a filing.
    #
    # Access to an already-loaded relationship still works, so this costs
    # nothing where the query did the right thing.
    #
    # String target: ScreeningRun lives in the screening domain.
    run: Mapped[ScreeningRun | None] = relationship(back_populates="alerts", lazy="raise_on_sql")
    rule_hits: Mapped[list[RuleHitRecord]] = relationship(
        back_populates="alert",
        lazy="selectin",
        cascade="all, delete-orphan",
        order_by="RuleHitRecord.rule_id",
    )
    narratives: Mapped[list[NarrativeRecord]] = relationship(
        back_populates="alert", lazy="raise_on_sql", cascade="all, delete-orphan"
    )
    dispositions: Mapped[list[Disposition]] = relationship(
        back_populates="alert", lazy="raise_on_sql", cascade="all, delete-orphan"
    )


class RuleHitRecord(Base, TimestampMixin):
    """One rule firing, with its structured evidence.

    A row per hit, not a JSON blob on the alert. That makes "which rule
    produces the most false positives" a ``GROUP BY`` instead of a
    JSON-walking script — and that question is the input to every
    threshold-tuning decision the team will make.
    """

    __tablename__ = "rule_hits"
    __table_args__ = (
        Index("ix_rule_hits_alert", "alert_id"),
        Index("ix_rule_hits_rule_created", "rule_id", "created_at"),
        # GIN on the evidence: lets an investigator ask "every alert whose
        # evidence mentions this branch code" without a full scan.
        Index("ix_rule_hits_evidence_gin", "evidence", postgresql_using="gin"),
        CheckConstraint("score >= 0 AND score <= 100", name="score_in_range"),
    )

    id: Mapped[str] = uuid_pk()
    alert_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )

    rule_id: Mapped[str] = mapped_column(String(8), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(120), nullable=False)
    severity: Mapped[RiskLevel] = mapped_column(_enum(RiskLevel, "risk_level"), nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    typology: Mapped[Typology] = mapped_column(_enum(Typology, "typology"), nullable=False)

    evidence: Mapped[JsonbColumn] = mapped_column(nullable=False, default=dict)
    #: The clause this hit is justified by. Non-null: an alert an auditor
    #: cannot trace back to a rule is not defensible.
    regulation_ref: Mapped[str] = mapped_column(String(200), nullable=False)

    alert: Mapped[Alert] = relationship(back_populates="rule_hits", lazy="raise_on_sql")


class NarrativeRecord(Base, TimestampMixin):
    """An LLM-drafted (or template) narrative for an alert.

    Versioned rather than overwritten — several rows per alert are normal.
    A regenerated narrative must not destroy the one an analyst already
    read and may have acted on, and comparing drafts across models is how
    the provider choice gets evaluated.
    """

    __tablename__ = "narratives"
    __table_args__ = (
        Index("ix_narratives_alert_created", "alert_id", "created_at"),
        Index("ix_narratives_status", "status"),
        CheckConstraint(
            "typology_confidence >= 0 AND typology_confidence <= 1",
            name="confidence_in_range",
        ),
    )

    id: Mapped[str] = uuid_pk()
    alert_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )

    typology: Mapped[Typology] = mapped_column(_enum(Typology, "typology"), nullable=False)
    typology_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)

    summary_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    summary_bn: Mapped[str] = mapped_column(Text, nullable=False, default="")
    str_draft_en: Mapped[str] = mapped_column(Text, nullable=False, default="")
    recommended_actions: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list
    )

    status: Mapped[NarrativeStatus] = mapped_column(
        _enum(NarrativeStatus, "narrative_status"), nullable=False
    )
    #: Provider and model, e.g. ``ollama:llama3.1:8b`` or
    #: ``fallback:template(llm_unavailable)``. An auditor asking what wrote
    #: a filing gets a specific answer.
    model_used: Mapped[str] = mapped_column(String(120), nullable=False)

    #: Evidence this narrative describes. If the alert is re-screened and
    #: the hash changes, the narrative is stale by definition.
    evidence_hash: Mapped[HashColumn] = mapped_column(nullable=False)
    generation_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    #: Figures the model cited that the evidence did not contain. Non-empty
    #: means the guardrail rejected the draft.
    guardrail_notes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, default=list)

    alert: Mapped[Alert] = relationship(back_populates="narratives", lazy="raise_on_sql")


class Disposition(Base, TimestampMixin):
    """An analyst's recorded conclusion on an alert.

    The feedback loop. Aggregated per rule, dispositions say which rules
    earn their place and which are generating noise — the evidence a
    threshold change should be based on, rather than a guess.
    """

    __tablename__ = "alert_dispositions"
    __table_args__ = (
        Index("ix_dispositions_alert", "alert_id"),
        Index("ix_dispositions_outcome_created", "outcome", "created_at"),
        CheckConstraint("length(rationale) >= 10", name="rationale_substantive"),
    )

    id: Mapped[str] = uuid_pk()
    alert_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("alerts.id", ondelete="CASCADE"), nullable=False
    )
    #: ``RESTRICT``: a disposition must always name its author. Deleting
    #: the user would orphan a judgement someone is accountable for.
    decided_by: Mapped[str] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    outcome: Mapped[DispositionOutcome] = mapped_column(
        _enum(DispositionOutcome, "disposition_outcome"), nullable=False
    )
    #: Free text, minimum length enforced in the database. "FP" is not a
    #: rationale a regulator will accept three years later.
    rationale: Mapped[str] = mapped_column(Text, nullable=False)

    previous_status: Mapped[AlertStatus] = mapped_column(
        _enum(AlertStatus, "alert_status"), nullable=False
    )
    new_status: Mapped[AlertStatus] = mapped_column(
        _enum(AlertStatus, "alert_status"), nullable=False
    )

    alert: Mapped[Alert] = relationship(back_populates="dispositions", lazy="raise_on_sql")
