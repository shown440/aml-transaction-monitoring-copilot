"""Threshold-tuning endpoints.

Mounted under ``/tuning``. Five operations, and the split of roles
matters more than the count:

``GET /tuning/review``
    How every rule is performing, what its dispositions support, and why
    nothing is proposed where nothing is. Open to ``analyst``: the person
    asked to justify an alert is entitled to know how often that rule is
    wrong.

``POST /tuning/recommendations``
    Compute and store proposals. ``admin``.

``GET /tuning/recommendations``
    The queue, open or decided. ``analyst``.

``POST /tuning/recommendations/{id}/apply``
    Hand the proposal to rule administration. ``admin`` — and the change
    still goes through the pre-activation checks and, when it reduces
    detection, through maker-checker. This endpoint cannot bypass either,
    because it does not write a rule at all; it asks the rule service to.

``POST /tuning/recommendations/{id}/dismiss``
    Record that the noise is accepted, with a reason.
    ``compliance_officer`` or above.

Why apply returns what the rule service decided
-----------------------------------------------
The response says whether the change took effect or is waiting for a
second signature, and names the change request when it is waiting. An
administrator who clicks "apply" and sees "applied" when the change is
in fact queued will assume the engine changed, and act on an alert queue
that has not moved.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, status

from src.auth.dependencies import RequireAdmin, RequireAnalyst, RequireComplianceOfficer
from src.common.dependencies import SettingsDep
from src.common.schemas.base import Schema
from src.screening.rule_models import RuleChangeRequest
from src.tuning.constants import RecommendationStatus
from src.tuning.dependencies import TuningDep
from src.tuning.models import TuningRecommendation
from src.tuning.service import RuleReview

router = APIRouter(prefix="/tuning", tags=["threshold tuning"])


class DecisionRequest(Schema):
    """Why an administrator applied or dismissed a proposal."""

    reason: str


def _recommendation_out(recommendation: TuningRecommendation) -> dict[str, Any]:
    return {
        "id": recommendation.id,
        "rule_id": recommendation.rule_id,
        "status": recommendation.status.value,
        "as_of": recommendation.as_of.isoformat(),
        "window_days": recommendation.window_days,
        "rule_version": recommendation.rule_version,
        "proposed_parameters": dict(recommendation.proposed_parameters),
        "basis": dict(recommendation.basis),
        "expected_effect": dict(recommendation.expected_effect),
        "applied_change_request_id": recommendation.applied_change_request_id,
        "applied_version": recommendation.applied_version,
        "decided_by": recommendation.decided_by,
        "decided_at": (
            recommendation.decided_at.isoformat() if recommendation.decided_at else None
        ),
        "decision_reason": recommendation.decision_reason,
        "created_at": recommendation.created_at.isoformat(),
    }


def _review_out(review: RuleReview) -> dict[str, Any]:
    assessment = review.assessment
    return {
        "rule_id": review.definition.rule_id,
        "rule_name": review.definition.rule_name,
        "template_id": review.definition.template_id,
        "is_enabled": review.definition.is_enabled,
        "current_version": review.definition.current_version,
        "alerts": assessment.alerts,
        "dispositioned": assessment.dispositioned,
        "true_positives": assessment.true_positives,
        "false_positives": assessment.false_positives,
        "needs_more_info": assessment.needs_more_info,
        "precision": (None if assessment.precision is None else format(assessment.precision, "f")),
        "is_noisy": review.is_noisy,
        "proposals": [
            {
                "parameter": proposal.parameter,
                "label": proposal.label,
                "kind": proposal.kind.value,
                "current": format(proposal.current, "f"),
                "proposed": format(proposal.proposed, "f"),
                "reduces_detection": proposal.reduces_detection,
                "hits_excluded": proposal.hits_excluded,
                "alerts_losing_the_rule": list(proposal.alerts_losing_the_rule),
                "alerts_that_would_not_exist": list(proposal.alerts_that_would_not_exist),
                "true_positives_retained": proposal.true_positives_retained,
                "basis": proposal.basis,
            }
            for proposal in assessment.proposals
        ],
        "no_proposal": [dict(entry) for entry in assessment.no_proposal],
        "open_recommendation_id": (
            review.recommendation.id if review.recommendation is not None else None
        ),
    }


@router.get("/review", summary="Rule performance and what the dispositions support")
async def review(tuning: TuningDep, settings: SettingsDep, user: RequireAnalyst) -> dict[str, Any]:
    reviews, as_of = await tuning.review(actor=user)
    return {
        "as_of": as_of.isoformat(),
        # The window is part of the answer: "precision 42%" means nothing
        # without the period it was measured over.
        "window_days": settings.tuning_window_days,
        "precision_floor": format(settings.tuning_precision_floor, ".2f"),
        "min_dispositions": settings.tuning_min_dispositions,
        "count": len(reviews),
        "rules": [_review_out(row) for row in reviews],
    }


@router.get("/recommendations", summary="Stored tuning recommendations")
async def list_recommendations(
    tuning: TuningDep,
    user: RequireAnalyst,
    recommendation_status: Annotated[RecommendationStatus | None, Query(alias="status")] = None,
    rule_id: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    rows = await tuning.listing(
        actor=user,
        status=recommendation_status,
        rule_id=rule_id.upper() if rule_id else None,
    )
    return {"count": len(rows), "recommendations": [_recommendation_out(row) for row in rows]}


@router.post(
    "/recommendations",
    status_code=status.HTTP_201_CREATED,
    summary="Generate recommendations from recorded dispositions",
)
async def generate(tuning: TuningDep, user: RequireAdmin) -> dict[str, Any]:
    """Recompute proposals and store them.

    Returns an empty list when the evidence supports nothing — which is a
    result, not a failure, and the review endpoint says why.
    """
    created = await tuning.generate(actor=user)
    return {
        "created": len(created),
        "recommendations": [_recommendation_out(row) for row in created],
    }


@router.post(
    "/recommendations/{recommendation_id}/apply",
    summary="Apply a recommendation through rule administration",
)
async def apply(
    recommendation_id: str,
    payload: DecisionRequest,
    tuning: TuningDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    recommendation, outcome = await tuning.apply(
        actor=user, recommendation_id=recommendation_id, reason=payload.reason
    )
    staged = isinstance(outcome, RuleChangeRequest)
    return {
        "recommendation": _recommendation_out(recommendation),
        "staged_for_approval": staged,
        "change_request_id": outcome.id if staged else None,
        "rule_version": None if staged else outcome.current_version,
        "detail": (
            "Staged for approval: this change reduces detection, so a second "
            "person must approve it."
            if staged
            else "Applied: this change increases detection, so it took effect immediately."
        ),
    }


@router.post(
    "/recommendations/{recommendation_id}/dismiss",
    summary="Dismiss a recommendation, with a reason",
)
async def dismiss(
    recommendation_id: str,
    payload: DecisionRequest,
    tuning: TuningDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    recommendation = await tuning.dismiss(
        actor=user, recommendation_id=recommendation_id, reason=payload.reason
    )
    return _recommendation_out(recommendation)
