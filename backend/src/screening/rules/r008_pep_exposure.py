"""R008 — material activity by a politically exposed person.

The column, the data and even a composite index — ``ix_customers_risk_pep``
— were all in place before this rule existed, and nothing read any of
them. An index built for a query nobody runs is a detection gap with
infrastructure already paid for.

Why this rule is not "is_pep == True"
-------------------------------------
Holding public office is not a predicate offence. A rule that fired on PEP
status alone would flag every official in the portfolio on their salary
credit, and a control that fires on everyone is a control an analyst
learns to clear without reading. FATF Recommendation 12 and BFIU's
customer due-diligence guidance both ask for *enhanced monitoring* of a
PEP relationship, not for treating the relationship itself as suspicious.

So the rule has two conditions, and both must hold: the account holder is
a PEP **and** their cash activity within the window reaches a material
floor. The PEP status is the amplifier; the money is the trigger.

Why cash, and why a window
--------------------------
Cash is the part of a PEP's activity that enhanced due diligence is
actually about — a salaried credit and a card payment are visible to
everyone downstream, a cash deposit is not. The window is a sliding one
anchored on ``as_of`` rather than a calendar month, because a calendar
boundary is an arbitrage: splitting activity across the 31st and the 1st
would halve the figure the rule sees.

Unknown is not False
--------------------
``ctx.is_pep`` is tri-state. A batch screened without KYC records yields
``None``, and the rule stays silent rather than reporting "not a PEP"
about a customer it has never seen. Silence is the honest answer to a
question the inputs cannot settle; a negative finding would be a claim.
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
    evidence_amounts,
    hours_between,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit


@register_rule
class PepExposureRule(Rule):
    rule_id = "R008"
    rule_name = "PEP Material Activity"
    severity = RiskLevel.HIGH
    typology = Typology.PEP_EXPOSURE
    regulation_ref = "FATF Recommendation 12 / BFIU CDD — enhanced due diligence for PEPs"
    description = (
        "Cash activity by a politically exposed person reaching a material floor within "
        "the monitoring window. PEP status alone never fires this rule — it is the "
        "amplifier, and the cash movement is the trigger."
    )
    template_id = "pep_exposure"
    parameters_spec = (
        ParamSpec(
            name="pep_activity_floor",
            label="Cash activity floor",
            kind=ParamKind.MONEY,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            minimum=Decimal("1000.00"),
            maximum=Decimal("1000000000.00"),
            unit="currency",
            help_text=(
                "Total cash moved by a PEP within the window before the relationship is "
                "escalated. Raising it lets larger PEP cash activity pass unreviewed."
            ),
        ),
        ParamSpec(
            name="pep_window_hours",
            label="Monitoring window",
            kind=ParamKind.HOURS,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(1),
            maximum=Decimal(8760),
            unit="hours",
            help_text=(
                "Sliding window ending at the screening reference time, not a calendar month."
            ),
        ),
        ParamSpec(
            name="pep_score",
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
            parameter="pep_activity_floor",
            evidence_key="cash_moved",
            comparison=Comparison.AT_OR_ABOVE,
            label="cash moved inside the window",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.pep_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f"a politically exposed person moving >= {settings.currency_code} "
            f"{settings.pep_activity_floor:,.2f} in cash within "
            f"{settings.pep_window_hours}h"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "activity_floor": format(settings.pep_activity_floor, "f"),
            "window_hours": str(settings.pep_window_hours),
            "comparison": ">= (the floor itself is material)",
            "applies_to": "cash deposits and cash withdrawals",
            "pep_status_alone": "never fires — PEP status is an amplifier, not a finding",
            "unknown_kyc": "no hit; an absent KYC record is unknown, not 'not a PEP'",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        # Tri-state: only an explicit True proceeds. False and None both
        # stop here, for different reasons the evidence would have to
        # explain differently — so neither produces a finding.
        if ctx.is_pep is not True or ctx.profile is None:
            return []

        window_hours = Decimal(ctx.settings.pep_window_hours)
        # Anchored on as_of, never on the wall clock: that is what makes a
        # replay of this rule reproduce its original verdict.
        in_window = tuple(
            txn for txn in ctx.cash if hours_between(txn.occurred_at, ctx.as_of) <= window_hours
        )
        if not in_window:
            return []

        moved = total(txn.amount for txn in in_window)
        floor = ctx.settings.pep_activity_floor
        # At or above: a PEP moving exactly the floor is exactly the case
        # the floor was set for. Excluding the boundary would let the
        # single most predictable amount through.
        if moved < floor:
            return []

        deposits = tuple(txn for txn in in_window if txn.txn_type.is_credit)
        withdrawals = tuple(txn for txn in in_window if txn.txn_type.is_debit)
        deposited = total(txn.amount for txn in deposits)
        withdrawn = total(txn.amount for txn in withdrawals)

        return [
            self.hit(
                ctx.settings,
                {
                    "is_pep": True,
                    # Named so an analyst can see *why* the relationship is
                    # in scope without opening the KYC record separately.
                    "occupation": ctx.profile.occupation,
                    "kyc_risk_rating": ctx.profile.kyc_risk_rating.value,
                    "customer_country": ctx.profile.country,
                    "window_hours": ctx.settings.pep_window_hours,
                    "cash_moved": format(moved, "f"),
                    "cash_moved_minor": to_minor(moved),
                    "activity_floor": format(floor, "f"),
                    "activity_floor_minor": to_minor(floor),
                    "exceeded_by": format(moved - floor, "f"),
                    "cash_txn_count": len(in_window),
                    "cash_deposit_count": len(deposits),
                    "cash_withdrawal_count": len(withdrawals),
                    "cash_deposited": format(deposited, "f"),
                    "cash_withdrawn": format(withdrawn, "f"),
                    "first_txn_at": in_window[0].occurred_at.isoformat(),
                    "last_txn_at": in_window[-1].occurred_at.isoformat(),
                    "amounts": evidence_amounts(in_window),
                    "txn_ids": truncate_list([txn.txn_id for txn in in_window]),
                },
            )
        ]
