"""Threshold tuning: what the dispositions support, and who may act on it.

The feature in one sentence: analysts already record whether an alert was
real, and this turns that record into a proposal an administrator can
accept, refuse, or ignore — through the controls that already exist.

Three boundaries this service does not cross
--------------------------------------------
**It never changes a rule.** Applying a recommendation calls
:class:`~src.screening.rule_service.RuleService` with the proposed
parameters and nothing else. The pre-activation checks still run, a
loosening is still staged for a second person, and the audit entry is
still the rule domain's own. A tuning engine with its own write path to
the engine would be a second way to change detection, and the second way
is always the one with fewer controls.

**It never proposes what the evidence does not support.** A proposal that
would exclude a confirmed true positive is not produced at all, and the
reason is reported with the overlapping figures. See
:mod:`src.tuning.recommender`.

**It never acts on its own.** Generation is explicit. Nothing in this
module runs on a schedule, and no column anywhere says "apply
automatically": a threshold that moves without a person deciding is the
exact failure the maker-checker control exists to prevent.

Why a recommendation goes stale
-------------------------------
A proposal is arithmetic against one version of one rule. If the rule
moves — by hand, or by another recommendation — the arithmetic is about a
threshold that no longer exists. Applying is therefore refused when the
stored ``rule_version`` is behind, and the stale proposal is marked
superseded rather than silently recomputed: recomputing it would change
what somebody was looking at while they were looking at it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now
from src.config import Settings
from src.constants import RiskLevel, Typology
from src.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from src.screening.rule_models import RuleChangeRequest, RuleDefinition
from src.screening.rule_service import RuleService
from src.screening.rules.base import Rule
from src.screening.rules.registry import get_template
from src.tuning.constants import RecommendationStatus
from src.tuning.models import TuningRecommendation
from src.tuning.recommender import Assessment, Judgement, assess_rule
from src.tuning.repository import HitRow, RulePerformance, TuningRepository

__all__ = ["RuleReview", "TuningService"]

#: Reading how rules are performing is open to an analyst: the person
#: expected to explain an alert needs to know how often that rule is
#: wrong. Generating and applying is authoring work, and authoring rules
#: is an administrator's job.
READ_ROLE = UserRole.ANALYST
AUTHOR_ROLE = UserRole.ADMIN
#: Accepting noise — dismissing a proposal — is an oversight judgement.
DISMISS_ROLE = UserRole.COMPLIANCE_OFFICER


@dataclass(frozen=True, slots=True)
class RuleReview:
    """One rule's performance, its assessment, and any stored proposal."""

    definition: RuleDefinition
    performance: RulePerformance
    assessment: Assessment
    recommendation: TuningRecommendation | None
    #: True when precision is at or below the configured floor. Reporting
    #: only: a rule can earn a low precision honestly.
    is_noisy: bool


