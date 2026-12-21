"""Typology labelling, with a deterministic floor.

A typology is the *name* of the pattern — structuring, layering,
jurisdiction exposure. It appears on the filing and drives which
investigative playbook an analyst follows.

Two layers, and the order matters
---------------------------------
1. :func:`from_rule_hits` derives the label from the rule ids. Pure,
   instant, free, and always available.
2. The narrative service may ask the model to confirm or refine it.

The deterministic layer is the **floor**, not the fallback-of-last-resort.
If the model is unreachable, disagrees, or returns something outside the
vocabulary, the alert still carries a correct typology — because the rule
that fired already told us what the pattern was. The model is being asked
to *name what the rules found*, not to work out what happened.

Precedence is by investigative weight
-------------------------------------
A single alert routinely fires several rules. The label picks the most
*specific* finding, not the highest-scoring one. Structuring outranks a
threshold breach because "deposits sized to evade reporting" is a sharper
description than "a large cash deposit" — and the threshold breach is
usually a *consequence* of the structuring being aggregated. Labelling the
consequence would send the analyst down the wrong path.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from src.constants import Typology
from src.screening.schemas import RuleHit

__all__ = ["TYPOLOGY_PRECEDENCE", "from_rule_hits", "is_valid_for_hits"]

#: Rule id → typology, most specific first. The first match wins.
#:
#: Order rationale, highest to lowest:
#:   R009 sanctions match   — a name on a list the institution is legally
#:                            forbidden to transact with. It outranks
#:                            every behavioural finding because it is not
#:                            a behaviour: the obligation attaches to the
#:                            identity, and an analyst must see it first
#:                            whatever else the account did
#:   R011 circular funds    — money that left and came back through other
#:                            accounts. A named mechanism with a route
#:                            attached, and there is no commercial reason
#:                            for a round trip, so it outranks every
#:                            single-account behaviour
#:   R002 structuring       — intent to evade; the most specific finding
#:   R010 funnel account    — a named *role* in a network: many payers in,
#:                            one or two destinations out. More specific
#:                            than pass-through, because it says what the
#:                            account is for rather than how fast money
#:                            moved through it
#:   R004 pass-through      — layering behaviour; a defined stage
#:   R003 jurisdiction      — a named external risk factor
#:   R008 PEP exposure      — a named relationship risk factor; it says
#:                            *who* the money belongs to, which is a
#:                            sharper investigative lead than a profile
#:                            inconsistency but a weaker one than a named
#:                            evasion mechanism
#:   R007 income mismatch   — a profile inconsistency to resolve
#:   R005 velocity          — behavioural anomaly, no mechanism implied
#:   R006 round amounts     — corroborating only; never a headline
#:   R001 threshold breach  — least specific; often just a reporting fact
TYPOLOGY_PRECEDENCE: Sequence[tuple[str, Typology]] = (
    ("R009", Typology.SANCTIONS_MATCH),
    ("R011", Typology.CIRCULAR_FUNDS),
    ("R002", Typology.STRUCTURING),
    ("R010", Typology.LAYERING_NETWORK),
    ("R004", Typology.RAPID_MOVEMENT),
    ("R003", Typology.HIGH_RISK_JURISDICTION),
    ("R008", Typology.PEP_EXPOSURE),
    ("R007", Typology.INCOME_MISMATCH),
    ("R005", Typology.VELOCITY_SPIKE),
    ("R006", Typology.ROUND_AMOUNT),
    ("R001", Typology.THRESHOLD_BREACH),
)


def from_rule_hits(hits: Iterable[RuleHit]) -> Typology:
    """Derive the dominant typology from the rules that fired.

    Returns :attr:`Typology.NONE` only when nothing fired. ``NONE`` is a
    meaningful outcome rather than missing data — but an alert exists
    precisely because something fired, so in practice it never surfaces
    on one.
    """
    fired = {hit.rule_id for hit in hits}
    for rule_id, typology in TYPOLOGY_PRECEDENCE:
        if rule_id in fired:
            return typology
    return Typology.NONE


def is_valid_for_hits(candidate: Typology, hits: Iterable[RuleHit]) -> bool:
    """Is ``candidate`` supported by the rules that actually fired?

    The guardrail on the model's typology suggestion. A label the evidence
    does not support is rejected and the deterministic one is kept — so a
    confidently wrong model answer cannot send an analyst after a pattern
    the engine never detected, or put the wrong typology on a filing.
    """
    if candidate is Typology.NONE:
        return True
    supported = {
        typology
        for rule_id, typology in TYPOLOGY_PRECEDENCE
        if rule_id in {h.rule_id for h in hits}
    }
    return candidate in supported
