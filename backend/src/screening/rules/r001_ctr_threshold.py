"""R001 — Cash Transaction Report threshold breach.

A single cash transaction at or above the reporting threshold is
**mandatorily reportable**. It is not a suspicion judgement, and the
distinction is the whole reason this rule is separate from the others: a
salary-day withdrawal of BDT 12 lakh is reportable and entirely innocent.

Two details that look small and are not:

``>=`` **not** ``>``
    The threshold is inclusive. An amount exactly equal to the limit is
    reportable. Writing ``>`` here is a one-character bug that misses
    every filing landing precisely on the threshold — and round numbers
    are exactly what a customer depositing to the limit will choose.

**Cash instruments only**
    A wire transfer of BDT 50 lakh is not a *cash* transaction report
    event. Including non-cash types here would over-file, which is as much
    a compliance failure as under-filing: it buries real alerts.
"""

from __future__ import annotations

from src.common.money import to_minor
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.screening.rules.base import Rule, RuleContext
from src.screening.rules.registry import register_rule
from src.screening.schemas import RuleHit


@register_rule
class CtrThresholdRule(Rule):
    rule_id = "R001"
    rule_name = "CTR Threshold Breach"
    severity = RiskLevel.MEDIUM
    typology = Typology.THRESHOLD_BREACH
    regulation_ref = "BFIU Circular — Cash Transaction Report (CTR)"
    description = (
        "A single cash deposit or withdrawal at or above the reporting threshold. "
        "Mandatorily reportable; not in itself an indicator of suspicion."
    )

    def score(self, settings: Settings) -> int:
        return settings.ctr_score

    def threshold_summary(self, settings: Settings) -> str:
        return (
            f"any single cash transaction >= {settings.currency_code} {settings.ctr_threshold:,.2f}"
        )

    def parameters(self, settings: Settings) -> dict[str, str]:
        return {
            "ctr_threshold": format(settings.ctr_threshold, "f"),
            "comparison": ">= (inclusive)",
            "instruments": "cash_deposit, cash_withdrawal",
        }

    def evaluate(self, ctx: RuleContext) -> list[RuleHit]:
        """One hit per breaching transaction.

        Deliberately not aggregated. Each breach is an independent filing
        obligation with its own transaction reference, so collapsing three
        breaches into one hit would lose two of the three filings.
        """
        threshold = ctx.settings.ctr_threshold
        hits: list[RuleHit] = []

        # ctx.cash is pre-filtered and chronological — see RuleContext.build.
        for txn in ctx.cash:
            if txn.amount < threshold:
                continue
            hits.append(
                self.hit(
                    ctx.settings,
                    {
                        "txn_id": txn.txn_id,
                        "amount": format(txn.amount, "f"),
                        "amount_minor": to_minor(txn.amount),
                        "threshold": format(threshold, "f"),
                        "threshold_minor": ctx.settings.ctr_threshold_minor,
                        "excess_over_threshold": format(txn.amount - threshold, "f"),
                        "txn_type": txn.txn_type.value,
                        "channel": txn.channel.value,
                        "branch_code": txn.branch_code,
                        "occurred_at": txn.occurred_at.isoformat(),
                    },
                )
            )
        return hits
