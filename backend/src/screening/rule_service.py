"""Rule administration: who may change what, and what must happen first.

The repository can write any definition it is handed. This module decides
which writes are allowed, in what order, and what has to be proved before
one takes effect. Three controls, each answering a different failure:

**Validation before storage.** Parameters are coerced through the
template's own ``ParamSpec`` list, so a value that is the wrong type, out
of bounds, or not a parameter of that template is refused at the edge
rather than at evaluation time. Money is the reason this is strict: a
threshold accepted as a float reaches a comparison carrying the float's
representation error, and the result is a missed filing nobody can
explain afterwards.

**Checks before activation.** Every create and every update runs the
generated conformance and boundary assertions plus a backtest, and a
failure blocks the write. A rule authored through a form has no
hand-written test suite; this is what stands in its place, and the report
is stored on the version row so a live rule can always show the evidence
it was checked.

**A second person before detection is reduced.** Disabling a rule, or
moving a parameter in the direction that produces fewer alerts, is staged
as a change request and takes effect only when somebody else approves it.
Creating and tightening apply immediately: they can only raise vigilance,
and making an analyst wait for a signature to *increase* scrutiny teaches
the whole team to route around the control.

Who may do what
---------------
Authoring is ``admin`` only. Approving is ``compliance_officer`` or above,
and never the person who asked — enforced here for a clear message, and
again by a ``CHECK`` constraint, so it holds even against a direct SQL
write.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.common.clock import utc_now
from src.config import Settings
from src.exceptions import (
    AuthorizationError,
    ConflictError,
    MakerCheckerError,
    NotFoundError,
    ValidationError,
)
from src.notifications.constants import NotificationEvent
from src.notifications.emitter import NotificationEmitter
from src.screening.rule_checks import CheckReport, run_checks
from src.screening.rule_constants import ChangeKind, ChangeStatus, RuleScope
from src.screening.rule_models import RuleChangeRequest, RuleDefinition
from src.screening.rule_repository import RuleRepository, binding_from_snapshot, snapshot_of
from src.screening.rules.base import ParamSpec, Rule, RuleBinding
from src.screening.rules.registry import bind, get_template, templates

__all__ = ["ProposedChange", "RuleService"]

#: Authoring a rule is an administrator's job.
AUTHOR_ROLE = UserRole.ADMIN
#: Approving a detection-reducing change needs a compliance officer.
APPROVER_ROLE = UserRole.COMPLIANCE_OFFICER


@dataclass(frozen=True, slots=True)
class ProposedChange:
    """A validated change, before anything has been decided about it."""

    definition: RuleDefinition
    changes: dict[str, Any]
    loosenings: list[dict[str, Any]]
    report: CheckReport
    kind: ChangeKind

    @property
    def needs_approval(self) -> bool:
        """Only a change that reduces detection waits for a second person."""
        return bool(self.loosenings) or self.kind is ChangeKind.DISABLE


class RuleService:
    """Rule administration, with its controls."""

    def __init__(
        self,
        repository: RuleRepository,
        audit: AuditService,
        settings: Settings,
        emitter: NotificationEmitter | None = None,
    ) -> None:
        self._rules = repository
        self._audit = audit
        self._settings = settings
        # Nullable for the same reason as elsewhere: the seed script and
        # the unit tests build this service with no notification surface,
        # and a rule seeded by a migration should not notify anybody.
        self._emitter = emitter

    # ── Reads ────────────────────────────────────────────────────────

    def templates(self) -> list[type[Rule]]:
        """The code templates a rule may be built from.

        Classes, not instances: a template is the code that decides, and it
        is only instantiated once a binding gives it an identity and
        parameters.
        """
        return list(templates())

    async def list_definitions(self, scope: RuleScope = RuleScope.ALL) -> list[RuleDefinition]:
        definitions = await self._rules.all_definitions()
        if scope is RuleScope.ENABLED:
            return [row for row in definitions if row.is_enabled]
        if scope is RuleScope.DISABLED:
            return [row for row in definitions if not row.is_enabled]
        return definitions

    async def require_definition(self, rule_id: str) -> RuleDefinition:
        definition = await self._rules.by_rule_id(rule_id)
        if definition is None:
            raise NotFoundError("Rule", rule_id)
        return definition

    async def bindings_in_force(self, as_of: datetime) -> list[RuleBinding]:
        """The rule set to screen with for a given instant.

        The engine's entry point into this module. Resolving by ``as_of``
        rather than by current state is what keeps a replayed alert
        reproducing its own ``evidence_hash`` after a threshold has moved.
        """
        return await self._rules.bindings_in_force(as_of)

    async def versions(self, rule_id: str) -> list[Any]:
        await self.require_definition(rule_id)
        return await self._rules.versions_of(rule_id)

    async def change_requests(
        self, *, status: ChangeStatus | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[RuleChangeRequest], int]:
        return await self._rules.change_requests(status=status, limit=limit, offset=offset)

    # ── Validation ───────────────────────────────────────────────────

    def validate_parameters(self, template_id: str, raw: dict[str, Any]) -> dict[str, Any]:
        """Coerce and bound-check a parameter document for one template.

        Returns the values in the form they are *stored*: money as an exact
        decimal string, counts as integers. Storing what was validated —
        rather than validating a copy and storing the input — is what stops
        the two from drifting.
        """
        template = get_template(template_id)
        if template is None:
            raise ValidationError(
                f"'{template_id}' is not a rule template.",
                details={"known_templates": [row.template_id for row in templates()]},
            )

        specs = {spec.name: spec for spec in template.parameters_spec}
        unknown = sorted(set(raw) - set(specs))
        if unknown:
            raise ValidationError(
                f"{unknown} are not parameters of template '{template_id}'.",
                details={"unknown": unknown, "accepted": sorted(specs)},
            )
        missing = sorted(set(specs) - set(raw))
        if missing:
            raise ValidationError(
                f"Template '{template_id}' also needs {missing}.",
                details={"missing": missing},
            )

        cleaned: dict[str, Any] = {}
        for name, spec in specs.items():
            try:
                value = spec.coerce(raw[name])
            except ValueError as error:
                # The spec's messages name the parameter and its bound, so
                # they are safe and useful to show the administrator.
                raise ValidationError(str(error), details={"parameter": name}) from error
            cleaned[name] = _storable(value)
        return cleaned

    # ── Create ───────────────────────────────────────────────────────

    async def create_rule(
        self,
        *,
        actor: User,
        template_id: str,
        rule_name: str,
        description: str,
        regulation_ref: str,
        parameters: dict[str, Any],
        reason: str,
        rule_id: str | None = None,
    ) -> tuple[RuleDefinition, CheckReport]:
        """Create a rule, if its generated checks pass.

        Creating never queues for approval. A new rule can only add alerts,
        and every alert it adds lands in a queue a human reads.
        """
        _require_author(actor)
        cleaned = self.validate_parameters(template_id, parameters)
        template = get_template(template_id)
        assert template is not None  # validate_parameters already refused None

        assigned = rule_id.upper() if rule_id else await self._rules.next_custom_rule_id()
        if await self._rules.by_rule_id(assigned) is not None:
            raise ConflictError(f"Rule '{assigned}' already exists.")

        binding = RuleBinding(
            rule_id=assigned,
            template_id=template_id,
            rule_name=rule_name,
            severity=template.severity,
            typology=template.typology,
            regulation_ref=regulation_ref or template.regulation_ref,
            description=description,
            params=cleaned,
            version=1,
        )
        report = self._run_checks(binding)
        if not report.passed:
            raise _blocked(report)

        definition = await self._rules.create(
            rule_id=assigned,
            template_id=template_id,
            rule_name=rule_name,
            description=description,
            regulation_ref=binding.regulation_ref,
            severity=template.severity,
            typology=template.typology,
            score=_score_from(cleaned, template, self._settings),
            parameters=cleaned,
            actor_id=actor.id,
            reason=reason,
            check_report=report.to_payload(),
        )
        await self._record(
            AuditAction.RULE_CREATED,
            actor,
            definition.rule_id,
            {
                "template_id": template_id,
                "parameters": cleaned,
                "reason": reason,
                "checks_passed": report.passed,
                "backtest": report.backtest,
            },
        )
        return definition, report

    # ── Update ───────────────────────────────────────────────────────

    async def propose_update(
        self,
        *,
        actor: User,
        rule_id: str,
        parameters: dict[str, Any] | None = None,
        rule_name: str | None = None,
        description: str | None = None,
        regulation_ref: str | None = None,
    ) -> ProposedChange:
        """Validate a change and work out whether it needs a second person.

        Separated from applying it so an administrator can be shown the
        loosenings and the backtest *before* committing to the change —
        and so the endpoint that applies it cannot skip the analysis.
        """
        _require_author(actor)
        definition = await self.require_definition(rule_id)
        await self._refuse_if_pending(definition.rule_id)

        changes: dict[str, Any] = {}
        loosenings: list[dict[str, Any]] = []
        cleaned = dict(definition.parameters)

        if parameters is not None:
            cleaned = self.validate_parameters(definition.template_id, parameters)
            loosenings = self._loosenings(definition, cleaned)
            if cleaned != dict(definition.parameters):
                changes["parameters"] = cleaned
                template = get_template(definition.template_id)
                if template is not None:
                    changes["score"] = _score_from(cleaned, template, self._settings)

        for field, value in (
            ("rule_name", rule_name),
            ("description", description),
            ("regulation_ref", regulation_ref),
        ):
            if value is not None and value != getattr(definition, field):
                changes[field] = value

        if not changes:
            raise ValidationError("Nothing would change.")

        report = self._run_checks(
            binding_from_snapshot({**snapshot_of(definition), "parameters": cleaned})
        )
        if not report.passed:
            raise _blocked(report)

        return ProposedChange(
            definition=definition,
            changes=changes,
            loosenings=loosenings,
            report=report,
            kind=ChangeKind.UPDATE,
        )

    async def apply_or_stage(
        self, proposal: ProposedChange, *, actor: User, reason: str
    ) -> RuleChangeRequest | RuleDefinition:
        """Apply a tightening at once; stage a loosening for approval."""
        definition = proposal.definition
        if proposal.needs_approval:
            request = await self._rules.open_change_request(
                rule_id=definition.rule_id,
                kind=proposal.kind,
                proposed={**snapshot_of(definition), **proposal.changes},
                current=snapshot_of(definition),
                loosenings=proposal.loosenings,
                check_report=proposal.report.to_payload(),
                requested_by=actor.id,
                reason=reason,
            )
            await self._record(
                AuditAction.RULE_CHANGE_REQUESTED,
                actor,
                definition.rule_id,
                {
                    "kind": proposal.kind.value,
                    "change_request_id": request.id,
                    "loosenings": proposal.loosenings,
                    "reason": reason,
                },
            )
            await self._notify_staged(request.id, definition.rule_id, proposal.kind.value)
            return request

        before = snapshot_of(definition)
        updated = await self._rules.update(
            definition,
            changes=proposal.changes,
            actor_id=actor.id,
            reason=reason,
            check_report=proposal.report.to_payload(),
        )
        await self._record(
            AuditAction.RULE_UPDATED,
            actor,
            updated.rule_id,
            {
                "before": before,
                "after": snapshot_of(updated),
                "reason": reason,
                "backtest": proposal.report.backtest,
            },
        )
        return updated

    # ── Enable and disable ───────────────────────────────────────────

    async def set_enabled(
        self, *, actor: User, rule_id: str, enabled: bool, reason: str
    ) -> RuleChangeRequest | RuleDefinition:
        """Switch a rule on, or ask for permission to switch it off.

        Switching off is the single administrative act that can stop
        filings being raised at all, and it leaves no trace in the alert
        queue — there is simply nothing there. So it queues. Switching on
        does not.
        """
        _require_author(actor)
        definition = await self.require_definition(rule_id)
        if definition.is_enabled == enabled:
            raise ConflictError(
                f"Rule '{definition.rule_id}' is already {'enabled' if enabled else 'disabled'}."
            )
        await self._refuse_if_pending(definition.rule_id)
        if not reason.strip():
            raise ValidationError("A reason is required.")

        if not enabled:
            request = await self._rules.open_change_request(
                rule_id=definition.rule_id,
                kind=ChangeKind.DISABLE,
                proposed={**snapshot_of(definition), "is_enabled": False},
                current=snapshot_of(definition),
                loosenings=[
                    {
                        "parameter": "is_enabled",
                        "label": "Rule enabled",
                        "before": True,
                        "after": False,
                        "effect": "the rule stops producing alerts entirely",
                    }
                ],
                check_report=None,
                requested_by=actor.id,
                reason=reason,
            )
            await self._record(
                AuditAction.RULE_CHANGE_REQUESTED,
                actor,
                definition.rule_id,
                {
                    "kind": ChangeKind.DISABLE.value,
                    "change_request_id": request.id,
                    "reason": reason,
                },
            )
            await self._notify_staged(request.id, definition.rule_id, ChangeKind.DISABLE.value)
            return request

        report = self._run_checks(binding_from_snapshot(snapshot_of(definition)))
        if not report.passed:
            raise _blocked(report)
        updated = await self._rules.update(
            definition,
            changes={"is_enabled": True},
            actor_id=actor.id,
            reason=reason,
            check_report=report.to_payload(),
        )
        await self._record(AuditAction.RULE_ENABLED, actor, updated.rule_id, {"reason": reason})
        return updated

    # ── Maker-checker ────────────────────────────────────────────────

    async def approve(self, *, actor: User, request_id: str, reason: str) -> RuleDefinition:
        """Approve a staged change and apply it in the same transaction.

        Approving and applying cannot be separate steps: an approved change
        that is not yet applied is a control that reports success without
        having done anything.
        """
        request = await self._require_pending(request_id)
        _require_approver(actor, request)

        definition = await self.require_definition(request.rule_id)
        proposed = dict(request.proposed)
        changes: dict[str, Any] = {
            "is_enabled": bool(proposed.get("is_enabled", definition.is_enabled)),
            "parameters": dict(proposed.get("parameters", definition.parameters)),
            "rule_name": str(proposed.get("rule_name", definition.rule_name)),
            "description": str(proposed.get("description", definition.description)),
            "regulation_ref": str(proposed.get("regulation_ref", definition.regulation_ref)),
            "score": int(proposed.get("score", definition.score)),
        }

        # Re-checked at approval, not trusted from request time. Hours may
        # have passed and the template's code may have been deployed over
        # in between; the report an approver acts on must describe the
        # rule that is about to go live.
        if changes["is_enabled"]:
            report = self._run_checks(binding_from_snapshot({**snapshot_of(definition), **changes}))
            if not report.passed:
                raise _blocked(report)
            report_payload = report.to_payload()
        else:
            # A rule being switched off has nothing to check: it will not
            # evaluate. The backtest from request time stays on the row as
            # the record of what it was doing when it was turned off.
            report_payload = dict(request.check_report) if request.check_report else None

        before = snapshot_of(definition)
        updated = await self._rules.update(
            definition,
            changes=changes,
            actor_id=request.requested_by,
            reason=request.request_reason,
            check_report=report_payload,
            approved_by=actor.id,
        )
        request.status = ChangeStatus.APPROVED
        request.decided_by = actor.id
        request.decided_at = utc_now()
        request.decision_reason = reason

        await self._record(
            AuditAction.RULE_CHANGE_APPROVED,
            actor,
            updated.rule_id,
            {
                "change_request_id": request.id,
                "kind": request.kind.value,
                "requested_by": request.requested_by,
                "before": before,
                "after": snapshot_of(updated),
                "decision_reason": reason,
            },
        )
        return updated

    async def reject(self, *, actor: User, request_id: str, reason: str) -> RuleChangeRequest:
        request = await self._require_pending(request_id)
        _require_approver(actor, request)
        if not reason.strip():
            raise ValidationError("A rejection needs a reason.")

        request.status = ChangeStatus.REJECTED
        request.decided_by = actor.id
        request.decided_at = utc_now()
        request.decision_reason = reason

        await self._record(
            AuditAction.RULE_CHANGE_REJECTED,
            actor,
            request.rule_id,
            {
                "change_request_id": request.id,
                "kind": request.kind.value,
                "requested_by": request.requested_by,
                "decision_reason": reason,
            },
        )
        return request

    # ── Preview ──────────────────────────────────────────────────────

    def backtest(self, binding: RuleBinding) -> CheckReport:
        """Run the checks without writing anything.

        What the create and edit screens call while an administrator is
        still typing. Same code path as the blocking check, so the preview
        cannot disagree with the gate.
        """
        return self._run_checks(binding)

    # ── Internals ────────────────────────────────────────────────────

    def _run_checks(self, binding: RuleBinding) -> CheckReport:
        return run_checks(binding, settings=self._settings)

    def _loosenings(
        self, definition: RuleDefinition, cleaned: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Which parameters move in the detection-reducing direction.

        Direction is declared on each ``ParamSpec`` rather than inferred:
        a higher threshold loosens, a higher minimum *count* loosens, but a
        higher outflow ratio tightens — and no amount of cleverness about
        names would get that consistently right.
        """
        template = get_template(definition.template_id)
        if template is None:
            return []
        specs: dict[str, ParamSpec] = {spec.name: spec for spec in template.parameters_spec}
        found: list[dict[str, Any]] = []
        for name, after in cleaned.items():
            spec = specs.get(name)
            before = definition.parameters.get(name)
            if spec is None or before is None or str(before) == str(after):
                continue
            if spec.is_looser(before, after):
                found.append(
                    {
                        "parameter": name,
                        "label": spec.label,
                        "before": str(before),
                        "after": str(after),
                        "effect": "fewer alerts",
                    }
                )
        return found

    async def _refuse_if_pending(self, rule_id: str) -> None:
        pending = await self._rules.pending_for_rule(rule_id)
        if pending is not None:
            raise ConflictError(
                f"Rule '{rule_id}' already has a change awaiting approval.",
                details={"change_request_id": pending.id},
            )

    async def _require_pending(self, request_id: str) -> RuleChangeRequest:
        request = await self._rules.change_request(request_id)
        if request is None:
            raise NotFoundError("Change request", request_id)
        if request.status is not ChangeStatus.PENDING:
            raise ConflictError(
                f"This change was already {request.status.value}.",
                details={"status": request.status.value},
            )
        return request

    async def _record(
        self, action: AuditAction, actor: User, rule_id: str, payload: dict[str, Any]
    ) -> None:
        await self._audit.record(
            action=action,
            entity_type="rule",
            entity_id=rule_id,
            payload=payload,
            actor_id=actor.id,
            actor_email=actor.email,
            actor_role=actor.role.value,
        )

    async def _notify_staged(self, request_id: str, rule_id: str, kind: str) -> None:
        """Queue the "a rule change is waiting" notification.

        This is the event with the sharpest operational meaning in the
        set: while the request sits unapproved, the engine is still
        running the **old** threshold. An administrator who believes a
        change is live and a queue that was produced under the previous
        value is how a tuning decision gets mis-read.
        """
        if self._emitter is None:
            return
        await self._emitter.emit(
            event=NotificationEvent.RULE_CHANGE_PENDING,
            entity_type="rule_change_request",
            entity_id=request_id,
            detail={"rule_id": rule_id, "change": kind},
        )


