"""R003 — exposure to a high-risk or monitored jurisdiction.

FATF publishes two lists: jurisdictions subject to a call for action, and
those under increased monitoring. Any transaction touching one is a
recognised indicator and warrants enhanced due diligence.

Why one aggregate hit rather than one per transaction
-----------------------------------------------------
Unlike R001, the finding here is *exposure to a country*, not a per-filing
obligation. Ten wires to the same jurisdiction are one investigative
question — "why is this customer transacting with Iran?" — so they become
one hit that lists all ten. One hit per wire would multiply the score
tenfold for a single underlying fact and distort the alert queue.

Country normalisation happens at the schema boundary
----------------------------------------------------
``CountryCode`` upper-cases on validation, so this rule compares
``"IR" == "IR"`` and never has to think about ``"ir"``. Normalising at the
edge instead of in seven rules is the difference between one correct
implementation and seven chances to forget.
"""

from __future__ import annotations

from decimal import Decimal

from src.common.money import to_minor, total
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.screening.rules.base import (
    ParamDirection,
    ParamKind,
    ParamSpec,
    Rule,
    RuleContext,
    evidence_amounts,
    truncate_list,
)
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit


@register_rule
class HighRiskJurisdictionRule(Rule):
    rule_id = "R003"
    rule_name = "High-Risk Jurisdiction Exposure"
    severity = RiskLevel.HIGH
    typology = Typology.HIGH_RISK_JURISDICTION
    regulation_ref = "FATF high-risk and increased-monitoring jurisdictions"
    description = (
        "Cross-border activity with a jurisdiction on the configured high-risk list. "
        "Triggers enhanced due diligence on the counterparty relationship."
    )
    template_id = "high_risk_jurisdiction"
    parameters_spec = (
        ParamSpec(
            name="high_risk_countries",
            label="High-risk countries",
            kind=ParamKind.COUNTRY_LIST,
            direction=ParamDirection.HIGHER_IS_LOOSER,
            unit="ISO 3166-1 alpha-2",
            help_text="Removing a country stops screening exposure to it.",
        ),
        ParamSpec(
            name="high_risk_score",
            label="Score contribution",
            kind=ParamKind.INTEGER,
            direction=ParamDirection.LOWER_IS_LOOSER,
            minimum=Decimal(0),
            maximum=Decimal(100),
            unit="points",
        ),
    )

    def score(self, settings: Settings) -> int:
        return settings.high_risk_score

    def threshold_summary(self, settings: Settings) -> str:
        listed = ", ".join(sorted(settings.high_risk_country_set))
        return f"any transaction with a counterparty in [{listed}]"

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "high_risk_countries": ", ".join(sorted(settings.high_risk_country_set)),
            "list_size": str(len(settings.high_risk_country_set)),
            "note": "configurable — FATF revises its lists three times a year",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        listed = ctx.settings.high_risk_country_set
        exposed = tuple(txn for txn in ctx.transactions if txn.counterparty_country in listed)
        if not exposed:
            return []

        countries = sorted({txn.counterparty_country for txn in exposed})
        aggregate = total(txn.amount for txn in exposed)

        # Direction materially changes the investigative question: funds
        # leaving for a sanctioned jurisdiction is a different concern from
        # funds arriving, so the split is recorded rather than summed away.
        inbound = [txn for txn in exposed if txn.txn_type.is_credit]
        outbound = [txn for txn in exposed if txn.txn_type.is_debit]

        return [
            self.hit(
                ctx.settings,
                {
                    "countries": countries,
                    "txn_count": len(exposed),
                    "aggregate_amount": format(aggregate, "f"),
                    "aggregate_amount_minor": to_minor(aggregate),
                    "inbound_count": len(inbound),
                    "inbound_amount": format(total(t.amount for t in inbound), "f"),
                    "outbound_count": len(outbound),
                    "outbound_amount": format(total(t.amount for t in outbound), "f"),
                    "counterparties": truncate_list(
                        sorted({txn.counterparty_name for txn in exposed if txn.counterparty_name})
                    ),
                    "first_exposure_at": exposed[0].occurred_at.isoformat(),
                    "last_exposure_at": exposed[-1].occurred_at.isoformat(),
                    "txn_ids": truncate_list([txn.txn_id for txn in exposed]),
                    "transactions": truncate_list(evidence_amounts(exposed)),
                },
            )
        ]