class TuningService:
    """Disposition-driven recommendations, and the decisions about them."""

    def __init__(
        self,
        session: AsyncSession,
        settings: Settings,
        audit: AuditService,
        rules: RuleService,
    ) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit
        self._rules = rules
        self._repo = TuningRepository(session)

    # ── Assess ───────────────────────────────────────────────────────

    async def review(
        self, *, actor: User, as_of: datetime | None = None
    ) -> tuple[list[RuleReview], datetime]:
        """Every rule, how it is performing, and what follows from that.

        Read-only. The expensive part is one grouped query plus one
        evidence query per rule that has enough verdicts to assess, so a
        rule nobody has dispositioned costs nothing beyond the group-by.
        """
        self._require(actor, READ_ROLE, "see how rules are performing")
        reference = as_of or utc_now()
        since = reference - timedelta(days=self._settings.tuning_window_days)

        definitions = await self._rules.list_definitions()
        performance = {
            row.rule_id: row for row in await self._repo.performance(since=since, until=reference)
        }

        reviews: list[RuleReview] = []
        for definition in definitions:
            measured = performance.get(definition.rule_id) or RulePerformance(
                rule_id=definition.rule_id,
                alerts=0,
                dispositioned=0,
                true_positives=0,
                false_positives=0,
                needs_more_info=0,
            )
            assessment = await self._assess(definition, measured, since=since, until=reference)
            reviews.append(
                RuleReview(
                    definition=definition,
                    performance=measured,
                    assessment=assessment,
                    recommendation=await self._repo.open_for_rule(definition.rule_id),
                    is_noisy=self._is_noisy(assessment),
                )
            )
        return reviews, reference

    async def _assess(
        self,
        definition: RuleDefinition,
        measured: RulePerformance,
        *,
        since: datetime,
        until: datetime,
    ) -> Assessment:
        """Assess one rule, reading its evidence only when it is worth it."""
        template = get_template(definition.template_id)
        judgements: dict[str, list[Judgement]] = {}

        worth_reading = (
            template is not None
            and bool(template.tuning_observations)
            and measured.dispositioned >= self._settings.tuning_min_dispositions
            and measured.false_positives >= self._settings.tuning_min_false_positives
        )
        if template is not None and worth_reading:
            hits = await self._repo.judged_hits(
                rule_id=definition.rule_id, since=since, until=until
            )
            judgements = _judgements_from(template, hits)

        return assess_rule(
            template=template or _NoTemplate,
            rule_id=definition.rule_id,
            parameters=_decimal_parameters(definition.parameters),
            judgements_by_parameter=judgements,
            alerts=measured.alerts,
            dispositioned=measured.dispositioned,
            true_positives=measured.true_positives,
            false_positives=measured.false_positives,
            needs_more_info=measured.needs_more_info,
            min_dispositions=self._settings.tuning_min_dispositions,
            min_false_positives=self._settings.tuning_min_false_positives,
        )

    def _is_noisy(self, assessment: Assessment) -> bool:
        if assessment.precision is None:
            return False
        if assessment.dispositioned < self._settings.tuning_min_dispositions:
            return False
        return assessment.precision <= Decimal(str(self._settings.tuning_precision_floor))

    # ── Generate ─────────────────────────────────────────────────────

    async def generate(
        self, *, actor: User, as_of: datetime | None = None
    ) -> list[TuningRecommendation]:
        """Store a recommendation for every rule whose evidence supports one.

        Generating is idempotent in effect, not in rows: a new proposal
        supersedes the rule's previous open one. Keeping both would let
        two administrators apply overlapping arithmetic to one threshold,
        each believing they were acting on current evidence.
        """
        self._require(actor, AUTHOR_ROLE, "generate tuning recommendations")
        reviews, reference = await self.review(actor=actor, as_of=as_of)

        created: list[TuningRecommendation] = []
        for review in reviews:
            if not review.assessment.has_proposal:
                continue
            await self._repo.supersede_open(review.definition.rule_id)
            created.append(await self._store(review, as_of=reference))

        await self._audit.record(
            action=AuditAction.TUNING_RECOMMENDED,
            entity_type="rule_tuning",
            entity_id=None,
            payload={
                "as_of": reference.isoformat(),
                "window_days": self._settings.tuning_window_days,
                "rules_reviewed": len(reviews),
                "recommendations": [rec.rule_id for rec in created],
            },
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
        )
        return created

    async def _store(self, review: RuleReview, *, as_of: datetime) -> TuningRecommendation:
        assessment = review.assessment
        proposed = {
            proposal.parameter: format(proposal.proposed, "f") for proposal in assessment.proposals
        }
        return await self._repo.create(
            rule_id=review.definition.rule_id,
            status=RecommendationStatus.OPEN,
            as_of=as_of,
            window_days=self._settings.tuning_window_days,
            rule_version=review.definition.current_version,
            proposed_parameters=proposed,
            basis={
                "alerts": assessment.alerts,
                "dispositioned": assessment.dispositioned,
                "true_positives": assessment.true_positives,
                "false_positives": assessment.false_positives,
                "needs_more_info": assessment.needs_more_info,
                "precision": None
                if assessment.precision is None
                else format(assessment.precision, "f"),
                "parameters": [
                    {
                        "parameter": proposal.parameter,
                        "label": proposal.label,
                        "current": format(proposal.current, "f"),
                        "proposed": format(proposal.proposed, "f"),
                        "reduces_detection": proposal.reduces_detection,
                        **proposal.basis,
                    }
                    for proposal in assessment.proposals
                ],
            },
            expected_effect={
                "measured_on": "alerts already dispositioned in the window, never a forecast",
                "hits_excluded": sum(p.hits_excluded for p in assessment.proposals),
                "alerts_losing_the_rule": sorted(
                    {aid for p in assessment.proposals for aid in p.alerts_losing_the_rule}
                ),
                "alerts_that_would_not_exist": sorted(
                    {aid for p in assessment.proposals for aid in p.alerts_that_would_not_exist}
                ),
                "true_positives_retained": min(
                    (p.true_positives_retained for p in assessment.proposals),
                    default=0,
                ),
                "true_positives_excluded": 0,
            },
        )

    # ── Read ─────────────────────────────────────────────────────────

    async def listing(
        self,
        *,
        actor: User,
        status: RecommendationStatus | None = None,
        rule_id: str | None = None,
    ) -> list[TuningRecommendation]:
        self._require(actor, READ_ROLE, "read tuning recommendations")
        return await self._repo.listing(status=status, rule_id=rule_id)

    async def require(self, recommendation_id: str) -> TuningRecommendation:
        recommendation = await self._repo.get(recommendation_id)
        if recommendation is None:
            raise NotFoundError("Recommendation not found.")
        return recommendation

    # ── Decide ───────────────────────────────────────────────────────

    async def dismiss(
        self, *, actor: User, recommendation_id: str, reason: str
    ) -> TuningRecommendation:
        """Record that the team accepts this noise, and why.

        The reason is required by a ``CHECK`` constraint as well as here.
        "We looked at it and decided not to act" is a defensible position;
        "it was dismissed and nobody wrote down why" is not.
        """
        self._require(actor, DISMISS_ROLE, "dismiss a tuning recommendation")
        recommendation = await self.require(recommendation_id)
        self._require_open(recommendation)
        if len(reason.strip()) < 10:
            raise ValidationError("Give a reason of at least 10 characters.")

        recommendation.status = RecommendationStatus.DISMISSED
        recommendation.decided_by = actor.id
        recommendation.decided_at = utc_now()
        recommendation.decision_reason = reason.strip()
        saved = await self._repo.save(recommendation)

        await self._record(
            AuditAction.TUNING_RECOMMENDATION_DISMISSED,
            actor,
            saved,
            {"reason": saved.decision_reason},
        )
        return saved

    async def apply(
        self, *, actor: User, recommendation_id: str, reason: str
    ) -> tuple[TuningRecommendation, RuleChangeRequest | RuleDefinition]:
        """Push a proposal into the ordinary rule-administration path.

        Returns the stored recommendation and whatever the rule service
        produced — a change request when the move reduces detection, a new
        definition when it does not. The caller does not get to choose
        which: that is the rule domain's decision, taken from the
        parameter's declared direction.
        """
        self._require(actor, AUTHOR_ROLE, "apply a tuning recommendation")
        recommendation = await self.require(recommendation_id)
        self._require_open(recommendation)

        definition = await self._rules.require_definition(recommendation.rule_id)
        if definition.current_version != recommendation.rule_version:
            # The rule moved under the proposal. Mark it rather than
            # recompute: somebody is looking at figures that are no longer
            # about this rule, and they should be told, not corrected.
            await self._repo.supersede_open(definition.rule_id)
            raise ConflictError(
                "This rule has changed since the recommendation was generated. "
                "Generate a fresh recommendation and review it again."
            )

        merged = {**dict(definition.parameters), **dict(recommendation.proposed_parameters)}
        proposal = await self._rules.propose_update(
            actor=actor, rule_id=definition.rule_id, parameters=merged
        )
        outcome = await self._rules.apply_or_stage(proposal, actor=actor, reason=reason)

        recommendation.status = RecommendationStatus.APPLIED
        recommendation.decided_by = actor.id
        recommendation.decided_at = utc_now()
        recommendation.decision_reason = reason.strip()
        if isinstance(outcome, RuleChangeRequest):
            recommendation.applied_change_request_id = outcome.id
        else:
            recommendation.applied_version = outcome.current_version
        saved = await self._repo.save(recommendation)

        await self._record(
            AuditAction.TUNING_RECOMMENDATION_APPLIED,
            actor,
            saved,
            {
                "reason": saved.decision_reason,
                "staged_for_approval": isinstance(outcome, RuleChangeRequest),
                "change_request_id": saved.applied_change_request_id,
                "applied_version": saved.applied_version,
                "parameters": dict(saved.proposed_parameters),
            },
        )
        return saved, outcome

    # ── Guards ───────────────────────────────────────────────────────

    def _require(self, actor: User, role: UserRole, what: str) -> None:
        if not actor.role.at_least(role):
            raise AuthorizationError(f"Your role may not {what}.")

    @staticmethod
    def _require_open(recommendation: TuningRecommendation) -> None:
        if recommendation.status.is_closed:
            raise ConflictError(f"This recommendation is already {recommendation.status.value}.")

    async def _record(
        self,
        action: AuditAction,
        actor: User,
        recommendation: TuningRecommendation,
        payload: dict[str, Any],
    ) -> None:
        await self._audit.record(
            action=action,
            entity_type="rule_tuning",
            entity_id=recommendation.id,
            payload={"rule_id": recommendation.rule_id, **payload},
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
        )


