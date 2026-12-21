"""Filing and export endpoints.

Two groups under one router. ``/filings`` is the lifecycle an analyst and
a compliance officer work through; ``/filings/templates`` is the
administration of what the documents look like.

Role floors, stated once
------------------------
Reading filings and exporting one is ``analyst``: the analyst drafted it
and has to be able to read back what the institution is sending.
Approving, rejecting and recording a submission are
``compliance_officer`` or above, and the service refuses the drafter as
the approver with a ``CHECK`` constraint refusing it again. Authoring and
previewing templates is ``admin``; putting one in force needs a
compliance officer who did not author it.

Why a download is its own endpoint and its own audit action
-----------------------------------------------------------
``POST /filings/{id}/export`` produces the artefact and returns its
metadata; ``GET /filings/{id}/export/{format}`` streams the bytes. They
are separate because "who produced this document" and "who took a copy of
it" are different questions, and only the second one answers where a
leaked filing came from. The listing endpoint deliberately returns no
bytes at all.

Why the preview takes the body rather than a version id
-------------------------------------------------------
An author previews a template *before* storing it. Taking the body means
the preview answers the question actually being asked — "what would this
produce?" — rather than requiring a pending version to exist for every
experiment, which would fill the version history with drafts nobody
approved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import Field

from src.alerts.constants import AcknowledgementState, FilingStatus, FilingType
from src.alerts.filing_models import Filing, FilingAcknowledgement
from src.auth.dependencies import RequireAdmin, RequireAnalyst, RequireComplianceOfficer
from src.common.schemas.base import Schema
from src.constants import (
    CONTENT_DISPOSITION_HEADER,
    CONTENT_SHA256_HEADER,
    PREVIEW_SAMPLE_HEADER,
    PREVIEW_SUBSTITUTIONS_HEADER,
)
from src.filing.constants import ExportFormat
from src.filing.dependencies import AcknowledgementDep, FilingDep
from src.filing.fields import FieldScope, catalogue_for
from src.filing.models import FilingExport, FilingTemplate, FilingTemplateVersion
from src.filing.template import LITERAL_SOURCE, TemplateBody

router = APIRouter(prefix="/filings", tags=["filings"])


# ══════════════════════════════════════════════════════════════════════
#  Payloads
# ══════════════════════════════════════════════════════════════════════


class DraftRequest(Schema):
    alert_id: str
    filing_type: FilingType
    #: The analyst's own narrative. Left empty, the alert's most recent
    #: narrative is copied — including a template fallback, which is built
    #: from the rule evidence and is a legitimate thing to file on.
    narrative_text: str = ""


class DecisionRequest(Schema):
    reason: str = ""


class RejectRequest(Schema):
    reason: str


class SubmitRequest(Schema):
    #: Recorded when the regulator's intake returns one immediately. Most
    #: channels return it later, which is why it is optional here.
    regulator_ack_ref: str = ""


class TemplateCreateRequest(Schema):
    code: str
    name: str
    filing_type: FilingType
    export_format: ExportFormat
    description: str = ""


class TemplateEnabledRequest(Schema):
    enabled: bool
    #: Required and stored on the audit entry. A template that stopped
    #: producing documents is a question somebody will ask about.
    reason: str


class VersionRequest(Schema):
    body: TemplateBody
    notes: str = ""


class PreviewRequest(Schema):
    body: TemplateBody
    export_format: ExportFormat
    #: Preview against a real filing when given. Omitted, the built-in
    #: fictional sample is used, so a fresh deployment can preview a
    #: template before any filing exists.
    filing_id: str | None = None


# ══════════════════════════════════════════════════════════════════════
#  Serialisation
# ══════════════════════════════════════════════════════════════════════


class AcknowledgementRequest(Schema):
    """One response from the regulator.

    ``received_at`` is **their** date, supplied by whoever logs it, and is
    required rather than defaulted to now: a letter dated the 3rd that
    reaches the console on the 9th was received on the 3rd, and measuring
    the deadline against the logging date would flatter every late reply.
    """

    state: AcknowledgementState
    received_at: datetime
    #: Required by the service for an acknowledgement or a rejection, and
    #: by a CHECK constraint behind it. Optional for a query, which often
    #: arrives as a phone call with no reference of its own.
    reference: str = Field(default="", max_length=64)
    note: str = Field(default="", max_length=2000)


def _filing_out(filing: Filing) -> dict[str, Any]:
    return {
        "id": filing.id,
        "filing_ref": filing.filing_ref,
        "alert_id": filing.alert_id,
        "filing_type": filing.filing_type.value,
        "status": filing.status.value,
        "narrative_text": filing.narrative_text,
        "evidence_hash": filing.evidence_hash,
        "narrative_id": filing.narrative_id,
        "drafted_by": filing.drafted_by,
        "drafted_at": filing.drafted_at.isoformat(),
        "approved_by": filing.approved_by,
        "approved_at": filing.approved_at.isoformat() if filing.approved_at else None,
        "submitted_at": filing.submitted_at.isoformat() if filing.submitted_at else None,
        "regulator_ack_ref": filing.regulator_ack_ref,
        "rejection_reason": filing.rejection_reason,
        "is_submittable": filing.is_submittable,
        # The regulator's side. ``ack_state`` is null on everything that
        # has not been sent, which is how the console tells "not yet
        # submitted" from "sent and waiting".
        "ack_state": filing.ack_state.value if filing.ack_state else None,
        "ack_state_label": filing.ack_state.label if filing.ack_state else None,
        "ack_due_at": filing.ack_due_at.isoformat() if filing.ack_due_at else None,
        "acknowledged_at": (filing.acknowledged_at.isoformat() if filing.acknowledged_at else None),
        "is_outstanding": filing.is_outstanding,
        "created_at": filing.created_at.isoformat(),
        "updated_at": filing.updated_at.isoformat(),
    }


def _ack_out(row: FilingAcknowledgement) -> dict[str, Any]:
    """One logged response. Both timestamps, deliberately.

    ``received_at`` is the regulator's and ``recorded_at`` is ours, and
    the gap between them is itself worth seeing: a response logged three
    weeks after it arrived is a control weakness of a different kind.
    """
    return {
        "id": row.id,
        "filing_id": row.filing_id,
        "state": row.state.value,
        "state_label": row.state.label,
        "reference": row.reference,
        "note": row.note,
        "received_at": row.received_at.isoformat(),
        "recorded_at": row.recorded_at.isoformat(),
        "recorded_by": row.recorded_by,
    }


def _template_out(template: FilingTemplate) -> dict[str, Any]:
    return {
        "id": template.id,
        "code": template.code,
        "name": template.name,
        "description": template.description,
        "filing_type": template.filing_type.value,
        "export_format": template.export_format.value,
        "is_enabled": template.is_enabled,
        "current_version": template.current_version,
        "created_at": template.created_at.isoformat(),
        "updated_at": template.updated_at.isoformat(),
    }


def _version_out(version: FilingTemplateVersion) -> dict[str, Any]:
    return {
        "id": version.id,
        "template_id": version.template_id,
        "version": version.version,
        "status": version.status.value,
        "body": version.body,
        "checksum": version.checksum,
        "notes": version.notes,
        "authored_by": version.authored_by,
        "activated_by": version.activated_by,
        "decided_at": version.decided_at.isoformat() if version.decided_at else None,
        "decision_reason": version.decision_reason,
        "valid_from": version.valid_from.isoformat() if version.valid_from else None,
        "valid_to": version.valid_to.isoformat() if version.valid_to else None,
        "created_at": version.created_at.isoformat(),
    }


def _export_out(export: FilingExport) -> dict[str, Any]:
    """An artefact's metadata. Never its bytes — those have their own route."""
    return {
        "id": export.id,
        "filing_id": export.filing_id,
        "template_version_id": export.template_version_id,
        "export_format": export.export_format.value,
        "byte_size": export.byte_size,
        "content_sha256": export.content_sha256,
        "substitutions": list(export.substitutions),
        "rendered_by": export.rendered_by,
        "rendered_at": export.rendered_at.isoformat(),
    }


