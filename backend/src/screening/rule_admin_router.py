"""Rule administration endpoints.

Mounted under ``/rules`` beside the read-only catalogue that
``screening/router.py`` serves. The split is deliberate: the catalogue is
open to any analyst and describes what the engine enforces, while
everything here changes it and is restricted accordingly.

Role floors, stated once
------------------------
``POST``, ``PATCH``, enable and disable are ``admin``. Approving or
rejecting a staged change is ``compliance_officer`` or above — and never
the requester, which the service refuses and a ``CHECK`` constraint
refuses again. Reading definitions, versions and the change queue is open
to ``analyst``: an analyst working a case needs to see which rule fired
and on what threshold, and hiding that would make the alert unexplainable
to the person expected to explain it.

Why ``POST`` can take seconds
-----------------------------
Creating or editing a rule runs its generated checks and a backtest
synchronously, which costs a second or two on the synthetic portfolio. A
background job would return "accepted" before anything had been proved,
and an administrator would have to go looking for the verdict. Blocking
is the point of a blocking check.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, Query

from src.auth.dependencies import RequireAdmin, RequireAnalyst, RequireComplianceOfficer
from src.common.dependencies import SettingsDep
from src.common.schemas.base import Schema
from src.config import Settings
from src.screening.dependencies import RuleServiceDep
from src.screening.rule_constants import ChangeStatus, RuleScope
from src.screening.rule_models import RuleChangeRequest, RuleDefinition
from src.screening.rule_repository import binding_from_snapshot, snapshot_of
from src.screening.rules.base import Rule
from src.screening.rules.registry import get_template

router = APIRouter(prefix="/rules", tags=["rule administration"])


# ══════════════════════════════════════════════════════════════════════
#  Payloads
# ══════════════════════════════════════════════════════════════════════


class RuleCreateRequest(Schema):
    """A new rule: which template, and the parameters for this instance.

    ``parameters`` is ``dict[str, Any]`` rather than a typed model because
    the accepted keys depend on the template chosen at runtime. Every
    value is coerced and bound-checked against that template's
    ``ParamSpec`` list before it is stored, so the looseness stops at this
    boundary.
    """

    template_id: str
    rule_name: str
    parameters: dict[str, Any]
    description: str = ""
    regulation_ref: str = ""
    reason: str
    #: Normally assigned automatically from the custom range (R100 up).
    rule_id: str | None = None


class RuleUpdateRequest(Schema):
    parameters: dict[str, Any] | None = None
    rule_name: str | None = None
    description: str | None = None
    regulation_ref: str | None = None
    reason: str


class EnabledRequest(Schema):
    enabled: bool
    #: Required, and stored on the audit entry. "Who turned this off" is
    #: answerable without it; "why" is not, and that is the question.
    reason: str


class DecisionRequest(Schema):
    reason: str


class BacktestRequest(Schema):
    """Try a parameter set without storing anything."""

    template_id: str
    parameters: dict[str, Any]


# ══════════════════════════════════════════════════════════════════════
#  Serialisation
# ══════════════════════════════════════════════════════════════════════


def _definition_out(definition: RuleDefinition) -> dict[str, Any]:
    return {
        **snapshot_of(definition),
        "current_version": definition.current_version,
        "created_at": definition.created_at.isoformat(),
        "updated_at": definition.updated_at.isoformat(),
    }


def _template_out(template: type[Rule], settings: Settings) -> dict[str, Any]:
    """A template and the parameters an administrator may set on it.

    The specs carry their own bounds and units, so the form can be built
    from this response rather than from a hand-written copy of the same
    limits — which is what keeps the UI's validation and the server's from
    drifting apart.
    """
    return {
        "template_id": template.template_id,
        "rule_id": template.rule_id,
        "rule_name": template.rule_name,
        "description": template.description,
        "severity": template.severity.value,
        "typology": template.typology.value,
        "regulation_ref": template.regulation_ref,
        "parameters": [
            {
                "name": spec.name,
                "label": spec.label,
                "kind": spec.kind.value,
                "direction": spec.direction.value,
                "minimum": str(spec.minimum) if spec.minimum is not None else None,
                "maximum": str(spec.maximum) if spec.maximum is not None else None,
                "unit": spec.unit,
                "help_text": spec.help_text,
                "current": _current_value(settings, spec.name),
            }
            for spec in template.parameters_spec
        ],
    }


def _current_value(settings: Settings, name: str) -> str | None:
    value = getattr(settings, name, None)
    return None if value is None else str(value)


def _request_out(request: RuleChangeRequest) -> dict[str, Any]:
    return {
        "id": request.id,
        "rule_id": request.rule_id,
        "kind": request.kind.value,
        "status": request.status.value,
        "proposed": dict(request.proposed),
        "current": dict(request.current) if request.current else None,
        "loosenings": list(request.loosenings),
        "check_report": dict(request.check_report) if request.check_report else None,
        "requested_by": request.requested_by,
        "request_reason": request.request_reason,
        "decided_by": request.decided_by,
        "decided_at": request.decided_at.isoformat() if request.decided_at else None,
        "decision_reason": request.decision_reason,
        "created_at": request.created_at.isoformat(),
    }


# ══════════════════════════════════════════════════════════════════════
#  Reads
# ══════════════════════════════════════════════════════════════════════


@router.get("/definitions", summary="Stored rule definitions, enabled and disabled")
async def list_definitions(
    rules: RuleServiceDep,
    user: RequireAnalyst,
    scope: Annotated[RuleScope, Query()] = RuleScope.ALL,
) -> dict[str, Any]:
    definitions = await rules.list_definitions(scope)
    return {
        "count": len(definitions),
        "definitions": [_definition_out(row) for row in definitions],
    }


@router.get("/templates", summary="Rule templates available to build a rule from")
async def list_templates(
    rules: RuleServiceDep, settings: SettingsDep, user: RequireAnalyst
) -> dict[str, Any]:
    templates = rules.templates()
    return {
        "count": len(templates),
        "templates": [_template_out(template, settings) for template in templates],
    }


@router.get("/change-requests", summary="Rule changes awaiting or past a decision")
async def list_change_requests(
    rules: RuleServiceDep,
    user: RequireAnalyst,
    status: Annotated[ChangeStatus | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    requests, total = await rules.change_requests(status=status, limit=limit, offset=offset)
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "change_requests": [_request_out(row) for row in requests],
    }


@router.get("/{rule_id}/versions", summary="Every state a rule has been in")
async def list_versions(
    rule_id: str, rules: RuleServiceDep, user: RequireAnalyst
) -> dict[str, Any]:
    """The history an examiner reads.

    Each entry carries the window it was in force, who changed it, why,
    who approved it, and the check report from the time — which is what
    makes "these were the rules in March" a statement with evidence behind
    it rather than an assertion.
    """
    versions = await rules.versions(rule_id)
    return {
        "rule_id": rule_id.upper(),
        "count": len(versions),
        "versions": [
            {
                "version": version.version,
                "snapshot": dict(version.snapshot),
                "valid_from": version.valid_from.isoformat(),
                "valid_to": version.valid_to.isoformat() if version.valid_to else None,
                "changed_by": version.changed_by,
                "change_reason": version.change_reason,
                "approved_by": version.approved_by,
                "approved_at": version.approved_at.isoformat() if version.approved_at else None,
                "check_report": dict(version.check_report) if version.check_report else None,
            }
            for version in versions
        ],
    }


# ══════════════════════════════════════════════════════════════════════
#  Writes
# ══════════════════════════════════════════════════════════════════════


@router.post("/backtest", summary="Preview what a parameter set would do")
async def backtest(
    payload: Annotated[BacktestRequest, Body()],
    rules: RuleServiceDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    """Run the checks and the backtest without storing anything.

    Same code path as the blocking gate, so the preview an administrator
    reads cannot disagree with the decision that follows it.
    """
    # Validated first: this refuses an unknown template with a message
    # naming the known ones, so the lookup below cannot come up empty.
    cleaned = rules.validate_parameters(payload.template_id, payload.parameters)
    template = get_template(payload.template_id)
    assert template is not None
    report = rules.backtest(
        binding_from_snapshot(
            {
                "rule_id": template.rule_id,
                "template_id": template.template_id,
                "rule_name": template.rule_name,
                "description": template.description,
                "regulation_ref": template.regulation_ref,
                "severity": template.severity.value,
                "typology": template.typology.value,
                "parameters": cleaned,
                "version": 1,
            }
        )
    )
    return report.to_payload()


@router.post("", status_code=201, summary="Create a rule from a template (admin)")
async def create_rule(
    payload: Annotated[RuleCreateRequest, Body()],
    rules: RuleServiceDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    definition, report = await rules.create_rule(
        actor=user,
        template_id=payload.template_id,
        rule_name=payload.rule_name,
        description=payload.description,
        regulation_ref=payload.regulation_ref,
        parameters=payload.parameters,
        reason=payload.reason,
        rule_id=payload.rule_id,
    )
    return {"definition": _definition_out(definition), "check_report": report.to_payload()}


@router.patch("/{rule_id}", summary="Retune a rule (admin; loosening needs approval)")
async def update_rule(
    rule_id: str,
    payload: Annotated[RuleUpdateRequest, Body()],
    rules: RuleServiceDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    """Apply a tightening at once; stage a loosening for a second person.

    The response says which happened, because an administrator who
    believes a threshold moved when it is in fact still pending would
    report the wrong figure to a regulator.
    """
    proposal = await rules.propose_update(
        actor=user,
        rule_id=rule_id,
        parameters=payload.parameters,
        rule_name=payload.rule_name,
        description=payload.description,
        regulation_ref=payload.regulation_ref,
    )
    outcome = await rules.apply_or_stage(proposal, actor=user, reason=payload.reason)
    if isinstance(outcome, RuleChangeRequest):
        return {
            "applied": False,
            "awaiting_approval": True,
            "loosenings": proposal.loosenings,
            "change_request": _request_out(outcome),
            "check_report": proposal.report.to_payload(),
        }
    return {
        "applied": True,
        "awaiting_approval": False,
        "definition": _definition_out(outcome),
        "check_report": proposal.report.to_payload(),
    }


@router.post("/{rule_id}/enabled", summary="Enable or disable a rule (admin)")
async def set_enabled(
    rule_id: str,
    payload: Annotated[EnabledRequest, Body()],
    rules: RuleServiceDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    """Enabling takes effect at once; disabling waits for approval.

    Disabling is the one act that can stop filings being raised without
    leaving anything in a queue for somebody to notice.
    """
    outcome = await rules.set_enabled(
        actor=user, rule_id=rule_id, enabled=payload.enabled, reason=payload.reason
    )
    if isinstance(outcome, RuleChangeRequest):
        return {
            "applied": False,
            "awaiting_approval": True,
            "change_request": _request_out(outcome),
        }
    return {"applied": True, "awaiting_approval": False, "definition": _definition_out(outcome)}


# ══════════════════════════════════════════════════════════════════════
#  Decisions
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/change-requests/{request_id}/approve",
    summary="Approve a staged rule change (compliance officer and above)",
)
async def approve_change(
    request_id: str,
    payload: Annotated[DecisionRequest, Body()],
    rules: RuleServiceDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    """Approve and apply, in one transaction.

    The checks run again here rather than being trusted from request time:
    hours may have passed, and the report an approver acts on has to
    describe the rule that is about to go live.
    """
    definition = await rules.approve(actor=user, request_id=request_id, reason=payload.reason)
    return {"applied": True, "definition": _definition_out(definition)}


@router.post(
    "/change-requests/{request_id}/reject",
    summary="Reject a staged rule change (compliance officer and above)",
)
async def reject_change(
    request_id: str,
    payload: Annotated[DecisionRequest, Body()],
    rules: RuleServiceDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    request = await rules.reject(actor=user, request_id=request_id, reason=payload.reason)
    return {"applied": False, "change_request": _request_out(request)}
