"""Case file endpoints.

Mounted under ``/cases``. Seven operations:

``GET /cases/kinds``
    The note and document vocabularies with their labels, so the console
    renders its selects from the server's list rather than from a copy
    that drifts out of step with the database enum.

``GET /cases/{alert_id}``
    One case's whole record — notes and document metadata — in a single
    call, because the console renders them as one timeline.

``POST /cases/{alert_id}/notes``
    Append a note. ``analyst``.

``POST /cases/notes/{note_id}/retract``
    Reverse a note, keeping its text. ``supervisor``.

``POST /cases/{alert_id}/attachments``
    Attach a document, as ``multipart/form-data``. ``analyst``.

``GET /cases/attachments/{attachment_id}/content``
    Download the bytes. ``analyst``, and the read is audited.

``POST /cases/attachments/{attachment_id}/withdraw``
    Destroy the bytes, keep the record. ``compliance_officer``.

Why a download is not served as its stored content type
-------------------------------------------------------
The response sets ``application/octet-stream``, an attachment
disposition and ``X-Content-Type-Options: nosniff`` — never the type the
file was uploaded as. Serving a user-supplied document back under a type
a browser will render, on the application's own origin, is how a document
store becomes stored cross-site scripting: the uploaded file executes
with the console's session. The stored content type is still reported in
the metadata, so a client that wants to preview a PDF can decide to, with
the knowledge that it is deciding.

Why the upload is ``multipart/form-data``
-----------------------------------------
The same reason the watchlist upload is: a base64 field in a JSON body
inflates the payload by a third in transit and makes the browser's own
file picker useless.
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import quote

from fastapi import APIRouter, Body, File, Form, Response, UploadFile, status
from pydantic import Field

from src.auth.dependencies import RequireAnalyst, RequireComplianceOfficer, RequireSupervisor
from src.casework.constants import (
    ALLOWED_CONTENT_TYPES,
    ATTACHMENT_DISPOSITION,
    MAX_ATTACHMENTS_PER_CASE,
    MAX_NOTE_LENGTH,
    MIN_NOTE_LENGTH,
    MIN_REASON_LENGTH,
    NOSNIFF_HEADER,
    AttachmentKind,
    NoteKind,
)
from src.casework.dependencies import CaseworkDep
from src.casework.models import CaseAttachment, CaseNote
from src.casework.service import CaseFile
from src.common.schemas.base import Schema

router = APIRouter(prefix="/cases", tags=["cases"])


# ══════════════════════════════════════════════════════════════════════
#  Payloads
# ══════════════════════════════════════════════════════════════════════


class NoteRequest(Schema):
    """A new case note.

    The length bounds are stated here *and* enforced by a database CHECK.
    Two places on purpose: Pydantic gives the analyst a field-level error
    before a round trip, and the constraint catches an insert that did not
    come through this endpoint.
    """

    kind: NoteKind
    body: str = Field(min_length=MIN_NOTE_LENGTH, max_length=MAX_NOTE_LENGTH)


class ReasonRequest(Schema):
    """The stated reason a record is being reversed."""

    reason: str = Field(min_length=MIN_REASON_LENGTH, max_length=500)


# ══════════════════════════════════════════════════════════════════════
#  Serialisation
# ══════════════════════════════════════════════════════════════════════


def _note_out(note: CaseNote) -> dict[str, Any]:
    return {
        "id": note.id,
        "alert_id": note.alert_id,
        "kind": note.kind.value,
        "kind_label": note.kind.label,
        "body": note.body,
        "author_id": note.author_id,
        "created_at": note.created_at,
        "retracted_at": note.retracted_at,
        "retracted_by": note.retracted_by,
        "retraction_reason": note.retraction_reason,
    }


def _attachment_out(attachment: CaseAttachment) -> dict[str, Any]:
    """Document metadata. The bytes are a separate route by design."""
    return {
        "id": attachment.id,
        "alert_id": attachment.alert_id,
        "kind": attachment.kind.value,
        "kind_label": attachment.kind.label,
        "filename": attachment.filename,
        "content_type": attachment.content_type,
        "byte_size": attachment.byte_size,
        "content_sha256": attachment.content_sha256,
        "description": attachment.description,
        "uploaded_by": attachment.uploaded_by,
        "created_at": attachment.created_at,
        "withdrawn_at": attachment.withdrawn_at,
        "withdrawn_by": attachment.withdrawn_by,
        "withdrawal_reason": attachment.withdrawal_reason,
    }


def _case_out(case: CaseFile) -> dict[str, Any]:
    live = [item for item in case.attachments if item.withdrawn_at is None]
    return {
        "alert_id": case.alert_id,
        "notes": [_note_out(note) for note in case.notes],
        "attachments": [_attachment_out(item) for item in case.attachments],
        # Computed here rather than in the browser: the per-case ceiling
        # is a server rule, and a client that counts rows itself would
        # have to know that withdrawn documents do not occupy a slot.
        "attachments_held": len(live),
        "attachments_limit": MAX_ATTACHMENTS_PER_CASE,
        "stored_bytes": sum(item.byte_size for item in live),
    }


# ══════════════════════════════════════════════════════════════════════
#  Vocabulary
# ══════════════════════════════════════════════════════════════════════


@router.get("/kinds", summary="Note and document vocabularies")
async def read_kinds(_: RequireAnalyst) -> dict[str, Any]:
    """What the selects in the console are built from.

    Served rather than duplicated in the frontend because these are
    PostgreSQL enums: a value the console offers that the database does
    not accept is a 500 at submit time, and a value the database accepts
    that the console never offers is a feature nobody can reach.
    """
    return {
        "note_kinds": [{"value": kind.value, "label": kind.label} for kind in NoteKind],
        "attachment_kinds": [{"value": kind.value, "label": kind.label} for kind in AttachmentKind],
        "accepted_content_types": sorted(ALLOWED_CONTENT_TYPES),
        "accepted_extensions": sorted(
            {suffix for suffixes in ALLOWED_CONTENT_TYPES.values() for suffix in suffixes}
        ),
        "max_attachments": MAX_ATTACHMENTS_PER_CASE,
    }


# ══════════════════════════════════════════════════════════════════════
#  The case file
# ══════════════════════════════════════════════════════════════════════


@router.get("/{alert_id}", summary="One case's notes and documents")
async def read_case(alert_id: str, cases: CaseworkDep, _: RequireAnalyst) -> dict[str, Any]:
    return _case_out(await cases.case_file(alert_id))


@router.post("/{alert_id}/notes", status_code=status.HTTP_201_CREATED, summary="Add a note")
async def add_note(
    alert_id: str, payload: NoteRequest, cases: CaseworkDep, user: RequireAnalyst
) -> dict[str, Any]:
    note = await cases.add_note(alert_id=alert_id, actor=user, kind=payload.kind, body=payload.body)
    return {"note": _note_out(note)}


@router.post("/notes/{note_id}/retract", summary="Retract a note (supervisor)")
async def retract_note(
    note_id: str, payload: ReasonRequest, cases: CaseworkDep, user: RequireSupervisor
) -> dict[str, Any]:
    """The text stays. What changes is that it is marked as withdrawn."""
    note = await cases.retract_note(note_id=note_id, actor=user, reason=payload.reason)
    return {"note": _note_out(note)}


# ══════════════════════════════════════════════════════════════════════
#  Documents
# ══════════════════════════════════════════════════════════════════════


@router.post(
    "/{alert_id}/attachments",
    status_code=status.HTTP_201_CREATED,
    summary="Attach a document",
)
async def add_attachment(
    alert_id: str,
    cases: CaseworkDep,
    user: RequireAnalyst,
    file: Annotated[UploadFile, File(description="PDF, PNG, JPEG, CSV or plain text")],
    kind: Annotated[AttachmentKind, Form()] = AttachmentKind.OTHER,
    description: Annotated[str, Form(max_length=500)] = "",
) -> dict[str, Any]:
    """Store one document against the case.

    The file is read into memory once and validated before anything is
    written: size, name, declared type, extension and the file's own
    leading bytes all have to agree. Nothing is ever written to disk —
    a copy of a customer's statement on a container's filesystem is a copy
    nobody is retaining, backing up or deleting on purpose.
    """
    attachment = await cases.add_attachment(
        alert_id=alert_id,
        actor=user,
        kind=kind,
        filename=file.filename or "",
        content_type=file.content_type or "",
        content=await file.read(),
        description=description,
    )
    return {"attachment": _attachment_out(attachment)}


@router.get("/attachments/{attachment_id}/content", summary="Download a document")
async def download_attachment(
    attachment_id: str, cases: CaseworkDep, user: RequireAnalyst
) -> Response:
    """The bytes, with the headers that make serving them safe.

    ``application/octet-stream`` and ``nosniff`` together mean the browser
    saves the file instead of trying to render it. The digest travels in a
    header so a recipient can check it against the audit entry written by
    this same call.
    """
    attachment, content = await cases.download(attachment_id=attachment_id, actor=user)
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            ATTACHMENT_DISPOSITION: _disposition(attachment.filename),
            NOSNIFF_HEADER: "nosniff",
            "X-Content-SHA256": attachment.content_sha256,
        },
    )


@router.post("/attachments/{attachment_id}/withdraw", summary="Withdraw a document (compliance)")
async def withdraw_attachment(
    attachment_id: str,
    cases: CaseworkDep,
    user: RequireComplianceOfficer,
    payload: Annotated[ReasonRequest, Body()],
) -> dict[str, Any]:
    """Destroy the bytes. The row, and who destroyed them, remain."""
    attachment = await cases.withdraw(
        attachment_id=attachment_id, actor=user, reason=payload.reason
    )
    return {"attachment": _attachment_out(attachment)}


def _disposition(filename: str) -> str:
    """``attachment; filename*=UTF-8''statement.pdf``.

    RFC 5987 encoding for the name, because a filename is user input that
    may contain non-ASCII characters, and the unencoded form of the header
    cannot carry them. The quoted ASCII form is sent alongside it for
    clients that predate the extended parameter.
    """
    ascii_fallback = filename.encode("ascii", "replace").decode("ascii").replace('"', "")
    return f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(filename)}"
