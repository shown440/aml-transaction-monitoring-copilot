"""Turning analyst verdicts into a threshold proposal — the arithmetic.

No database, no session, no clock. Every function here is a pure function
of the judgements it is handed, for the same reason the rules themselves
are: a recommendation that cannot be recomputed from its stored evidence
is a recommendation nobody can argue with, and an examiner's first
question about a threshold change is *why*.

The rule this module follows
----------------------------
**A proposal may never exclude a confirmed true positive.** That is the
whole safety property. Reducing false positives is worth doing, but the
cost of over-doing it is a laundering case that no longer raises an
alert, and nobody finds out. So the proposed value is the one that
excludes as many confirmed false positives as possible *while staying on
the safe side of every confirmed true positive*, and when those two
demands conflict the answer is "no proposal", stated with the figures that
made it impossible.

Why the margin is one minor unit
--------------------------------
A rule firing at ``amount >= threshold`` is excluded by a threshold one
paisa above the amount — not by a threshold equal to it. Encoding that in
:class:`~src.screening.rules.base.Comparison` rather than assuming an
operator keeps the arithmetic correct for the rule that fires on *strictly
greater* as well, and both exist in the registry.

What a proposal is not
----------------------
It is not a forecast. The expected effect reported here is a count over
the alerts that have *already* been dispositioned — "of the 84 alerts
analysts judged, 19 would not have fired" — and never a projection onto
future volume, which would need an assumption about future behaviour that
this system has no grounds for.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Final

from src.alerts.constants import DispositionOutcome
from src.screening.rules.base import (
    Comparison,
    ParamDirection,
    ParamKind,
    ParamSpec,
    Rule,
    TuningObservation,
)
from src.tuning.constants import NoProposalReason

__all__ = [
    "Assessment",
    "Judgement",
    "ParameterProposal",
    "assess_rule",
    "minor_unit",
]


#: The smallest change that is meaningful for each parameter kind.
#:
#: Money moves in paisa because that is the unit the ledger is stored in.
#: Ratios and similarity scores move in ten-thousandths because that is
#: the precision the engine compares and the evidence publishes — a
#: smaller step would propose a change the rule cannot act on.
_UNITS: Final[dict[ParamKind, Decimal]] = {
    ParamKind.MONEY: Decimal("0.01"),
    ParamKind.INTEGER: Decimal(1),
    ParamKind.HOURS: Decimal(1),
    ParamKind.RATIO: Decimal("0.0001"),
    ParamKind.SIMILARITY: Decimal("0.0001"),
    #: A multiplier moves in tenths; see ``ParamSpec.step``.
    ParamKind.MULTIPLIER: Decimal("0.1"),
}


def minor_unit(kind: ParamKind) -> Decimal:
    """The step size for a parameter kind.

    :raises KeyError: for a kind with no numeric step — a country list has
        none, and silently inventing one would be worse than the error.
    """
    return _UNITS[kind]


@dataclass(frozen=True, slots=True)
class Judgement:
    """One dispositioned rule hit, as evidence about one parameter.

    A hit, not an alert: R001 raises one hit per breaching transaction, so
    an alert can hold several figures for the same parameter and the rule
    stops firing on that alert only when *every* one of them is excluded.
    """

    alert_id: str
    outcome: DispositionOutcome
    #: The observed figure, in the parameter's own units.
    value: Decimal
    #: How many distinct rules fired on this alert. An alert that exists
    #: only because of this rule disappears when the rule stops firing;
    #: one with other hits remains, at a lower score.
    rules_on_alert: int = 1


@dataclass(frozen=True, slots=True)
class ParameterProposal:
    """A proposed new value for one parameter, with what it rests on."""

    parameter: str
    label: str
    kind: ParamKind
    direction: ParamDirection
    current: Decimal
    proposed: Decimal
    #: True when the move reduces detection, which is what decides whether
    #: applying it needs a second person. Derived from the parameter's
    #: declared direction, never from the sign of the change alone.
    reduces_detection: bool
    #: Rule hits that would no longer fire, and the alerts behind them.
    hits_excluded: int
    alerts_losing_the_rule: tuple[str, ...]
    alerts_that_would_not_exist: tuple[str, ...]
    #: Confirmed true positives the proposed value still catches. The
    #: proposal is refused outright if this would cost even one.
    true_positives_retained: int
    basis: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Assessment:
    """What the dispositions say about one rule, and what follows from it."""

    rule_id: str
    #: Alerts in the window carrying at least one hit from this rule.
    alerts: int
    dispositioned: int
    true_positives: int
    false_positives: int
    needs_more_info: int
    #: ``true_positives / (true_positives + false_positives)``, or ``None``
    #: when no verdict has been recorded. Zero and "unknown" are different
    #: answers and a bank should never see them rendered the same way.
    precision: Decimal | None
    proposals: tuple[ParameterProposal, ...] = ()
    #: Why nothing was proposed, when nothing was. Several can be true at
    #: once — one per parameter — so this is a list, not a single reason.
    no_proposal: tuple[dict[str, Any], ...] = ()

    @property
    def has_proposal(self) -> bool:
        return bool(self.proposals)


def assess_rule(
    *,
    template: type[Rule],
    rule_id: str,
    parameters: dict[str, Decimal],
    judgements_by_parameter: dict[str, Sequence[Judgement]],
    alerts: int,
    dispositioned: int,
    true_positives: int,
    false_positives: int,
    needs_more_info: int,
    min_dispositions: int,
    min_false_positives: int,
) -> Assessment:
    """Assess one rule and propose what its dispositions support.

    ``parameters`` carries the rule's values *as they stand now*, so a
    proposal is always arithmetic against the live threshold rather than
    against the settings default the template was shipped with.
    """
    precision = _precision(true_positives, false_positives)
    assessment = Assessment(
        rule_id=rule_id,
        alerts=alerts,
        dispositioned=dispositioned,
        true_positives=true_positives,
        false_positives=false_positives,
        needs_more_info=needs_more_info,
        precision=precision,
    )

    if not template.tuning_observations:
        return _without(assessment, NoProposalReason.NO_OBSERVABLE_PARAMETER, {})
    if dispositioned < min_dispositions:
        return _without(
            assessment,
            NoProposalReason.TOO_FEW_DISPOSITIONS,
            {"dispositioned": dispositioned, "required": min_dispositions},
        )
    if false_positives < min_false_positives:
        return _without(
            assessment,
            NoProposalReason.TOO_FEW_FALSE_POSITIVES,
            {"false_positives": false_positives, "required": min_false_positives},
        )

    proposals: list[ParameterProposal] = []
    refusals: list[dict[str, Any]] = []

    for observation in template.tuning_observations:
        spec = template.spec_for(observation.parameter)
        if spec is None or spec.kind not in _UNITS:
            # A declared observation whose parameter has no numeric step
            # is a template bug, but it must not take the whole assessment
            # down with it: the other parameters are still answerable.
            refusals.append(
                _refusal(
                    observation.parameter,
                    NoProposalReason.NO_OBSERVABLE_PARAMETER,
                    {},
                )
            )
            continue

        current = parameters.get(observation.parameter)
        if current is None:
            refusals.append(
                _refusal(observation.parameter, NoProposalReason.NO_OBSERVABLE_PARAMETER, {})
            )
            continue

        outcome = _propose(
            spec=spec,
            observation=observation,
            current=current,
            judgements=judgements_by_parameter.get(observation.parameter, ()),
            min_false_positives=min_false_positives,
        )
        if isinstance(outcome, ParameterProposal):
            proposals.append(outcome)
        else:
            refusals.append(outcome)

    return Assessment(
        rule_id=assessment.rule_id,
        alerts=assessment.alerts,
        dispositioned=assessment.dispositioned,
        true_positives=assessment.true_positives,
        false_positives=assessment.false_positives,
        needs_more_info=assessment.needs_more_info,
        precision=assessment.precision,
        proposals=tuple(proposals),
        no_proposal=tuple(refusals),
    )


# ══════════════════════════════════════════════════════════════════════
#  One parameter
# ══════════════════════════════════════════════════════════════════════


def _propose(
    *,
    spec: ParamSpec,
    observation: TuningObservation,
    current: Decimal,
    judgements: Sequence[Judgement],
    min_false_positives: int,
) -> ParameterProposal | dict[str, Any]:
    """Propose a value for one parameter, or say why nothing was proposed."""
    if not judgements:
        return _refusal(spec.name, NoProposalReason.OBSERVATION_NOT_IN_EVIDENCE, {})

    false_values = _values(judgements, DispositionOutcome.FALSE_POSITIVE)
    true_values = _values(judgements, DispositionOutcome.TRUE_POSITIVE)

    if len(false_values) < min_false_positives:
        return _refusal(
            spec.name,
            NoProposalReason.TOO_FEW_FALSE_POSITIVES,
            {"with_this_figure": len(false_values), "required": min_false_positives},
        )

    step = minor_unit(spec.kind)
    tightest = _boundary(observation.comparison, false_values, true_values, step)
    if tightest is None:
        return _refusal(
            spec.name,
            NoProposalReason.NO_SEPARATING_VALUE,
            {
                "false_positive_range": _range(false_values),
                "true_positive_range": _range(true_values),
                "note": (
                    "confirmed false positives and confirmed true positives overlap on this "
                    "figure, so no value of this parameter separates them"
                ),
            },
        )

    proposed = _quantise(tightest, step)
    if proposed == current:
        return _refusal(
            spec.name,
            NoProposalReason.NO_SEPARATING_VALUE,
            {"note": "the separating value is the value already in force"},
        )
    if (spec.minimum is not None and proposed < spec.minimum) or (
        spec.maximum is not None and proposed > spec.maximum
    ):
        return _refusal(
            spec.name,
            NoProposalReason.OUTSIDE_PARAMETER_BOUNDS,
            {
                "separating_value": format(proposed, "f"),
                "minimum": None if spec.minimum is None else format(spec.minimum, "f"),
                "maximum": None if spec.maximum is None else format(spec.maximum, "f"),
            },
        )

    effect = _effect(judgements, observation.comparison, proposed)
    return ParameterProposal(
        parameter=spec.name,
        label=spec.label,
        kind=spec.kind,
        direction=spec.direction,
        current=current,
        proposed=proposed,
        reduces_detection=_reduces_detection(spec.direction, current, proposed),
        hits_excluded=effect["hits_excluded"],
        alerts_losing_the_rule=effect["alerts_losing_the_rule"],
        alerts_that_would_not_exist=effect["alerts_that_would_not_exist"],
        true_positives_retained=len(true_values),
        basis={
            "evidence_key": observation.evidence_key,
            "observed": observation.label,
            "comparison": observation.comparison.value,
            "false_positives_considered": len(false_values),
            "true_positives_considered": len(true_values),
            "false_positive_range": _range(false_values),
            "true_positive_range": _range(true_values),
            "step": format(step, "f"),
        },
    )


def _boundary(
    comparison: Comparison,
    false_values: Sequence[Decimal],
    true_values: Sequence[Decimal],
    step: Decimal,
) -> Decimal | None:
    """The tightest value that excludes every false positive and no true one.

    ``None`` means the two sets overlap. Returning the overlap rather than
    a "best effort" value is the point: a best effort here silently trades
    a confirmed detection for a quieter queue.
    """
    if comparison is Comparison.AT_OR_BELOW:
        # Fires when observed <= parameter, so lowering it excludes the
        # largest observations first.
        candidate = min(false_values) - step
        if true_values and candidate < max(true_values):
            return None
        return candidate

    worst_false = max(false_values)
    candidate = worst_false + step if comparison is Comparison.AT_OR_ABOVE else worst_false
    if true_values:
        smallest_true = min(true_values)
        excludes_a_true_positive = (
            candidate > smallest_true
            if comparison is Comparison.AT_OR_ABOVE
            else candidate >= smallest_true
        )
        if excludes_a_true_positive:
            return None
    return candidate


def _effect(
    judgements: Sequence[Judgement],
    comparison: Comparison,
    proposed: Decimal,
) -> dict[str, Any]:
    """What the proposed value would have done to the alerts already seen."""
    per_alert: dict[str, list[Judgement]] = defaultdict(list)
    for judgement in judgements:
        per_alert[judgement.alert_id].append(judgement)

    hits_excluded = 0
    losing_the_rule: list[str] = []
    would_not_exist: list[str] = []

    for alert_id, hits in sorted(per_alert.items()):
        excluded = [hit for hit in hits if not _still_fires(comparison, hit.value, proposed)]
        hits_excluded += len(excluded)
        if len(excluded) == len(hits):
            losing_the_rule.append(alert_id)
            if max(hit.rules_on_alert for hit in hits) <= 1:
                would_not_exist.append(alert_id)

    return {
        "hits_excluded": hits_excluded,
        "alerts_losing_the_rule": tuple(losing_the_rule),
        "alerts_that_would_not_exist": tuple(would_not_exist),
    }


def _still_fires(comparison: Comparison, observed: Decimal, parameter: Decimal) -> bool:
    """Would this hit still fire at the proposed parameter value?"""
    match comparison:
        case Comparison.AT_OR_ABOVE:
            return observed >= parameter
        case Comparison.ABOVE:
            return observed > parameter
        case Comparison.AT_OR_BELOW:
            return observed <= parameter


def _reduces_detection(direction: ParamDirection, current: Decimal, proposed: Decimal) -> bool:
    """Whether the move is a loosening, by the parameter's declared direction."""
    if direction is ParamDirection.HIGHER_IS_LOOSER:
        return proposed > current
    return proposed < current