# ══════════════════════════════════════════════════════════════════════
#  Guards and helpers
# ══════════════════════════════════════════════════════════════════════


def _require_author(actor: User) -> None:
    if not actor.role.at_least(AUTHOR_ROLE):
        raise AuthorizationError("Only an administrator may change detection rules.")


def _require_approver(actor: User, request: RuleChangeRequest) -> None:
    if not actor.role.at_least(APPROVER_ROLE):
        raise AuthorizationError(
            "Approving a rule change needs a compliance officer or administrator."
        )
    if actor.id == request.requested_by:
        # Also a CHECK constraint. Stated twice because the message
        # matters here and the guarantee matters there.
        raise MakerCheckerError("A rule change cannot be approved by the person who requested it.")


def _blocked(report: CheckReport) -> ValidationError:
    """Turn a failed check run into the refusal the administrator sees."""
    return ValidationError(
        "This rule did not pass its pre-activation checks.",
        details={
            "failures": [
                {"name": outcome.name, "detail": outcome.detail, "category": outcome.category}
                for outcome in report.failures
            ],
            "check_report": report.to_payload(),
        },
    )


def _storable(value: Any) -> Any:
    """The JSON form a validated value is stored as.

    Every non-integer number becomes an exact string. Money is the obvious
    case, but ratios matter for the same reason and are easier to miss: a
    stored parameter ends up inside an audit payload, audit payloads are
    hashed, and ``canonical_json`` refuses floats outright — a value that
    serialises as ``0.2`` on one machine and ``0.20000000000000001`` on
    another would break the chain rather than merely look untidy.

    Integers and booleans are exact in JSON and stay as they are.

    This is the single place the storage form is decided, so the seeding
    migration, the service and the repository cannot disagree about what a
    parameter looks like in the database.
    """
    if isinstance(value, bool | int):
        return value
    if isinstance(value, Decimal | float):
        return str(value)
    return value


def _score_from(parameters: dict[str, Any], template: type[Rule], settings: Settings) -> int:
    """The rule's contribution to the risk score, as configured.

    Read back through the template rather than taken from the parameter
    document: the score is itself a declared parameter for every current
    template, but a template that computed it some other way would still
    answer correctly here.
    """
    binding = RuleBinding(
        rule_id=template.rule_id,
        template_id=template.template_id,
        rule_name=template.rule_name,
        severity=template.severity,
        typology=template.typology,
        regulation_ref=template.regulation_ref,
        description=template.description,
        params=parameters,
        version=1,
    )
    bound = bind(binding)
    return bound.score(bound.settings_for(settings))
