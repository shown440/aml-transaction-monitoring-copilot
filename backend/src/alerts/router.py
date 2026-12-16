"""Alert queue and case management.

Every write here goes through the workflow guard in ``AlertRepository`` and
is recorded in the audit chain. There is no endpoint that sets a status
directly: a case moves only along a transition ``ALERT_FLOW`` declares,
performed by a role that transition permits.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from src.alerts.constants import AlertStatus
from src.alerts.dependencies import NarrativeDep
from src.alerts.models import Disposition, NarrativeRecord
from src.alerts.repository import AlertRepository
from src.alerts.schemas import AlertStatusChangeIn, DispositionIn, NarrativeOut
from src.audit.constants import AuditAction
from src.auth.dependencies import AuditDep, RequireAnalyst
from src.common.dependencies import SessionDep, rate_limit
from src.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, RiskLevel
from src.exceptions import NotFoundError
from src.screening.repository import TransactionRepository
from src.screening.schemas import RuleHit

router = APIRouter(prefix="/alerts", tags=["alerts"])


@router.get("", summary="The analyst queue — filtered, paged, worst case first")
async def list_alerts(
    session: SessionDep,
    user: RequireAnalyst,
    status: Annotated[list[AlertStatus] | None, Query()] = None,
    risk_level: Annotated[list[RiskLevel] | None, Query()] = None,
    rule_id: Annotated[str | None, Query(pattern=r"^[Rr]\d{3}$")] = None,
    account_no: Annotated[str | None, Query(max_length=64)] = None,
    assigned_to_me: Annotated[bool, Query()] = False,
    requires_ctr: Annotated[bool | None, Query()] = None,
    requires_str: Annotated[bool | None, Query()] = None,
    created_after: Annotated[datetime | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Page the alert queue.

    Paged server-side, always. An AML queue reaches tens of thousands of
    open cases; shipping that to a browser to filter there is how a
    dashboard becomes unusable in its second month.
    """
    repository = AlertRepository(session)
    alerts, total = await repository.queue(
        statuses=status,
        risk_levels=risk_level,
        rule_id=rule_id,
        account_no=account_no,
        assigned_to=user.id if assigned_to_me else None,
        requires_ctr=requires_ctr,
        requires_str=requires_str,
        created_after=created_after,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [_summary(alert) for alert in alerts],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(alerts) < total,
    }


@router.get("/stats", summary="Queue counts for the dashboard")
async def alert_stats(session: SessionDep, user: RequireAnalyst) -> dict[str, Any]:
    repository = AlertRepository(session)
    return {
        "alerts": await repository.dashboard_stats(),
        "transactions": await TransactionRepository(session).summary(),
        "rule_effectiveness": await repository.rule_effectiveness(),
    }


@router.get("/{alert_id}", summary="Full case file for one alert")
async def get_alert(alert_id: str, session: SessionDep, user: RequireAnalyst) -> dict[str, Any]:
    """The alert, its rule hits with evidence, its narratives, its history."""
    alert = await AlertRepository(session).get(alert_id)
    if alert is None:
        raise NotFoundError("Alert", alert_id)

    # ``execute`` and not ``scalars``. These select whole rows, and
    # ``scalars()`` keeps only the FIRST COLUMN of each one — so every row
    # arrived as a bare string and ``row._mapping`` below raised
    # ``AttributeError: 'str' object has no attribute '_mapping'``, making
    # the whole case file a 500. ``execute`` returns ``Row`` objects, which
    # is what ``_mapping`` needs.
    narratives = list(
        await session.execute(
            NarrativeRecord.__table__.select()
            .where(NarrativeRecord.alert_id == alert_id)
            .order_by(NarrativeRecord.created_at.desc())
        )
    )
    dispositions = list(
        await session.execute(
            Disposition.__table__.select()
            .where(Disposition.alert_id == alert_id)
            .order_by(Disposition.created_at.desc())
        )
    )

    return {
        **_summary(alert),
        "txn_ids": alert.txn_ids,
        "evidence_hash": alert.evidence_hash,
        "rule_hits": [
            {
                "rule_id": hit.rule_id,
                "rule_name": hit.rule_name,
                "severity": hit.severity.value,
                "score": hit.score,
                "typology": hit.typology.value,
                "regulation_ref": hit.regulation_ref,
                "evidence": hit.evidence,
            }
            for hit in alert.rule_hits
        ],
        "narratives": [dict(row._mapping) for row in narratives],
        "dispositions": [dict(row._mapping) for row in dispositions],
        # What the current role may do next, so the UI renders exactly the
        # available actions rather than guessing and being refused.
        "allowed_transitions": _allowed_transitions(alert.status, user.role),
    }