# ══════════════════════════════════════════════════════════════════════
#  Small helpers
# ══════════════════════════════════════════════════════════════════════


def _values(judgements: Iterable[Judgement], outcome: DispositionOutcome) -> tuple[Decimal, ...]:
    return tuple(sorted(j.value for j in judgements if j.outcome is outcome))


def _range(values: Sequence[Decimal]) -> dict[str, str] | None:
    if not values:
        return None
    return {"lowest": format(min(values), "f"), "highest": format(max(values), "f")}


def _quantise(value: Decimal, step: Decimal) -> Decimal:
    """Snap a value onto the parameter's own grid.

    Without this a money proposal could carry more decimal places than the
    ledger has, and the stored threshold would not be the threshold that
    was approved.
    """
    return value.quantize(step)


def _precision(true_positives: int, false_positives: int) -> Decimal | None:
    judged = true_positives + false_positives
    if judged == 0:
        return None
    return (Decimal(true_positives) / Decimal(judged)).quantize(Decimal("0.0001"))


def _refusal(parameter: str, reason: NoProposalReason, detail: dict[str, Any]) -> dict[str, Any]:
    return {"parameter": parameter, "reason": reason.value, **detail}


def _without(
    assessment: Assessment, reason: NoProposalReason, detail: dict[str, Any]
) -> Assessment:
    return Assessment(
        rule_id=assessment.rule_id,
        alerts=assessment.alerts,
        dispositioned=assessment.dispositioned,
        true_positives=assessment.true_positives,
        false_positives=assessment.false_positives,
        needs_more_info=assessment.needs_more_info,
        precision=assessment.precision,
        proposals=(),
        no_proposal=({"parameter": None, "reason": reason.value, **detail},),
    )
