"""Audit trail: browse it, verify it, and anchor its head.

Two kinds of verification live here, and the difference is the point.

``POST /audit/verify`` re-walks the hash chain and reports the first
sequence that fails, which localises the earliest altered or deleted row.
It needs no trust in the application that wrote the entries — but it also
cannot tell a chain that was never touched from one that was rewritten
*and recomputed*, because it has no memory of what the head used to be.

The checkpoint endpoints are that memory. The head's sequence and hash
are signed at intervals with a key that is not in the database, so a
rewrite can no longer be made consistent without it. See
:mod:`src.audit.checkpoints` for the boundary that remains.
"""

from __future__ import annotations

import json
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from sqlalchemy import func, select

from src.audit.constants import AuditAction
from src.audit.models import AuditEntry
from src.audit.schemas import (
    ChainVerificationOut,
    CheckpointOut,
    CheckpointStatusOut,
    CheckpointVerdictOut,
)
from src.auth.dependencies import (
    AuditCheckpointDep,
    AuditDep,
    RequireAdmin,
    RequireComplianceOfficer,
    RequireSupervisor,
)
from src.common.dependencies import SessionDep
from src.constants import CONTENT_DISPOSITION_HEADER, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE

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


# ══════════════════════════════════════════════════════════════════════
#  Checkpoints
# ══════════════════════════════════════════════════════════════════════


def _to_out(checkpoint: Any) -> CheckpointOut:
    return CheckpointOut(
        checkpoint_id=checkpoint.id,
        head_sequence=checkpoint.head_sequence,
        chain_head_hash=checkpoint.chain_head_hash,
        signed_at=checkpoint.signed_at,
        environment=checkpoint.environment,
        algorithm=checkpoint.algorithm,
        signature=checkpoint.signature,
        public_key_fingerprint=checkpoint.public_key_fingerprint,
    )


@router.get(
    "/checkpoints/status",
    response_model=CheckpointStatusOut,
    summary="Is the chain's head anchored, and how recently",
)
async def checkpoint_status(
    checkpoints: AuditCheckpointDep,
    session: SessionDep,
    user: RequireSupervisor,
) -> CheckpointStatusOut:
    """The one number an operator should be watching.

    ``entries_since_latest`` is the window: every audit entry written
    after the last checkpoint is currently unanchored, so a rewrite
    confined to those rows would still verify. It is reported rather than
    hidden, because the honest description of this control is "the chain
    is anchored up to here", not "the chain is anchored".
    """
    latest = await checkpoints.latest()
    _, total = await checkpoints.list(limit=1)

    entries_since = None
    if latest is not None:
        head = await session.scalar(select(func.max(AuditEntry.sequence)))
        entries_since = max(int(head or 0) - latest.head_sequence, 0)

    if not checkpoints.is_configured:
        message = (
            "No signing key is configured, so the chain's head is not anchored. "
            "Tampering remains evident through the hash chain, but a rewrite that "
            "recomputed every hash would not be."
        )
    elif latest is None:
        message = "A signing key is configured, but no checkpoint has been signed yet."
    elif entries_since:
        message = (
            f"Anchored to sequence {latest.head_sequence}. {entries_since} later "
            "entries are not yet covered by a checkpoint."
        )
    else:
        message = f"Anchored to sequence {latest.head_sequence}, with nothing written since."

    return CheckpointStatusOut(
        is_configured=checkpoints.is_configured,
        trusted_public_key_fingerprint=checkpoints.trusted_fingerprint,
        total_checkpoints=total,
        latest=None if latest is None else _to_out(latest),
        entries_since_latest=entries_since,
        message=message,
    )


@router.get("/checkpoints", summary="Signed checkpoints, newest first")
async def list_checkpoints(
    checkpoints: AuditCheckpointDep,
    user: RequireSupervisor,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    rows, total = await checkpoints.list(limit=limit, offset=offset)
    return {
        "items": [_to_out(row).model_dump(mode="json") for row in rows],
        "total": total,
        "limit": limit,
        "offset": offset,
        "has_more": offset + len(rows) < total,
    }


@router.post(
    "/checkpoints",
    response_model=CheckpointOut,
    status_code=201,
    summary="Sign the chain's head now",
)
async def create_checkpoint(checkpoints: AuditCheckpointDep, user: RequireAdmin) -> CheckpointOut:
    """Sign a checkpoint on demand, in addition to the daily job.

    Admin only. Signing is not a destructive act, but it is the one
    operation in this module that *writes*, and the useful reason to do it
    by hand is before an export or an examination — both administrator
    activities. The scheduled job is what keeps the window small in
    ordinary operation.
    """
    checkpoint = await checkpoints.create(actor_id=user.id)
    return _to_out(checkpoint)


@router.post(
    "/checkpoints/verify",
    summary="Re-check recent checkpoints against the chain",
)
async def verify_checkpoints(
    checkpoints: AuditCheckpointDep,
    user: RequireComplianceOfficer,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
) -> dict[str, Any]:
    """Three independent findings per checkpoint.

    A sound checkpoint says: the row was not altered, it was signed by the
    key this deployment trusts, and the audit entry it pinned still has
    the hash that was signed. Any one of those failing has a different
    cause and a different response, so they are reported separately
    rather than reduced to a single pass or fail.
    """
    verdicts = await checkpoints.verify_all(limit=limit)
    return {
        "items": [
            CheckpointVerdictOut(
                checkpoint_id=verdict.checkpoint_id,
                head_sequence=verdict.head_sequence,
                signed_at=verdict.signed_at,
                public_key_fingerprint=verdict.public_key_fingerprint,
                signature_valid=verdict.signature_valid,
                key_is_trusted=verdict.key_is_trusted,
                chain_matches=verdict.chain_matches,
                is_sound=verdict.is_sound,
                message=verdict.message,
            ).model_dump(mode="json")
            for verdict in verdicts
        ],
        "checked": len(verdicts),
        "all_sound": all(verdict.is_sound for verdict in verdicts),
    }


@router.get("/checkpoints/export", summary="Download every checkpoint")
async def export_checkpoints(
    checkpoints: AuditCheckpointDep,
    audit: AuditDep,
    user: RequireComplianceOfficer,
) -> Response:
    """The checkpoints as a self-contained file.

    The whole value of a checkpoint is that copies exist where this
    database cannot reach them: a checkpoint table an attacker can delete
    from pins nothing, while one downloaded last month and filed in a
    compliance share is what makes the deletion visible. The file carries
    each public key, the exact fields the signature covers and the
    canonicalisation rule, so verifying it needs a dozen lines of code and
    no access to this system.

    The download is itself audited. A bulk export of integrity evidence is
    a read worth recording.
    """
    document = await checkpoints.export()
    await audit.record(
        action=AuditAction.DATA_EXPORTED,
        entity_type="audit_checkpoint",
        actor_id=user.id,
        actor_email=user.email,
        actor_role=user.role.value,
        payload={"exported": document["total"], "kind": "audit_checkpoints"},
    )
    return Response(
        content=json.dumps(document, indent=2),
        media_type="application/json",
        headers={CONTENT_DISPOSITION_HEADER: ('attachment; filename="audit-checkpoints.json"')},
    )