def _disposition(filing_ref: str, export_format: ExportFormat) -> str:
    """A filename a compliance team can file without renaming it.

    ``attachment`` rather than ``inline`` for every format: a PDF opening
    in a browser tab is convenient and also how a regulatory document ends
    up in a shared browser session nobody signed out of.
    """
    return f'attachment; filename="{filing_ref}.{export_format.value}"'


# ══════════════════════════════════════════════════════════════════════
#  The field catalogue — what a template may reach
# ══════════════════════════════════════════════════════════════════════


@router.get("/fields", summary="Every field a template may use")
async def list_fields(user: RequireAnalyst) -> dict[str, Any]:
    """The catalogue, so the editor can offer it rather than guess.

    Served from the code that resolves the fields, so the editor's list
    and the renderer's capability cannot drift apart — the same reason
    ``GET /rules`` is generated from the rule objects.
    """

    def describe(scope: FieldScope) -> list[dict[str, Any]]:
        return [
            {
                "key": source.key,
                "label": source.label,
                "scope": source.scope.value,
                "value_type": source.value_type.value,
                "help_text": source.help_text,
            }
            for source in catalogue_for(scope)
        ]

    return {
        "literal_source": LITERAL_SOURCE,
        "report_fields": describe(FieldScope.REPORT),
        "transaction_fields": describe(FieldScope.TRANSACTION),
    }


