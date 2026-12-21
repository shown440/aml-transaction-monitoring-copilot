"""R005 — transaction velocity spike.

An abnormal *count* of transactions in a single day. Unlike the other
rules this one is indifferent to amount: a hundred small transfers in an
afternoon is a mule-account signature, and each individual transfer is
unremarkable.

Why the limit is absolute rather than a per-customer baseline
-------------------------------------------------------------
A behavioural baseline — "5× this customer's 90-day average" — is the
better control, and it needs a profiling store, a warm-up period and a
policy for new accounts. None of that exists in a screening engine that
takes a transaction batch as its only input, so the honest version is a
configured absolute limit, labelled as internal monitoring rather than a
regulatory requirement. Per-customer baselining is named in the roadmap
instead of being half-built here.

The day boundary is UTC, and the rule says so
---------------------------------------------
``day_bucket`` keys on the UTC date, so a Dhaka "day" runs 06:00–06:00
local. That is a real limitation, and the chosen bucket is published in
the evidence so an analyst is never left guessing which 24 hours the rule
means.
"""

from __future__ import annotations

from decimal import Decimal

from src.common.money import to_minor, total
from src.config import Settings
from src.constants import RiskLevel, Typology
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
class VelocitySpikeRule(Rule):
    rule_id = "R005"
    rule_name = "Transaction Velocity Spike"
    severity = RiskLevel.MEDIUM
    typology = Typology.VELOCITY_SPIKE
    regulation_ref = "Internal — behavioural velocity monitoring"
    description = (
        "Transaction count on a single day exceeding the configured limit, regardless "
        "of amount — the signature of an account used to fan funds in or out."
    )
    template_id = "velocity_spike"
    parameters_spec = (
        ParamSpec(
            name="velocity_max_txn_per_day",
            label="Transactions per day before firing",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(10000),
            unit="transactions/day",
        ),
        ParamSpec(
            name="velocity_score",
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
            parameter="velocity_max_txn_per_day",
            evidence_key="txn_count",
            comparison=Comparison.ABOVE,
            label="transactions on the busiest day",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.velocity_score

    def threshold_summary(self, settings: Settings) -> str:
        return f"more than {settings.velocity_max_txn_per_day} transactions on any UTC calendar day"

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "max_txn_per_day": str(settings.velocity_max_txn_per_day),
            "comparison": "> (strictly above the limit)",
            "day_boundary": "UTC calendar day",
            "limitation": "absolute limit, not a per-customer behavioural baseline",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        if not ctx.by_day:
            return []

        limit = ctx.settings.velocity_max_txn_per_day

        # Busiest day wins; ties break on the earlier date so the chosen
        # bucket — and therefore evidence_hash — is stable across runs.
        busiest_day, busiest = max(ctx.by_day.items(), key=lambda item: (len(item[1]), item[0]))

        # Strictly greater: a day exactly at the limit is within policy.
        if len(busiest) <= limit:
            return []

        day_total = total(txn.amount for txn in busiest)
        channels = sorted({txn.channel.value for txn in busiest})
        types = sorted({txn.txn_type.value for txn in busiest})
        exceeded_days = sorted(day for day, rows in ctx.by_day.items() if len(rows) > limit)

        return [
            self.hit(
                ctx.settings,
                {
                    "date": busiest_day,
                    "txn_count": len(busiest),
                    "daily_limit": limit,
                    "exceeded_by": len(busiest) - limit,
                    "day_total_amount": format(day_total, "f"),
                    "day_total_amount_minor": to_minor(day_total),
                    "channels": channels,
                    "txn_types": types,
                    "first_txn_at": busiest[0].occurred_at.isoformat(),
                    "last_txn_at": busiest[-1].occurred_at.isoformat(),
                    # More than one breaching day is a sustained pattern
                    # rather than a one-off burst — a different conversation
                    # with the customer, so it is surfaced separately.
                    "days_exceeding_limit": len(exceeded_days),
                    "exceeded_dates": truncate_list(exceeded_days),
                    "day_boundary": "UTC",
                    "txn_ids": truncate_list([txn.txn_id for txn in busiest]),
                },
            )
        ]
