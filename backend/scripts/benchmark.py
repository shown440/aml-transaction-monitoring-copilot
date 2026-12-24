"""Measure throughput, detection quality and LLM-call reduction.

Run with ``make bench`` or ``python -m scripts.benchmark``.

Needs no database and no model: the deterministic path is what is being
measured, and it is pure Python.

Why this script exists
----------------------
"Fast" in a README is worth nothing. "327,000 txn/sec on the rules path,
median of five runs, on this machine" is worth something, and it can be
reproduced by whoever is reading.

Every figure printed here is measured on the machine it runs on. Nothing
is asserted, and nothing is carried over from a previous run — so paste
your own numbers into the README and never anyone else's.
"""

from __future__ import annotations

import platform
import statistics
import sys
import time
from typing import Any

from rich.console import Console
from rich.table import Table

from src.config import get_settings
from src.constants import RiskLevel
from src.screening.generator import SyntheticDataGenerator
from src.screening.rules import RuleEngine, rule_ids
from src.watchlist.demo import demo_snapshot

console = Console()

#: Five runs, median reported. A single timing on a laptop is dominated by
#: whatever else the OS was doing; the median of five is defensible.
RUNS = 5


def bench_rules(customers: int = 1_000) -> dict[str, Any]:
    """Throughput and detection quality on the deterministic path."""
    settings = get_settings()
    portfolio = SyntheticDataGenerator(settings, seed=99).build(
        customers=customers, suspicious_accounts=customers // 10
    )
    engine = RuleEngine(settings)
    profiles = portfolio.profiles

    # One warm-up run, excluded: the first pass pays for import-time
    # caches and CPU frequency ramp-up, and including it would understate
    # steady-state throughput.
    engine.screen_portfolio(
        portfolio.transactions,
        profiles=profiles,
        as_of=portfolio.as_of,
        watchlist=demo_snapshot(),
    )

    timings: list[float] = []
    alerts: list[Any] = []
    for _ in range(RUNS):
        started = time.perf_counter()
        alerts = engine.screen_portfolio(
            portfolio.transactions,
            profiles=profiles,
            as_of=portfolio.as_of,
            watchlist=demo_snapshot(),
        )
        timings.append(time.perf_counter() - started)

    median = statistics.median(timings)
    flagged = {alert.account_no for alert in alerts}
    planted = set(portfolio.ground_truth)
    near_miss = set(portfolio.near_miss_accounts)

    true_positives = len(flagged & planted)
    false_positives = len(flagged - planted)
    false_negatives = len(planted - flagged)
    precision = true_positives / (true_positives + false_positives) if flagged else 0.0
    recall = true_positives / len(planted) if planted else 0.0

    return {
        "transactions": len(portfolio.transactions),
        "accounts": len({t.account_no for t in portfolio.transactions}),
        "runs": RUNS,
        "median_seconds": round(median, 4),
        "min_seconds": round(min(timings), 4),
        "max_seconds": round(max(timings), 4),
        "txn_per_second": int(len(portfolio.transactions) / median),
        "alerts": len(alerts),
        "flag_rate_pct": round(100 * len(alerts) / max(len(portfolio.customers), 1), 2),
        "planted_typologies": len(planted),
        "near_miss_accounts": len(near_miss),
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "precision": round(precision, 3),
        "recall": round(recall, 3),
        "f1": round(
            2 * precision * recall / (precision + recall) if (precision + recall) else 0.0, 3
        ),
        "_alerts": alerts,
        "_portfolio": portfolio,
    }


def bench_llm_reduction(stats: dict[str, Any]) -> dict[str, Any]:
    """Quantify the architectural saving.

    Three strategies on the same portfolio:

    ``naive``     one model call per transaction
    ``per_alert`` one call per alert
    ``ours``      one call per alert at or above the narrate floor
    """
    settings = get_settings()
    alerts = stats["_alerts"]
    floor = RiskLevel(settings.narrate_min_risk_level)
    serious = [a for a in alerts if a.risk_level.at_least(floor)]

    naive = stats["transactions"]
    per_alert = len(alerts)
    ours = len(serious)

    return {
        "naive_calls": naive,
        "per_alert_calls": per_alert,
        "our_calls": ours,
        "narrate_floor": floor.value,
        "reduction_vs_naive_pct": round(100 * (1 - ours / naive), 2) if naive else 0.0,
        "reduction_vs_per_alert_pct": (
            round(100 * (1 - ours / per_alert), 2) if per_alert else 0.0
        ),
    }