# ══════════════════════════════════════════════════════════════════════
#  Templates
# ══════════════════════════════════════════════════════════════════════


@router.get("/templates", summary="Every export template")
async def list_templates(
    filings: FilingDep,
    user: RequireAnalyst,
    enabled_only: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    rows = await filings.templates(enabled_only=enabled_only)
    return {"count": len(rows), "templates": [_template_out(row) for row in rows]}


@router.post("/templates", status_code=201, summary="Register an export template")
async def create_template(
    payload: TemplateCreateRequest, filings: FilingDep, user: RequireAdmin
) -> dict[str, Any]:
    template = await filings.create_template(
        code=payload.code,
        name=payload.name,
        filing_type=payload.filing_type,
        export_format=payload.export_format,
        description=payload.description,
        actor=user,
    )
    return {"template": _template_out(template)}


@router.patch("/templates/{code}/enabled", summary="Put a template in or out of use")
async def set_template_enabled(
    code: str,
    payload: TemplateEnabledRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    template = await filings.set_template_enabled(
        code=code, enabled=payload.enabled, reason=payload.reason, actor=user
    )
    return {"template": _template_out(template)}


@router.get("/templates/{code}/versions", summary="Every version of one template")
async def list_versions(code: str, filings: FilingDep, user: RequireAnalyst) -> dict[str, Any]:
    template, versions = await filings.versions(code)
    return {
        "template": _template_out(template),
        "count": len(versions),
        "versions": [_version_out(row) for row in versions],
    }


@router.post("/templates/{code}/versions", status_code=201, summary="Author a new version")
async def author_version(
    code: str, payload: VersionRequest, filings: FilingDep, user: RequireAdmin
) -> dict[str, Any]:
    version = await filings.author_version(
        code=code, body=payload.body, notes=payload.notes, actor=user
    )
    return {"version": _version_out(version)}


@router.post("/templates/versions/{version_id}/activate", summary="Put a version in force")
async def activate_version(
    version_id: str,
    payload: DecisionRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    version = await filings.activate_version(
        version_id=version_id, actor=user, reason=payload.reason
    )
    return {"version": _version_out(version)}


@router.post("/templates/versions/{version_id}/reject", summary="Refuse a pending version")
async def reject_version(
    version_id: str,
    payload: RejectRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    version = await filings.reject_version(version_id=version_id, actor=user, reason=payload.reason)
    return {"version": _version_out(version)}


@router.post("/templates/preview", summary="Render a template without storing it")
async def preview_template(
    payload: PreviewRequest, filings: FilingDep, user: RequireAdmin
) -> Response:
    """The rendered document itself, as bytes.

    Returned as the document rather than as JSON carrying a base64 string:
    the browser can then show a PDF in an object element and the XML as
    text, and nothing has to agree about an encoding. The two headers
    below carry what JSON would otherwise have had to.
    """
    outcome = await filings.preview(
        body=payload.body,
        export_format=payload.export_format,
        actor=user,
        filing_id=payload.filing_id,
    )
    return Response(
        content=outcome.content,
        media_type=outcome.media_type,
        headers={
            # Read by the editor to warn that a correct-looking preview
            # was produced from fictional data.
            PREVIEW_SAMPLE_HEADER: "true" if outcome.used_sample else "false",
            PREVIEW_SUBSTITUTIONS_HEADER: ",".join(outcome.substitutions),
        },
    )


# ══════════════════════════════════════════════════════════════════════
#  The filing lifecycle
# ══════════════════════════════════════════════════════════════════════


@router.get("", summary="Filings, newest first")
async def list_filings(
    filings: FilingDep,
    user: RequireAnalyst,
    status: Annotated[FilingStatus | None, Query()] = None,
    filing_type: Annotated[FilingType | None, Query()] = None,
    alert_id: Annotated[str | None, Query(max_length=36)] = None,
    awaiting_my_approval: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    rows, total = await filings.filings(
        status=status,
        filing_type=filing_type,
        alert_id=alert_id,
        awaiting_me=user.id if awaiting_my_approval else None,
        limit=limit,
        offset=offset,
    )
    return {
        "total": total,
        "limit": limit,
        "offset": offset,
        "filings": [_filing_out(row) for row in rows],
    }


# ══════════════════════════════════════════════════════════════════════
#  Regulator acknowledgement
# ══════════════════════════════════════════════════════════════════════
#
# The outstanding route is declared **before** ``/{filing_id}``, and that
# ordering is load-bearing: FastAPI matches in declaration order, so a
# literal path registered after a parameterised one of the same shape is
# unreachable — the request arrives at ``get_filing`` with
# ``filing_id="outstanding"`` and answers 404.


@router.get("/outstanding", summary="Filings sent and not answered")
async def outstanding_filings(
    acks: AcknowledgementDep,
    user: RequireAnalyst,
    overdue_only: Annotated[bool, Query()] = False,
) -> dict[str, Any]:
    """What has been reported to the regulator and not answered.

    The question this feature exists for, and the one a submission-only
    workflow cannot answer: a filing that was sent and ignored looks
    exactly like a filing that was sent and accepted.
    """
    rows = await acks.outstanding(user, overdue_only=overdue_only)
    return {
        "total": len(rows),
        "overdue": sum(1 for row in rows if row.overdue),
        "filings": [
            {
                "filing": _filing_out(row.filing),
                "days_waiting": row.days_waiting,
                "overdue": row.overdue,
            }
            for row in rows
        ],
    }


@router.get("/{filing_id}", summary="One filing")
async def get_filing(filing_id: str, filings: FilingDep, user: RequireAnalyst) -> dict[str, Any]:
    filing = await filings.get(filing_id)
    exports = await filings.exports_for(filing_id)
    return {
        "filing": _filing_out(filing),
        "exports": [_export_out(row) for row in exports],
    }


@router.post("", status_code=201, summary="Draft a filing on an alert")
async def draft_filing(
    payload: DraftRequest, filings: FilingDep, user: RequireAnalyst
) -> dict[str, Any]:
    outcome = await filings.draft(
        alert_id=payload.alert_id,
        filing_type=payload.filing_type,
        actor=user,
        narrative_text=payload.narrative_text,
    )
    return {
        "filing": _filing_out(outcome.filing),
        "narrative_from_model": outcome.narrative_from_model,
    }


@router.post("/{filing_id}/submit-for-approval", summary="Hand a draft to a second person")
async def submit_for_approval(
    filing_id: str, filings: FilingDep, user: RequireAnalyst
) -> dict[str, Any]:
    filing = await filings.submit_for_approval(filing_id=filing_id, actor=user)
    return {"filing": _filing_out(filing)}


@router.post("/{filing_id}/approve", summary="Approve a filing")
async def approve_filing(
    filing_id: str,
    payload: DecisionRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    filing = await filings.approve(filing_id=filing_id, actor=user, reason=payload.reason)
    return {"filing": _filing_out(filing)}


@router.post("/{filing_id}/reject", summary="Send a filing back")
async def reject_filing(
    filing_id: str,
    payload: RejectRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    filing = await filings.reject(filing_id=filing_id, actor=user, reason=payload.reason)
    return {"filing": _filing_out(filing)}


@router.post("/{filing_id}/submitted", summary="Record that a filing was transmitted")
async def mark_submitted(
    filing_id: str,
    payload: SubmitRequest,
    filings: FilingDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    filing = await filings.mark_submitted(
        filing_id=filing_id, actor=user, regulator_ack_ref=payload.regulator_ack_ref
    )
    return {"filing": _filing_out(filing)}


# ══════════════════════════════════════════════════════════════════════
#  Export
# ══════════════════════════════════════════════════════════════════════


@router.post("/{filing_id}/export/{export_format}", summary="Produce the document")
async def export_filing(
    filing_id: str,
    export_format: ExportFormat,
    filings: FilingDep,
    user: RequireAnalyst,
) -> dict[str, Any]:
    """Render and store the document, or return the one already stored.

    Returns metadata, not bytes. A client that wants the file follows up
    with the download route, which records that it did.
    """
    export = await filings.export(filing_id=filing_id, export_format=export_format, actor=user)
    return {"export": _export_out(export)}


@router.get("/{filing_id}/export/{export_format}", summary="Download the document")
async def download_filing(
    filing_id: str,
    export_format: ExportFormat,
    filings: FilingDep,
    user: RequireAnalyst,
) -> Response:
    export = await filings.download(filing_id=filing_id, export_format=export_format, actor=user)
    filing = await filings.get(filing_id)
    return Response(
        content=export.content,
        media_type=export_format.media_type,
        headers={
            CONTENT_DISPOSITION_HEADER: _disposition(filing.filing_ref, export_format),
            # The checksum travels with the document, so a recipient can
            # check it against the audit entry without a second request.
            # Both headers are listed in the CORS `expose_headers`, or the
            # browser would hide them from the console that reads them.
            CONTENT_SHA256_HEADER: export.content_sha256,
        },
    )


# ── Acknowledgement thread ────────────────────────────────────────────


@router.get("/{filing_id}/acknowledgements", summary="What the regulator has said")
async def read_acknowledgements(
    filing_id: str, acks: AcknowledgementDep, user: RequireAnalyst
) -> dict[str, Any]:
    rows = await acks.thread(filing_id, user)
    return {"acknowledgements": [_ack_out(row) for row in rows]}


@router.post(
    "/{filing_id}/acknowledgements",
    status_code=201,
    summary="Record a regulator response (compliance)",
)
async def record_acknowledgement(
    filing_id: str,
    payload: AcknowledgementRequest,
    acks: AcknowledgementDep,
    user: RequireComplianceOfficer,
) -> dict[str, Any]:
    """Log what came back, with the regulator's own date.

    Append-only: a correction is a further response, because that is what
    the regulator sends. Nothing here changes the filing's ``status`` — a
    refused filing was still submitted, and saying otherwise would lose
    the fact that it reached them.
    """
    row = await acks.record(
        filing_id=filing_id,
        actor=user,
        state=payload.state,
        received_at=payload.received_at,
        reference=payload.reference,
        note=payload.note,
    )
    return {"acknowledgement": _ack_out(row)}
