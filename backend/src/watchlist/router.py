"""Watchlist administration endpoints.

Mounted under ``/watchlists``. Everything an administrator needs to run
name screening from the interface: register a list, upload a version,
read the diff, activate or reject it, clear a false positive, and test a
name against what is live.

Role floors, stated once
------------------------
Reading lists, versions, entries and exemptions is ``analyst``: an
analyst clearing a sanctions alert has to see which list and which
version raised it, and hiding that makes the alert unexplainable to the
person expected to explain it. Creating a list and uploading a version
are ``admin``. Activating, rejecting, switching a list off, approving an
exemption and revoking one are ``compliance_officer`` or above — and the
service refuses the uploader as the approver, with a ``CHECK`` constraint
refusing it again.

Why the upload is ``multipart/form-data``
-----------------------------------------
A sanctions list is a file, and a base64 field in a JSON body would
double its size in transit and make the browser's own file picker
useless. The file is read into memory once, size-capped before parsing,
and never written to disk: a copy of a list on a disk somewhere is a copy
nobody is versioning.

Why the name test is a ``POST``
-------------------------------
It takes a name as input and performs no mutation, which would make
``GET`` defensible — but a customer's name in a query string lands in
every access log and proxy cache between the browser and the database. A
body keeps it out of them.
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Body, File, Form, Query, UploadFile

from src.auth.dependencies import RequireAdmin, RequireAnalyst, RequireComplianceOfficer
from src.common.schemas.base import Schema
from src.watchlist.constants import MAX_UPLOAD_BYTES, WatchlistSource
from src.watchlist.dependencies import WatchlistDep
from src.watchlist.models import Watchlist, WatchlistEntry, WatchlistExemption, WatchlistVersion
from src.watchlist.service import UploadOutcome

router = APIRouter(prefix="/watchlists", tags=["watchlists"])


# ══════════════════════════════════════════════════════════════════════
#  Payloads
# ══════════════════════════════════════════════════════════════════════


class ListCreateRequest(Schema):
    code: str
    name: str
    source: WatchlistSource = WatchlistSource.INTERNAL
    description: str = ""


class EnabledRequest(Schema):
    enabled: bool
    #: Required, and stored on the audit entry. "Who switched this off" is
    #: answerable without it; "why" is not, and that is the question an
    #: examiner asks about a list that stopped screening.
    reason: str


class DecisionRequest(Schema):
    reason: str = ""


class ExemptionRequest(Schema):
    customer_id: str
    watchlist_code: str
    entry_external_id: str
    listed_name: str = ""
    reason: str
    expires_at: datetime | None = None


class ExemptionDecision(Schema):
    expires_at: datetime | None = None


class RevokeRequest(Schema):
    reason: str


class NameTestRequest(Schema):
    """A name to screen against the live lists."""

    name: str
    #: Defaults to the rule's own configured threshold, so the screen's
    #: answer is the engine's answer. Overridable to explore what a
    #: proposed threshold would do before anybody proposes it.
    threshold: Decimal | None = None
    as_of: datetime | None = None


# ══════════════════════════════════════════════════════════════════════
#  Serialisation
# ══════════════════════════════════════════════════════════════════════


def _list_out(watchlist: Watchlist) -> dict[str, Any]:
    return {
        "id": watchlist.id,
        "code": watchlist.code,
        "name": watchlist.name,
        "source": watchlist.source.value,
        "description": watchlist.description,
        "is_enabled": watchlist.is_enabled,
        "current_version": watchlist.current_version,
        "created_at": watchlist.created_at.isoformat(),
        "updated_at": watchlist.updated_at.isoformat(),
    }


def _version_out(version: WatchlistVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "watchlist_id": version.watchlist_id,
        "version": version.version,
        "status": version.status.value,
        "entry_count": version.entry_count,
        "added_count": version.added_count,
        "removed_count": version.removed_count,
        "checksum": version.checksum,
        "source_filename": version.source_filename,
        "source_format": version.source_format,
        "uploaded_by": version.uploaded_by,
        "activated_by": version.activated_by,
        "decided_at": version.decided_at.isoformat() if version.decided_at else None,
        "decision_reason": version.decision_reason,
        "upload_notes": version.upload_notes,
        "valid_from": version.valid_from.isoformat() if version.valid_from else None,
        "valid_to": version.valid_to.isoformat() if version.valid_to else None,
        "created_at": version.created_at.isoformat(),
    }


def _entry_out(entry: WatchlistEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "version_id": entry.version_id,
        "external_id": entry.external_id,
        "full_name": entry.full_name,
        "normalised_name": entry.normalised_name,
        "entity_type": entry.entity_type.value,
        "country": entry.country,
        "date_of_birth": entry.date_of_birth.isoformat() if entry.date_of_birth else None,
        "programs": list(entry.programs),
        "aliases": list(entry.aliases),
        "remarks": entry.remarks,
    }


def _exemption_out(exemption: WatchlistExemption) -> dict[str, Any]:
    return {
        "id": exemption.id,
        "customer_id": exemption.customer_id,
        "watchlist_code": exemption.watchlist_code,
        "entry_external_id": exemption.entry_external_id,
        "listed_name": exemption.listed_name,
        "reason": exemption.reason,
        "is_active": exemption.is_active,
        "requested_by": exemption.requested_by,
        "approved_by": exemption.approved_by,
        "approved_at": exemption.approved_at.isoformat() if exemption.approved_at else None,
        "expires_at": exemption.expires_at.isoformat() if exemption.expires_at else None,
        "created_at": exemption.created_at.isoformat(),
    }


def _upload_out(outcome: UploadOutcome) -> dict[str, Any]:
    """The upload as the approval screen reads it.

    The *names* added and removed are capped at fifty each. The counts
    are exact and the sample is a sample: a diff of nine thousand names
    is not something anybody reads in a browser, and sending it pretends
    otherwise.
    """
    return {
        "version": _version_out(outcome.version),
        "is_shrinking": outcome.is_shrinking,
        "added_sample": list(outcome.added[:50]),
        "removed_sample": list(outcome.removed[:50]),
        "skipped": outcome.report.skipped[:50],
        "skipped_count": len(outcome.report.skipped),
        "duplicate_ids": outcome.report.duplicate_ids[:50],
        "duplicate_count": len(outcome.report.duplicate_ids),
    }


# ══════════════════════════════════════════════════════════════════════
#  Reads
# ══════════════════════════════════════════════════════════════════════


@router.get("", summary="Every list the institution screens against")
async def list_watchlists(
    watchlists: WatchlistDep,
    user: RequireAnalyst,
    enabled_only: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    rows = await watchlists.lists(enabled_only=enabled_only)
    return {
        "count": len(rows),
        "max_upload_bytes": MAX_UPLOAD_BYTES,
        "watchlists": [_list_out(row) for row in rows],
    }


@router.get("/{code}/versions", summary="Every version uploaded for one list")
async def list_versions(
    code: str, watchlists: WatchlistDep, user: RequireAnalyst
) -> dict[str, Any]:
    versions = await watchlists.versions(code)
    return {
        "code": code.upper(),
        "count": len(versions),
        "versions": [_version_out(row) for row in versions],
    }


@router.get("/versions/{version_id}/entries", summary="Names in one version, paged")
async def list_entries(
    version_id: str,
    watchlists: WatchlistDep,
    user: RequireAnalyst,
    search: Annotated[str | None, Query(max_length=120)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    entries, total = await watchlists.entries(version_id, limit=limit, offset=offset, search=search)
    return {
        "version_id": version_id,
        "total": total,
        "limit": limit,
        "offset": offset,
        "entries": [_entry_out(row) for row in entries],
    }


@router.get("/exemptions", summary="Discounted name matches")
async def list_exemptions(
    watchlists: WatchlistDep,
    user: RequireAnalyst,
    customer_id: Annotated[str | None, Query(max_length=64)] = None,
    active_only: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    rows = await watchlists.exemptions(customer_id=customer_id, active_only=active_only)
    return {"count": len(rows), "exemptions": [_exemption_out(row) for row in rows]}


# ══════════════════════════════════════════════════════════════════════
#  The name test
# ══════════════════════════════════════════════════════════════════════


@router.post("/screen", summary="Score a name against the live lists")
async def screen_name(
    payload: Annotated[NameTestRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """What the engine would find for this name, right now.

    Open to an analyst because it is the question an analyst asks while
    clearing a case: "is this the same person the list means?". It reads
    the same index and applies the same threshold the rule applies, so the
    answer here cannot disagree with the engine's.
    """
    candidates = await watchlists.screen_name(
        payload.name, as_of=payload.as_of, threshold=payload.threshold
    )
    return {
        "name": payload.name,
        "match_count": len(candidates),
        "matches": [candidate.as_evidence() for candidate in candidates],
    }


# ══════════════════════════════════════════════════════════════════════
#  Writes
# ══════════════════════════════════════════════════════════════════════


@router.post("", status_code=201, summary="Register a list (admin)")
async def create_watchlist(
    payload: Annotated[ListCreateRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireAdmin,
) -> dict[str, Any]:
    watchlist = await watchlists.create_list(
        actor=user,
        code=payload.code,
        name=payload.name,
        source=payload.source,
        description=payload.description,
    )
    return {"watchlist": _list_out(watchlist)}


@router.patch("/{code}/enabled", summary="Switch a list in or out of screening (compliance)")
async def set_enabled(
    code: str,
    payload: Annotated[EnabledRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    watchlist = await watchlists.set_list_enabled(
        actor=user, code=code, enabled=payload.enabled, reason=payload.reason
    )
    return {"watchlist": _list_out(watchlist)}


@router.post("/{code}/versions", status_code=201, summary="Upload a list version (admin)")
async def upload_version(
    code: str,
    watchlists: WatchlistDep,
    user: RequireAdmin,
    file: Annotated[UploadFile, File(description="CSV or XML export from the list publisher")],
    notes: Annotated[str, Form()] = "",
) -> dict[str, Any]:
    """Parse a file into a pending version and report the diff.

    Nothing screens as a result of this call. The response is what the
    person approving reads, and the removal count is the number they are
    being asked about.
    """
    payload = await file.read()
    outcome = await watchlists.upload_version(
        actor=user,
        code=code,
        payload=payload,
        filename=file.filename or "upload",
        notes=notes,
    )
    return _upload_out(outcome)


@router.post("/versions/{version_id}/activate", summary="Put a version into force (compliance)")
async def activate_version(
    version_id: str,
    watchlists: WatchlistDep,
    user: RequireComplianceOfficer,
    payload: Annotated[DecisionRequest, Body()] = DecisionRequest(),
) -> dict[str, Any]:
    version = await watchlists.activate_version(
        actor=user, version_id=version_id, reason=payload.reason
    )
    return {"version": _version_out(version)}


@router.post("/versions/{version_id}/reject", summary="Refuse a version (compliance)")
async def reject_version(
    version_id: str,
    payload: Annotated[DecisionRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    version = await watchlists.reject_version(
        actor=user, version_id=version_id, reason=payload.reason
    )
    return {"version": _version_out(version)}


@router.post("/exemptions", status_code=201, summary="Ask for a match to be discounted")
async def request_exemption(
    payload: Annotated[ExemptionRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Open to an analyst, because the analyst is who read the match.

    Routing the request through a supervisor would lose the reasoning
    that makes it reviewable, and the approval is a separate act anyway.
    """
    exemption = await watchlists.request_exemption(
        actor=user,
        customer_id=payload.customer_id,
        watchlist_code=payload.watchlist_code,
        entry_external_id=payload.entry_external_id,
        listed_name=payload.listed_name,
        reason=payload.reason,
        expires_at=payload.expires_at,
    )
    return {"exemption": _exemption_out(exemption)}


@router.post("/exemptions/{exemption_id}/approve", summary="Accept a discounted match (compliance)")
async def approve_exemption(
    exemption_id: str,
    watchlists: WatchlistDep,
    user: RequireComplianceOfficer,
    payload: Annotated[ExemptionDecision, Body()] = ExemptionDecision(),
) -> dict[str, Any]:
    exemption = await watchlists.approve_exemption(
        actor=user, exemption_id=exemption_id, expires_at=payload.expires_at
    )
    return {"exemption": _exemption_out(exemption)}


@router.post("/exemptions/{exemption_id}/revoke", summary="Put a customer back in scope")
async def revoke_exemption(
    exemption_id: str,
    payload: Annotated[RevokeRequest, Body()],
    watchlists: WatchlistDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    exemption = await watchlists.revoke_exemption(
        actor=user, exemption_id=exemption_id, reason=payload.reason
    )
    return {"exemption": _exemption_out(exemption)}
