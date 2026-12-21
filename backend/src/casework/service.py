"""The case file: what may be written, by whom, and what is recorded.

The decisions in this module, in the order they matter.

**Nothing is edited and nothing is deleted.** A note is retracted and a
document is withdrawn; in both cases the row stays, the reversal names a
person and a reason, and the original content of a note is still
readable. A compliance record that can be silently rewritten is worth
less than no record, because its existence implies a guarantee it does
not provide.

**Withdrawing a document destroys the bytes and keeps the record.** The
blob row is deleted, the metadata row — who uploaded it, what it was
called, its size and its digest — remains. That is the only erasure path
in the system, and it exists because an uploader can attach the wrong
customer's statement to a case and that must be fixable without
pretending it never happened.

**A download is an audited event.** Adding a document is recorded by every
system; *reading* one usually is not. The bytes of a customer's bank
statement leaving the application is the act with the most exposure
attached to it, so it writes an audit entry naming the reader, the
document and its digest.

**Writing is analyst work; reversing is not.** Any analyst may add a note
or a document to a case they are working. Retracting a note needs a
supervisor and withdrawing a document needs a compliance officer, because
both remove something from a record other people have already relied on.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from src.alerts.models import Alert
from src.audit.constants import AuditAction
from src.audit.service import AuditService
from src.auth.constants import UserRole
from src.auth.models import User
from src.casework.constants import (
    MAX_ATTACHMENTS_PER_CASE,
    MIN_REASON_LENGTH,
    AttachmentKind,
    NoteKind,
)
from src.casework.models import CaseAttachment, CaseNote
from src.casework.repository import CaseworkRepository
from src.casework.upload import accept_upload
from src.common.clock import utc_now
from src.config import Settings
from src.exceptions import AuthorizationError, ConflictError, NotFoundError, ValidationError
from src.observability import record_case_document, record_case_note

__all__ = ["CaseFile", "CaseworkService"]

#: Reading and writing a case file is the analyst's own work.
WRITE_ROLE = UserRole.ANALYST
#: Reversing a note needs the person who supervises the analyst.
RETRACT_ROLE = UserRole.SUPERVISOR
#: Destroying document bytes needs the officer accountable for the record.
WITHDRAW_ROLE = UserRole.COMPLIANCE_OFFICER


@dataclass(frozen=True, slots=True)
class CaseFile:
    """One case's human record, as the console reads it in a single call.

    Returned as one object rather than two endpoints because the console
    renders notes and documents as one timeline, and two requests for one
    view is two chances to show half of it.
    """

    alert_id: str
    notes: tuple[CaseNote, ...]
    attachments: tuple[CaseAttachment, ...]


class CaseworkService:
    """Case notes and case attachments."""

    def __init__(self, session: AsyncSession, settings: Settings, audit: AuditService) -> None:
        self._session = session
        self._settings = settings
        self._audit = audit
        self._repo = CaseworkRepository(session)

    # ── Reading ──────────────────────────────────────────────────────

    async def case_file(self, alert_id: str) -> CaseFile:
        """Everything held against one case, bytes excluded."""
        await self._require_alert(alert_id)
        return CaseFile(
            alert_id=alert_id,
            notes=tuple(await self._repo.notes(alert_id)),
            attachments=tuple(await self._repo.attachments(alert_id)),
        )

    # ── Notes ────────────────────────────────────────────────────────

    async def add_note(self, *, alert_id: str, actor: User, kind: NoteKind, body: str) -> CaseNote:
        """Append one entry to a case's record."""
        self._require(actor, WRITE_ROLE, "add a case note")
        await self._require_alert(alert_id)

        note = CaseNote(alert_id=alert_id, author_id=actor.id, kind=kind, body=body.strip())
        self._repo.add_note(note)
        await self._session.flush()

        await self._audit.record(
            action=AuditAction.CASE_NOTE_ADDED,
            entity_type="case_note",
            entity_id=note.id,
            actor_id=actor.id,
            payload={
                "alert_id": alert_id,
                "kind": kind.value,
                # The length, never the text. The note is already stored
                # and readable through the case; copying it into the audit
                # chain would duplicate customer detail into a table whose
                # whole point is that it is never amended.
                "body_length": len(note.body),
            },
        )
        record_case_note(kind=kind.value)
        await self._session.commit()
        await self._session.refresh(note)
        return note

    async def retract_note(self, *, note_id: str, actor: User, reason: str) -> CaseNote:
        """Reverse a note without erasing it."""
        self._require(actor, RETRACT_ROLE, "retract a case note")
        self._require_reason(reason, "Retracting a case note")

        note = await self._repo.note(note_id)
        if note is None:
            raise NotFoundError("case note", note_id)
        if note.retracted_at is not None:
            raise ConflictError("That note has already been retracted.")

        note.retracted_at = utc_now()
        note.retracted_by = actor.id
        note.retraction_reason = reason.strip()

        await self._audit.record(
            action=AuditAction.CASE_NOTE_RETRACTED,
            entity_type="case_note",
            entity_id=note.id,
            actor_id=actor.id,
            payload={"alert_id": note.alert_id, "reason": note.retraction_reason},
        )
        await self._session.commit()
        await self._session.refresh(note)
        return note

    # ── Attachments ──────────────────────────────────────────────────

    async def add_attachment(
        self,
        *,
        alert_id: str,
        actor: User,
        kind: AttachmentKind,
        filename: str,
        content_type: str,
        content: bytes,
        description: str = "",
    ) -> CaseAttachment:
        """Validate a file and store it against the case.

        Every rejection happens before the insert, so a refused upload
        leaves nothing behind — not a metadata row, not a partial blob,
        and not a gap in the sequence of document ids.
        """
        self._require(actor, WRITE_ROLE, "attach a document to a case")
        await self._require_alert(alert_id)

        accepted = accept_upload(
            filename=filename,
            content_type=content_type,
            content=content,
            max_bytes=self._settings.case_attachment_max_bytes,
        )

        held = await self._repo.live_attachment_count(alert_id)
        if held >= MAX_ATTACHMENTS_PER_CASE:
            raise ConflictError(
                f"This case already holds the maximum of {MAX_ATTACHMENTS_PER_CASE} documents. "
                "Withdraw one before attaching another."
            )
        if await self._repo.digest_exists(alert_id, accepted.content_sha256):
            raise ConflictError("That exact document is already attached to this case.")

        attachment = CaseAttachment(
            alert_id=alert_id,
            uploaded_by=actor.id,
            kind=kind,
            filename=accepted.filename,
            content_type=accepted.content_type,
            byte_size=accepted.byte_size,
            content_sha256=accepted.content_sha256,
            description=description.strip(),
        )
        self._repo.add_attachment(attachment, accepted.content)
        await self._session.flush()

        await self._audit.record(
            action=AuditAction.CASE_ATTACHMENT_ADDED,
            entity_type="case_attachment",
            entity_id=attachment.id,
            actor_id=actor.id,
            payload={
                "alert_id": alert_id,
                "kind": kind.value,
                "filename": accepted.filename,
                "content_type": accepted.content_type,
                "byte_size": accepted.byte_size,
                "content_sha256": accepted.content_sha256,
            },
        )
        record_case_document(action="added")
        await self._session.commit()
        await self._session.refresh(attachment)
        return attachment

    async def download(self, *, attachment_id: str, actor: User) -> tuple[CaseAttachment, bytes]:
        """The stored bytes, their digest re-checked, the read recorded."""
        self._require(actor, WRITE_ROLE, "download a case document")

        attachment = await self._require_attachment(attachment_id)
        if attachment.withdrawn_at is not None:
            raise ConflictError("That document was withdrawn and its content is no longer held.")

        content = await self._repo.content(attachment_id)
        if content is None:
            # Metadata without bytes and no withdrawal recorded: the one
            # inconsistency this schema can still express, and it is a
            # storage fault rather than a user error.
            raise ConflictError("The stored content for that document is missing.")

        actual = hashlib.sha256(content).hexdigest()
        if actual != attachment.content_sha256:
            # Verified on every read, not only on a verification pass: a
            # corrupted document that reaches a filing is worse than a
            # download that fails with a reason.
            raise ConflictError(
                "The stored content does not match its recorded checksum and was not served."
            )

        await self._audit.record(
            action=AuditAction.CASE_ATTACHMENT_DOWNLOADED,
            entity_type="case_attachment",
            entity_id=attachment.id,
            actor_id=actor.id,
            payload={
                "alert_id": attachment.alert_id,
                "filename": attachment.filename,
                "content_sha256": attachment.content_sha256,
            },
        )
        record_case_document(action="downloaded")
        await self._session.commit()
        return attachment, content

    async def withdraw(self, *, attachment_id: str, actor: User, reason: str) -> CaseAttachment:
        """Destroy a document's bytes and keep its record."""
        self._require(actor, WITHDRAW_ROLE, "withdraw a case document")
        self._require_reason(reason, "Withdrawing a case document")

        attachment = await self._require_attachment(attachment_id)
        if attachment.withdrawn_at is not None:
            raise ConflictError("That document has already been withdrawn.")

        await self._repo.discard_content(attachment_id)
        attachment.withdrawn_at = utc_now()
        attachment.withdrawn_by = actor.id
        attachment.withdrawal_reason = reason.strip()

        await self._audit.record(
            action=AuditAction.CASE_ATTACHMENT_WITHDRAWN,
            entity_type="case_attachment",
            entity_id=attachment.id,
            actor_id=actor.id,
            payload={
                "alert_id": attachment.alert_id,
                "filename": attachment.filename,
                # Kept in the audit entry precisely because the bytes are
                # gone: the digest is the only remaining way to say which
                # document this was.
                "content_sha256": attachment.content_sha256,
                "reason": attachment.withdrawal_reason,
            },
        )
        record_case_document(action="withdrawn")
        await self._session.commit()
        await self._session.refresh(attachment)
        return attachment

    # ── Helpers ──────────────────────────────────────────────────────

    async def _require_alert(self, alert_id: str) -> Alert:
        """A case file hangs off a case, so the case must exist.

        Checked before anything is written, so a typo in an alert id gets
        a 404 rather than a foreign-key violation rendered as a 500.
        """
        alert = await self._session.get(Alert, alert_id)
        if alert is None:
            raise NotFoundError("alert", alert_id)
        return alert

    async def _require_attachment(self, attachment_id: str) -> CaseAttachment:
        attachment = await self._repo.attachment(attachment_id)
        if attachment is None:
            raise NotFoundError("case attachment", attachment_id)
        return attachment

    @staticmethod
    def _require(actor: User, role: UserRole, what: str) -> None:
        if not actor.role.at_least(role):
            raise AuthorizationError(f"Only a {role.value} or above may {what}.")

    @staticmethod
    def _require_reason(reason: str, what: str) -> None:
        if len(reason.strip()) < MIN_REASON_LENGTH:
            raise ValidationError(
                f"{what} needs a stated reason of at least {MIN_REASON_LENGTH} characters."
            )
