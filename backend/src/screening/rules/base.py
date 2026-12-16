"""The rule contract and the shared context every rule reads.

Two problems this module solves.

**Repetition.** In the original single-function design each rule re-sorted
the account's transactions, re-filtered cash from non-cash and re-bucketed
by day. Seven rules over an account meant seven passes and seven chances
for two rules to disagree about what "a day" or "cash" means.
:class:`RuleContext` computes those views **once** per account and hands
them to every rule, so the definitions are shared by construction.

**Reproducibility.** No rule may call ``utc_now()``. The screening
reference time arrives as ``ctx.as_of``, which is what makes a run
replayable: an auditor re-screening last month's data with last month's
``as_of`` gets byte-identical hits and the same ``evidence_hash``. A rule
reaching for the wall clock would silently break that guarantee, so the
clock simply is not in scope.

Adding a rule
-------------
Subclass :class:`Rule`, decorate with ``@register_rule``, implement
``evaluate``. The engine, the ``GET /rules`` catalogue, the OpenAPI schema
and the frontend rule reference all pick it up with no further edits.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, ClassVar, Final, Self

from src.common.clock import day_bucket, ensure_utc
from src.common.money import Money, to_minor, total
from src.config import Settings
from src.constants import DAYS_PER_MONTH, MAX_EVIDENCE_LIST_ITEMS, RiskLevel, Typology
from src.screening.constants import TxnType
from src.screening.schemas import RuleDescriptor, RuleHit, TransactionIn

__all__ = [
    "Rule",
    "RuleContext",
    "evidence_amounts",
    "hours_between",
    "percentage",
    "truncate_list",
]


# ══════════════════════════════════════════════════════════════════════
#  Shared, precomputed view of one account
# ══════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True)
class RuleContext:
    """Everything a rule may look at, computed once per account.

    Frozen and built from tuples: a rule cannot mutate what the next rule
    will read, so the order rules run in can never change the outcome.
    """

    account_no: str
    customer_id: str
    #: Chronological. Every rule relies on this ordering rather than sorting.
    transactions: tuple[TransactionIn, ...]
    declared_monthly_income: Money
    #: Screening reference time. Replay this to reproduce the verdict.
    as_of: datetime
    settings: Settings

    # ── Derived views ────────────────────────────────────────────────
    cash: tuple[TransactionIn, ...] = field(default=())
    credits: tuple[TransactionIn, ...] = field(default=())
    debits: tuple[TransactionIn, ...] = field(default=())
    by_day: Mapping[str, tuple[TransactionIn, ...]] = field(default_factory=dict)
    turnover: Money = field(default=Decimal("0.00"))

    @classmethod
    def build(
        cls,
        *,
        account_no: str,
        customer_id: str,
        transactions: Iterable[TransactionIn],
        declared_monthly_income: Money,
        as_of: datetime,
        settings: Settings,
    ) -> Self:
        """Compute every shared view in a single pass over the account.

        One sort plus one linear scan, whatever the rule count. Adding an
        eighth rule costs no extra traversal.
        """
        ordered = tuple(sorted(transactions, key=lambda txn: txn.occurred_at))

        cash: list[TransactionIn] = []
        credits: list[TransactionIn] = []
        debits: list[TransactionIn] = []
        buckets: dict[str, list[TransactionIn]] = {}

        for txn in ordered:
            kind: TxnType = txn.txn_type
            if kind.is_cash:
                cash.append(txn)
            if kind.is_credit:
                credits.append(txn)
            if kind.is_debit:
                debits.append(txn)
            buckets.setdefault(day_bucket(txn.occurred_at), []).append(txn)

        return cls(
            account_no=account_no,
            customer_id=customer_id,
            transactions=ordered,
            declared_monthly_income=declared_monthly_income,
            as_of=ensure_utc(as_of),
            settings=settings,
            cash=tuple(cash),
            credits=tuple(credits),
            debits=tuple(debits),
            by_day={day: tuple(rows) for day, rows in buckets.items()},
            turnover=total(txn.amount for txn in ordered),
        )

    # ── Convenience accessors ────────────────────────────────────────

    @property
    def is_empty(self) -> bool:
        return not self.transactions

    @property
    def observed_span_days(self) -> int:
        """Calendar days covered by the account's history, floored at 1.

        A floor of 1 keeps R007 from dividing by zero on a single-day
        account, and is reported in that rule's evidence so the period used
        is never implicit.
        """
        if len(self.transactions) < 2:
            return 1
        span = self.transactions[-1].occurred_at - self.transactions[0].occurred_at
        return max(span.days, 1)

    @property
    def observed_months(self) -> Decimal:
        """Observation window in months, for income comparison.

        Quantised to two places. Unquantised, ``83 / 30`` yields
        ``2.766666666666666666666666667`` — 28 significant digits of false
        precision that would land verbatim in an evidence payload and the
        audit hash, and would read as absurd beside a figure rounded to
        the paisa.
        """
        months = Decimal(self.observed_span_days) / DAYS_PER_MONTH
        return max(months.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), Decimal("1.00"))

    def cash_in_band(self, floor: Money, ceiling: Money) -> tuple[TransactionIn, ...]:
        """Cash transactions in ``[floor, ceiling)``.

        Half-open on purpose. An amount *equal to* the reporting threshold
        is a CTR event (R001), not structuring (R002) — if the band were
        closed at the top, one transaction would fire both rules and the
        account would be double-scored for a single fact.
        """
        return tuple(txn for txn in self.cash if floor <= txn.amount < ceiling)


# ══════════════════════════════════════════════════════════════════════
#  Rule contract
# ══════════════════════════════════════════════════════════════════════


class Rule(ABC):
    """One deterministic AML rule.

    Subclass invariants, all of them load-bearing:

    * **No LLM, no network, no database.** Pure function of the context.
    * **No wall clock, no randomness.** Same input ⇒ same output, forever.
    * **Structured evidence.** A dict of named figures, never a sentence.
    * **A regulation reference.** An auditor must be able to walk from an
      alert back to the clause that justifies it.
    """

    rule_id: ClassVar[str]
    rule_name: ClassVar[str]
    severity: ClassVar[RiskLevel]
    typology: ClassVar[Typology]
    regulation_ref: ClassVar[str]
    #: One-sentence plain-language description, served by ``GET /rules``.
    description: ClassVar[str]

    def __init_subclass__(cls, **kwargs: Any) -> None:
        """Fail at import if a rule is missing required metadata.

        A rule without a ``regulation_ref`` produces an untraceable alert.
        Catching that when the module loads is better than discovering it
        in an audit.
        """
        super().__init_subclass__(**kwargs)
        if ABC in cls.__bases__:
            return
        for attribute in (
            "rule_id",
            "rule_name",
            "severity",
            "typology",
            "regulation_ref",
            "description",
        ):
            if not getattr(cls, attribute, None):
                raise TypeError(f"{cls.__name__} must define a class-level '{attribute}'")

    # ── Required behaviour ───────────────────────────────────────────

    @abstractmethod
    def score(self, settings: Settings) -> int:
        """Points this rule contributes when it fires.

        Read from settings rather than hardcoded, so a portfolio can be
        retuned by configuration after the false-positive rate is known.
        """

    @abstractmethod
    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        """Return every hit for this account. Empty list when silent."""

    @abstractmethod
    def threshold_summary(self, settings: Settings) -> str:
        """Human-readable trigger condition, with live threshold values."""

    def parameters(self, settings: Settings) -> dict[str, str]:
        """Live parameter values behind this rule, for the catalogue.

        Default is empty; rules override. Reported as strings because they
        are for display, and because a monetary parameter must not be
        rendered through a float on its way to the screen.
        """
        return {}

    # ── Shared helpers ───────────────────────────────────────────────

    def hit(self, settings: Settings, evidence: dict[str, Any]) -> RuleHit:
        """Build this rule's ``RuleHit``.

        Every rule constructs its hit through here, so the id, name,
        severity, typology, score and regulation reference can only ever
        come from one place. Spelling those six fields out inside each
        rule body would be seven chances to mistype a rule id and quietly
        break the audit trail.
        """
        return RuleHit(
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=self.severity,
            score=self.score(settings),
            typology=self.typology,
            evidence=evidence,
            regulation_ref=self.regulation_ref,
        )

    def describe(self, settings: Settings) -> RuleDescriptor:
        """Catalogue entry built from this object and the live settings.

        ``GET /rules`` is therefore generated, not maintained: the
        documented threshold is the enforced threshold, always.
        """
        return RuleDescriptor(
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=self.severity,
            score=self.score(settings),
            typology=self.typology,
            regulation_ref=self.regulation_ref,
            description=self.description,
            threshold_summary=self.threshold_summary(settings),
            parameters=self.parameters(settings),
        )

    def __repr__(self) -> str:
        return f"<{self.rule_id} {self.rule_name}>"


# ══════════════════════════════════════════════════════════════════════
#  Evidence helpers
# ══════════════════════════════════════════════════════════════════════


#: Evidence payloads carry **no floats**, only exact decimals and strings.
#:
#: Not pedantry. An evidence payload is hashed into ``evidence_hash``, and
#: a float's shortest-repr can differ between platforms and interpreter
#: versions — so ``0.1 + 0.2`` serialised on one machine and re-serialised
#: on another can disagree, and the engine would report tampering where
#: there was none. :func:`src.common.hashing.canonical_json` refuses
#: floats outright; these two helpers are how derived ratios and durations
#: get into a payload safely.
_TWO_PLACES: Final[Decimal] = Decimal("0.01")


def hours_between(start: datetime, end: datetime) -> Decimal:
    """Elapsed hours as an exact 2-decimal value, for evidence payloads."""
    seconds = Decimal(str((end - start).total_seconds()))
    return (seconds / Decimal(3600)).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def percentage(part: int, whole: int) -> Decimal:
    """``part`` as an exact 2-decimal percentage of ``whole``.

    Returns zero on a zero denominator: an empty account is ordinary input
    for a rule, not an exceptional condition.
    """
    if whole == 0:
        return Decimal("0.00")
    ratio_value = Decimal(part) * Decimal(100) / Decimal(whole)
    return ratio_value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def truncate_list(items: Sequence[Any], limit: int = MAX_EVIDENCE_LIST_ITEMS) -> list[Any]:
    """Cap a list before it enters an evidence payload.

    A velocity alert can span hundreds of transactions. Writing all of them
    into JSONB bloats the row and the audit hash for no analytical gain, so
    the list is capped and the full count is reported separately.
    """
    return list(items[:limit])


def evidence_amounts(transactions: Iterable[TransactionIn]) -> list[dict[str, Any]]:
    """Render transactions for an evidence payload.

    Amounts appear as an exact decimal **string** plus integer minor units.
    Never a float: this payload is hashed into ``evidence_hash`` and shown
    to an LLM, and a figure that reformats between runs would both break
    reproducibility and give the model a wrong number to quote.
    """
    return [
        {
            "txn_id": txn.txn_id,
            "occurred_at": txn.occurred_at.isoformat(),
            "amount": format(txn.amount, "f"),
            "amount_minor": to_minor(txn.amount),
            "txn_type": txn.txn_type.value,
            "branch_code": txn.branch_code,
            "counterparty_country": txn.counterparty_country,
        }
        for txn in transactions
    ]
