"""R011 — funds that leave an account and come back through other accounts.

The pattern
-----------
Money leaves an account, moves through one or two intermediaries, and
returns to where it started at roughly the amount that left. There is no
commercial reason for a round trip: nothing was bought, nobody was paid,
and the only thing the money gained was a history of hops. In FATF's
vocabulary it is layering in its purest form, and it is invisible to every
per-account rule in this engine because each hop, read alone, is an
ordinary transfer.

Why the search is bounded, and why that is a design decision
------------------------------------------------------------
Cycle detection on a dense graph is exponential. Three limits keep it a
*rule* rather than an open-ended query:

**Hops.** Three by default. At three the cycle is still a story an analyst
can follow — A paid B, B paid C, C paid A — and beyond it the matches
become coincidences of ordinary trade credit between businesses that buy
from each other.

**Time.** Each hop must occur after the one before it, and the whole cycle
must sit inside the window. Money cannot return before it left, and a
"cycle" assembled out of unordered transfers is an artefact of the search,
not a finding.

**Paths.** A hard ceiling on paths explored per account. Without it one
densely connected portfolio could make a screening run unbounded, and a
rule that sometimes does not finish is not deterministic. When the ceiling
is reached the evidence says so: a hit then reports a cycle that was
found, and a non-hit reports that the search was truncated rather than
claiming the account is clean.

Why a tolerance on the returning amount
---------------------------------------
A ring takes its cut. Demanding an exact round trip would detect only the
laziest version of the pattern, so the returning amount must be within a
configured fraction of the amount that left. The tolerance is reported in
the evidence next to both amounts, so a reader can see how close the round
trip actually was rather than taking "circular" on trust.

Determinism
-----------
Edges are walked in the snapshot's order, which is by instant then
transaction id, and the reported cycle is chosen by an explicit total
order — fewest hops, then earliest start, then the transaction ids. Two
runs over the same data therefore report the same cycle, which is what
keeps the evidence hash, and with it the alert id, stable.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from src.common.money import to_minor
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.network.graph import SCOPE_NOTE, Edge, NetworkSnapshot
from src.screening.rules.base import (
    Comparison,
    ParamDirection,
    ParamKind,
    ParamSpec,
    Rule,
    RuleContext,
    TuningObservation,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit

#: One candidate round trip: the edges in the order the money moved.
Cycle = tuple[Edge, ...]


@register_rule
class CircularFundsRule(Rule):
    rule_id = "R011"
    reads_network = True
    rule_name = "Circular Funds Flow"
    severity = RiskLevel.CRITICAL
    typology = Typology.CIRCULAR_FUNDS
    regulation_ref = "FATF layering typology / BFIU STR — circular and round-trip transfers"
    description = (
        "Funds leaving the account and returning to it through other accounts within the "
        "window, at an amount within tolerance of the amount that left. The search is "
        "bounded by hops, time order and a path ceiling, and reports which bound it hit."
    )
    template_id = "circular_funds"
    parameters_spec = (
        ParamSpec(
            name="network_cycle_max_hops",
            label="Maximum hops",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(2),
            maximum=Decimal(6),
            unit="transfers",
            help_text=(
                "Length of the round trip the search will consider. Longer cycles are "
                "progressively more likely to be ordinary trade credit between businesses."
            ),
        ),
        ParamSpec(
            name="network_cycle_window_hours",
            label="Cycle window",
            kind=ParamKind.HOURS,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(2_160),
            unit="hours",
            help_text=(
                "Sliding window ending at the screening reference time. The whole cycle must "
                "fit inside it, in time order."
            ),
        ),
        ParamSpec(
            name="network_cycle_min_amount",
            label="Minimum hop amount",
            kind=ParamKind.MONEY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("1000.00"),
            maximum=Decimal("1000000000.00"),
            unit="currency",
            help_text=(
                "Every hop must be at least this large. A materiality floor per hop, so "
                "small reciprocal payments between regular trading partners stay out."
            ),
        ),
        ParamSpec(
            name="network_cycle_tolerance",
            label="Return tolerance",
            kind=ParamKind.RATIO,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("0.00"),
            maximum=Decimal("0.50"),
            unit="ratio",
            help_text=(
                "How much the returning amount may differ from the amount that left. Zero "
                "demands an exact round trip, which only the laziest version of the pattern "
                "produces."
            ),
        ),
        ParamSpec(
            name="network_cycle_score",
            label="Score contribution",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(0),
            maximum=Decimal(100),
            unit="points",
        ),
    )

    tuning_observations = (
        TuningObservation(
            parameter="network_cycle_min_amount",
            evidence_key="amount_sent",
            comparison=Comparison.AT_OR_ABOVE,
            label="the amount that went round the ring",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.network_cycle_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f"funds returning to the account within {settings.network_cycle_max_hops} hops "
            f"and {settings.network_cycle_window_hours}h, each hop >= "
            f"{settings.currency_code} {settings.network_cycle_min_amount:,.2f}, "
            f"returning within {settings.network_cycle_tolerance:.0%} of the amount sent"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "max_hops": str(settings.network_cycle_max_hops),
            "window_hours": str(settings.network_cycle_window_hours),
            "min_hop_amount": format(settings.network_cycle_min_amount, "f"),
            "return_tolerance": format(Decimal(str(settings.network_cycle_tolerance)), "f"),
            "max_paths_explored": str(settings.network_cycle_max_paths),
            "edges_from": "counterparty account numbers only, never names",
            "hop_order": "each hop must occur after the one before it",
            "scope": "transfers between accounts screened in the same run",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        graph = ctx.network
        if graph is None or graph.is_empty:
            return []

        settings = ctx.settings
        since = graph.window_start(settings.network_cycle_window_hours)
        cycles, truncated = _find_cycles(
            graph=graph,
            origin=ctx.account_no,
            since=since,
            max_hops=settings.network_cycle_max_hops,
            min_amount=settings.network_cycle_min_amount,
            tolerance=Decimal(str(settings.network_cycle_tolerance)),
            max_paths=settings.network_cycle_max_paths,
        )
        if not cycles:
            return []

        # Total order, stated rather than relied upon: fewest hops first
        # (the clearest story), then the earliest, then by transaction id.
        best = min(cycles, key=lambda c: (len(c), c[0].occurred_at, tuple(e.txn_id for e in c)))
        sent = best[0].amount
        returned = best[-1].amount
        difference = abs(returned - sent)

        return [
            self.hit(
                settings,
                {
                    "hops": len(best),
                    "max_hops": settings.network_cycle_max_hops,
                    "window_hours": settings.network_cycle_window_hours,
                    "window_start": since.isoformat(),
                    "window_end": graph.as_of.isoformat(),
                    # The route, as account numbers in the order the money
                    # moved, ending where it started.
                    "path": [best[0].source, *[edge.target for edge in best]],
                    "legs": [
                        {
                            "txn_id": edge.txn_id,
                            "from_account": edge.source,
                            "to_account": edge.target,
                            "amount": format(edge.amount, "f"),
                            "amount_minor": to_minor(edge.amount),
                            "occurred_at": edge.occurred_at.isoformat(),
                        }
                        for edge in best
                    ],
                    "amount_sent": format(sent, "f"),
                    "amount_sent_minor": to_minor(sent),
                    "amount_returned": format(returned, "f"),
                    "amount_returned_minor": to_minor(returned),
                    "difference": format(difference, "f"),
                    "return_tolerance": format(Decimal(str(settings.network_cycle_tolerance)), "f"),
                    "min_hop_amount": format(settings.network_cycle_min_amount, "f"),
                    "elapsed_hours": _elapsed_hours(best),
                    "cycles_found": len(cycles),
                    # True when the path ceiling stopped the search. A hit
                    # carrying this is still a hit; what it cannot claim is
                    # that the reported cycle is the only one.
                    "search_truncated": truncated,
                    "basis": (
                        "a directed cycle in the counterparty graph, in time order, "
                        "returning within tolerance of the amount that left"
                    ),
                    "graph_scope": SCOPE_NOTE,
                },
            )
        ]


def _elapsed_hours(cycle: Cycle) -> str:
    """Hours from the first hop to the last, to two places.

    Quantised, because an unquantised division lands 28 significant digits
    of false precision in an evidence payload and then in the audit hash.
    """
    span = cycle[-1].occurred_at - cycle[0].occurred_at
    hours = Decimal(int(span.total_seconds())) / Decimal(3600)
    return format(hours.quantize(Decimal("0.01")), "f")


def _find_cycles(
    *,
    graph: NetworkSnapshot,
    origin: str,
    since: datetime,
    max_hops: int,
    min_amount: Decimal,
    tolerance: Decimal,
    max_paths: int,
) -> tuple[list[Cycle], bool]:
    """Bounded depth-first search for round trips back to ``origin``.

    Returns the cycles found and whether the path ceiling stopped the
    search early. Implemented as an explicit stack rather than recursion:
    the depth is configurable, and a configuration change should not be
    able to reach Python's recursion limit.

    Pruning, in the order it is applied, because each cut removes work the
    later cuts would otherwise repeat:

    * a hop below the materiality floor is never followed;
    * a hop earlier than the previous one is never followed, so a cycle
      cannot be assembled out of time order;
    * an account already on the path is not revisited, except ``origin``
      itself, which is the only way a cycle closes;
    * the returning amount must sit within tolerance of the amount that
      left, which is checked at the moment the cycle closes rather than
      afterwards.
    """
    out_edges = graph.out_edges
    as_of = graph.as_of

    first_legs = [
        edge
        for edge in out_edges.get(origin, ())
        if since <= edge.occurred_at <= as_of and edge.amount >= min_amount
    ]

    cycles: list[Cycle] = []
    explored = 0
    truncated = False

    for first in first_legs:
        # Tolerance is a fraction of the amount that left, so it is
        # computed once per starting leg rather than per candidate.
        allowed = (first.amount * tolerance).quantize(Decimal("0.01"))
        stack: list[tuple[Cycle, frozenset[str]]] = [((first,), frozenset({origin, first.target}))]

        while stack:
            path, visited = stack.pop()
            explored += 1
            if explored > max_paths:
                truncated = True
                break

            last = path[-1]
            if len(path) >= max_hops:
                continue

            for edge in out_edges.get(last.target, ()):
                if edge.occurred_at < last.occurred_at or edge.occurred_at > as_of:
                    continue
                if edge.amount < min_amount:
                    continue
                if edge.target == origin:
                    if abs(edge.amount - first.amount) <= allowed:
                        cycles.append((*path, edge))
                    continue
                if edge.target in visited:
                    continue
                stack.append(((*path, edge), visited | {edge.target}))

        if truncated:
            break

    return cycles, truncated
