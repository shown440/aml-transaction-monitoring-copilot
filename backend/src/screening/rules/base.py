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
from dataclasses import dataclass, field, replace
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Any, ClassVar, Final, Self

from src.common.clock import day_bucket, ensure_utc
from src.common.money import Money, to_minor, total
from src.config import Settings
from src.constants import DAYS_PER_MONTH, MAX_EVIDENCE_LIST_ITEMS, RiskLevel, Typology
from src.network.graph import NetworkSnapshot
from src.screening.baseline import BaselineSnapshot
from src.screening.constants import TxnType
from src.screening.schemas import CustomerIn, RuleDescriptor, RuleHit, TransactionIn
from src.watchlist.matching import WatchlistSnapshot

__all__ = [
    "EvidenceLink",
    "ParamComparison",
    "ParamDirection",
    "ParamKind",
    "ParamSpec",
    "Rule",
    "RuleBinding",
    "RuleContext",
    "TuningObservation",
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

    #: The account holder's KYC profile, when the caller supplied one.
    #:
    #: One channel for every customer attribute a rule may need — PEP
    #: status, KYC rating, occupation, country — rather than a new
    #: argument on ``screen_account`` per rule. ``None`` means the caller
    #: screened transactions without profiles, and a rule that needs one
    #: must then stay silent rather than guess: an absent KYC record is
    #: unknown, never "not a PEP".
    profile: CustomerIn | None = None

    #: The sanctions and watchlist surface in force at ``as_of``.
    #:
    #: Frozen data — an index, a set of exemptions and the list versions
    #: it was built from — never a repository. A rule that could reach a
    #: session could reach the clock, and the whole determinism guarantee
    #: rests on it not being able to. ``None`` means the caller screened
    #: without lists, and R009 then stays silent: no snapshot is *unknown*,
    #: not "no name is sanctioned".
    watchlist: WatchlistSnapshot | None = None

    #: The counterparty graph this run can see.
    #:
    #: Built once per run from the transactions being screened, so every
    #: account in the run is read against the same graph — an account
    #: screened halfway through cannot see a different network from one
    #: screened first. ``None`` means the caller screened without a graph
    #: and R010/R011 stay silent: no graph is *unknown*, not "no ring".
    network: NetworkSnapshot | None = None

    #: What an ordinary day looks like for the accounts in this run.
    #:
    #: Built once per run from one aggregate query, so every account is
    #: measured against history gathered at the same instant. ``None``
    #: means the caller screened without a baseline, and R005 then applies
    #: the configured absolute limit exactly as it did before baselining
    #: existed — the one rule that reads it degrades to its old behaviour
    #: rather than falling silent, because an absolute limit is still a
    #: real control.
    baseline: BaselineSnapshot | None = None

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
        declared_monthly_income: Money | None = None,
        as_of: datetime,
        settings: Settings,
        profile: CustomerIn | None = None,
        watchlist: WatchlistSnapshot | None = None,
        network: NetworkSnapshot | None = None,
        baseline: BaselineSnapshot | None = None,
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
            # The profile carries the declared income, so a caller that
            # passes a profile need not pass the figure twice — and the
            # two can never disagree about the same customer.
            declared_monthly_income=_resolve_income(declared_monthly_income, profile),
            as_of=ensure_utc(as_of),
            settings=settings,
            profile=profile,
            watchlist=watchlist,
            network=network,
            baseline=baseline,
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
    def is_pep(self) -> bool | None:
        """Tri-state on purpose: ``True``, ``False``, or *not known*.

        Collapsing an absent KYC profile to ``False`` would let a rule
        report "not a politically exposed person" about a customer it has
        never seen. ``None`` forces a rule to say so instead.
        """
        return None if self.profile is None else self.profile.is_pep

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


def _resolve_income(explicit: Money | None, profile: CustomerIn | None) -> Money:
    """The declared income to screen against.

    An explicit figure wins — a caller that passes one is asserting it.
    Otherwise the profile's figure is used, and a caller with neither gets
    zero, which R007 already treats as *not declared* rather than as a
    tiny income.
    """
    if explicit is not None:
        return explicit
    if profile is not None:
        return profile.declared_monthly_income
    return Decimal("0.00")


# ══════════════════════════════════════════════════════════════════════
#  What an administrator may change about a rule
# ══════════════════════════════════════════════════════════════════════


class ParamKind(StrEnum):
    """How a parameter is typed, validated and rendered.

    The UI builds its form from this and the service validates against it,
    so a parameter's type is stated once rather than in three places that
    can disagree.
    """

    MONEY = "money"
    INTEGER = "integer"
    RATIO = "ratio"
    #: A name-similarity threshold, 0–1, held as ``Decimal`` to four
    #: places. Distinct from ``RATIO`` because a ratio is kept as a float
    #: and this one is compared against a ``Decimal`` score that lands in
    #: hashed evidence, where a float is refused outright.
    SIMILARITY = "similarity"
    HOURS = "hours"
    #: A factor applied to a measured figure, such as "five times this
    #: account's median day". Distinct from ``RATIO``, which is bounded at
    #: one and is rendered as a percentage: a multiplier of 5 shown as
    #: "500%" is readable but wrong, and a validator that caps at 1 would
    #: refuse every value this kind exists to express.
    MULTIPLIER = "multiplier"
    COUNTRY_LIST = "country_list"


class ParamDirection(StrEnum):
    """Which way of moving this parameter *reduces* detection.

    This is what lets the service tell a tightening from a loosening
    without a human classifying each field. Raising a threshold means
    fewer transactions breach it, so detection falls; raising a required
    count means fewer patterns qualify, so detection falls too. Lowering a
    score lowers the risk band an account reaches, which can drop it below
    the narrate-and-file line.

    Maker-checker is required for a loosening and not for a tightening,
    so getting this wrong in the permissive direction would let somebody
    quietly weaken the engine alone. Each spec states it explicitly rather
    than inferring it from the name.
    """

    #: Raising the value reduces detection (a threshold, a required count).
    HIGHER_IS_LOOSER = "higher_is_looser"
    #: Lowering the value reduces detection (a score, a severity).
    LOWER_IS_LOOSER = "lower_is_looser"


class Comparison(StrEnum):
    """How a rule compares an observed figure against its threshold.

    Stated because the difference decides what a *new* threshold would
    exclude. R001 fires at ``amount >= threshold``, so moving the
    threshold to exactly the observed amount still catches it; R005 fires
    at ``count > limit``, so a limit equal to the observed count no longer
    does. One operator's difference is one alert.
    """

    #: The rule fires when the observed value is at or above the parameter.
    AT_OR_ABOVE = "at_or_above"
    #: The rule fires when the observed value is strictly above it.
    ABOVE = "above"
    #: The rule fires when the observed value is at or below the parameter.
    AT_OR_BELOW = "at_or_below"


@dataclass(frozen=True, slots=True)
class TuningObservation:
    """Which figure in a hit's evidence a threshold was compared against.

    This is the bridge between an analyst's verdict and a number. A
    disposition says "this alert was a false positive"; it does not say
    *why*, and a threshold cannot be tuned from a verdict alone. What
    makes the verdict actionable is the figure the rule actually weighed:
    the amount that breached, the count that qualified, the ratio that
    cleared.

    Declared on the template rather than inferred from the evidence keys,
    for the same reason :attr:`Rule.reads_network` is declared: guessing
    wrong here is silent. A recommender reading the wrong key would
    confidently propose a threshold derived from an unrelated number, and
    the proposal would look exactly as credible as a correct one.

    A parameter with no observation is simply not recommendable from
    evidence — a country list is the clear case — and the recommender says
    so instead of inventing a figure for it.
    """

    #: The :class:`ParamSpec` name this observation belongs to.
    parameter: str
    #: The evidence key carrying the observed figure, as an exact decimal
    #: string or a number. Minor-unit mirrors are deliberately not used:
    #: the recommender works in the same units an administrator types.
    evidence_key: str
    comparison: Comparison
    #: What the figure is, in words, for the recommendation's own evidence.
    label: str = ""


class ParamComparison(StrEnum):
    """How a rule compares a recorded observation against a parameter.

    Stated rather than inferred. It could *almost* be derived from
    :class:`ParamDirection` — a floor is usually ``higher_is_looser`` and a
    ceiling usually is not — but "usually" is the wrong word to build a
    threshold recommendation on, and the off-by-one between ``>=`` and
    ``>`` is exactly the kind of error that proposes a limit which silences
    a confirmed case.
    """

    #: The rule fires when the observation is at or above the parameter.
    AT_LEAST = "at_least"
    #: The rule fires when the observation is strictly above it.
    ABOVE = "above"
    #: The rule fires when the observation is at or below it (a ceiling).
    AT_MOST = "at_most"
    #: The rule fires when the observation is strictly below it.
    BELOW = "below"

    @property
    def is_floor(self) -> bool:
        """Does raising the parameter make the rule harder to trigger?"""
        return self in (ParamComparison.AT_LEAST, ParamComparison.ABOVE)

    @property
    def is_strict(self) -> bool:
        """Is the comparison exclusive of the parameter's own value?"""
        return self in (ParamComparison.ABOVE, ParamComparison.BELOW)

    def qualifies(self, observed: Decimal, parameter: Decimal) -> bool:
        """Would an observation of ``observed`` satisfy this condition?"""
        if self is ParamComparison.AT_LEAST:
            return observed >= parameter
        if self is ParamComparison.ABOVE:
            return observed > parameter
        if self is ParamComparison.AT_MOST:
            return observed <= parameter
        return observed < parameter


@dataclass(frozen=True, slots=True)
class EvidenceLink:
    """Which recorded observation a parameter is compared against.

    A rule writes its evidence for a human to read. This says which of
    those keys holds the *number the parameter gated*, so the tuning
    service can ask a question nobody could answer before: given what
    analysts concluded about the alerts this rule raised, which value of
    this parameter would have suppressed the false ones and kept every
    confirmed one?

    A parameter without a link gets no recommendation, and the report says
    so explicitly. That is the honest outcome for a window length whose
    observed span the evidence never records, or for a score, which changes
    how loud an alert is and not whether it exists. Guessing the key would
    produce a confident recommendation computed from the wrong column.
    """

    #: The evidence key, exactly as the rule writes it.
    key: str
    #: How the rule compares that observation against the parameter.
    comparison: ParamComparison


@dataclass(frozen=True, slots=True)
class ParamSpec:
    """One editable parameter of a rule template.

    ``name`` is the :class:`~src.config.Settings` field the rule already
    reads. That is deliberate: a rule instance supplies its parameters as
    an overlay on the settings object, so no rule body has to change to
    become configurable, and the seven hand-written rule test suites keep
    testing exactly the code that runs.
    """

    name: str
    label: str
    kind: ParamKind
    direction: ParamDirection
    #: Inclusive bounds, mirroring the ``Field(ge=..., le=...)`` on the
    #: settings field. Stated again here because an administrator editing
    #: a value needs the bound *before* the request, and because
    #: ``model_copy`` does not re-run field validators.
    minimum: Decimal | None = None
    maximum: Decimal | None = None
    unit: str = ""
    help_text: str = ""
    #: Set when the parameter gates a single number the rule records in
    #: its evidence. Left unset deliberately where no such number exists.
    evidence: EvidenceLink | None = None

    @property
    def step(self) -> Decimal:
        """The smallest change this parameter can express.

        A recommendation has to move a threshold by *something*, and that
        something differs by kind: one paisa of money, one unit of a
        count, one basis point of a ratio. Hard-coding "one" would propose
        a money threshold a taka away from the value it meant.
        """
        if self.kind in (ParamKind.INTEGER, ParamKind.HOURS):
            return Decimal(1)
        if self.kind is ParamKind.SIMILARITY:
            return Decimal("0.0001")
        if self.kind is ParamKind.RATIO:
            return Decimal("0.01")
        if self.kind is ParamKind.MULTIPLIER:
            # A tenth. Hundredths of a multiplier are below the precision
            # a behavioural limit can act on: at a median of 8, 5.00 and
            # 5.04 ask for the same 40 transactions.
            return Decimal("0.1")
        return Decimal("0.01")

    def quantise(self, value: Decimal) -> Decimal:
        """Round ``value`` to the precision this parameter is stored at."""
        if self.kind in (ParamKind.INTEGER, ParamKind.HOURS):
            return value.to_integral_value(rounding=ROUND_HALF_UP)
        return value.quantize(self.step, rounding=ROUND_HALF_UP)

    def coerce(self, value: Any) -> Any:
        """Parse a submitted value into what the settings field expects.

        :raises ValueError: when the value is not of the parameter's kind,
            or falls outside its bounds. The message is safe to show.
        """
        if self.kind is ParamKind.COUNTRY_LIST:
            codes = (
                [code.strip().upper() for code in value.split(",")]
                if isinstance(value, str)
                else [str(code).strip().upper() for code in value]
            )
            cleaned = [code for code in codes if code]
            if not cleaned:
                raise ValueError(f"{self.label}: give at least one country code.")
            for code in cleaned:
                if len(code) != 2 or not code.isalpha():
                    raise ValueError(f"{self.label}: '{code}' is not a two-letter country code.")
            # Stored as the comma-joined string the settings field holds.
            return ",".join(cleaned)

        try:
            if self.kind in (ParamKind.INTEGER, ParamKind.HOURS):
                parsed: Any = int(value)
            elif self.kind in (ParamKind.RATIO, ParamKind.MULTIPLIER):
                # The two floats the settings model keeps, and neither is
                # ever money — see RatioField and MultiplierField.
                parsed = float(value)
            elif self.kind is ParamKind.SIMILARITY:
                # Four places, same as the matcher quantises its scores to.
                # A float here would compare unequally against a Decimal
                # score on some values and land in hashed evidence on the
                # rest, so the float is refused the way money is.
                if isinstance(value, float):
                    raise ValueError(
                        f"{self.label}: send an exact decimal string such as "
                        f'"0.8800", not a JSON number.'
                    )
                parsed = Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
            else:
                # Money arrives as an exact decimal string. `Decimal(float)`
                # would import the float's representation error into a
                # threshold that decides filings, so a float is refused.
                if isinstance(value, float):
                    raise ValueError(
                        f"{self.label}: send an exact decimal string such as "
                        f'"1000000.00", not a JSON number.'
                    )
                parsed = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (TypeError, ValueError, ArithmeticError) as error:
            raise ValueError(
                f"{self.label}: {value!r} is not a valid {self.kind.value}."
            ) from error

        as_decimal = Decimal(str(parsed))
        if self.minimum is not None and as_decimal < self.minimum:
            raise ValueError(f"{self.label}: must be at least {self.minimum}.")
        if self.maximum is not None and as_decimal > self.maximum:
            raise ValueError(f"{self.label}: must be at most {self.maximum}.")
        return parsed

    def is_looser(self, before: Any, after: Any) -> bool:
        """Does moving from ``before`` to ``after`` reduce detection?"""
        if self.kind is ParamKind.COUNTRY_LIST:
            # Removing a country stops screening it; adding one cannot
            # reduce detection.
            return not set(_country_codes(after)) >= set(_country_codes(before))
        try:
            left, right = Decimal(str(before)), Decimal(str(after))
        except ArithmeticError:
            return False
        if self.direction is ParamDirection.HIGHER_IS_LOOSER:
            return right > left
        return right < left


def _country_codes(value: Any) -> list[str]:
    if isinstance(value, str):
        return [code.strip().upper() for code in value.split(",") if code.strip()]
    return [str(code).strip().upper() for code in value if str(code).strip()]


@dataclass(frozen=True, slots=True)
class RuleBinding:
    """A stored rule definition, ready to be evaluated.

    What the database holds for one rule, resolved for one point in time.
    A rule *template* is the code that decides; a binding is the identity,
    presentation and parameters an administrator gave one instance of it.
    """

    rule_id: str
    #: Which code template evaluates this rule.
    template_id: str
    rule_name: str
    severity: RiskLevel
    typology: Typology
    regulation_ref: str
    description: str
    #: Settings-field name → value. Validated against the template's specs.
    params: Mapping[str, Any] = field(default_factory=dict)
    version: int = 1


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
    #: Stable identifier for this rule *as a template*, independent of any
    #: one instance's id. An administrator creating a rule picks a template
    #: by this name, and stored definitions reference it — so renaming a
    #: class never orphans a row.
    template_id: ClassVar[str]
    #: What an administrator may change. Empty means "nothing": the rule is
    #: fixed logic with no tunable surface.
    parameters_spec: ClassVar[tuple[ParamSpec, ...]] = ()
    #: Whether this rule reads the counterparty graph.
    #:
    #: Declared rather than inferred, because the consequence of getting it
    #: wrong is silent: a graph rule handed no graph stays quiet, and a
    #: pre-activation backtest would then report "0 alerts" for a rule that
    #: is working perfectly. The checks read this flag to decide whether a
    #: synthetic run has to carry a network at all.
    reads_network: ClassVar[bool] = False
    #: Which stored evidence figure each tunable threshold was compared
    #: against, for the disposition-driven tuning recommender. Empty means
    #: this template's parameters cannot be recommended from evidence, and
    #: the recommender then reports that rather than guessing a key.
    tuning_observations: ClassVar[tuple[TuningObservation, ...]] = ()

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
            # A template without an id cannot be instantiated from the
            # database, which would make the rule invisible to the admin
            # screen while still firing — the worst of both.
            "template_id",
        ):
            if not getattr(cls, attribute, None):
                raise TypeError(f"{cls.__name__} must define a class-level '{attribute}'")

    def __init__(self, binding: RuleBinding | None = None) -> None:
        """Bind a stored definition onto this template.

        Called with no argument for a built-in registered at import, and
        with a binding when the engine resolves a rule from the database.
        The binding's fields become *instance* attributes, which shadow the
        class attributes the rule body already reads — so a template
        instantiated twice with different parameters behaves as two rules
        without a line of its logic changing.
        """
        self._binding = binding
        if binding is None:
            self._params: Mapping[str, Any] = {}
            return

        self.rule_id = binding.rule_id
        self.rule_name = binding.rule_name
        self.severity = binding.severity
        self.typology = binding.typology
        self.regulation_ref = binding.regulation_ref
        self.description = binding.description
        self._params = dict(binding.params)

    @property
    def params(self) -> Mapping[str, Any]:
        """Stored parameter values, empty for an unbound built-in."""
        return self._params

    @property
    def version(self) -> int:
        """Which stored version of this rule is bound, 1 when unbound."""
        return self._binding.version if self._binding is not None else 1

    @classmethod
    def spec_for(cls, name: str) -> ParamSpec | None:
        return next((spec for spec in cls.parameters_spec if spec.name == name), None)

    @classmethod
    def observation_for(cls, name: str) -> TuningObservation | None:
        """The observed figure behind one parameter, when there is one."""
        return next(
            (obs for obs in cls.tuning_observations if obs.parameter == name),
            None,
        )

    def settings_for(self, settings: Settings) -> Settings:
        """This rule's view of the settings: the base, with its overlay.

        A rule reads its thresholds from ``settings``; a bound rule should
        read *its own*. Rather than rewrite seven rule bodies to consult a
        parameter dictionary, the parameters are laid over a copy of the
        settings object, so the body that runs in production is the body
        the hand-written tests exercise.

        Returns the base object unchanged when there is no overlay, which
        keeps the built-in path allocation-free — the engine screens tens
        of thousands of accounts and a defensive copy per rule per account
        would be felt.
        """
        if not self._params:
            return settings
        # Only declared parameters may be overlaid. Without this, a stored
        # row could overwrite any setting at all — the database connection
        # string included — simply by naming it.
        by_name = {spec.name: spec for spec in self.parameters_spec}
        unknown = set(self._params) - set(by_name)
        if unknown:
            raise ValueError(
                f"{self.rule_id}: {sorted(unknown)} are not parameters of template "
                f"'{self.template_id}'."
            )
        # Every value is coerced through its own spec rather than copied in
        # as it arrived. Parameters stored as JSONB come back as strings —
        # a money threshold laid over the settings as "500000.00" would
        # reach a rule body that formats it as a number and raise there,
        # deep inside evaluation, instead of here where the message can
        # name the parameter. Coercing in one place also means the bounds
        # declared on the spec are enforced on every path into the engine.
        overlay = {name: by_name[name].coerce(value) for name, value in self._params.items()}
        return settings.model_copy(update=overlay)

    def context_for(self, ctx: RuleContext, settings: Settings) -> RuleContext:
        """``ctx`` as this rule should see it, with its own settings.

        The derived views (cash, credits, by_day, turnover) are shared by
        reference rather than recomputed: no declared parameter takes part
        in building them, which :meth:`settings_for` enforces.
        """
        overlaid = self.settings_for(settings)
        return ctx if overlaid is settings else replace(ctx, settings=overlaid)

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
        resolved = self.settings_for(settings)
        return RuleDescriptor(
            rule_id=self.rule_id,
            rule_name=self.rule_name,
            severity=self.severity,
            score=self.score(resolved),
            typology=self.typology,
            regulation_ref=self.regulation_ref,
            description=self.description,
            threshold_summary=self.threshold_summary(resolved),
            parameters=self.parameters(resolved),
            template_id=self.template_id,
            version=self.version,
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
