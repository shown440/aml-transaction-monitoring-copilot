"""R010 — funnel account: many parties in, few out, almost all of it through.

The blind spot this rule covers
-------------------------------
R001 to R009 each read one account's own history. That is the correct
shape for a threshold, a velocity spike or a name match, and it is a
structural blind spot for a laundering ring: every member can sit under
every threshold while the group as a whole moves a fortune. A funnel
account is the simplest version of the pattern — collectors pay into one
account, which passes almost everything on to one or two destinations.

Why four conditions, and why all four are needed
------------------------------------------------
Any one of them alone describes ordinary banking.

**Many distinct payers.** A shop receives from dozens of customers a day.
Fan-in alone is a business model.

**A materiality floor on the inflow.** Without it the rule fires on a
group of friends settling a dinner bill.

**Almost all of it leaving again.** This is what separates a funnel from a
deposit account: a merchant keeps a balance and sweeps on a schedule, a
funnel is empty by the evening. The ratio is below 1.0 on purpose, because
demanding every taka would be defeated by leaving a hundred behind.

**Few distinct destinations.** The narrowing is the finding. Money in from
forty accounts and out to thirty-eight is a payment hub; in from forty and
out to one is a collection point.

What the rule does not claim
----------------------------
It does not trace which taka went where. Money is fungible and this is an
indicator, not a reconciliation: the evidence reports the inflow, the
outflow, the two counterparty sets and the ratio between the totals, and
says so in as many words. A rule that implied funds tracing would be
offering an analyst a precision the arithmetic has not got.

Scope honesty
-------------
The graph only contains transfers between accounts that were part of this
screening run, and only those whose counterparty account the source system
actually supplied. Both figures are in the evidence of every hit. "No
funnel found" means none was visible in this run — which is a weaker
statement than "no funnel exists", and the difference belongs on the page
rather than in a footnote nobody reads.
"""

from __future__ import annotations

from decimal import Decimal