# ══════════════════════════════════════════════════════════════════════
#  Helpers
# ══════════════════════════════════════════════════════════════════════


class _NoTemplate(Rule):
    """Stand-in for a definition whose template is missing from the code.

    A stored rule can name a template that a later release removed. The
    assessment still has to render — the alerts it raised are real — so it
    is assessed as a rule with no tunable surface rather than crashing the
    whole screen for every other rule on it.
    """

    rule_id = "R000"
    rule_name = "Unknown template"
    severity = RiskLevel.LOW
    typology = Typology.NONE
    regulation_ref = "n/a"
    description = "The code template this stored rule names is not in this build."
    template_id = "unknown"

    def evaluate(self, ctx: Any) -> list[Any]:  # pragma: no cover - never evaluated
        return []


def _judgements_from(template: type[Rule], hits: list[HitRow]) -> dict[str, list[Judgement]]:
    """Group dispositioned hits by the parameter each figure belongs to.

    A hit missing the declared key is skipped rather than defaulted. An
    absent figure means the alert predates the rule publishing it, and a
    zero in its place would drag every proposal towards the floor.
    """
    grouped: dict[str, list[Judgement]] = {}
    for observation in template.tuning_observations:
        for hit in hits:
            value = _decimal(hit.evidence.get(observation.evidence_key))
            if value is None:
                continue
            grouped.setdefault(observation.parameter, []).append(
                Judgement(
                    alert_id=hit.alert_id,
                    outcome=hit.outcome,
                    value=value,
                    rules_on_alert=hit.rules_on_alert,
                )
            )
    return grouped


def _decimal(value: Any) -> Decimal | None:
    """Read an evidence figure as an exact decimal, or not at all.

    Evidence carries money and ratios as strings precisely so that no
    float representation reaches a comparison. ``bool`` is excluded
    explicitly: it is an ``int`` in Python, and ``Decimal(True)`` is a
    perfectly valid 1 that means nothing here.
    """
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _decimal_parameters(parameters: Any) -> dict[str, Decimal]:
    """The rule's stored parameters, as decimals where they are numeric."""
    typed: dict[str, Decimal] = {}
    for name, value in dict(parameters or {}).items():
        parsed = _decimal(value)
        if parsed is not None:
            typed[name] = parsed
    return typed
