"""Screening contracts: transaction inputs and rule-engine output.

``AlertOut`` is defined here rather than in ``alerts`` because the
screening engine produces it — the producer owns the cross-stage
contract, and the alerts domain consumes it.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any, Self

from pydantic import Field, computed_field, field_validator, model_validator

from src.alerts.constants import AlertStatus

# ScreeningResult carries the narratives a run produced, and a
# narrative is an alerts-domain artefact. A real import, not a
# TYPE_CHECKING one: Pydantic resolves field types when the class is
# created, so a deferred import leaves the model unbuilt. The
# direction is one-way — alerts.schemas never imports screening.
from src.alerts.schemas import NarrativeOut
from src.common.money import Money, to_minor
from src.common.schemas.base import (
    CountryCode,
    MoneyDecimal,
    Schema,
    Score,
    UtcDatetime,
)
from src.constants import RiskLevel, Typology
from src.screening.constants import Channel, TxnType


class CustomerIn(Schema):
    """KYC profile. ``declared_monthly_income`` is what R007 measures against."""

    customer_id: str = Field(min_length=1, max_length=64)
    full_name: str = Field(min_length=1, max_length=200)
    account_opened_at: UtcDatetime
    kyc_risk_rating: RiskLevel = RiskLevel.LOW
    occupation: str = Field(default="", max_length=120)
    declared_monthly_income: MoneyDecimal = Decimal("0.00")
    is_pep: bool = Field(
        default=False,
        description="Politically Exposed Person — an aggravating factor, never a verdict",
    )
    country: CountryCode = "BD"
    #: Identity fields a regulatory filing has to carry. Optional,
    #: because an incomplete KYC record is a real state and filling the
    #: gap with a placeholder would put the placeholder in a report.
    national_id: str | None = Field(default=None, max_length=32)
    date_of_birth: date | None = None
    branch_code: str = Field(default="0001", max_length=16)

    @field_validator("declared_monthly_income", mode="after")
    @classmethod
    def _income_may_be_zero(cls, value: Money) -> Money:
        """Zero means "not declared", which R007 treats as unknown.

        A zero income must never behave like a tiny income — dividing by it
        would make every customer look like a 100% mismatch, flooding the
        queue with false positives on incomplete KYC records.
        """
        return value


class TransactionIn(Schema):
    """One transaction as submitted for screening.

    ``amount`` is always positive. Direction lives in ``txn_type``, so no
    rule has to reason about a sign — a whole class of bug removed by the
    data model rather than by care.
    """

    txn_id: str = Field(min_length=1, max_length=64)
    account_no: str = Field(min_length=1, max_length=64)
    customer_id: str = Field(min_length=1, max_length=64)
    occurred_at: UtcDatetime
    amount: MoneyDecimal
    txn_type: TxnType
    counterparty_country: CountryCode = "BD"
    counterparty_name: str | None = Field(default=None, max_length=200)
    #: The other side's account, where the source system knows it.
    #:
    #: Optional, and the optionality is the point: a cash deposit has no
    #: counterparty account, and a feed from a core banking system often
    #: carries a name without one. Network detection reads this field and
    #: nothing else — a name is not an identity, and two people called
    #: "Mohammad Rahman" are not one node on a graph. Where it is absent
    #: the transaction simply contributes no edge, and the rules say how
    #: many such transactions they had to ignore rather than quietly
    #: treating the account as unconnected.
    counterparty_account_no: str | None = Field(default=None, max_length=64)
    channel: Channel = Channel.BRANCH
    branch_code: str = Field(default="0001", max_length=16)
    narration: str | None = Field(default=None, max_length=500)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def amount_minor(self) -> int:
        """Amount in integer minor units, for exact client-side arithmetic."""
        return to_minor(self.amount)


class RuleHit(Schema):
    """One rule firing, with the evidence that caused it.

    ``evidence`` is a ``dict``, never prose. That makes it assertable in a
    test, renderable in an audit UI, hashable for reproducibility, and
    safe to hand an LLM — structured JSON carries no rhetorical slant that
    could nudge the model toward a conclusion.
    """

    rule_id: str = Field(pattern=r"^R\d{3}$")
    rule_name: str
    severity: RiskLevel
    score: Score
    typology: Typology
    evidence: dict[str, Any] = Field(default_factory=dict)
    regulation_ref: str = Field(
        description="Citation an auditor can follow from alert back to rule"
    )


class RuleDescriptor(Schema):
    """Self-describing rule metadata served by ``GET /rules``.

    Built from the live rule objects and the live settings, so the
    documented threshold is by construction the threshold being enforced.
    A hand-maintained catalogue drifts the first time a limit changes.
    """

    rule_id: str
    rule_name: str
    severity: RiskLevel
    score: Score
    typology: Typology
    regulation_ref: str
    description: str
    threshold_summary: str
    parameters: dict[str, str]
    #: Which code template decides this rule. Built-ins and
    #: administrator-created instances of the same template share it.
    template_id: str = ""
    #: Which stored version of the definition is in force.
    version: int = 1
    is_enabled: bool = True


class AlertOut(Schema):
    """A deterministic verdict on one account. No LLM involved.

    ``evidence_hash`` fingerprints the rule hits, and ``alert_id`` derives
    from it, so screening the same unchanged account twice produces the
    same alert rather than a duplicate case.
    """

    alert_id: str
    account_no: str
    customer_id: str
    created_at: UtcDatetime
    as_of: UtcDatetime = Field(
        description="Screening reference time — replay this value to reproduce the verdict"
    )
    txn_ids: list[str]
    rule_hits: list[RuleHit]
    total_score: int = Field(ge=0)
    risk_level: RiskLevel
    requires_ctr: bool = Field(
        default=False,
        description="Mandatory cash threshold report — a fact, not a suspicion",
    )
    requires_str: bool = Field(
        default=False,
        description="Suspicion judgement warranting a report to the regulator",
    )
    evidence_hash: str = Field(min_length=64, max_length=64)
    status: AlertStatus = AlertStatus.OPEN
    assigned_to: str | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def rule_ids(self) -> list[str]:
        return [hit.rule_id for hit in self.rule_hits]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def score_breakdown(self) -> dict[str, int]:
        """Score as a sum of named, per-rule contributions.

        The reason the score is additive rather than a weighted model: a
        compliance officer can be shown *why* an account reached 85 without
        anyone explaining a formula.

        Keyed by rule, so a rule that raised several hits appears once —
        matching how the total is computed. See
        :func:`src.screening.scoring.score_by_rule` for why hits must
        not each contribute.
        """
        from src.screening.scoring import score_by_rule

        return score_by_rule(self.rule_hits)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def hit_counts(self) -> dict[str, int]:
        """How many times each rule fired.

        Kept separate from the score: multiplicity informs the analyst
        without inflating the risk band.
        """
        counts: dict[str, int] = {}
        for hit in self.rule_hits:
            counts[hit.rule_id] = counts.get(hit.rule_id, 0) + 1
        return dict(sorted(counts.items()))

    @model_validator(mode="after")
    def _ctr_requires_r001(self) -> Self:
        """``requires_ctr`` is true only when the threshold rule actually fired.

        CTR and STR are independent flags, and this invariant is what keeps
        them from collapsing into each other — the single most common
        modelling error in this domain, producing either over-filing or
        under-filing.
        """
        if self.requires_ctr and "R001" not in {hit.rule_id for hit in self.rule_hits}:
            raise ValueError("requires_ctr set without an R001 hit")
        return self


class EngineMetrics(Schema):
    """Detection quality against injected ground truth.

    Only computable because the generator labels what it injects. This is
    what separates a measured engine from an asserted one.
    """

    injected_suspicious: int
    alerts_raised: int
    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    f1: float = Field(ge=0.0, le=1.0)
    per_rule_hits: dict[str, int] = Field(default_factory=dict)


class ScreeningResult(Schema):
    """Full pipeline output for one screening run."""

    run_id: str
    transactions_screened: int
    accounts_screened: int
    alerts_raised: int
    alerts: list[AlertOut]
    narratives: list[NarrativeOut] = Field(default_factory=list)
    rules_duration_ms: float = Field(ge=0)
    narrative_duration_ms: float = Field(ge=0)
    llm_calls_made: int = Field(ge=0)
    llm_calls_avoided: int = Field(
        ge=0,
        description="Transactions that never reached a model — the architectural saving",
    )
    metrics: EngineMetrics | None = None
    #: How wide the counterparty graph was for this run.
    #:
    #: Reported here rather than inside a rule's evidence, and the reason
    #: is the determinism guarantee: these counts grow as transactions
    #: arrive, so an alert carrying them would hash differently on every
    #: replay and a perfectly reproduced finding would be reported as
    #: diverged. The *limit* a network finding is subject to is stated in
    #: the hit itself, as a constant; the size of the data behind it
    #: belongs to the run.
    network_scope: dict[str, int] = Field(
        default_factory=dict,
        description="Accounts, transfers and unlinked transfers in the graph this run screened",
    )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def flag_rate_pct(self) -> float:
        if self.accounts_screened == 0:
            return 0.0
        return round(100 * self.alerts_raised / self.accounts_screened, 2)
