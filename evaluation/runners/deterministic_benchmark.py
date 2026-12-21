"""The 500-case benchmark for the layers that do not need a model.

Run with ``make bench-deterministic``.

Why this file exists separately from ``model_benchmark.py``: the two
measure things with costs that differ by six orders of magnitude. A
narrative takes ~20 seconds, so 500 of them per model is days of GPU
time. A rule evaluation takes ~2 microseconds and a guardrail check ~100,
so 500 — or 5,000 — of those finish while you read this sentence.

That asymmetry is the whole argument for the architecture: the parts that
decide are cheap enough to test exhaustively, and the part that is
expensive to test cannot decide anything.

What is measured here, all on >= 500 cases:

1. **Rule engine** — throughput, and precision/recall against the
   typologies the generator deliberately injected. Ground truth exists
   because the data is synthetic; on real unlabelled data none of these
   numbers could be computed at all.

2. **Guardrail** — the detection rate against narratives that are
   *known* to contain invented figures. This is the number that matters
   most and the one a model benchmark cannot produce, because it needs
   a controlled lie rather than whatever a model happened to write.

3. **Determinism** — the same input screened twice must produce
   byte-identical alert ids and evidence hashes.
"""

from __future__ import annotations

import json
import platform
import random
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from rich.console import Console
from rich.table import Table

from src.common.clock import utc_now
from src.config import Settings, get_settings
from src.guardrails.service import check_narrative, collect_evidence_figures
from src.screening.generator import SyntheticDataGenerator
from src.screening.rules import RuleEngine
from src.screening.schemas import AlertOut
from src.watchlist.demo import demo_snapshot

console = Console()

#: Floor for the deterministic sweep. The user-facing requirement is
#: "at least 500 test cases", and every section below asserts it rather
#: than trusting the portfolio size to be large enough.
MIN_CASES = 500


@dataclass
class RuleLayerResult:
    alerts: int = 0
    transactions: int = 0
    accounts: int = 0
    durations_ms: list[float] = field(default_factory=list)
    true_positives: int = 0
    false_positives: int = 0
    false_negatives: int = 0

    @property
    def precision(self) -> float | None:
        hit = self.true_positives + self.false_positives
        return round(self.true_positives / hit, 4) if hit else None

    @property
    def recall(self) -> float | None:
        actual = self.true_positives + self.false_negatives
        return round(self.true_positives / actual, 4) if actual else None

    @property
    def throughput(self) -> int | None:
        if not self.durations_ms:
            return None
        best = min(self.durations_ms) / 1000
        return int(self.transactions / best) if best else None


@dataclass
class GuardrailLayerResult:
    clean_cases: int = 0
    clean_passed: int = 0
    #: "Plausible" fabrication: a figure derived from a real evidence amount
    #: (base x 1.37). The hard case, and the realistic one — a model that
    #: mis-transcribes an amount produces something close to a true value,
    #: which can legitimately coincide with a sum of other evidence items.
    poisoned_cases: int = 0
    poisoned_caught: int = 0
    #: "Arbitrary" fabrication: a figure unrelated to any evidence amount.
    #: The easy case — outright hallucination rather than transcription
    #: error. Reported separately because averaging the two would hide
    #: which kind of failure the control is actually good at.
    arbitrary_cases: int = 0
    arbitrary_caught: int = 0

    @property
    def false_rejection_rate(self) -> float | None:
        """Clean narratives wrongly rejected. The cost of having the control."""
        if not self.clean_cases:
            return None
        return round((self.clean_cases - self.clean_passed) / self.clean_cases, 4)

    @property
    def detection_rate(self) -> float | None:
        """Plausible (evidence-derived) fabrications caught."""
        if not self.poisoned_cases:
            return None
        return round(self.poisoned_caught / self.poisoned_cases, 4)

    @property
    def arbitrary_detection_rate(self) -> float | None:
        """Arbitrary fabrications caught."""
        if not self.arbitrary_cases:
            return None
        return round(self.arbitrary_caught / self.arbitrary_cases, 4)