from src.common.money import ratio, to_minor
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.network.graph import SCOPE_NOTE
from src.screening.rules.base import (
    Comparison,
    ParamDirection,
    ParamKind,
    ParamSpec,
    Rule,
    RuleContext,
    TuningObservation,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit


@register_rule
class FunnelAccountRule(Rule):
    rule_id = "R010"
    reads_network = True
    rule_name = "Funnel Account (Fan-In / Fan-Out)"
    severity = RiskLevel.HIGH
    typology = Typology.LAYERING_NETWORK
    regulation_ref = "FATF layering typology / BFIU STR — collection and pass-through accounts"
    description = (
        "Inbound transfers from many distinct accounts, consolidated and passed on to very "
        "few destinations within the window. Reports the inflow, the outflow and both "
        "counterparty sets; it does not claim to trace which funds went where."
    )
    template_id = "funnel_account"
    parameters_spec = (
        ParamSpec(
            name="network_window_hours",
            label="Network window",
            kind=ParamKind.HOURS,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(720),
            unit="hours",
            help_text=(
                "Sliding window ending at the screening reference time. Shortening it makes "
                "the rule look at less activity and so lets slower funnels through."
            ),
        ),
        ParamSpec(
            name="network_min_fan_in",
            label="Minimum distinct payers",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(2),
            maximum=Decimal(1_000),
            unit="accounts",
            help_text=(
                "Distinct source accounts paying in before the concentration is reportable."
            ),
        ),
        ParamSpec(
            name="network_max_fan_out",
            label="Maximum distinct destinations",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(1_000),
            unit="accounts",
            help_text=(
                "The narrowing that makes it a funnel. Raising this admits accounts that "
                "redistribute widely, which is a payment hub rather than a collection point."
            ),
        ),
        ParamSpec(
            name="network_min_flow",
            label="Minimum inbound flow",
            kind=ParamKind.MONEY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("1000.00"),
            maximum=Decimal("1000000000.00"),
            unit="currency",
            help_text=(
                "Materiality floor on the total received. Without one the rule fires on any "
                "group settling a small shared bill."
            ),
        ),
        ParamSpec(
            name="network_outflow_ratio",
            label="Outflow ratio",
            kind=ParamKind.RATIO,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("0.10"),
            maximum=Decimal("1.00"),
            unit="ratio",
            help_text=(
                "How much of the inflow must leave again. Below roughly 0.5 the rule stops "
                "describing a conduit and starts describing any active account."
            ),
        ),
        ParamSpec(
            name="network_score",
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
            parameter="network_min_fan_in",
            evidence_key="distinct_payers",
            comparison=Comparison.AT_OR_ABOVE,
            label="how many distinct payers funded the account",
        ),
        TuningObservation(
            parameter="network_min_flow",
            evidence_key="inbound_total",
            comparison=Comparison.AT_OR_ABOVE,
            label="total inbound flow in the window",
        ),
        TuningObservation(
            parameter="network_outflow_ratio",
            evidence_key="outflow_ratio",
            comparison=Comparison.AT_OR_ABOVE,
            label="the share of inbound flow that left again",
        ),
        TuningObservation(
            parameter="network_max_fan_out",
            evidence_key="distinct_destinations",
            comparison=Comparison.AT_OR_BELOW,
            label="how many destinations the money left to",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.network_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f">= {settings.network_min_fan_in} payers totalling >= "
            f"{settings.currency_code} {settings.network_min_flow:,.2f}, with >= "
            f"{settings.network_outflow_ratio:.0%} leaving to <= "
            f"{settings.network_max_fan_out} accounts within "
            f"{settings.network_window_hours}h"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "window_hours": str(settings.network_window_hours),
            "min_fan_in": str(settings.network_min_fan_in),
            "max_fan_out": str(settings.network_max_fan_out),
            "min_flow": format(settings.network_min_flow, "f"),
            "outflow_ratio": format(Decimal(str(settings.network_outflow_ratio)), "f"),
            "edges_from": "counterparty account numbers only, never names",
            "scope": "transfers between accounts screened in the same run",
            "claim": "an indicator of concentration, not a tracing of specific funds",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        graph = ctx.network
        # No graph is *unknown*, not "no funnel". A batch screened without
        # one must not produce a negative finding about a network nobody
        # looked at.
        if graph is None or graph.is_empty:
            return []

        settings = ctx.settings
        since = graph.window_start(settings.network_window_hours)
        inflows = graph.inflows(ctx.account_no, since=since, until=graph.as_of)
        if not inflows:
            return []

        payers = graph.counterparties(inflows, of=ctx.account_no)
        if len(payers) < settings.network_min_fan_in:
            return []

        received = graph.flow(inflows)
        # At or above the floor: the floor is the figure it was set for.
        if received < settings.network_min_flow:
            return []

        outflows = graph.outflows(ctx.account_no, since=since, until=graph.as_of)
        if not outflows:
            return []

        destinations = graph.counterparties(outflows, of=ctx.account_no)
        if len(destinations) > settings.network_max_fan_out:
            return []

        sent = graph.flow(outflows)
        moved_on = ratio(sent, received)
        required = Decimal(str(settings.network_outflow_ratio))
        if moved_on < required:
            return []

        return [
            self.hit(
                settings,
                {
                    "window_hours": settings.network_window_hours,
                    "window_start": since.isoformat(),
                    "window_end": graph.as_of.isoformat(),
                    "distinct_payers": len(payers),
                    "min_fan_in": settings.network_min_fan_in,
                    "distinct_destinations": len(destinations),
                    "max_fan_out": settings.network_max_fan_out,
                    "inbound_total": format(received, "f"),
                    "inbound_total_minor": to_minor(received),
                    "min_flow": format(settings.network_min_flow, "f"),
                    "outbound_total": format(sent, "f"),
                    "outbound_total_minor": to_minor(sent),
                    "outflow_ratio": format(moved_on, "f"),
                    "required_outflow_ratio": format(required, "f"),
                    "inbound_transfer_count": len(inflows),
                    "outbound_transfer_count": len(outflows),
                    "payer_accounts": truncate_list(list(payers)),
                    "destination_accounts": truncate_list(list(destinations)),
                    "inbound_txn_ids": truncate_list([edge.txn_id for edge in inflows]),
                    "outbound_txn_ids": truncate_list([edge.txn_id for edge in outflows]),
                    # Stated on the hit itself, because the reader of an
                    # alert is not the reader of this module's docstring.
                    "basis": (
                        "concentration of inbound transfers against a narrow set of "
                        "destinations; funds are not traced individually"
                    ),
                    "graph_scope": SCOPE_NOTE,
                },
            )
        ]
