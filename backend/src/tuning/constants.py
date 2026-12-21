"""Vocabulary for disposition-driven threshold tuning.

One idea runs through this whole domain: a recommendation is evidence
arranged into a sentence, not a decision. Nothing here changes a rule.
The statuses below describe what happened to a *suggestion*, and the
reasons describe why a suggestion was not made at all — which is the more
interesting half, because a tuning engine that always has an answer is
one that is guessing.
"""

from __future__ import annotations

from enum import StrEnum, unique


@unique
class RecommendationStatus(StrEnum):
    """What became of a recommendation.

    ``SUPERSEDED`` exists because the rule can move underneath a
    recommendation. If an administrator retunes a parameter by hand, an
    open recommendation derived from the old value is no longer about the
    rule that exists — leaving it ``OPEN`` would invite somebody to apply
    arithmetic to a threshold that has already changed.
    """

    OPEN = "open"
    APPLIED = "applied"
    DISMISSED = "dismissed"
    SUPERSEDED = "superseded"

    @property
    def is_closed(self) -> bool:
        return self is not RecommendationStatus.OPEN


@unique
class NoProposalReason(StrEnum):
    """Why a rule produced no proposal.

    Reported rather than hidden. "No recommendation" and "not enough
    evidence to make one" look identical in a UI that only lists
    recommendations, and they mean opposite things to whoever is deciding
    whether to trust the screen.
    """

    #: Fewer dispositioned alerts than the configured minimum.
    TOO_FEW_DISPOSITIONS = "too_few_dispositions"
    #: Dispositions exist, but not enough confirmed false positives.
    TOO_FEW_FALSE_POSITIVES = "too_few_false_positives"
    #: The template declares no figure behind any of its parameters, so
    #: nothing can be derived from evidence. A country list is the case.
    NO_OBSERVABLE_PARAMETER = "no_observable_parameter"
    #: False positives and true positives occupy the same range, so no
    #: threshold separates them. The honest answer, and a common one.
    NO_SEPARATING_VALUE = "no_separating_value"
    #: A separating value exists but falls outside the parameter's bounds.
    OUTSIDE_PARAMETER_BOUNDS = "outside_parameter_bounds"
    #: Every hit recorded for the rule is missing the declared evidence
    #: key — the alerts predate the figure being published.
    OBSERVATION_NOT_IN_EVIDENCE = "observation_not_in_evidence"


#: Dispositions that count as evidence about a threshold.
#:
#: ``needs_more_info`` is deliberately excluded from the arithmetic and
#: counted separately. It is not a verdict — it is the absence of one, and
#: treating "I could not tell" as either a hit or a miss would put a
#: number on an analyst's uncertainty that the analyst did not put there.
EVIDENTIAL_OUTCOMES: frozenset[str] = frozenset({"true_positive", "false_positive"})

__all__ = [
    "EVIDENTIAL_OUTCOMES",
    "NoProposalReason",
    "RecommendationStatus",
]
