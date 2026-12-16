"""Risk scoring: named contributions summed into a banded level.

Why additive, and not a model
-----------------------------
A gradient-boosted scorer would almost certainly rank alerts better. It
would also be unexplainable to the person who has to sign the filing.
"This account scored 85 because structuring contributed 45, high-risk
jurisdiction 40" can be read aloud in a regulatory meeting. "The model
output 0.87" cannot.

So the score is a plain sum of the rules that fired, each contributing a
configured number of points, and the bands are explicit constants rather
than a formula. The mapping can be shown to a compliance officer without
anyone explaining code.

The cap, and what it costs
--------------------------
The total is capped at ``RISK_SCORE_CAP`` (100) so the scale stays
interpretable. The trade-off is real and worth stating: once an account
reaches the cap, further rules add nothing, so two CRITICAL accounts of
genuinely different severity can tie. Ranking *within* CRITICAL is the job
of alert prioritisation — named in the roadmap — not of inflating the
scale past the point a human can reason about it.

CTR and STR
-----------
Determined here, and deliberately independent:

* ``requires_ctr`` is a **fact** — a cash transaction crossed a published
  threshold. Mechanical, no judgement.
* ``requires_str`` is a **judgement** — the aggregate pattern warrants a
  report of suspicion.

Collapsing them is the most common modelling error in this domain. Treat
every CTR as suspicious and you over-file until the regulator stops
reading you; treat STR as merely a bigger CTR and you under-file the
cases that matter.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from src.config import Settings
from src.constants import RiskLevel
from src.screening.schemas import RuleHit

__all__ = [
    "requires_ctr",
    "requires_str",
    "risk_level_for",
    "score_by_rule",
    "total_score",
]


def score_by_rule(hits: Iterable[RuleHit]) -> dict[str, int]:
    """Points contributed per **rule**, not per hit.

    This distinction is the difference between a usable score and a
    meaningless one. R001 raises one hit per breaching cash transaction,
    because each breach is its own filing obligation. If the score summed
    *hits*, an account with four large — entirely legitimate — cash
    deposits would score 4 × 25 = 100 and arrive as CRITICAL, on nothing
    but mandatorily-reportable activity.

    The risk signal is "this account exhibits structuring", not "it did so
    four times". Multiplicity is real information and it lives in the
    evidence payload, where an analyst can weigh it; it does not get to
    inflate the band and crowd out genuinely suspicious accounts.
    """
    contributions: dict[str, int] = {}
    for hit in hits:
        # A rule's score is fixed per rule, so max() only guards against a
        # future rule varying its own score across hits.
        contributions[hit.rule_id] = max(contributions.get(hit.rule_id, 0), hit.score)
    return dict(sorted(contributions.items()))


def total_score(hits: Iterable[RuleHit], settings: Settings) -> int:
    """Sum of distinct rule contributions, capped at the scale ceiling."""
    return min(sum(score_by_rule(hits).values()), settings.risk_score_cap)


def risk_level_for(score: int, settings: Settings) -> RiskLevel:
    """Map an additive score onto a band.

    Bands are configuration and validated at startup to be strictly
    increasing, so a mis-edited ``.env`` cannot make CRITICAL unreachable —
    a detection gap that would otherwise be invisible until an audit.
    """
    if score >= settings.risk_band_critical:
        return RiskLevel.CRITICAL
    if score >= settings.risk_band_high:
        return RiskLevel.HIGH
    if score >= settings.risk_band_medium:
        return RiskLevel.MEDIUM
    return RiskLevel.LOW


def requires_ctr(hits: Sequence[RuleHit]) -> bool:
    """A cash threshold was crossed. A fact, not an opinion."""
    return any(hit.rule_id == "R001" for hit in hits)


def requires_str(level: RiskLevel) -> bool:
    """The pattern warrants a suspicion report.

    Driven by the aggregate risk level rather than by any single rule: a
    MEDIUM threshold breach is reportable but not suspicious, while
    structuring plus jurisdiction exposure is suspicious without either
    rule saying so alone.

    The trigger is the HIGH band, and ``RISK_BAND_HIGH`` is configuration,
    so the filing appetite is tunable without a second knob that could
    drift out of step with the bands.

    Note this is **not** the same gate as ``NARRATE_MIN_RISK_LEVEL``.
    Whether a case must be reported is a regulatory question; whether it
    is worth spending an inference call drafting prose for is an
    operational one. They default to the same level and are deliberately
    separate settings.
    """
    return level.at_least(RiskLevel.HIGH)
