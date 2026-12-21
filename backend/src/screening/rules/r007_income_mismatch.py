"""R007 — turnover far exceeds declared KYC income.

A customer who declared BDT 25,000 a month and moved BDT 50 lakh in a
quarter has either under-declared, changed circumstances, or is moving
someone else's money. All three need an explanation, and none of them is
a conclusion the engine is entitled to draw.

An unknown income is unknown, not zero
--------------------------------------
This is the rule's most important behaviour. A customer record with no
declared income must produce **no hit at all**. Treating a blank as zero
would make every such customer an infinite mismatch, and the alert queue
would fill with incomplete KYC records while the real pattern sat behind
them. Missing data is a data-quality finding for the KYC team, not a
money-laundering alert — and it would also be a division by zero.

The period is published because the period is approximate
---------------------------------------------------------
Expected turnover is declared monthly income × observed months, where a
month is taken as 30 days. That approximation is fine for a 10× screen
and indefensible if hidden, so the rule reports the span it observed, the
months it derived, the expected figure and the multiplier. An analyst can
redo the arithmetic from the evidence alone.

Turnover counts gross flow
--------------------------
Credits and debits both count. The question is "how much money moved
through this account", not "what is the closing balance" — a conduit
nets to roughly zero while moving a fortune.
"""

from __future__ import annotations

from decimal import Decimal

from src.common.money import ratio, to_minor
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
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit


@register_rule
class IncomeMismatchRule(Rule):
    rule_id = "R007"
    rule_name = "Turnover vs Declared Income Mismatch"
    severity = RiskLevel.MEDIUM
    typology = Typology.INCOME_MISMATCH
    regulation_ref = "BFIU — KYC / customer profile consistency"
    description = (
        "Observed account turnover exceeds the declared KYC income by the configured "
        "multiplier. Silent when no income is on record — unknown is not zero."
    )
    template_id = "income_mismatch"
    parameters_spec = (
        ParamSpec(
            name="income_mismatch_multiplier",
            label="Turnover multiple of declared income",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal(2),
            maximum=Decimal(1000),
            unit="times",
        ),
        ParamSpec(
            name="income_mismatch_score",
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
            parameter="income_mismatch_multiplier",
            evidence_key="ratio",
            comparison=Comparison.AT_OR_ABOVE,
            label="turnover as a multiple of declared income",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.income_mismatch_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f"gross turnover >= {settings.income_mismatch_multiplier}x "
            "(declared monthly income x observed months)"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "multiplier": str(settings.income_mismatch_multiplier),
            "turnover_basis": "gross credits + debits",
            "days_per_month": "30 (approximation, reported in evidence)",
            "zero_income_behaviour": "rule is silent — treated as unknown, not zero",
            "tuning_note": "the rule most portfolio-sensitive to calibration",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        settings = ctx.settings
        declared = ctx.declared_monthly_income

        # Unknown income: no hit. See the module docstring — this guard is
        # the difference between a usable queue and one drowning in
        # incomplete KYC records.
        if declared <= 0 or ctx.is_empty:
            return []

        months = ctx.observed_months
        expected = (declared * months).quantize(Decimal("0.01"))
        if expected <= 0:
            return []

        observed_ratio = ratio(ctx.turnover, expected, places=2)
        multiplier = Decimal(settings.income_mismatch_multiplier)
        if observed_ratio < multiplier:
            return []

        return [
            self.hit(
                settings,
                {
                    "observed_turnover": format(ctx.turnover, "f"),
                    "observed_turnover_minor": to_minor(ctx.turnover),
                    "declared_monthly_income": format(declared, "f"),
                    "declared_monthly_income_minor": to_minor(declared),
                    # Everything needed to reproduce the ratio by hand.
                    "observed_span_days": ctx.observed_span_days,
                    "period_months": format(months, "f"),
                    "expected_turnover": format(expected, "f"),
                    "ratio": format(observed_ratio, "f"),
                    "multiplier_trigger": settings.income_mismatch_multiplier,
                    "txn_count": len(ctx.transactions),
                    "period_start": ctx.transactions[0].occurred_at.isoformat(),
                    "period_end": ctx.transactions[-1].occurred_at.isoformat(),
                    "turnover_basis": "gross (credits + debits)",
                    "days_per_month_assumed": 30,
                },
            )
        ]
