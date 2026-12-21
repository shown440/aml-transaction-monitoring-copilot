"""Every database access the case file makes.

Two reads carry the design.

**Listing a case file never touches a byte of document content.** The
blob lives in its own table and is never joined in. The only query that
reads ``case_attachment_blobs`` is the download, and it reads exactly one
row by primary key.

**Counting and summing are done in the database.** "How many documents
does this case already hold" and "how many bytes are we storing" are both
aggregates, and pulling the rows back to count them in Python would read
the metadata of twenty documents to produce one integer.
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.casework.models import CaseAttachment, CaseAttachmentBlob, CaseNote

__all__ = ["CaseworkRepository"]


class CaseworkRepository:
    """Notes, attachment metadata and attachment bytes. No policy."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    # ── Notes ────────────────────────────────────────────────────────

    def add_note(self, note: CaseNote) -> CaseNote:
        self._session.add(note)
        return note

    async def note(self, note_id: str) -> CaseNote | None:
        return await self._session.get(CaseNote, note_id)

    async def notes(self, alert_id: str) -> Sequence[CaseNote]:
        """One case's timeline, oldest first.

        Chronological rather than newest-first: a case file is read as a
        narrative, and the interface reverses it if it wants to.
        """
        statement = (
            select(CaseNote).where(CaseNote.alert_id == alert_id).order_by(CaseNote.created_at)
        )
        return (await self._session.scalars(statement)).all()

    # ── Attachments ──────────────────────────────────────────────────

    def add_attachment(self, attachment: CaseAttachment, content: bytes) -> CaseAttachment:
        """Insert the metadata row and its bytes as one unit.

        The blob is added through the relationship rather than as a
        separate ``session.add``, so SQLAlchemy orders the two inserts
        itself and the foreign key is never written before the row it
        points at.
        """
        attachment.blob = CaseAttachmentBlob(content=content)
        self._session.add(attachment)
        return attachment

    async def attachment(self, attachment_id: str) -> CaseAttachment | None:
        return await self._session.get(CaseAttachment, attachment_id)

    async def attachments(self, alert_id: str) -> Sequence[CaseAttachment]:
        statement = (
            select(CaseAttachment)
            .where(CaseAttachment.alert_id == alert_id)
            .order_by(CaseAttachment.created_at)
        )
        return (await self._session.scalars(statement)).all()

    async def content(self, attachment_id: str) -> bytes | None:
        """The stored bytes, by primary key, and nothing else.

        Returns the column rather than the ORM object: the blob entity has
        no other field worth loading, and selecting the scalar keeps the
        bytes out of the identity map, where they would stay resident for
        the rest of the request.
        """
        statement = select(CaseAttachmentBlob.content).where(
            CaseAttachmentBlob.attachment_id == attachment_id
        )
        return await self._session.scalar(statement)

    async def discard_content(self, attachment_id: str) -> None:
        """Destroy the bytes, keep the record that they existed.

        Issued as a ``DELETE`` on the blob table rather than by loading
        the object: the row being deleted is the one thing in this schema
        that must not be read into memory on its way out.
        """
        blob = await self._session.get(CaseAttachmentBlob, attachment_id)
        if blob is not None:
            await self._session.delete(blob)

    # ── Aggregates ───────────────────────────────────────────────────

    async def live_attachment_count(self, alert_id: str) -> int:
        """Documents still held for a case — withdrawn ones excluded.

        The per-case ceiling is about stored bytes, so a withdrawn
        document, whose bytes are gone, must not consume a slot.
        """
        statement = (
            select(func.count())
            .select_from(CaseAttachment)
            .where(
                CaseAttachment.alert_id == alert_id,
                CaseAttachment.withdrawn_at.is_(None),
            )
        )
        return await self._session.scalar(statement) or 0

    async def digest_exists(self, alert_id: str, content_sha256: str) -> bool:
        """Whether this exact document is already held for this case.

        Checked before the insert so the uploader gets a sentence naming
        the duplicate rather than a unique-violation traceback. The
        partial unique index behind it is still the authority — this is the
        courtesy, not the control.
        """
        statement = select(CaseAttachment.id).where(
            CaseAttachment.alert_id == alert_id,
            CaseAttachment.content_sha256 == content_sha256,
            CaseAttachment.withdrawn_at.is_(None),
        )
        return await self._session.scalar(statement) is not None

    async def stored_bytes(self) -> int:
        """Total bytes held across every case file still holding bytes.

        The operational number for storing documents in the database: it
        is what grows the backup, and the only one of these figures an
        operator needs on a dashboard.
        """
        statement = select(func.coalesce(func.sum(CaseAttachment.byte_size), 0)).where(
            CaseAttachment.withdrawn_at.is_(None)
        )
        return int(await self._session.scalar(statement) or 0)
