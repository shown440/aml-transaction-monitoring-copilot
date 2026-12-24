"""R005 — transaction velocity spike.

An abnormal *count* of transactions in a single day. Unlike the other
rules this one is indifferent to amount: a hundred small transfers in an
afternoon is a mule-account signature, and each individual transfer is
unremarkable.

Two limits, and the day must clear both
--------------------------------------
"Abnormal" cannot be one number shared by every account in the bank. A
salaried customer with four transactions a month and a retail merchant
with sixty a day are both measured against it, so a single figure is
either an alert factory for the merchant or a free pass for the salaried
account. This rule therefore fires only on a day that exceeds **both**:

* the configured absolute limit, ``velocity_max_txn_per_day`` — the floor
  below which nothing fires, whatever an account's habits are; and
* that account's learned baseline, its median active-day count across the
  look-back window, multiplied by ``velocity_baseline_multiplier``.

Taking the larger of the two is what makes it an ``AND``. A merchant
whose median day is sixty gets the headroom its history earns; an account
with a median of two is not put on a hair trigger by arithmetic, because
the floor still applies.

The baseline is a frozen snapshot built once per run — see
:mod:`src.screening.baseline` for why it uses a median rather than a mean,
why only active days count, and how a new account with too little history
falls back to the absolute limit. Every one of those decisions is
published in the evidence, so an alert reviewed months later still says
which limit fired it and what the account's ordinary day looked like.

When no baseline was supplied at all the rule applies the absolute limit
alone, exactly as it did before baselining existed. That degradation is
deliberate: an absolute limit is still a real control, and a velocity rule
that fell silent because a profiling query failed would be worse than one
that is temporarily blunt.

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
from src.screening.baseline import BaselineSnapshot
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
            name="velocity_baseline_window_days",
            label="Baseline look-back window",
            kind=ParamKind.INTEGER,
            # A longer window is a steadier median, and a steadier median
            # is a *higher* limit for an account whose activity is rising
            # — so lengthening the window loosens detection.
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(7),
            maximum=Decimal(365),
            unit="days",
            help_text=(
                "How far back the account's ordinary day is measured. Shorter reacts "
                "faster to a change in behaviour; longer is harder for an attacker to "
                "shift by acting gradually."
            ),
        ),
        ParamSpec(
            name="velocity_baseline_min_days",
            label="Active days before a baseline is trusted",
            kind=ParamKind.INTEGER,
            # More days required means more accounts fall back to the
            # absolute limit. For a thin account the absolute limit is
            # usually the *tighter* of the two, so demanding more history
            # tightens detection rather than loosening it.
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(3),
            maximum=Decimal(90),
            unit="active days",
            help_text=(
                "An account with fewer active days than this inside the window is "
                "screened on the absolute limit alone, rather than on a median learned "
                "from a handful of days."
            ),
        ),
        ParamSpec(
            name="velocity_baseline_multiplier",
            label="Multiple of the account's median day",
            kind=ParamKind.MULTIPLIER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(50),
            unit="x median",
            help_text=(
                "How far above its own median an account's day has to go. The absolute "
                "limit still applies underneath, so lowering this can never take the "
                "limit below it."
            ),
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
        if not settings.velocity_baseline_enabled:
            return (
                f"more than {settings.velocity_max_txn_per_day} transactions "
                f"on any UTC calendar day"
            )
        return (
            f"more than {settings.velocity_max_txn_per_day} transactions on any UTC "
            f"calendar day, and more than {format(settings.velocity_baseline_multiplier, 'g')}x "
            f"the account's median active day over {settings.velocity_baseline_window_days} days"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "max_txn_per_day": str(settings.velocity_max_txn_per_day),
            "comparison": "> (strictly above the limit)",
            "day_boundary": "UTC calendar day",
            "baseline_enabled": str(settings.velocity_baseline_enabled).lower(),
            "baseline_window_days": str(settings.velocity_baseline_window_days),
            "baseline_min_active_days": str(settings.velocity_baseline_min_days),
            "baseline_multiplier": format(settings.velocity_baseline_multiplier, "g"),
            "effective_limit": "max(absolute limit, ceil(median active day x multiplier))",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        if not ctx.by_day:
            return []

        # The whole limit decision, including the fallback for a thin
        # account, lives in ``BaselineSnapshot.limit_for``. When no
        # snapshot was supplied the absolute limit stands alone — see
        # "When no baseline was supplied" in the module docstring.
        applied = (
            ctx.baseline.limit_for(ctx.account_no, ctx.settings)
            if ctx.baseline is not None and ctx.settings.velocity_baseline_enabled
            else BaselineSnapshot.empty(
                as_of=ctx.as_of, window_days=ctx.settings.velocity_baseline_window_days
            ).limit_for(ctx.account_no, ctx.settings)
        )
        limit = applied.limit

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
                    # ``daily_limit`` and the baseline's provenance come
                    # from one place, so the number the rule compared
                    # against and the explanation of where it came from
                    # can never drift apart.
                    **applied.as_evidence(),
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