@router.get("/{alert_id}/transactions", summary="Transactions an alert was raised on")
async def alert_transactions(
    alert_id: str, session: SessionDep, user: RequireAnalyst
) -> dict[str, Any]:
    alert = await AlertRepository(session).get(alert_id)
    if alert is None:
        raise NotFoundError("Alert", alert_id)
    transactions = await TransactionRepository(session).for_alert(alert.txn_ids)
    return {
        "alert_id": alert_id,
        "count": len(transactions),
        "items": [txn.model_dump(mode="json") for txn in transactions],
    }


@router.patch("/{alert_id}/status", summary="Move a case along the workflow")
async def change_status(
    alert_id: str,
    payload: AlertStatusChangeIn,
    session: SessionDep,
    audit: AuditDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Transition a case.

    The repository rejects any move ``ALERT_FLOW`` does not declare, and
    any move the caller's role is too junior to perform.
    """
    repository = AlertRepository(session)
    before = await repository.get(alert_id)
    if before is None:
        raise NotFoundError("Alert", alert_id)
    previous = before.status

    alert = await repository.transition(
        alert_id=alert_id, next_status=payload.next_status, actor_role=user.role
    )
    await audit.record(
        action=AuditAction.ALERT_STATUS_CHANGED,
        entity_type="alert",
        entity_id=alert_id,
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
        payload={
            "from": previous.value,
            "to": alert.status.value,
            "note": payload.note,
        },
    )
    return {
        "alert_id": alert_id,
        "status": alert.status.value,
        "allowed_transitions": _allowed_transitions(alert.status, user.role),
    }


@router.post("/{alert_id}/assign", summary="Assign or unassign a case")
async def assign(
    alert_id: str,
    session: SessionDep,
    audit: AuditDep,
    user: RequireAnalyst,
    user_id: Annotated[str | None, Query(description="Omit to take the case yourself")] = None,
) -> dict[str, Any]:
    target = user_id or user.id
    alert = await AlertRepository(session).assign(alert_id=alert_id, user_id=target)
    await audit.record(
        action=AuditAction.ALERT_ASSIGNED,
        entity_type="alert",
        entity_id=alert_id,
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
        payload={"assigned_to": target},
    )
    return {"alert_id": alert_id, "assigned_to": alert.assigned_to}


@router.post("/{alert_id}/disposition", summary="Record a conclusion and close or escalate")
async def record_disposition(
    alert_id: str,
    payload: DispositionIn,
    session: SessionDep,
    audit: AuditDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Record the analyst's conclusion and move the case in one transaction.

    Atomic on purpose. A disposition recorded without the status change,
    or a status change with no recorded reasoning, are both audit findings
    — so either both land or neither does.

    Dispositions are also the feedback signal for rule tuning: a rule
    dispositioned false-positive again and again is costing analyst hours,
    and ``/alerts/stats`` surfaces that per rule.
    """
    repository = AlertRepository(session)
    alert = await repository.get(alert_id)
    if alert is None:
        raise NotFoundError("Alert", alert_id)
    previous = alert.status

    session.add(
        Disposition(
            alert_id=alert_id,
            decided_by=user.id,
            outcome=payload.outcome,
            rationale=payload.rationale,
            previous_status=previous,
            new_status=payload.next_status,
        )
    )
    updated = await repository.transition(
        alert_id=alert_id, next_status=payload.next_status, actor_role=user.role
    )
    await audit.record(
        action=AuditAction.DISPOSITION_RECORDED,
        entity_type="alert",
        entity_id=alert_id,
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
        payload={
            "outcome": payload.outcome.value,
            "from": previous.value,
            "to": updated.status.value,
            "rationale_length": len(payload.rationale),
        },
    )
    return {
        "alert_id": alert_id,
        "outcome": payload.outcome.value,
        "status": updated.status.value,
    }


@router.post(
    "/{alert_id}/narrative",
    response_model=NarrativeOut,
    summary="Draft or redraft the STR narrative",
    dependencies=[Depends(rate_limit("narrate", "rate_limit_narrate_per_minute"))],
)
async def generate_narrative(
    alert_id: str,
    session: SessionDep,
    narrative: NarrativeDep,
    audit: AuditDep,
    user: RequireAnalyst,
    force: Annotated[bool, Query(description="Bypass the cache and redraft")] = False,
) -> NarrativeOut:
    """Generate a narrative for an existing alert.

    Never fails on a model problem. If the provider is unreachable, the
    draft invents a figure, or the response is unusable, the response is a
    template narrative built from the rule evidence with its ``status``
    saying which — so the analyst always knows what they are reading.
    """
    repository = AlertRepository(session)
    stored = await repository.get(alert_id)
    if stored is None:
        raise NotFoundError("Alert", alert_id)

    drafted = await narrative.generate(_to_alert_dto(stored), use_cache=not force)

    session.add(
        NarrativeRecord(
            alert_id=alert_id,
            typology=drafted.typology,
            typology_confidence=drafted.typology_confidence,
            summary_en=drafted.summary_en,
            summary_bn=drafted.summary_bn,
            str_draft_en=drafted.str_draft_en,
            recommended_actions=list(drafted.recommended_actions),
            status=drafted.status,
            model_used=drafted.model_used,
            evidence_hash=drafted.evidence_hash,
            generation_ms=drafted.generation_ms,
            guardrail_notes=list(drafted.guardrail_notes),
        )
    )
    await audit.record(
        action=AuditAction.NARRATIVE_REGENERATED if force else AuditAction.NARRATIVE_GENERATED,
        entity_type="alert",
        entity_id=alert_id,
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
        payload={
            "status": drafted.status.value,
            "model": drafted.model_used,
            "typology": drafted.typology.value,
            "guardrail_notes": drafted.guardrail_notes,
        },
    )
    return drafted


# ── Helpers ───────────────────────────────────────────────────────────


def _summary(alert: Any) -> dict[str, Any]:
    """Queue-row projection. Deliberately excludes evidence payloads.

    An evidence blob per row would make a 200-row page megabytes wide for
    data the list view never renders.
    """
    return {
        "alert_id": alert.id,
        "account_no": alert.account_no,
        "customer_id": alert.customer_id,
        "created_at": alert.created_at.isoformat(),
        "as_of": alert.as_of.isoformat(),
        "total_score": alert.total_score,
        "risk_level": alert.risk_level.value,
        "rule_ids": alert.rule_ids,
        "requires_ctr": alert.requires_ctr,
        "requires_str": alert.requires_str,
        "status": alert.status.value,
        "assigned_to": alert.assigned_to,
        "txn_count": len(alert.txn_ids),
    }


def _allowed_transitions(status: AlertStatus, role: Any) -> list[str]:
    """Transitions this role may perform from this state."""
    from src.alerts.constants import ALERT_FLOW

    return sorted(
        next_status.value
        for next_status, required in ALERT_FLOW.get(status, {}).items()
        if role.at_least(required)
    )


def _to_alert_dto(row: Any) -> Any:
    """ORM alert → domain DTO, for the narrative service.

    The narrative layer takes DTOs so it stays testable without a
    database and cannot trigger a lazy load mid-generation.
    """
    from src.screening.schemas import AlertOut

    return AlertOut(
        alert_id=row.id,
        account_no=row.account_no,
        customer_id=row.customer_id,
        created_at=row.created_at,
        as_of=row.as_of,
        txn_ids=row.txn_ids,
        rule_hits=[
            RuleHit(
                rule_id=hit.rule_id,
                rule_name=hit.rule_name,
                severity=hit.severity,
                score=hit.score,
                typology=hit.typology,
                evidence=hit.evidence,
                regulation_ref=hit.regulation_ref,
            )
            for hit in row.rule_hits
        ],
        total_score=row.total_score,
        risk_level=row.risk_level,
        requires_ctr=row.requires_ctr,
        requires_str=row.requires_str,
        evidence_hash=row.evidence_hash,
        status=row.status,
        assigned_to=row.assigned_to,
    )
