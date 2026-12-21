"""R002 — Structuring / smurfing.

Structuring is deliberately splitting one reportable amount into several
individually unreportable ones. Each deposit is legal on its face; the
aggregate is the offence. It is the highest-value pattern this engine
detects, which is why it carries the largest score.

Design decisions
----------------
**A sliding window, not a calendar day.**
    Structuring is *timed* to evade. A fixed daily bucket is defeated by
    depositing at 23:00 and again at 01:00 — two calendar days, two hours
    apart. The window slides over actual timestamps, so the clock offers
    no hiding place.

**A band just below the threshold, half-open at the top.**
    The pattern of interest is ``[threshold × (1 − band), threshold)``.
    An amount *at* the threshold is a CTR event (R001), not structuring,
    so the band excludes it — otherwise one transaction would fire both
    rules and the account would be scored twice for a single fact.

**Two pointers, not nested loops.**
    The densest qualifying window is found in a single linear pass over
    the sorted candidates. The obvious implementation — for each
    transaction, scan forward collecting everything inside the window — is
    O(n²), and an account with a few thousand in-band cash transactions is
    exactly the account you least want the engine to stall on.

**Multi-branch deposits are captured, not scored.**
    Splitting across branches is strong evidence of intent, so the count
    of distinct branches is recorded. It does not change the score: a
    customer with three nearby branches is not thereby more suspicious,
    and that judgement belongs to the analyst reading the evidence.
"""

from __future__ import annotations

from decimal import Decimal

from src.common.clock import hours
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
    evidence_amounts,
    hours_between,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit, TransactionIn


@register_rule
class StructuringRule(Rule):
    rule_id = "R002"
    rule_name = "Structuring / Smurfing Pattern"
    severity = RiskLevel.HIGH
    typology = Typology.STRUCTURING
    regulation_ref = "BFIU — Suspicious Transaction Report (STR), structuring"
    description = (
        "Multiple cash transactions sized just below the reporting threshold inside a "
        "sliding time window — individually unreportable, collectively evasive."
    )
    template_id = "structuring"
    parameters_spec = (
        ParamSpec(
            name="structuring_window_hours",
            label="Sliding window",
            kind=ParamKind.HOURS,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(720),
            unit="hours",
            help_text="A shorter window catches fewer split-deposit patterns.",
        ),
        ParamSpec(
            name="structuring_min_count",
            label="Minimum transactions in the window",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(2),
            maximum=Decimal(100),
            unit="transactions",
        ),
        ParamSpec(
            name="structuring_band_pct",
            label="Band below the threshold",
            kind=ParamKind.RATIO,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal("0.01"),
            maximum=Decimal("0.99"),
            unit="ratio",
            help_text="0.20 means amounts from 80% of the threshold up to it.",
        ),
        ParamSpec(
            name="structuring_score",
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
            parameter="structuring_min_count",
            evidence_key="txn_count",
            comparison=Comparison.AT_OR_ABOVE,
            label="how many transactions fell in the band",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.structuring_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f"{settings.structuring_min_count}+ cash transactions in "
            f"[{settings.structuring_floor:,.2f}, {settings.ctr_threshold:,.2f}) "
            f"within any {settings.structuring_window_hours}h window"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "band_floor": format(settings.structuring_floor, "f"),
            "band_ceiling_exclusive": format(settings.ctr_threshold, "f"),
            "band_pct_below_threshold": f"{settings.structuring_band_pct:.0%}",
            "window_hours": str(settings.structuring_window_hours),
            "min_count": str(settings.structuring_min_count),
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        settings = ctx.settings
        candidates = ctx.cash_in_band(settings.structuring_floor, settings.ctr_threshold)

        # Cheap exit before any windowing work.
        if len(candidates) < settings.structuring_min_count:
            return []

        densest = self._densest_window(candidates, settings.structuring_window_hours)
        if len(densest) < settings.structuring_min_count:
            return []

        aggregate = total(txn.amount for txn in densest)
        branches = sorted({txn.branch_code for txn in densest})
        channels = sorted({txn.channel.value for txn in densest})

        return [
            self.hit(
                settings,
                {
                    "txn_count": len(densest),
                    "aggregate_amount": format(aggregate, "f"),
                    "aggregate_amount_minor": to_minor(aggregate),
                    # The point of the whole pattern, stated numerically:
                    # the total is reportable even though no single part was.
                    "threshold": format(settings.ctr_threshold, "f"),
                    "aggregate_exceeds_threshold": aggregate >= settings.ctr_threshold,
                    "band_floor": format(settings.structuring_floor, "f"),
                    "window_hours": settings.structuring_window_hours,
                    "observed_span_hours": format(
                        hours_between(densest[0].occurred_at, densest[-1].occurred_at), "f"
                    ),
                    "window_start": densest[0].occurred_at.isoformat(),
                    "window_end": densest[-1].occurred_at.isoformat(),
                    "distinct_branches": len(branches),
                    "branch_codes": branches,
                    "channels": channels,
                    "individual_amounts": [format(txn.amount, "f") for txn in densest],
                    "txn_ids": truncate_list([txn.txn_id for txn in densest]),
                    "transactions": truncate_list(evidence_amounts(densest)),
                },
            )
        ]

    @staticmethod
    def _densest_window(
        candidates: tuple[TransactionIn, ...], window_hours: int
    ) -> tuple[TransactionIn, ...]:
        """Longest run of candidates fitting inside one window. O(n).

        ``candidates`` is already chronological (``RuleContext`` sorts
        once), so a left pointer that only ever moves forward is enough:
        each transaction is visited at most twice.

        Ties go to the earliest window. Arbitrary, but *fixed* — and a
        fixed tie-break is what keeps ``evidence_hash`` stable across runs.
        """
        window = hours(window_hours)
        left = 0
        best_start, best_end = 0, 0

        for right in range(len(candidates)):
            # Shrink from the left until the window is satisfied again.
            while candidates[right].occurred_at - candidates[left].occurred_at > window:
                left += 1
            if (right - left) > (best_end - best_start):
                best_start, best_end = left, right

        return candidates[best_start : best_end + 1]
