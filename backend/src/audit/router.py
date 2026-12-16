"""Audit trail: browse it, and verify it has not been tampered with.

The verify endpoint is the one worth reading. It re-walks the hash chain
and reports the first sequence that fails, which localises the earliest
altered or deleted row. Anyone can run it — including an examiner — and
it needs no trust in the application that wrote the entries.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from src.audit.constants import AuditAction
from src.audit.schemas import ChainVerificationOut
from src.auth.dependencies import AuditDep, RequireComplianceOfficer, RequireSupervisor
from src.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", summary="Browse the audit trail")
async def list_audit_entries(
    audit: AuditDep,
    user: RequireSupervisor,
    entity_type: Annotated[str | None, Query(max_length=40)] = None,
    entity_id: Annotated[str | None, Query(max_length=64)] = None,
    actor_id: Annotated[str | None, Query(max_length=36)] = None,
    action: Annotated[AuditAction | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """Filtered, paged audit entries, newest first.

    Restricted to supervisors and above. An audit trail records who did
    what, so broad read access would let any analyst study a colleague's
    activity — and reading the log is itself an activity worth limiting.
    """
    entries, total = await audit.list_entries(
        entity_type=entity_type,
        entity_id=entity_id,
        actor_id=actor_id,
        action=action,
        limit=limit,
        offset=offset,
    )
    return {
        "items": [entry.model_dump(mode="json") for entry in entries],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(entries) < total,
    }


@router.post(
    "/verify",
    response_model=ChainVerificationOut,
    summary="Re-walk the hash chain and report any tampering",
)
async def verify_chain(
    audit: AuditDep,
    user: RequireComplianceOfficer,
    limit: Annotated[int | None, Query(ge=1, description="Verify only the first N entries")] = None,
) -> ChainVerificationOut:
    """Recompute every row hash and report the first break.

    What this proves, precisely: each entry's stored hash matches its
    content *and* its predecessor's hash, and the sequence has no gaps.
    Any edit or deletion invalidates every subsequent hash, so the chain
    makes tampering **evident**.

    What it does not prove: that tampering is impossible. A database
    superuser can rewrite rows and recompute the tail. Detecting that
    requires anchoring the head hash somewhere outside this database —
    write-once storage, or a notary — which is noted in the roadmap rather
    than claimed here.
    """
    return await audit.verify_chain(limit=limit)


@router.get("/actions", summary="Audit action vocabulary")
async def list_actions(user: RequireSupervisor) -> dict[str, Any]:
    """Every action the system records, for building a filter UI."""
    return {
        "actions": sorted(action.value for action in AuditAction),
        "count": len(AuditAction),
    }