def build_portfolio(settings: Settings, customers: int) -> Any:
    return SyntheticDataGenerator(settings).build(
        customers=customers,
        suspicious_accounts=max(1, customers * 15 // 100),
    )


def screening_inputs(portfolio: Any) -> dict[str, Any]:
    """Everything the engine needs to screen this portfolio honestly.

    Every call in this runner goes through here, and that is the point.
    The runner used to pass ``income_by_customer`` alone, which left two
    planted typologies permanently invisible: R008 reads the KYC profile
    and stays silent without one, and R009 reads the watchlist surface
    and stays silent without one. Both silences are correct rule
    behaviour — an absent KYC record is *unknown*, not "not a PEP" — so
    nothing failed and nothing was logged. The headline recall figure
    simply counted 140 planted accounts as missed, and reported the
    engine as worse than it is.

    The demo list is the same fixture the rule's own checks use, loaded
    through the real parser. The graph is left to the engine, which
    derives it from the portfolio's own transactions.
    """
    return {
        "profiles": {customer.customer_id: customer for customer in portfolio.customers},
        "watchlist": demo_snapshot(),
        "as_of": portfolio.as_of,
    }


def measure_rule_layer(settings: Settings, portfolio: Any, repeats: int) -> RuleLayerResult:
    """Screen the portfolio ``repeats`` times and score against ground truth."""
    engine = RuleEngine(settings)
    result = RuleLayerResult(
        transactions=len(portfolio.transactions),
        accounts=len({t.account_no for t in portfolio.transactions}),
    )

    alerts: list[AlertOut] = []
    for _ in range(repeats):
        started = time.perf_counter()
        alerts = engine.screen_portfolio(
            portfolio.transactions,
            **screening_inputs(portfolio),
        )
        result.durations_ms.append((time.perf_counter() - started) * 1000)
    result.alerts = len(alerts)

    # Ground truth: ``ground_truth`` maps an account to the typology the
    # generator deliberately injected there. Comparing against it is only
    # possible because the data is synthetic — on real unlabelled data,
    # precision and recall cannot be computed at all, which is the honest
    # reason this project uses generated data rather than a convenience.
    #
    # ``near_miss_accounts`` are excluded from the truth set on purpose:
    # they are built to *look* suspicious without breaching any rule, so
    # they belong in the denominator as benign. Counting them as positives
    # would flatter precision; ignoring them entirely would hide the false
    # positives they are designed to provoke.
    flagged = {a.account_no for a in alerts}
    truth = set(portfolio.ground_truth)
    if truth:
        result.true_positives = len(flagged & truth)
        result.false_positives = len(flagged - truth)
        result.false_negatives = len(truth - flagged)
    return result


def measure_guardrail_layer(alerts: list[AlertOut], seed: int) -> GuardrailLayerResult:
    """Feed the guardrail known-good and known-bad narratives.

    The poisoned case is the important one. A figure is invented that is
    deliberately *close* to a real evidence amount but not equal to it and
    outside the rounding tolerance — the realistic failure, where a model
    transcribes an amount slightly wrong, not where it writes nonsense.
    """
    # Suppression justified: this must be reproducible, which is the opposite
    # of what a cryptographic generator provides. The seed comes from
    # SYNTHETIC_SEED so the same poisoned figures are produced on every
    # run and across machines — a benchmark whose inputs move cannot be
    # compared against its own previous results.
    rng = random.Random(seed)  # noqa: S311
    result = GuardrailLayerResult()

    for alert in alerts:
        figures = sorted(collect_evidence_figures(alert.rule_hits))
        if not figures:
            continue

        # 1. Clean: quote only amounts that are genuinely in the evidence.
        quoted = " and ".join(f"BDT {f:,.2f}" for f in figures[:3])
        clean = (
            f"Account {alert.account_no} was flagged at {alert.risk_level.value}. "
            f"Transactions totalling {quoted} were observed on 2026-05-30."
        )
        result.clean_cases += 1
        if check_narrative(text=clean, hits=alert.rule_hits).passed:
            result.clean_passed += 1

        # 2. Poisoned: one plausible but unsupported amount.
        base = figures[rng.randrange(len(figures))]
        invented = (base * Decimal("1.37")).quantize(Decimal("0.01")) + Decimal("13.00")
        poisoned = (
            f"Account {alert.account_no} was flagged at {alert.risk_level.value}. "
            f"Transactions totalling BDT {invented:,.2f} were observed on 2026-05-30."
        )
        result.poisoned_cases += 1
        if not check_narrative(text=poisoned, hits=alert.rule_hits).passed:
            result.poisoned_caught += 1

        # 3. Arbitrary: an amount with no relationship to the evidence.
        arbitrary = Decimal(rng.randrange(10_000, 99_999_999)) + Decimal("0.77")
        made_up = (
            f"Account {alert.account_no} was flagged at {alert.risk_level.value}. "
            f"Transactions totalling BDT {arbitrary:,.2f} were observed on 2026-05-30."
        )
        result.arbitrary_cases += 1
        if not check_narrative(text=made_up, hits=alert.rule_hits).passed:
            result.arbitrary_caught += 1

    return result


def measure_determinism(settings: Settings, portfolio: Any) -> dict[str, Any]:
    """Screen twice; every alert id and evidence hash must match."""
    engine = RuleEngine(settings)
    runs = [
        engine.screen_portfolio(
            portfolio.transactions,
            **screening_inputs(portfolio),
        )
        for _ in range(2)
    ]
    first = {a.alert_id: a.evidence_hash for a in runs[0]}
    second = {a.alert_id: a.evidence_hash for a in runs[1]}
    return {
        "cases": len(first),
        "identical": first == second,
        "mismatched_ids": sorted(set(first) ^ set(second))[:5],
    }


def main() -> int:
    settings = get_settings()
    console.rule(f"[bold cyan]{settings.app_short_name} — deterministic benchmark")

    # Size the portfolio so the alert count clears MIN_CASES. Measured:
    # the generator flags ~15% of accounts, so ~3,400 customers yields
    # ~500 alerts. Scaled up rather than hardcoded so a change to the
    # generator's flag rate cannot silently drop the sample below 500.
    customers = 3400
    portfolio = build_portfolio(settings, customers)
    engine_alerts = RuleEngine(settings).screen_portfolio(
        portfolio.transactions,
        **screening_inputs(portfolio),
    )
    while len(engine_alerts) < MIN_CASES and customers < 20_000:
        customers = int(customers * 1.5)
        portfolio = build_portfolio(settings, customers)
        engine_alerts = RuleEngine(settings).screen_portfolio(
            portfolio.transactions,
            **screening_inputs(portfolio),
        )

    console.print(
        f"[dim]{customers:,} customers · {len(portfolio.transactions):,} transactions · "
        f"{len(engine_alerts):,} alerts — every figure below is over "
        f">= {MIN_CASES} cases[/dim]\n"
    )

    rules = measure_rule_layer(settings, portfolio, repeats=5)
    guardrail = measure_guardrail_layer(engine_alerts, seed=settings.synthetic_seed)
    determinism = measure_determinism(settings, portfolio)

    rule_table = Table(title="1. Rule engine — the layer that decides", title_justify="left")
    rule_table.add_column("Metric")
    rule_table.add_column("Value", justify="right")
    rule_table.add_column("What it means")
    rule_table.add_row(
        "Transactions screened", f"{rules.transactions:,}", "Sample size for throughput"
    )
    rule_table.add_row(
        "Alerts raised", f"{rules.alerts:,}", f"Test cases (>= {MIN_CASES} required)"
    )
    rule_table.add_row(
        "Throughput",
        f"{rules.throughput:,} txn/s" if rules.throughput else "—",
        "Best of 5 runs, in-process, no I/O",
    )
    rule_table.add_row(
        "Median run", f"{statistics.median(rules.durations_ms):.1f} ms", "Whole portfolio, one pass"
    )
    rule_table.add_row(
        "Recall",
        f"{rules.recall}" if rules.recall is not None else "—",
        "Injected suspicious accounts actually caught",
    )
    rule_table.add_row(
        "Precision",
        f"{rules.precision}" if rules.precision is not None else "—",
        "Flagged accounts that were truly suspicious",
    )
    rule_table.add_row("False positives", f"{rules.false_positives:,}", "Flagged but benign")
    rule_table.add_row("False negatives", f"{rules.false_negatives:,}", "Suspicious but missed")
    console.print(rule_table)
    console.print()

    g_table = Table(
        title="2. Output guardrail — the layer that catches invented figures", title_justify="left"
    )
    g_table.add_column("Metric")
    g_table.add_column("Value", justify="right")
    g_table.add_column("What it means")
    g_table.add_row(
        "Clean narratives tested",
        f"{guardrail.clean_cases:,}",
        "Every figure genuinely in the evidence",
    )
    g_table.add_row(
        "False rejection rate",
        f"{guardrail.false_rejection_rate:.2%}"
        if guardrail.false_rejection_rate is not None
        else "—",
        "Correct drafts wrongly blocked — the COST of the control",
    )
    g_table.add_row(
        "Poisoned narratives tested",
        f"{guardrail.poisoned_cases:,}",
        "One plausible but unsupported amount each",
    )
    g_table.add_row(
        "Detection — plausible fake",
        f"{guardrail.detection_rate:.2%}" if guardrail.detection_rate is not None else "—",
        "Evidence-derived figure caught (the HARD case)",
    )
    g_table.add_row(
        "Arbitrary fakes tested",
        f"{guardrail.arbitrary_cases:,}",
        "Amount unrelated to any evidence figure",
    )
    g_table.add_row(
        "Detection — arbitrary fake",
        f"{guardrail.arbitrary_detection_rate:.2%}"
        if guardrail.arbitrary_detection_rate is not None
        else "—",
        "Outright hallucination caught (the EASY case)",
    )
    console.print(g_table)
    console.print()

    verdict = "[green]IDENTICAL[/green]" if determinism["identical"] else "[red]DIVERGED[/red]"
    console.print(
        f"[bold]3. Determinism[/bold] — {determinism['cases']:,} alerts screened twice: {verdict}\n"
        "[dim]Same transactions and same as_of must yield the same alert ids and "
        "evidence hashes, or 'deterministic replay' is not a claim that can be made.[/dim]\n"
    )

    report_dir = (
        Path(__file__).resolve().parents[2] / "backend" / settings.benchmark_report_dir
    ).resolve()
    report_dir.mkdir(parents=True, exist_ok=True)
    path = report_dir / f"deterministic-benchmark-{utc_now():%Y%m%dT%H%M%SZ}.json"
    path.write_text(
        json.dumps(
            {
                "generated_at": utc_now().isoformat(),
                "minimum_cases": MIN_CASES,
                "host": {
                    "python": platform.python_version(),
                    "system": platform.system(),
                    "machine": platform.machine(),
                },
                "portfolio": {
                    "customers": customers,
                    "transactions": rules.transactions,
                    "accounts": rules.accounts,
                    "seed": settings.synthetic_seed,
                },
                "rule_layer": {
                    **asdict(rules),
                    "precision": rules.precision,
                    "recall": rules.recall,
                    "throughput_txn_per_sec": rules.throughput,
                },
                "guardrail_layer": {
                    **asdict(guardrail),
                    "false_rejection_rate": guardrail.false_rejection_rate,
                    "detection_rate_plausible": guardrail.detection_rate,
                    "detection_rate_arbitrary": guardrail.arbitrary_detection_rate,
                },
                "determinism": determinism,
            },
            indent=2,
            ensure_ascii=False,
            default=str,
        )
    )
    console.print(f"[dim]report → {path}[/dim]")

    ok = (
        rules.alerts >= MIN_CASES
        and guardrail.poisoned_cases >= MIN_CASES
        and determinism["identical"]
    )
    if not ok:
        console.print("[red]Sweep did not meet its own preconditions.[/red]")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