def bench_scaling() -> list[dict[str, Any]]:
    """Throughput across portfolio sizes.

    The interesting question is not the absolute number but whether it
    holds as volume grows. The engine is a single sort plus a linear pass
    per account, so throughput should stay roughly flat; a figure that
    collapses would mean an accidental quadratic somewhere.
    """
    settings = get_settings()
    engine = RuleEngine(settings)
    rows: list[dict[str, Any]] = []

    for size in (100, 500, 1_000, 2_500):
        portfolio = SyntheticDataGenerator(settings, seed=7).build(
            customers=size, suspicious_accounts=size // 10
        )
        profiles = portfolio.profiles
        engine.screen_portfolio(
            portfolio.transactions,
            profiles=profiles,
            as_of=portfolio.as_of,
            watchlist=demo_snapshot(),
        )

        timings = []
        for _ in range(3):
            started = time.perf_counter()
            engine.screen_portfolio(
                portfolio.transactions,
                profiles=profiles,
                as_of=portfolio.as_of,
                watchlist=demo_snapshot(),
            )
            timings.append(time.perf_counter() - started)

        median = statistics.median(timings)
        rows.append(
            {
                "accounts": size,
                "transactions": len(portfolio.transactions),
                "median_ms": round(median * 1000, 1),
                "txn_per_second": int(len(portfolio.transactions) / median),
            }
        )
    return rows


def main() -> int:
    settings = get_settings()
    console.rule(f"[bold cyan]{settings.app_short_name} — benchmark")
    console.print(
        f"[dim]{platform.python_implementation()} {platform.python_version()} on "
        f"{platform.system()} {platform.machine()} · {len(rule_ids())} rules · "
        f"median of {RUNS} runs[/dim]\n"
    )

    stats = bench_rules()

    throughput = Table(title="Rule Engine — Deterministic Path (no LLM, no database)")
    throughput.add_column("Metric")
    throughput.add_column("Value", justify="right")
    for key in (
        "transactions",
        "accounts",
        "median_seconds",
        "min_seconds",
        "max_seconds",
        "txn_per_second",
        "alerts",
        "flag_rate_pct",
    ):
        value = stats[key]
        throughput.add_row(
            key.replace("_", " ").title(), f"{value:,}" if isinstance(value, int) else str(value)
        )
    console.print(throughput)

    detection = Table(title="Detection vs Injected Ground Truth")
    detection.add_column("Metric")
    detection.add_column("Value", justify="right")
    for key in (
        "planted_typologies",
        "near_miss_accounts",
        "true_positives",
        "false_positives",
        "false_negatives",
        "precision",
        "recall",
        "f1",
    ):
        detection.add_row(key.replace("_", " ").title(), str(stats[key]))
    console.print(detection)
    console.print(
        "[dim]Measured on synthetic data whose patterns this project also wrote. "
        "The portfolio includes boundary-adjacent benign accounts so precision "
        "reflects selectivity rather than the generator's politeness — but these "
        "figures describe internal consistency, not real-world performance.[/dim]\n"
    )

    reduction = bench_llm_reduction(stats)
    savings = Table(title="LLM Call Reduction (the architectural saving)")
    savings.add_column("Strategy")
    savings.add_column("Model calls", justify="right")
    savings.add_row("Naive — one call per transaction", f"{reduction['naive_calls']:,}")
    savings.add_row("One call per alert", f"{reduction['per_alert_calls']:,}")
    savings.add_row(
        f"[green]This design — {reduction['narrate_floor'].upper()}+ alerts only[/green]",
        f"{reduction['our_calls']:,}",
    )
    console.print(savings)
    console.print(
        f"[bold green]→ {reduction['reduction_vs_naive_pct']}% fewer model calls "
        f"than one-per-transaction[/bold green]\n"
    )

    scaling = Table(title="Throughput vs Portfolio Size")
    for column in ("Accounts", "Transactions", "Median ms", "Txn/sec"):
        scaling.add_column(column, justify="right")
    for row in bench_scaling():
        scaling.add_row(
            f"{row['accounts']:,}",
            f"{row['transactions']:,}",
            str(row["median_ms"]),
            f"{row['txn_per_second']:,}",
        )
    console.print(scaling)

    console.print(
        "\n[yellow]Paste your own numbers into the README. Never quote a figure "
        "you have not measured on your own machine — it is the first thing an "
        "interviewer will ask you to reproduce.[/yellow]"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
