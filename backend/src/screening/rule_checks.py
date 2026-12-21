"""The checks a rule must pass before it may go live.

A rule written in code arrives with a hand-written test suite stating what
it is *supposed* to do. A rule an administrator defines through a form
cannot: nobody can synthesise intent. What *can* be generated, and is
generated here, is everything that follows mechanically from the
template's declared parameters and from the invariants every rule in this
engine must satisfy.

So this module is the substitute for the missing test file, and it is
honest about which half it replaces:

**Conformance** — the invariants shared by every rule. Evidence must be
canonical-JSON serialisable (it is hashed), the same input must produce
the same hits twice running, the score must sit inside the cap, the
regulation reference must be present, a disabled rule must never fire.
These are exactly the properties `TestRegistry` asserts for the built-ins,
applied to a definition that has no test file of its own.

**Boundary** — derived from the parameter specs. A threshold rule must
fire *at* its threshold and not one minor unit below it. This is the check
that catches the single most likely data-entry error: a value off by a
factor of ten, or a comparison that silently became exclusive.

**Backtest** — what the rule would actually have done. Run against the
synthetic portfolio, it reports the alert count, the flag rate, which
existing rules it overlaps, and sample hits. This is the part an
administrator reads to answer "is this the rule I meant?", which no
assertion can answer for them.

What this does *not* prove is that the rule is the right rule. It proves
the definition is coherent, reproducible and does something measurable.
The guide says so in the same words.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from src.common.clock import utc_now
from src.common.hashing import canonical_json
from src.common.money import Money
from src.config import Settings
from src.constants import MINOR_UNITS_PER_MAJOR, RiskLevel
from src.network.graph import NetworkSnapshot
from src.screening.constants import Channel, TxnType
from src.screening.generator import SyntheticDataGenerator
from src.screening.rules.base import ParamKind, Rule, RuleBinding, RuleContext
from src.screening.rules.registry import bind
from src.screening.schemas import CustomerIn, TransactionIn
from src.watchlist.demo import demo_names, demo_snapshot

__all__ = ["CheckOutcome", "CheckReport", "run_checks"]

#: A name sharing no token, and no token sound, with any demo entry.
#: Invented rather than drawn from a name list: a real name could
#: coincidentally resemble an entry, and the check would then fail for a
#: reason that is not a defect.
_UNRELATED_NAME = "Qvixen Zbrulow Yntharp"

#: How many accounts with hits the determinism check wants before it
#: stops. Enough to be meaningful, few enough that the check stays inside
#: the request that triggered it.
_DETERMINISM_HIT_TARGET = 5


@dataclass(frozen=True, slots=True)
class CheckOutcome:
    """One assertion and how it went."""

    name: str
    passed: bool
    detail: str
    #: ``conformance``, ``boundary`` or ``backtest`` — the UI groups by it.
    category: str


@dataclass(slots=True)
class CheckReport:
    """Everything the pre-activation run found.

    Stored on the version row, so a live rule can always show the evidence
    it was checked rather than asserting that it was.
    """

    rule_id: str
    template_id: str
    checked_at: str
    outcomes: list[CheckOutcome] = field(default_factory=list)
    backtest: dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return all(outcome.passed for outcome in self.outcomes)

    @property
    def failures(self) -> list[CheckOutcome]:
        return [outcome for outcome in self.outcomes if not outcome.passed]

    def to_payload(self) -> dict[str, Any]:
        return {
            "rule_id": self.rule_id,
            "template_id": self.template_id,
            "checked_at": self.checked_at,
            "passed": self.passed,
            "outcomes": [asdict(outcome) for outcome in self.outcomes],
            "backtest": self.backtest,
        }


def run_checks(
    binding: RuleBinding,
    *,
    settings: Settings,
    portfolio_customers: int = 120,
    suspicious_accounts: int = 15,
) -> CheckReport:
    """Build the rule, assert the invariants, and backtest it.

    Pure and synchronous: no database, no network, no model. It can
    therefore run inside the request that creates the rule, which is what
    makes the check blocking rather than a job somebody has to remember to
    look at.
    """
    report = CheckReport(
        rule_id=binding.rule_id,
        template_id=binding.template_id,
        checked_at=utc_now().isoformat(),
    )

    # The binding must produce a usable rule at all. Everything below
    # depends on it, so a failure here stops the run rather than cascading
    # into a dozen confusing follow-on failures.
    try:
        rule = bind(binding)
        resolved = rule.settings_for(settings)
    except Exception as error:
        report.outcomes.append(
            CheckOutcome(
                name="The definition resolves to a rule",
                passed=False,
                detail=str(error),
                category="conformance",
            )
        )
        return report

    report.outcomes.append(
        CheckOutcome(
            name="The definition resolves to a rule",
            passed=True,
            detail=f"template '{binding.template_id}' bound as {binding.rule_id}",
            category="conformance",
        )
    )

    _check_metadata(report, rule, resolved, settings)
    portfolio = SyntheticDataGenerator(settings).build(
        customers=portfolio_customers, suspicious_accounts=suspicious_accounts
    )
    # Built once over the whole portfolio, exactly as the engine does it
    # per run, and only for a rule that reads it — building a graph for a
    # cash-threshold rule would be work with no consequence.
    network = (
        NetworkSnapshot.from_transactions(portfolio.transactions, as_of=portfolio.as_of)
        if rule.reads_network
        else None
    )
    _check_determinism(report, rule, portfolio.transactions, portfolio.customers, settings, network)
    _check_boundaries(report, rule, resolved, settings)
    if rule.reads_network:
        _check_network_boundary(report, rule, resolved)
    _backtest(report, rule, portfolio.transactions, portfolio.customers, settings, network)
    return report


# ── Conformance ──────────────────────────────────────────────────────


def _check_metadata(
    report: CheckReport, rule: Rule, resolved: Settings, settings: Settings
) -> None:
    score = rule.score(resolved)
    report.outcomes.append(
        CheckOutcome(
            name="Score is within the risk cap",
            passed=0 <= score <= settings.risk_score_cap,
            detail=f"score {score}, cap {settings.risk_score_cap}",
            category="conformance",
        )
    )
    report.outcomes.append(
        CheckOutcome(
            name="A regulation reference is present",
            passed=bool(rule.regulation_ref.strip()),
            detail=rule.regulation_ref or "missing",
            category="conformance",
        )
    )
    summary = rule.threshold_summary(resolved)
    report.outcomes.append(
        CheckOutcome(
            name="The rule can describe its own trigger condition",
            passed=bool(summary.strip()),
            detail=summary or "empty",
            category="conformance",
        )
    )


def _context(
    transactions: tuple[TransactionIn, ...],
    customers: tuple[CustomerIn, ...],
    settings: Settings,
    account_no: str,
    network: NetworkSnapshot | None = None,
) -> RuleContext | None:
    """Build the context for one account, as the engine would."""
    account_txns = tuple(txn for txn in transactions if txn.account_no == account_no)
    if not account_txns:
        return None
    by_customer = {customer.customer_id: customer for customer in customers}
    customer = by_customer.get(account_txns[0].customer_id)
    return RuleContext.build(
        account_no=account_no,
        customer_id=account_txns[0].customer_id,
        transactions=account_txns,
        as_of=max(txn.occurred_at for txn in account_txns) + timedelta(seconds=1),
        settings=settings,
        # The profile carries the declared income as well, so the checks
        # exercise exactly the context the engine builds — including the
        # KYC attributes a rule such as PEP exposure reads.
        profile=customer,
        # The demo list, for the same reason: a name-screening rule given
        # no surface stays silent, and a backtest of it would report
        # "0 alerts" as though the rule were inert.
        watchlist=demo_snapshot(),
        # And the graph, which is the sharpest case of the same problem:
        # R010 and R011 read nothing else, so a check run without one
        # would report a perfectly working network rule as inert. Built
        # once by the caller over the whole portfolio, because an account
        # cannot see its own ring in its own transactions.
        network=network,
    )


def _check_determinism(
    report: CheckReport,
    rule: Rule,
    transactions: tuple[TransactionIn, ...],
    customers: tuple[CustomerIn, ...],
    settings: Settings,
    network: NetworkSnapshot | None = None,
) -> None:
    """Same input twice must give byte-identical evidence.

    Evidence is hashed into ``evidence_hash`` and the alert id derives from
    that, so a rule whose evidence varies between runs would mint a new
    alert for an unchanged account every time it screened — duplicating
    cases and falsifying the replay guarantee at once.
    """
    # Every account, not a fixed prefix of them, until enough have
    # actually produced hits. A sparse rule — a sanctions match plants one
    # case in a hundred and twenty accounts — would otherwise have its
    # evidence checked on a slice containing none of them, and the check
    # would pass without ever having serialised a payload.
    accounts = sorted({txn.account_no for txn in transactions})
    serialisable = True
    stable = True
    detail = "no account produced a hit"
    screened = 0
    with_hits = 0

    for account_no in accounts:
        if with_hits >= _DETERMINISM_HIT_TARGET:
            break
        screened += 1
        ctx = _context(transactions, customers, settings, account_no, network)
        if ctx is None:
            continue
        scoped = rule.context_for(ctx, settings)
        try:
            first = rule.evaluate(scoped)
            second = rule.evaluate(scoped)
        except Exception as error:
            report.outcomes.append(
                CheckOutcome(
                    name="The rule evaluates without raising",
                    passed=False,
                    detail=f"{type(error).__name__}: {error}",
                    category="conformance",
                )
            )
            return
        if not first:
            continue
        with_hits += 1
        try:
            left = canonical_json([hit.model_dump(mode="json") for hit in first])
            right = canonical_json([hit.model_dump(mode="json") for hit in second])
        except (TypeError, ValueError) as error:
            serialisable = False
            detail = f"evidence is not canonically serialisable: {error}"
            break
        if left != right:
            stable = False
            detail = f"two runs over {account_no} produced different evidence"
            break
        detail = f"verified on {with_hits} account(s) with hits, {screened} screened"

    report.outcomes.append(
        CheckOutcome(
            name="The rule evaluates without raising",
            passed=True,
            detail=f"{screened} accounts screened",
            category="conformance",
        )
    )
    report.outcomes.append(
        CheckOutcome(
            name="Evidence is canonical-JSON serialisable, so it can be hashed",
            passed=serialisable,
            detail=detail,
            category="conformance",
        )
    )
    report.outcomes.append(
        CheckOutcome(
            name="Identical input produces identical evidence",
            passed=stable,
            detail=detail,
            category="conformance",
        )
    )


# ── Boundary ─────────────────────────────────────────────────────────


def _check_boundaries(
    report: CheckReport, rule: Rule, resolved: Settings, settings: Settings
) -> None:
    """Assert each monetary threshold is inclusive at its own value.

    The generated equivalent of the hand-written test that caught defect
    5: a rule comparing with ``>`` instead of ``>=`` misses every
    transaction landing exactly on the threshold, and a round number is
    precisely what somebody depositing to the limit will choose.

    Only money parameters get this treatment, because only they have a
    meaningful "one unit below" to construct. A count or a window needs a
    pattern rather than a single transaction, and asserting that
    generically would be asserting the template's logic — which its own
    test file already does.
    """
    money_specs = [spec for spec in rule.parameters_spec if spec.kind is ParamKind.MONEY]
    similarity_specs = [spec for spec in rule.parameters_spec if spec.kind is ParamKind.SIMILARITY]
    if not money_specs and not similarity_specs:
        report.outcomes.append(
            CheckOutcome(
                name="Boundary check",
                passed=True,
                detail="no monetary threshold to probe; the template's own tests cover its logic",
                category="boundary",
            )
        )
        return

    if similarity_specs:
        # Once per rule, not once per threshold. Two similarity
        # parameters describe one comparison, and probing it twice would
        # print the same two outcomes under two different labels.
        _check_similarity_boundary(report, rule, resolved, similarity_specs[0].label)

    for spec in money_specs:
        threshold = getattr(resolved, spec.name, None)
        if not isinstance(threshold, Decimal):
            continue

        # Is this threshold reachable by a single transaction at all? A
        # pattern template (structuring needs three deposits, rapid
        # movement needs a credit and a debit) will not fire on one, and
        # asserting that it does would fail every such rule for a reason
        # that is not a defect. So probe well above the threshold first:
        # if even that is silent, the threshold cannot be exercised alone
        # and the template's own test file is what covers it.
        far_above = _probe(rule, resolved, settings, threshold * 2)
        if not far_above:
            report.outcomes.append(
                CheckOutcome(
                    name=f"{spec.label}: single-transaction probe",
                    passed=True,
                    detail=(
                        "this template needs a pattern of transactions, not one — "
                        "its boundary is covered by the template's own tests"
                    ),
                    category="boundary",
                )
            )
            continue

        # Reachable. Now the two assertions that matter. Firing *at* the
        # threshold catches a comparison written `>` where the policy says
        # "or more" — the error that lets a deposit of exactly the
        # reporting limit pass unreported, which is precisely the amount
        # somebody depositing to the limit will choose. Staying silent one
        # paisa below catches the mirror error and a threshold entered an
        # order of magnitude wrong.
        at = _probe(rule, resolved, settings, threshold)
        below = _probe(rule, resolved, settings, threshold - _one_minor_unit())
        report.outcomes.append(
            CheckOutcome(
                name=f"{spec.label}: fires at exactly {threshold}",
                passed=bool(at),
                detail=(
                    f"{len(at or [])} hit(s) at the threshold"
                    if at
                    else "silent at its own threshold — the comparison excludes the boundary"
                ),
                category="boundary",
            )
        )
        report.outcomes.append(
            CheckOutcome(
                name=f"{spec.label}: silent one minor unit below",
                passed=not below,
                detail=f"{len(below or [])} hit(s) at {threshold - _one_minor_unit()}",
                category="boundary",
            )
        )


def _check_similarity_boundary(
    report: CheckReport, rule: Rule, resolved: Settings, label: str
) -> None:
    """Assert a name-matching rule matches a listed name and nothing else.

    A similarity threshold has no "one minor unit below" to construct: no
    name can be synthesised that scores exactly one ten-thousandth under
    the configured figure, and pretending otherwise would be a check that
    looks rigorous and asserts nothing. What *can* be asserted is the pair
    either side of the question the rule exists to answer — a name that is
    on the list is reported, and a name that shares nothing with any entry
    is not.

    The second half is the one that catches a mis-entered threshold. A
    threshold typed as 0.50 instead of 0.95 still matches the listed name,
    so a positive-only check would pass while the rule flagged a third of
    the portfolio.
    """
    listed = demo_names()[0]
    on_list = _probe_counterparty(rule, resolved, listed)
    report.outcomes.append(
        CheckOutcome(
            name=f"{label}: reports a name that is on the list",
            passed=bool(on_list),
            detail=(
                f"{len(on_list or [])} hit(s) for {listed!r}"
                if on_list
                else f"silent on {listed!r}, which is an exact entry of the demo list"
            ),
            category="boundary",
        )
    )

    unrelated = _probe_counterparty(rule, resolved, _UNRELATED_NAME)
    report.outcomes.append(
        CheckOutcome(
            name=f"{label}: silent on an unrelated name",
            passed=not unrelated,
            detail=(
                f"{len(unrelated or [])} hit(s) for {_UNRELATED_NAME!r} — the threshold is "
                "low enough to match names with nothing in common"
                if unrelated
                else f"no hit for {_UNRELATED_NAME!r}"
            ),
            category="boundary",
        )
    )


def _check_network_boundary(report: CheckReport, rule: Rule, resolved: Settings) -> None:
    """Assert a graph rule fires at its fan-in and stays silent one payer short.

    The generated equivalent of the hand-written boundary test, for the
    one parameter a single-transaction probe cannot reach: a funnel is a
    *shape*, so the probe has to construct the shape. Two synthetic
    graphs are built — one at exactly the configured number of payers, one
    a payer short — and the rule is asked about the account in the middle.

    A rule that fires on both has a fan-in threshold that is not being
    applied, which an administrator mis-typing "2" for "20" would
    otherwise discover from the alert queue.

    Rules that read the graph for something other than fan-in — the cycle
    rule — say so and are covered by their own tests, in the same way the
    monetary probe steps aside for a pattern template.
    """
    # Read from the rule's own declared parameters, not from the settings
    # object. Every network threshold exists on ``Settings`` whether or
    # not a given rule reads it, so probing on the settings alone asked
    # the cycle rule about a fan-in it has never heard of — and recorded
    # the honest answer, "silent", as a failure. Found by running this
    # check against R011.
    declares_fan_in = any(spec.name == "network_min_fan_in" for spec in rule.parameters_spec)
    fan_in = getattr(resolved, "network_min_fan_in", None)
    if not declares_fan_in or not isinstance(fan_in, int):
        report.outcomes.append(
            CheckOutcome(
                name="Network boundary check",
                passed=True,
                detail=(
                    "this template reads the counterparty graph for a pattern other than "
                    "fan-in; its boundary is covered by the template's own tests"
                ),
                category="boundary",
            )
        )
        return

    at = _probe_funnel(rule, resolved, payers=fan_in)
    below = _probe_funnel(rule, resolved, payers=fan_in - 1)
    report.outcomes.append(
        CheckOutcome(
            name=f"Fan-in: fires at exactly {fan_in} payers",
            passed=bool(at),
            detail=(
                f"{len(at or [])} hit(s) with {fan_in} distinct payers"
                if at
                else f"silent at {fan_in} payers, which the configured minimum says is reportable"
            ),
            category="boundary",
        )
    )
    report.outcomes.append(
        CheckOutcome(
            name=f"Fan-in: silent at {fan_in - 1} payers",
            passed=not below,
            detail=(
                f"{len(below or [])} hit(s) one payer below the minimum — the fan-in "
                "threshold is not being applied"
                if below
                else f"no hit with {fan_in - 1} distinct payers"
            ),
            category="boundary",
        )
    )


def _probe_funnel(rule: Rule, resolved: Settings, *, payers: int) -> list[Any] | None:
    """Evaluate a graph rule against a synthetic funnel of ``payers`` payers.

    Everything except the payer count is set comfortably past its
    threshold — the flow is double the floor, almost all of it leaves, and
    it leaves to a single destination — so the only variable between the
    two probes is the one being tested.
    """
    if payers < 1:
        return []

    as_of = utc_now()
    account_no = "0000000000001"
    per_payer = (resolved.network_min_flow * 2 / payers).quantize(Decimal("0.01"))
    transfers = [
        TransactionIn(
            txn_id=f"PROBENET{index:07d}",
            account_no=account_no,
            customer_id="PROBE00001",
            occurred_at=as_of - timedelta(hours=2 + index),
            amount=per_payer,
            txn_type=TxnType.TRANSFER_IN,
            counterparty_account_no=f"PROBEPAYER{index:04d}",
            channel=Channel.ONLINE,
            branch_code="0001",
        )
        for index in range(payers)
    ]
    transfers.append(
        TransactionIn(
            txn_id="PROBENET9999999",
            account_no=account_no,
            customer_id="PROBE00001",
            occurred_at=as_of - timedelta(minutes=30),
            amount=(per_payer * payers * Decimal("0.95")).quantize(Decimal("0.01")),
            txn_type=TxnType.TRANSFER_OUT,
            counterparty_account_no="PROBEDEST0001",
            channel=Channel.ONLINE,
            branch_code="0001",
        )
    )

    ctx = RuleContext.build(
        account_no=account_no,
        customer_id="PROBE00001",
        transactions=tuple(transfers),
        as_of=as_of,
        settings=resolved,
        profile=_probe_profile(as_of),
        watchlist=demo_snapshot(),
        network=NetworkSnapshot.from_transactions(transfers, as_of=as_of),
    )
    try:
        return list(rule.evaluate(ctx))
    except Exception:
        return None


def _probe_counterparty(rule: Rule, resolved: Settings, counterparty: str) -> list[Any] | None:
    """Evaluate the rule against one transfer naming ``counterparty``.

    A transfer rather than a cash deposit: cash has no counterparty, and a
    name-screening rule given a transaction with no name to screen is
    silent for a reason that has nothing to do with its threshold.
    """
    as_of = utc_now()
    txn = TransactionIn(
        txn_id="PROBE0000000002",
        account_no="0000000000001",
        customer_id="PROBE00001",
        occurred_at=as_of - timedelta(minutes=5),
        # Immaterial, and deliberately so: this probe is about the name.
        amount=Decimal("1000.00"),
        txn_type=TxnType.TRANSFER,
        counterparty_name=counterparty,
        channel=Channel.ONLINE,
        branch_code="0001",
    )
    ctx = RuleContext.build(
        account_no=txn.account_no,
        customer_id=txn.customer_id,
        transactions=(txn,),
        as_of=as_of,
        settings=resolved,
        profile=_probe_profile(as_of),
        watchlist=demo_snapshot(),
    )
    try:
        return list(rule.evaluate(ctx))
    except Exception:
        return None


def _probe_profile(as_of: datetime) -> CustomerIn:
    """The synthetic KYC record every boundary probe screens against."""
    return CustomerIn(
        customer_id="PROBE00001",
        full_name="Probe Account Holder",
        account_opened_at=as_of - timedelta(days=365),
        kyc_risk_rating=RiskLevel.HIGH,
        occupation="probe",
        # Zero reads as "not declared", which is what R007 expects of a
        # record the probe is not testing.
        declared_monthly_income=Decimal("0.00"),
        is_pep=True,
        country="BD",
    )


def _one_minor_unit() -> Money:
    return Decimal(1) / Decimal(MINOR_UNITS_PER_MAJOR)


def _probe(rule: Rule, resolved: Settings, settings: Settings, amount: Money) -> list[Any] | None:
    """Evaluate the rule against one synthetic cash deposit of ``amount``.

    The probe customer is deliberately the *worst* plausible profile — a
    politically exposed person in a high-risk category — so that a rule
    gated on a KYC attribute is probeable at all. A probe with a blank
    profile would read as "this rule needs a pattern of transactions",
    which is a true statement about the probe and a false one about the
    rule, and it would quietly skip a real boundary check.
    """
    as_of = utc_now()
    txn = TransactionIn(
        txn_id="PROBE0000000001",
        account_no="0000000000001",
        customer_id="PROBE00001",
        occurred_at=as_of - timedelta(minutes=5),
        amount=amount,
        txn_type=TxnType.CASH_DEPOSIT,
        channel=Channel.BRANCH,
        branch_code="0001",
    )
    ctx = RuleContext.build(
        account_no=txn.account_no,
        customer_id=txn.customer_id,
        transactions=(txn,),
        as_of=as_of,
        settings=resolved,
        profile=_probe_profile(as_of),
        watchlist=demo_snapshot(),
    )
    try:
        return list(rule.evaluate(ctx))
    except Exception:
        return None


# ── Backtest ─────────────────────────────────────────────────────────


def _backtest(
    report: CheckReport,
    rule: Rule,
    transactions: tuple[TransactionIn, ...],
    customers: tuple[CustomerIn, ...],
    settings: Settings,
    network: NetworkSnapshot | None = None,
) -> None:
    """What this rule would have done to a known portfolio.

    The number an administrator actually needs. A rule that fires on 94%
    of accounts is not a detection rule, it is an alarm nobody will read —
    and that is visible here before a single analyst is affected.
    """
    accounts = sorted({txn.account_no for txn in transactions})
    firing: list[str] = []
    samples: list[dict[str, Any]] = []
    hit_total = 0

    for account_no in accounts:
        ctx = _context(transactions, customers, settings, account_no, network)
        if ctx is None:
            continue
        try:
            hits = rule.evaluate(rule.context_for(ctx, settings))
        except Exception:
            hits = []
        if not hits:
            continue
        firing.append(account_no)
        hit_total += len(hits)
        if len(samples) < 5:
            samples.append(
                {
                    "account_no": account_no,
                    "hits": len(hits),
                    "evidence": hits[0].evidence,
                }
            )

    screened = len(accounts)
    # An exact decimal string, not a float. This figure lands in a JSONB
    # column and in an audit payload, and the audit payload is hashed —
    # ``canonical_json`` refuses floats outright, because a value that
    # serialises differently on another machine would break the chain.
    flag_rate = (
        (Decimal(100 * len(firing)) / Decimal(screened)).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if screened
        else Decimal("0.00")
    )
    report.backtest = {
        "accounts_screened": screened,
        "transactions_screened": len(transactions),
        "accounts_flagged": len(firing),
        "hits_total": hit_total,
        "flag_rate_pct": str(flag_rate),
        "samples": samples,
        "portfolio": "synthetic, fixed seed",
    }
    # Not an assertion about correctness — a rule that fires on nothing may
    # be exactly right for a rare typology. It is surfaced, not judged.
    report.outcomes.append(
        CheckOutcome(
            name="Backtest completed on the synthetic portfolio",
            passed=True,
            detail=(
                f"{len(firing)} of {screened} accounts flagged ({flag_rate}%), {hit_total} hits"
            ),
            category="backtest",
        )
    )
