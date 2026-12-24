"""R004 — rapid movement of funds (pass-through / layering).

A large credit arrives and almost all of it leaves within hours. The
account is behaving as a *conduit*, not a store of value, which is the
layering stage of a laundering chain.

Calibration, and why each number is a judgement call
----------------------------------------------------
**A materiality floor on the credit.** Without one, every payday — salary
in, rent and groceries out — fires the rule. The floor is what keeps this
rule's false-positive rate survivable, and it is configuration because the
right value depends on the portfolio: a corporate book and a retail book
do not share a definition of "large".

**An outflow ratio below 1.0.** Demanding 100% out would be defeated by
leaving BDT 500 behind. The default 85% tolerates fees, charges and a
token residual while still describing a conduit.

**A single hit, from the strongest pairing.** One debit can fall inside
the window of two overlapping credits. Scoring every pairing would
multiply the score for one episode, so the rule reports the highest-ratio
credit only — the clearest instance — and records how many others also
qualified. This rule is an *indicator*, not a funds-tracing
reconciliation; it does not claim which taka went where, and saying so in
the evidence is more honest than implying a precision it has not got.
"""

from __future__ import annotations

from bisect import bisect_right
from decimal import Decimal

from src.common.clock import hours
from src.common.money import Money, ratio, to_minor, total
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
    evidence_amounts,
    hours_between,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit, TransactionIn


@register_rule
class RapidMovementRule(Rule):
    rule_id = "R004"
    rule_name = "Rapid Movement of Funds (Pass-Through)"
    severity = RiskLevel.HIGH
    typology = Typology.RAPID_MOVEMENT
    regulation_ref = "BFIU — STR, pass-through / layering indicator"
    description = (
        "A material credit followed by near-total outflow inside a short window, "
        "indicating the account is being used as a conduit rather than for savings."
    )
    template_id = "rapid_movement"
    parameters_spec = (
        ParamSpec(
            name="rapid_movement_min_credit",
            label="Minimum incoming credit",
            kind=ParamKind.MONEY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("1000.00"),
            maximum=Decimal("1000000000.00"),
            unit="currency",
        ),
        ParamSpec(
            name="rapid_movement_outflow_ratio",
            label="Outflow ratio",
            kind=ParamKind.RATIO,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("0.10"),
            maximum=Decimal("1.00"),
            unit="ratio",
            help_text="0.85 means 85% or more of the credit left within the window.",
        ),
        ParamSpec(
            name="rapid_movement_window_hours",
            label="Outflow window",
            kind=ParamKind.HOURS,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(168),
            unit="hours",
        ),
        ParamSpec(
            name="rapid_movement_score",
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
            parameter="rapid_movement_min_credit",
            evidence_key="credit_amount",
            comparison=Comparison.AT_OR_ABOVE,
            label="the credit that was passed through",
        ),
        TuningObservation(
            parameter="rapid_movement_outflow_ratio",
            evidence_key="outflow_ratio",
            comparison=Comparison.AT_OR_ABOVE,
            label="the share of the credit that left again",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.rapid_movement_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f">= {settings.rapid_movement_outflow_ratio:.0%} of a credit of "
            f"{settings.currency_code} {settings.rapid_movement_min_credit:,.2f} or more "
            f"leaving within {settings.rapid_movement_window_hours}h"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "min_credit": format(settings.rapid_movement_min_credit, "f"),
            "outflow_ratio": f"{settings.rapid_movement_outflow_ratio:.2f}",
            "window_hours": str(settings.rapid_movement_window_hours),
            "credit_instruments": "wire_in, cash_deposit",
            "debit_instruments": "wire_out, cash_withdrawal",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        settings = ctx.settings
        if not ctx.credits or not ctx.debits:
            return []

        window = hours(settings.rapid_movement_window_hours)
        required = Decimal(str(settings.rapid_movement_outflow_ratio))
        # Pre-extracted sort key lets bisect locate the window in O(log n)
        # instead of rescanning every debit for every credit.
        debit_times = [txn.occurred_at for txn in ctx.debits]

        best: tuple[Decimal, TransactionIn, tuple[TransactionIn, ...], Money] | None = None
        qualifying_credits = 0

        for credit in ctx.credits:
            if credit.amount < settings.rapid_movement_min_credit:
                continue

            # Debits strictly after the credit, up to and INCLUDING the
            # window edge.
            #
            # ``bisect_right`` on both bounds, for two different reasons:
            # on the lower bound it excludes a debit at the same instant as
            # the credit (money cannot leave before it has landed); on the
            # upper bound it *includes* a debit exactly at
            # ``credit + window``, because "within 24 hours" inclusive is
            # both the natural reading and consistent with the inclusive
            # CTR threshold. ``bisect_left`` here would silently drop the
            # boundary case.
            start = bisect_right(debit_times, credit.occurred_at)
            end = bisect_right(debit_times, credit.occurred_at + window, lo=start)
            outflows = ctx.debits[start:end]
            if not outflows:
                continue

            moved = total(txn.amount for txn in outflows)

            # Cross-multiply instead of dividing. ``moved / credit`` has to
            # be rounded to some number of places, and a rounded ratio
            # admits amounts just *below* the threshold: at 4 places,
            # 849,999.99 / 1,000,000.00 rounds to exactly 0.8500 and passes
            # an 85% test it should fail. Comparing
            # ``moved >= credit x required`` is exact and has no boundary
            # to get wrong.
            if moved < credit.amount * required:
                continue
            observed = ratio(moved, credit.amount)

            qualifying_credits += 1
            if best is None or observed > best[0]:
                best = (observed, credit, outflows, moved)

        if best is None:
            return []

        observed_ratio, credit, outflows, moved = best
        retained = credit.amount - moved if moved < credit.amount else Decimal("0.00")
        time_to_first = hours_between(credit.occurred_at, outflows[0].occurred_at)

        return [
            self.hit(
                settings,
                {
                    "credit_txn_id": credit.txn_id,
                    "credit_amount": format(credit.amount, "f"),
                    "credit_amount_minor": to_minor(credit.amount),
                    "credit_type": credit.txn_type.value,
                    "credit_at": credit.occurred_at.isoformat(),
                    "credit_counterparty_country": credit.counterparty_country,
                    "credit_counterparty_name": credit.counterparty_name,
                    "outflow_amount": format(moved, "f"),
                    "outflow_amount_minor": to_minor(moved),
                    "outflow_ratio": format(observed_ratio, "f"),
                    "required_ratio": format(required, "f"),
                    "retained_amount": format(retained, "f"),
                    "window_hours": settings.rapid_movement_window_hours,
                    "hours_to_first_outflow": format(time_to_first, "f"),
                    "outflow_txn_count": len(outflows),
                    "outflow_txn_ids": truncate_list([txn.txn_id for txn in outflows]),
                    "outflow_transactions": truncate_list(evidence_amounts(outflows)),
                    # Stated plainly so neither an analyst nor the narrative
                    # model reads this as traced funds.
                    "other_qualifying_credits": qualifying_credits - 1,
                    "attribution_note": (
                        "Outflows are aggregated by time window, not traced to the "
                        "specific credit. This is a behavioural indicator, not a "
                        "funds-flow reconciliation."
                    ),
                },
            )
        ]
